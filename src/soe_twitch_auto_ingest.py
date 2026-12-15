from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import tempfile
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from soe_automation import (
    load_automation_settings,
    normalize_automation_settings,
    save_automation_settings,
)

from soe_paths import CLIPS_ROOT, ROOT, SOURCE_ROOT, TOOLS_ROOT
from soe_autopilot import apply_autopilot, load_autopilot_settings, save_autopilot_settings
from soe_core import ShortReviewOutcome, configure_process_control, engine_status, scan_media_files
from soe_live_stream import LiveStreamError, LiveTwitchSession, normalize_twitch_channel
from soe_content_rotation import load_youtube_cooldowns, record_youtube_facecam_rejection
from soe_facecam import ContentRejection
import soe_edit_chime
import soe_review_miss
REVIEW_DIR = ROOT / "review_data"
STATUS_FILE = REVIEW_DIR / "twitch_auto_status.json"
REFERENCE_FILE = REVIEW_DIR / "reference_videos.json"
NOTIFICATION_SETTINGS = REVIEW_DIR / "notification_settings.json"
INBOX = ROOT / "inbox"
PORT = 8766
MAX_DOWNLOADS_PER_SCAN = 12
YT_MAX_DOWNLOADS_PER_SCAN = 3
YT_SHORT_EDITOR_MAX_SECONDS = 65
YT_SHORT_PRIORITY_FRESHNESS = timedelta(days=1)
YT_RESULTS_PER_QUERY = 10
YT_MAX_SOURCE_SECONDS = 20 * 60
MAX_YOUTUBE_AGE_DAYS = 30
YT_DOWNLOAD_ROOT = ROOT / "downloads" / "YouTube"
UPLOAD_QUEUE_DIR = ROOT / "upload_queue"
YT_ARCHIVE_FILE = REVIEW_DIR / "youtube_download_archive.json"
YT_CONTENT_COOLDOWN_FILE = REVIEW_DIR / "youtube_facecam_retry.json"
CACHE_CLEANUP_SETTINGS = REVIEW_DIR / "download_cache_cleanup.json"
TWITCH_CLIP_ARCHIVE_FILE = REVIEW_DIR / "twitch_public_clip_archive.json"
# Clips whose review finished with a definite "no" are not picked again, so the
# next scan moves on to clips nobody has reviewed. Bump the schema when the
# review itself changes, so every clip gets one fresh look under the new rules.
TWITCH_REVIEWED_FILE = REVIEW_DIR / "twitch_reviewed_clips.json"
TWITCH_REVIEW_SCHEMA = "twitch-review-v1"
TWITCH_REVIEWED_LIMIT = 3000
YT_DISCOVERY_QUERIES = [
    "GTA 6 streamer reactions facecam",
    "GTA 6 streamer reacts live funny moments",
    "GTA 6 Twitch streamer rage surprise reaction",
    "GTA 6 live streamer no way reaction",
    "GTA 6 roleplay creator facecam reactions",
]
SCAN_DAYS = 7
LOCK = threading.Lock()
SCAN_MUTEX = threading.Lock()
SCAN_CONTROL_LOCK = threading.Lock()
SCAN_RUNNING = False
CANCEL_FILE = REVIEW_DIR / "soe_cancel.flag"
ACTIVE_PROCESS: subprocess.Popen | None = None
ACTIVE_PROCESSES: dict[int, subprocess.Popen] = {}
PROCESS_LOCK = threading.Lock()
APP_SHUTTING_DOWN = threading.Event()
LIVE_EDIT_PROCESSES: dict[int, subprocess.Popen] = {}
SCAN_FINISHED = threading.Event()
SCAN_FINISHED.set()
YOUTUBE_CONNECT_REQUEST = threading.Event()
YOUTUBE_CLIENT_FILE = ROOT / "youtube_client_secret.json"
YOUTUBE_TOKEN_FILE = REVIEW_DIR / "youtube_token.json"
AUTOMATION_SETTINGS_FILE = REVIEW_DIR / "automation_settings.json"
UPDATE_IN_PROGRESS = threading.Event()
UPDATE_LOCK = threading.Lock()
UPDATE_TICKET: dict[str, Any] = {}
UPDATE_STATUS: dict[str, Any] = {"state": "idle", "message": "No update installation has started.",
                                 "downloaded_bytes": 0, "total_bytes": None}
AUTOPILOT_SETTINGS_FILE = REVIEW_DIR / "autopilot_settings.json"
AUTO_SCAN_WAKE = threading.Event()
LIVE_SESSION: LiveTwitchSession | None = None
LIVE_SESSION_LOCK = threading.Lock()

# Shared dashboard/scan state. The HTTP status endpoint and scan worker both
# read and update this dictionary under LOCK.
STATE: dict[str, Any] = {
    "status": "idle",
    "message": "SOE — Stream Optimization Engine is ready. Select Scan when you want to start.",
    "found": 0,
    "downloaded": 0,
    "processed": 0,
    "errors": [],
    "cancel_requested": False,
    "updated_at": datetime.now(timezone.utc).isoformat(),
    "youtube_upload_status": "Waiting for the first finished clip.",
    "auto_scan_enabled": False,
    "auto_scan_interval_hours": 6,
    "next_auto_scan_at": None,
    "core_engine": engine_status(),
}


def cancel_requested() -> bool:
    return APP_SHUTTING_DOWN.is_set() or CANCEL_FILE.exists()


def raise_if_cancelled() -> None:
    if cancel_requested():
        raise InterruptedError("Scan cancelled by user.")


def stop_process_tree(proc: subprocess.Popen) -> None:
    """Stop the full media-process tree without blocking for a long taskkill timeout."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.Popen(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def request_stop_process_tree(proc: subprocess.Popen) -> None:
    """Terminate one subprocess and its descendants without blocking the UI."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # taskkill handles descendants; Popen.kill guarantees the tracked root
        # is terminated even if taskkill is delayed or unavailable.
        try:
            subprocess.Popen(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            pass
        try:
            proc.kill()
        except Exception:
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        else:
            def escalate() -> None:
                time.sleep(0.5)
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        try:
                            proc.kill()
                        except Exception:
                            pass
            threading.Thread(
                target=escalate, name="SOE-cancel-escalation", daemon=True
            ).start()


def request_stop_active_process() -> int:
    """Terminate every active media/search subprocess owned by the scan."""
    with PROCESS_LOCK:
        processes = list(ACTIVE_PROCESSES.values())
        if ACTIVE_PROCESS is not None and all(
            item is not ACTIVE_PROCESS for item in processes
        ):
            processes.append(ACTIVE_PROCESS)
    return request_stop_owned_processes(processes)


def request_stop_owned_processes(processes: list[subprocess.Popen]) -> int:
    """Stop only processes explicitly registered by an SOE worker."""
    stopped = 0
    for process in processes:
        try:
            if process.poll() is None:
                request_stop_process_tree(process)
                stopped += 1
        except Exception:
            # One inaccessible child must not prevent stopping the others.
            continue
    return stopped


def observe_active_process(
    proc: subprocess.Popen | None,
    active: bool = True,
) -> None:
    """Register/unregister the exact child so overlapping media work cannot clear it."""
    global ACTIVE_PROCESS
    with PROCESS_LOCK:
        if proc is None:
            return
        pid = int(proc.pid)
        if active:
            ACTIVE_PROCESSES[pid] = proc
            ACTIVE_PROCESS = proc
        else:
            ACTIVE_PROCESSES.pop(pid, None)
            if ACTIVE_PROCESS is proc:
                ACTIVE_PROCESS = next(reversed(ACTIVE_PROCESSES.values()), None) if ACTIVE_PROCESSES else None


def run_cancellable(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    global ACTIVE_PROCESS
    raise_if_cancelled()
    process_options = (
        {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        if os.name == "nt" else {"start_new_session": True}
    )
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", **process_options
    )
    observe_active_process(proc, True)
    started = time.monotonic()
    try:
        while True:
            if cancel_requested():
                stop_process_tree(proc)
                try: proc.communicate(timeout=3)
                except Exception: pass
                raise InterruptedError("Scan cancelled by user.")
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                stop_process_tree(proc)
                try: proc.communicate(timeout=3)
                except Exception: pass
                raise TimeoutError(f"yt-dlp exceeded its {timeout}-second limit.")
            try:
                stdout, stderr = proc.communicate(timeout=min(0.25, remaining))
                if cancel_requested():
                    raise InterruptedError("Scan cancelled by user.")
                return subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                continue
    finally:
        observe_active_process(proc, False)


def load_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def http_json(url: str, method: str = "GET", headers: dict[str, str] | None = None,
              form: dict[str, str] | None = None, timeout: int = 30) -> dict[str, Any]:
    body = urllib.parse.urlencode(form).encode("utf-8") if form is not None else None
    h = {"User-Agent": "SOE-Local-GTA-Clipper/0.7"}
    if headers:
        h.update(headers)
    if form is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=body, headers=h, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def save_state() -> None:
    with LOCK:
        snapshot = dict(STATE)
    snapshot["updated_at"] = datetime.now(timezone.utc).isoformat()
    save_json(STATUS_FILE, snapshot)


def set_state(**kwargs: Any) -> None:
    with LOCK:
        STATE.update(kwargs)
        STATE["updated_at"] = datetime.now(timezone.utc).isoformat()
        snapshot = dict(STATE)
    save_json(STATUS_FILE, snapshot)


GTA_VI_TITLE_RE = re.compile(
    r"\b(?:gta\s*(?:6|vi)|grand theft auto\s*(?:6|vi))\b",
    re.IGNORECASE,
)


def is_gta6_candidate_title(title: str) -> bool:
    """Require an explicit GTA VI identifier; reject GTA V-only or ambiguous titles."""
    return bool(GTA_VI_TITLE_RE.search(str(title or "")))


def is_reaction_source_candidate(item: dict[str, Any]) -> bool:
    """Require metadata that points to creator reaction content before downloading."""
    title = str(item.get("title") or "").casefold()
    description = str(item.get("description") or "").casefold()
    text = title + " " + description
    intent_terms = (
        "streamer reaction", "streamer reacts", "streamer react",
        "creator reaction", "creator reacts", "reaction", "reacts to",
        "reacted to", "facecam", "streamer", "streaming", "live stream",
        "twitch", "streamer rage", "streamer screams", "streamer surprised",
        "roleplay reaction", "gta rp streamer",
    )
    low_value_terms = (
        "jason and lucia are a couple", "relationship explained",
        "official trailer", "teaser trailer", "update explained",
        "release date", "review", "benchmark", "graphics comparison",
    )
    if any(term in title for term in low_value_terms):
        return False
    return any(term in text for term in intent_terms)


TWITCH_GQL_CLIENT_ID = "ue6666qo983tsx6so1t0vnawi233wa"
TWITCH_GQL_CLIPS_HASH = "cc14976959c8f31c617e956a7c4c32216c3e04f6b586088b7bf49561c35e841b"
TWITCH_GTA_CATEGORY_SLUG = "grand-theft-auto-vi"
TWITCH_CLIP_PAGE_SIZE = 20
TWITCH_CLIP_MAX_PAGES = 5


def twitch_public_graphql(variables: dict[str, Any]) -> dict[str, Any]:
    """Read Twitch's public GTA VI clip directory without a user login or OAuth token.

    This uses the same public persisted GraphQL query used by Twitch's web clip
    directory. It only reads public category clips; it does not act on an account.
    """
    raise_if_cancelled()
    operation = {
        "operationName": "ClipsCards__Game",
        "variables": variables,
        "extensions": {
            "persistedQuery": {
                "version": 1,
                "sha256Hash": TWITCH_GQL_CLIPS_HASH,
            }
        },
    }
    request = urllib.request.Request(
        "https://gql.twitch.tv/gql",
        data=json.dumps([operation]).encode("utf-8"),
        headers={
            "Content-Type": "text/plain;charset=UTF-8",
            "Client-ID": TWITCH_GQL_CLIENT_ID,
            "Origin": "https://www.twitch.tv",
            "Referer": (
                "https://www.twitch.tv/directory/category/"
                + TWITCH_GTA_CATEGORY_SLUG
                + "/clips?range=7d"
            ),
            "User-Agent": "Mozilla/5.0 SOE-YaKo",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        payload = json.loads(response.read().decode("utf-8"))
    raise_if_cancelled()
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        raise RuntimeError("Twitch returned an unexpected public clip-directory response.")
    result = payload[0]
    if result.get("errors"):
        details = "; ".join(
            str(item.get("message") or "Twitch clip directory error")
            for item in result["errors"][:3]
            if isinstance(item, dict)
        )
        raise RuntimeError(details or "Twitch could not load public category clips.")
    data = result.get("data") or {}
    game = data.get("game") if isinstance(data, dict) else None
    if not isinstance(game, dict):
        raise RuntimeError(
            "Twitch's public GTA VI category clip feed is unavailable. "
            "SOE will continue with other sources."
        )
    return game


def parse_date(value: str | None) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return datetime.now(timezone.utc) - timedelta(days=SCAN_DAYS)


def clip_trend(clip: dict[str, Any]) -> tuple[float, float]:
    views = max(0, int(clip.get("view_count") or 0))
    created = parse_date(clip.get("created_at"))
    age_hours = max(1.0, (datetime.now(timezone.utc) - created).total_seconds() / 3600)
    per_hour = views / age_hours
    import math
    freshness = max(0.0, 1.0 - min(age_hours, 24 * 7) / (24 * 7))
    score = min(100.0, 22 * math.log10(per_hour + 1) + 5 * math.log10(views + 1) + 12 * freshness)
    return round(score, 1), round(per_hour, 1)


def discover_twitch_clips() -> list[dict[str, Any]]:
    """Discover recent, public GTA VI clips without connecting a Twitch account."""
    now = datetime.now(timezone.utc)
    earliest = now - timedelta(days=SCAN_DAYS)
    cursor: str | None = None
    all_clips: dict[str, dict[str, Any]] = {}

    for page_number in range(TWITCH_CLIP_MAX_PAGES):
        raise_if_cancelled()
        variables: dict[str, Any] = {
            "categorySlug": TWITCH_GTA_CATEGORY_SLUG,
            "limit": TWITCH_CLIP_PAGE_SIZE,
            "criteria": {"filter": "LAST_WEEK"},
        }
        if cursor:
            variables["cursor"] = cursor
        game = twitch_public_graphql(variables)
        clips_container = game.get("clips") or {}
        edges = clips_container.get("edges") or []
        if not isinstance(edges, list) or not edges:
            break

        next_cursor = None
        for edge in edges:
            raise_if_cancelled()
            if not isinstance(edge, dict):
                continue
            next_cursor = edge.get("cursor") or next_cursor
            node = edge.get("node")
            if not isinstance(node, dict):
                continue
            clip_id = str(node.get("id") or "")
            slug = str(node.get("slug") or "")
            broadcaster = node.get("broadcaster") or {}
            creator = node.get("creator") or {}
            broadcaster_login = str(
                (broadcaster.get("login") if isinstance(broadcaster, dict) else "")
                or ""
            )
            if not clip_id or not slug or not broadcaster_login:
                continue
            duration = float(node.get("durationSeconds") or 0)
            language = str(node.get("language") or "")
            created_at = str(node.get("createdAt") or "").strip()
            if not created_at:
                continue
            try:
                created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            except ValueError:
                continue
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created < earliest or duration < 8 or duration > 60:
                continue
            if language and language not in {"en", "other"}:
                continue
            trend, velocity = clip_trend({
                "view_count": node.get("viewCount"),
                "created_at": created_at,
            })
            broadcaster_name = str(
                (broadcaster.get("displayName") if isinstance(broadcaster, dict) else "")
                or broadcaster_login
            )
            creator_name = str(
                (creator.get("displayName") if isinstance(creator, dict) else "")
                or (creator.get("login") if isinstance(creator, dict) else "")
                or "Twitch creator"
            )
            url = f"https://www.twitch.tv/{broadcaster_login}/clip/{slug}"
            item = {
                "id": clip_id,
                "slug": slug,
                "url": url,
                "embed_url": f"https://clips.twitch.tv/embed?clip={slug}",
                "thumbnail_url": node.get("thumbnailURL"),
                "title": str(node.get("title") or "GTA VI Twitch clip"),
                "broadcaster_id": str(
                    (broadcaster.get("id") if isinstance(broadcaster, dict) else "") or ""
                ),
                "broadcaster_name": broadcaster_name,
                "creator_name": creator_name,
                "view_count": int(node.get("viewCount") or 0),
                "created_at": created_at,
                "duration": duration,
                "language": language,
                "game_name": "Grand Theft Auto VI",
                "trend_score": trend,
                "views_per_hour": velocity,
                "platform": "Twitch",
                "kind": "twitch_auto_discovered",
            }
            all_clips[clip_id] = item

        cursor = str(next_cursor) if next_cursor else None
        if not cursor or len(edges) < TWITCH_CLIP_PAGE_SIZE:
            break

    return sorted(
        all_clips.values(),
        key=lambda item: (
            item.get("trend_score", 0),
            item.get("view_count", 0),
        ),
        reverse=True,
    )


def update_reference_feed(clips: list[dict[str, Any]]) -> None:
    existing = load_json(REFERENCE_FILE, [])
    if not isinstance(existing, list):
        existing = []
    by_id = {str(x.get("id")): x for x in existing if isinstance(x, dict) and x.get("id")}
    for c in clips:
        clip_id = str(c["id"])
        by_id[f"twitch:{clip_id}"] = {
            "id": f"twitch:{clip_id}",
            "platform": "Twitch",
            "external_id": clip_id,
            "title": c.get("title") or "Twitch GTA 6 clip",
            "creator": c.get("broadcaster_name") or "Twitch streamer",
            "description": f"{c.get('game_name','GTA')} clip by {c.get('creator_name','Twitch user')}",
            "url": c.get("url"),
            "embed_url": c.get("embed_url"),
            "thumbnail": c.get("thumbnail_url"),
            "views": c.get("view_count"),
            "likes": None,
            "comments": None,
            "published_at": c.get("created_at"),
            "trend_score": c.get("trend_score"),
            "views_per_hour": c.get("views_per_hour"),
            "duration": c.get("duration"),
            "query": f"Automatic Twitch discovery · {c.get('game_name','GTA')}",
            "kind": "twitch_auto_discovered"
        }
    save_json(REFERENCE_FILE, list(by_id.values()))


def download_twitch_public_clip(clip: dict[str, Any], target: Path) -> None:
    """Download one public Twitch clip through yt-dlp; no creator/account token is used."""
    url = str(clip.get("url") or "")
    if not url.startswith("https://www.twitch.tv/") or "/clip/" not in url:
        raise ValueError("SOE received an invalid public Twitch clip URL.")
    command = yt_dlp_command() + [
        "--no-warnings",
        "--quiet",
        "--no-progress",
        "--no-part",
        "--no-playlist",
        "--format", "best[ext=mp4]/best",
        "--remux-video", "mp4",
        "--socket-timeout", "20",
        "--output", str(target),
        url,
    ]
    result = run_cancellable(command, timeout=120)
    if result.returncode:
        detail = (result.stderr or result.stdout or "yt-dlp could not download this public Twitch clip.").strip()
        raise RuntimeError(detail[-500:])
    if not target.is_file() or target.stat().st_size < 80_000:
        raise RuntimeError("Downloaded public Twitch clip is empty or unexpectedly small.")


def parse_youtube_upload_date(value: Any) -> datetime | None:
    raw = str(value or "")
    if len(raw) == 8 and raw.isdigit():
        try:
            return datetime.strptime(raw, "%Y%m%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YT_DURATION_CHECK_LIMIT = 6
# Without a connected YouTube account SOE searches through yt-dlp. yt-dlp waits
# between its requests so SOE never sends YouTube a burst, and after YouTube asks
# for a check, scheduled scans leave YouTube alone for a day.
YT_SECONDS_BETWEEN_REQUESTS = 3
YT_ACCESS_PAUSE = timedelta(hours=24)
YT_ACCESS_PAUSED_UNTIL: datetime | None = None
YT_DURATION_FALLBACK_QUERIES = ("GTA 6 streamer reaction short", "GTA VI trailer reaction facecam clip")
YT_ENTRY_COUNTERS = (
    "entries_seen", "invalid_id", "duration_filtered", "duration_unknown", "too_short",
    "too_long", "live_or_upcoming", "unavailable_entries", "title_filtered",
    "stale_filtered", "missing_date_filtered", "accepted",
)


def youtube_duration(entry: dict[str, Any]) -> float | None:
    numeric = entry.get("duration")
    if type(numeric) in (int, float, str):
        try:
            seconds = float(numeric)
            if math.isfinite(seconds) and seconds > 0:
                return seconds
        except (TypeError, ValueError, OverflowError):
            pass
    # yt-dlp documents this alternative display field. Do not treat arbitrary
    # title text, approximate video lengths, a stream start time, or zero as proof.
    display = entry.get("duration_string")
    if isinstance(display, str) and re.fullmatch(r"\d{1,3}(?::[0-5]\d){1,2}", display, flags=re.ASCII):
        seconds = 0
        for part in display.split(":"):
            seconds = seconds * 60 + int(part)
        return float(seconds) if seconds else None
    return None


def _blocked_youtube_entry(entry: dict[str, Any]) -> str | None:
    if entry.get("is_live") is True or entry.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        return "live_or_upcoming"
    if entry.get("availability") in ("private", "premium_only", "subscriber_only", "needs_auth", "unlisted"):
        return "unavailable_entries"
    return None


def _canonical_youtube_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def youtube_trend(entry: dict[str, Any]) -> tuple[float, float]:
    def safe_count(key: str) -> int:
        try:
            return max(0, min(2**53 - 1, int(entry.get(key) or 0)))
        except (TypeError, ValueError, OverflowError):
            return 0
    views = safe_count("view_count")
    published = parse_youtube_upload_date(entry.get("upload_date"))
    age_hours = max(1.0, (datetime.now(timezone.utc) - published).total_seconds() / 3600) if published else 24 * 30
    velocity = views / age_hours
    likes = safe_count("like_count")
    comments = safe_count("comment_count")
    like_rate = likes / max(views, 1)
    comment_rate = comments / max(views, 1)
    freshness = max(0.0, 1.0 - min(age_hours, 24 * 30) / (24 * 30))
    score = min(100.0, 27 * math.log10(velocity + 1) + 8 * math.log10(views + 1)
                + 14 * freshness + min(12, like_rate * 500 + comment_rate * 1500))
    return round(score, 1), round(velocity, 1)


def deno_runtime_path() -> Path | None:
    """Find SOE's bundled Deno runtime, then a developer-installed runtime."""
    bundled_names = ("deno.exe", "deno") if os.name == "nt" else ("deno", "deno.exe")
    for name in bundled_names:
        bundled = TOOLS_ROOT / name
        if bundled.is_file() and (os.name == "nt" or os.access(bundled, os.X_OK)):
            return bundled
    discovered = shutil.which("deno")
    return Path(discovered).resolve() if discovered else None


def youtube_runtime_args() -> list[str]:
    """Explicitly give yt-dlp the JavaScript runtime required for YouTube EJS."""
    runtime = deno_runtime_path()
    if runtime is None:
        raise RuntimeError(
            "YouTube discovery requires the Deno JavaScript runtime for current "
            "YouTube challenge solving. The bundled runtime is missing. Reinstall "
            "the latest SOE build; source developers can install Deno 2.3 or newer."
        )
    return ["--js-runtimes", f"deno:{runtime}"]


def yt_dlp_command() -> list[str]:
    """Use the platform-native bundled yt-dlp executable in packaged builds."""
    bundled_names = ("yt-dlp.exe", "yt-dlp", "yt-dlp_macos") if os.name == "nt" else (
        "yt-dlp", "yt-dlp_macos", "yt-dlp.exe"
    )
    for name in bundled_names:
        bundled = TOOLS_ROOT / name
        if bundled.is_file() and (os.name == "nt" or os.access(bundled, os.X_OK)):
            return [str(bundled)]
    if getattr(sys, "frozen", False):
        raise RuntimeError(
            f"SOE's bundled yt-dlp tool is missing or not executable in {TOOLS_ROOT}. "
            "Close SOE and reinstall the latest matching desktop build."
        )
    return [sys.executable, "-m", "yt_dlp"]


def search_youtube_with_diagnostics(
    query: str, sort_by: str = "relevance"
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Search YouTube without suppressing extractor errors and explain empty results."""
    if sort_by not in {"relevance", "date"}:
        raise ValueError("YouTube search sort must be relevance or date.")
    from soe_youtube_api_search import YouTubeApiQuotaExhausted, official_search_entries
    try:
        api_entries = official_search_entries(
            query, max_results=YT_RESULTS_PER_QUERY,
            days=7 if sort_by == "date" else MAX_YOUTUBE_AGE_DAYS,
        )
    except YouTubeApiQuotaExhausted:
        return [], {**dict.fromkeys(YT_ENTRY_COUNTERS, 0), "duration_candidates": [],
                    "provider_blocker": "api_quota", "source": "youtube_data_api",
                    "warning": _youtube_provider_message("api_quota")}
    if api_entries is not None:
        found, counters, duration_candidates = _eligible_youtube_metadata(api_entries, query)
        if sort_by == "date":
            found.sort(key=lambda item: str(item.get("published_at") or ""), reverse=True)
        return found, {**counters, "warning": None, "duration_candidates": duration_candidates,
                       "provider_blocker": None, "source": "youtube_data_api"}
    if sort_by == "date":
        # Use yt-dlp's supported YouTube search-URL extractor with YouTube's
        # current "Upload date: This week" filter. YouTube removed the old
        # chronological sort control, so SOE applies an exact local newest-first
        # sort after filtering the returned upload dates.
        search_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({
            "search_query": query,
            "sp": "EgIIAw==",
        })
        playlist_options = ["--playlist-items", f"1:{YT_RESULTS_PER_QUERY}"]
    else:
        search_url = f"ytsearch{YT_RESULTS_PER_QUERY}:{query}"
        playlist_options = ["--no-playlist"]
    # Search still expands metadata for every result: a flat playlist can
    # omit the upload date or creator details needed by the eligibility gates.
    # Only the later, selected download needs to fetch streaming manifests.
    command = yt_dlp_command() + youtube_runtime_args() + [
        "--ignore-config", "--skip-download", "--dump-single-json", "--ignore-no-formats-error",
        "--quiet", "--no-progress",
        "--extractor-args", "youtube:approximate_date;skip=hls,dash",
        "--sleep-requests", str(YT_SECONDS_BETWEEN_REQUESTS),
        "--socket-timeout", "12", *playlist_options, search_url
    ]
    result = run_cancellable(command, timeout=35 + YT_RESULTS_PER_QUERY * (YT_SECONDS_BETWEEN_REQUESTS + 4))
    raw = (result.stdout or "").strip()
    provider_blocker = _youtube_provider_blocker(result.stderr or "")
    if not raw and result.returncode != 0 and not provider_blocker:
        raise RuntimeError(
            (result.stderr or f"yt-dlp exited with code {result.returncode} and returned no search data.").strip()[-900:]
        )
    if not raw:
        return [], {**dict.fromkeys(YT_ENTRY_COUNTERS, 0), "duration_candidates": [],
                    "provider_blocker": provider_blocker,
                    "warning": (_youtube_provider_message(provider_blocker) if provider_blocker
                                else (result.stderr or "").strip()[-500:] or None)}

    data: Any = None
    entries: list[Any] = []
    parse_warning: str | None = None
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            raw_entries = data.get("entries", [])
            if isinstance(raw_entries, list):
                entries = raw_entries
            if not entries and data.get("id"):
                entries = [data]
        elif isinstance(data, list):
            entries = data
    except json.JSONDecodeError as exc:
        parse_warning = f"Could not parse yt-dlp JSON output: {exc}"
        for line in raw.splitlines():
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    entries.append(item)
            except json.JSONDecodeError:
                continue

    if not entries and result.returncode != 0 and not provider_blocker:
        detail = (result.stderr or raw or f"yt-dlp exited with code {result.returncode}.").strip()
        raise RuntimeError(detail[-900:])
    if not entries and parse_warning and not provider_blocker:
        raise RuntimeError((parse_warning + " Output: " + raw[-500:])[-900:])

    found, counters, duration_candidates = _eligible_youtube_metadata(entries, query)
    if sort_by == "date":
        found.sort(key=lambda item: str(item.get("published_at") or ""), reverse=True)
    warning = None
    if provider_blocker:
        # A successful process can contain partial JSON from a blocked query.
        # Count it for diagnosis but never use it to authorize another request.
        found, duration_candidates = [], []
        counters["accepted"] = 0
        warning = _youtube_provider_message(provider_blocker)
    elif result.returncode != 0:
        warning = (result.stderr or f"yt-dlp exited with code {result.returncode}.").strip()[-500:]
    return found, {**counters, "warning": warning, "duration_candidates": duration_candidates,
                   "provider_blocker": provider_blocker}


def _eligible_youtube_metadata(entries: list, query: str):
    found: list[dict[str, Any]] = []
    counters = dict.fromkeys(YT_ENTRY_COUNTERS, 0)
    counters["entries_seen"] = len(entries)
    duration_candidates = []
    now = datetime.now(timezone.utc)
    for entry in entries:
        if not isinstance(entry, dict):
            counters["invalid_id"] += 1
            continue
        video_id = str(entry.get("id") or "")
        if not YOUTUBE_VIDEO_ID.fullmatch(video_id):
            counters["invalid_id"] += 1
            continue
        blocked = _blocked_youtube_entry(entry)
        if blocked:
            counters[blocked] += 1
            continue
        duration = youtube_duration(entry)
        if duration is None:
            counters["duration_unknown"] += 1
            published = parse_youtube_upload_date(entry.get("upload_date"))
            if (is_gta6_candidate_title(entry.get("title")) and is_reaction_source_candidate(entry)
                    and (published is None or -timedelta(days=1) <= now - published <= timedelta(days=MAX_YOUTUBE_AGE_DAYS))):
                duration_candidates.append(video_id)
            continue
        if not 8 <= duration <= YT_MAX_SOURCE_SECONDS:
            counters["duration_filtered"] += 1
            counters["too_short" if duration < 8 else "too_long"] += 1
            continue
        published = parse_youtube_upload_date(entry.get("upload_date"))
        if published is None:
            counters["missing_date_filtered"] += 1
            continue
        if not -timedelta(days=1) <= now - published <= timedelta(days=MAX_YOUTUBE_AGE_DAYS):
            counters["stale_filtered"] += 1
            continue
        title = str(entry.get("title") or "Untitled YouTube video")
        if not is_gta6_candidate_title(title):
            counters["title_filtered"] += 1
            continue
        score, velocity = youtube_trend(entry)
        try:
            views = max(0, int(entry.get("view_count") or 0))
        except (TypeError, ValueError, OverflowError):
            views = 0
        found.append({
            "id": f"youtube:{video_id}", "platform": "YouTube", "external_id": video_id,
            "title": title, "creator": str(entry.get("channel") or entry.get("uploader") or "YouTube creator"),
            "description": str(entry.get("description") or "")[:1000],
            "url": _canonical_youtube_url(video_id), "embed_url": f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0",
            "thumbnail": str(entry.get("thumbnail") or f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg"),
            "views": views, "likes": entry.get("like_count"),
            "comments": entry.get("comment_count"),
            "published_at": published.isoformat() if published else None,
            "views_per_hour": velocity, "trend_score": score, "duration": duration,
            "query": query, "kind": "youtube_auto_discovered",
            "discovered_at": datetime.now(timezone.utc).isoformat()
        })

    counters["accepted"] = len(found)
    return found, counters, duration_candidates


class YouTubeDiscoveryRestricted(RuntimeError):
    """YouTube explicitly rate-limited the request or requires verification."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(_youtube_provider_message(reason))


def _youtube_provider_blocker(message: str) -> str | None:
    text = message.casefold()
    if re.search(r"\b(?:http(?: error)?|status(?: code)?)[ :]+429\b", text) or "too many requests" in text:
        return "rate_limited"
    if any(term in text for term in ("not a bot", "captcha", "sign in to watch", "sign in to confirm", "login required")):
        return "access_verification"
    return None


def _youtube_provider_message(reason: str) -> str:
    if reason == "api_quota":
        return ("Your connected YouTube account used today's free search allowance. "
                "SOE will search YouTube again tomorrow.")
    if reason == "rate_limited":
        return "YouTube rate-limited discovery. SOE stopped YouTube requests and scheduled scans will skip YouTube for 24 hours."
    return ("YouTube requested an access or sign-in check. SOE stopped YouTube requests and "
            "scheduled scans will skip YouTube for 24 hours.")


def youtube_access_paused_until(now: datetime | None = None) -> datetime | None:
    now = now or datetime.now(timezone.utc)
    until = YT_ACCESS_PAUSED_UNTIL
    return until if until is not None and now < until else None


def pause_youtube_access(reason: str) -> None:
    """Remember YouTube's check so scheduled scans don't ask again straight away."""
    global YT_ACCESS_PAUSED_UNTIL
    if reason in {"access_verification", "rate_limited"}:
        YT_ACCESS_PAUSED_UNTIL = datetime.now(timezone.utc) + YT_ACCESS_PAUSE


def _resolve_youtube_duration_metadata(video_ids: list[str]) -> list[dict[str, Any]]:
    """One bounded metadata-only watch extraction; never download unresolved sources.

    Unlike search, ask yt-dlp's normal watch extractor with its default clients
    and normal manifest metadata enabled. No alternate client or auth workaround.
    """
    ids = list(dict.fromkeys(video_id for video_id in video_ids if YOUTUBE_VIDEO_ID.fullmatch(video_id)))[:YT_DURATION_CHECK_LIMIT]
    if not ids:
        return []
    command = yt_dlp_command() + youtube_runtime_args() + [
        "--ignore-config", "--skip-download", "--dump-json", "--ignore-errors",
        "--no-playlist", "--ignore-no-formats-error", "--quiet", "--no-progress",
        "--socket-timeout", "6", "--retries", "0", "--extractor-retries", "0",
        "--extractor-args", "youtube:approximate_date", "--",
        *(_canonical_youtube_url(video_id) for video_id in ids),
    ]
    result = run_cancellable(command, timeout=25)
    blocker = _youtube_provider_blocker(result.stderr or "")
    if blocker:
        raise YouTubeDiscoveryRestricted(blocker)
    resolved: dict[str, dict[str, Any]] = {}
    for line in (result.stdout or "").splitlines():
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"] in ids:
            resolved.setdefault(entry["id"], entry)
    return list(resolved.values())


def search_youtube(query: str, sort_by: str = "relevance") -> list[dict[str, Any]]:
    """Search public YouTube metadata with yt-dlp; no account cookies are used."""
    return search_youtube_with_diagnostics(query, sort_by=sort_by)[0]

def discovery_rank_score(item: dict[str, Any]) -> float:
    """Rank observed discovery evidence, not predicted future virality."""
    base = max(0.0, min(100.0, float(item.get("trend_score") or 0)))
    matched = item.get("matched_queries") if isinstance(item.get("matched_queries"), list) else []
    coverage_bonus = min(6.0, max(0, len(set(matched)) - 1) * 1.5)
    title = str(item.get("title") or "").casefold()
    terms = ("highlight", "moment", "reaction", "funny", "fail", "chase", "escape", "roleplay", "heist", "secret")
    intent_bonus = min(3.0, sum(0.5 for term in terms if term in title))
    try:
        duration = max(0.0, float(item.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0.0
    duration_penalty = 2.0 if duration > 12 * 60 else 0.0
    return round(max(0.0, min(100.0, base + coverage_bonus + intent_bonus - duration_penalty)), 1)


def merge_discovery_result(by_id: dict[str, dict[str, Any]], item: dict[str, Any], query: str) -> None:
    video_id = str(item.get("id") or "")
    if not video_id:
        return
    current = by_id.get(video_id)
    if current is None:
        merged = dict(item)
        merged["matched_queries"] = [query]
        merged["query_coverage"] = 1
        merged["raw_trend_score"] = float(item.get("trend_score") or 0)
        merged["trend_score"] = discovery_rank_score(merged)
        by_id[video_id] = merged
        return
    matched = list(current.get("matched_queries") or [])
    if query not in matched:
        matched.append(query)
    best = dict(item) if float(item.get("trend_score") or 0) > float(current.get("raw_trend_score") or 0) else dict(current)
    best["matched_queries"] = matched
    best["query_coverage"] = len(matched)
    best["raw_trend_score"] = max(float(item.get("trend_score") or 0), float(current.get("raw_trend_score") or 0))
    best["trend_score"] = discovery_rank_score(best)
    for field in ("views", "likes", "comments", "published_at", "views_per_hour", "thumbnail", "description"):
        if best.get(field) in (None, "", 0) and current.get(field) not in (None, "", 0):
            best[field] = current[field]
    by_id[video_id] = best


DEFAULT_VISUAL_AI_MODEL = os.environ.get("SOE_OLLAMA_MODEL", "qwen3.5:9b")
DEFAULT_OLLAMA_GENERATE_URL = os.environ.get(
    "SOE_OLLAMA_URL", "http://localhost:11434/api/generate"
)
# Limit how long a manual scan waits for a service that was not running.
SCAN_VISUAL_START_TIMEOUT = 8.0
SCAN_VISUAL_PROBE_TIMEOUT = 1.0
LOCAL_OLLAMA_REQUIRED = "Use a local Ollama HTTP endpoint on localhost, 127.0.0.1, or ::1."
VISUAL_AI_SETUP_LOCK = threading.Lock()
VISUAL_AI_SETUP_STATE: dict[str, Any] = {
    "status": "idle", "progress": 0, "message": "Visual AI setup has not been started.",
    "model": DEFAULT_VISUAL_AI_MODEL, "error": None,
}


def ollama_binary_path() -> str | None:
    """Find the Ollama CLI installed by the official desktop application."""
    found = shutil.which("ollama")
    if found:
        return found
    candidates: list[Path] = []
    if sys.platform == "darwin":
        candidates.extend([
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
            Path.home() / "Applications/Ollama.app/Contents/Resources/ollama",
        ])
    elif os.name == "nt":
        for root in (os.environ.get("LOCALAPPDATA"), os.environ.get("PROGRAMFILES"), os.environ.get("ProgramW6432")):
            if root:
                candidates.append(Path(root) / "Programs" / "Ollama" / "ollama.exe")
                candidates.append(Path(root) / "Ollama" / "ollama.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def local_ollama_address() -> tuple[str, int] | None:
    """Accept only a literal loopback address or localhost for local setup."""
    try:
        parsed = urllib.parse.urlsplit(DEFAULT_OLLAMA_GENERATE_URL)
        host = parsed.hostname
        if (
            parsed.scheme != "http" or host not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username is not None or parsed.password is not None
        ):
            return None
        return host, parsed.port or 80
    except ValueError:
        return None


def ollama_api_base() -> str:
    if local_ollama_address() is None:
        raise ValueError(LOCAL_OLLAMA_REQUIRED)
    parsed = urllib.parse.urlsplit(DEFAULT_OLLAMA_GENERATE_URL)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", "")).rstrip("/")


def ollama_api_tags(timeout: float = 2.0) -> dict[str, Any]:
    request = urllib.request.Request(
        ollama_api_base() + "/api/tags",
        headers={"Accept": "application/json", "User-Agent": "SOE-Visual-AI-Setup"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise ValueError("Ollama’s local service did not return a valid model list.")
    return payload


def inspect_visual_ai(*, timeout: float = 2.0) -> dict[str, Any]:
    """Check local Ollama and model readiness without launching or downloading anything."""
    base = {
        "model": DEFAULT_VISUAL_AI_MODEL,
        "setup_command": f"ollama pull {DEFAULT_VISUAL_AI_MODEL}",
        "download_url": "https://ollama.com/download",
    }
    if local_ollama_address() is None:
        return dict(base, ready=False, server_ready=False, model_installed=False,
                    ollama_installed=False, configuration_supported=False, error=LOCAL_OLLAMA_REQUIRED)
    try:
        entries = ollama_api_tags(timeout=timeout)["models"]
        names = [
            str(item.get("name") or item.get("model") or "").strip()
            for item in entries if isinstance(item, dict)
        ]
        installed = any(name.casefold() == DEFAULT_VISUAL_AI_MODEL.casefold() for name in names)
        return dict(
            base, ready=installed, server_ready=True, model_installed=installed,
            error=None if installed else f"Ollama is running, but {DEFAULT_VISUAL_AI_MODEL} is not installed.",
        )
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        binary = ollama_binary_path()
        return dict(
            base, ready=False, server_ready=False, ollama_installed=bool(binary), model_installed=False,
            error=(
                "Ollama is installed but its local service is not responding."
                if binary else "Ollama is not installed. Install the Ollama app once, then let SOE finish the model setup."
            ),
        )


def set_visual_ai_setup_state(**updates: Any) -> None:
    with VISUAL_AI_SETUP_LOCK:
        VISUAL_AI_SETUP_STATE.update(updates)


def visual_ai_setup_snapshot() -> dict[str, Any]:
    with VISUAL_AI_SETUP_LOCK:
        return dict(VISUAL_AI_SETUP_STATE)


def run_visual_ai_setup(*, allow_download: bool = False) -> None:
    """Start Ollama and verify its models; pull only after explicit confirmation."""
    try:
        set_visual_ai_setup_state(
            status="starting", progress=0, message="Checking the local Ollama installation…",
            error=None, model=DEFAULT_VISUAL_AI_MODEL,
        )
        address = local_ollama_address()
        if address is None:
            raise RuntimeError(LOCAL_OLLAMA_REQUIRED)
        host, port = address
        try:
            tags = ollama_api_tags(timeout=2.0)
        except (OSError, ValueError):
            tags = None

        if tags is None:
            binary = ollama_binary_path()
            if not binary:
                raise RuntimeError(
                    "Install the Ollama desktop app once from https://ollama.com/download. "
                    "After installation, click Set up Visual AI again; SOE will check which models are installed."
                )
            set_visual_ai_setup_state(status="starting", message="Starting the local Ollama service…")
            try:
                subprocess.Popen(
                    [binary, "serve"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    # Never honor a wider interface binding inherited from OLLAMA_HOST.
                    env={**os.environ, "OLLAMA_HOST": f"[{host}]:{port}" if host == "::1" else f"{host}:{port}"},
                    close_fds=True,
                    start_new_session=(os.name != "nt"),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                )
            except OSError as exc:
                raise RuntimeError(f"Could not start the Ollama service: {exc}") from exc
            for _ in range(60):
                time.sleep(1)
                try:
                    tags = ollama_api_tags(timeout=2.0)
                    break
                except (OSError, ValueError):
                    continue
            if tags is None:
                raise RuntimeError("Ollama did not start within 60 seconds. Open the Ollama app and retry.")

        installed = [
            str(item.get("name") or item.get("model") or "").strip()
            for item in (tags.get("models") or []) if isinstance(item, dict)
        ]
        if any(name.casefold() == DEFAULT_VISUAL_AI_MODEL.casefold() for name in installed):
            set_visual_ai_setup_state(
                status="ready", progress=100,
                message=f"{DEFAULT_VISUAL_AI_MODEL} is already installed and ready.",
                error=None,
            )
            return

        if not allow_download:
            set_visual_ai_setup_state(
                status="model_missing", progress=0,
                message=f"Ollama is running, but {DEFAULT_VISUAL_AI_MODEL} is not installed. "
                        "Choose Download model if you want to install it.",
                error=None,
            )
            return

        set_visual_ai_setup_state(
            status="downloading", progress=0,
            message=f"Downloading {DEFAULT_VISUAL_AI_MODEL}. Keep SOE open while the model is installed…",
        )
        request = urllib.request.Request(
            ollama_api_base() + "/api/pull",
            data=json.dumps({"model": DEFAULT_VISUAL_AI_MODEL, "stream": True}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/x-ndjson"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            while True:
                line = response.readline()
                if not line:
                    break
                try:
                    event = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                message = str(event.get("status") or "Downloading model…")
                total = int(event.get("total") or 0)
                completed = int(event.get("completed") or 0)
                progress = min(99, int(completed * 100 / total)) if total > 0 else None
                if event.get("error"):
                    raise RuntimeError(str(event["error"])[:500])
                if progress is not None:
                    set_visual_ai_setup_state(
                        status="downloading", progress=progress,
                        message=f"{message} · {progress}% of current layer",
                    )
                else:
                    set_visual_ai_setup_state(status="downloading", message=message[:220])
        verified = inspect_visual_ai()
        if not verified.get("ready"):
            raise RuntimeError(verified.get("error") or "Ollama finished downloading, but the model did not pass verification.")
        set_visual_ai_setup_state(
            status="ready", progress=100,
            message=f"{DEFAULT_VISUAL_AI_MODEL} is installed, verified, and ready for reaction review.",
            error=None,
        )
    except Exception as exc:
        set_visual_ai_setup_state(
            status="error", message="Visual AI setup did not finish.",
            error=str(exc)[:700],
        )


def queue_visual_ai_setup(*, allow_download: bool = False) -> bool:
    """Queue one setup worker; never starts duplicate model downloads."""
    with VISUAL_AI_SETUP_LOCK:
        if VISUAL_AI_SETUP_STATE.get("status") in {"starting", "downloading"}:
            return False
        VISUAL_AI_SETUP_STATE.update({
            "status": "starting", "progress": 0,
            "message": "Preparing local visual AI…", "error": None,
            "model": DEFAULT_VISUAL_AI_MODEL,
        })
    threading.Thread(
        target=run_visual_ai_setup,
        kwargs={"allow_download": allow_download},
        name="soe-visual-ai-setup",
        daemon=True,
    ).start()
    return True


def inspect_runtime_tool(name: str, candidate: Path | None) -> dict[str, Any]:
    """Check that a bundled executable exists and can actually start."""
    path = str(candidate) if candidate else None
    if candidate is None or not candidate.is_file():
        return {"ready": False, "path": path, "version": None, "error": "File is missing."}
    if os.name != "nt" and not os.access(candidate, os.X_OK):
        return {"ready": False, "path": path, "version": None, "error": "File is not executable."}

    version_args = ["--version"] if name in {"yt_dlp", "deno"} else ["-version"]
    try:
        result = subprocess.run(
            [str(candidate), *version_args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ready": False, "path": path, "version": None, "error": str(exc)[:300]}

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or f"Exited with code {result.returncode}.").strip()
        return {"ready": False, "path": path, "version": None, "error": detail[-500:]}
    version = (result.stdout or result.stderr or "").strip().splitlines()
    return {"ready": True, "path": path, "version": version[0][:120] if version else None, "error": None}


def discover_youtube_videos() -> list[dict[str, Any]]:
    """Search a broad portfolio and retain exact diagnostic counts for every query."""
    by_id: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    search_totals = {
        **dict.fromkeys(YT_ENTRY_COUNTERS, 0), "queries": 0, "failed_queries": 0,
        "duration_recheck_attempted": 0, "duration_recheck_returned": 0,
        "duration_recheck_accepted": 0, "fallback_queries": 0, "provider_restricted": 0,
        "provider_blocker": None,
    }
    duration_candidates: dict[str, str] = {}
    def search(query: str, sort_by: str, index: int, count: int):
        raise_if_cancelled()
        set_state(
            status="searching",
            message=f"YouTube search {index + 1}/{count} ({sort_by}): {query}"
        )
        try:
            results, diagnostics = search_youtube_with_diagnostics(query, sort_by=sort_by)
            search_totals["queries"] += 1
            for key in YT_ENTRY_COUNTERS:
                search_totals[key] += int(diagnostics.get(key) or 0)
            for video_id in diagnostics.get("duration_candidates") or []:
                duration_candidates.setdefault(video_id, query)
            blocker = diagnostics.get("provider_blocker") or _youtube_provider_blocker(diagnostics.get("warning") or "")
            if blocker:
                search_totals["provider_restricted"] += 1
                search_totals["provider_blocker"] = blocker
            elif diagnostics.get("warning"):
                errors.append(f"YouTube {sort_by} search '{query}': {diagnostics['warning']}")
            for item in results:
                merge_discovery_result(by_id, item, query)
        except InterruptedError:
            raise
        except Exception as exc:
            search_totals["failed_queries"] += 1
            blocker = _youtube_provider_blocker(str(exc))
            if blocker:
                search_totals["provider_restricted"] += 1
                search_totals["provider_blocker"] = blocker
            else:
                errors.append(f"YouTube {sort_by} search '{query}': {str(exc)[:260]}")

    for index, query in enumerate(YT_DISCOVERY_QUERIES):
        search(query, "date", index, len(YT_DISCOVERY_QUERIES))
        if search_totals["provider_restricted"]:
            break

    def recheck_lengths():
        if (any(is_reaction_source_candidate(item) for item in by_id.values()) or not duration_candidates
                or search_totals["failed_queries"] or search_totals["provider_restricted"]
                or search_totals["duration_recheck_attempted"]):
            return
        raise_if_cancelled()
        planned = list(duration_candidates)[:YT_DURATION_CHECK_LIMIT]
        search_totals["duration_recheck_attempted"] = len(planned)
        set_state(status="searching", message=f"Checking exact lengths for {len(planned)} promising YouTube source(s)…")
        try:
            resolved = _resolve_youtube_duration_metadata(planned)
            raise_if_cancelled()
            search_totals["duration_recheck_returned"] = len(resolved)
            for entry in resolved:
                if entry.get("id") not in planned:
                    continue
                rows, _, _ = _eligible_youtube_metadata([entry], duration_candidates[entry["id"]])
                for row in rows:
                    if is_reaction_source_candidate(row):
                        merge_discovery_result(by_id, row, duration_candidates[entry["id"]])
                        search_totals["duration_recheck_accepted"] += 1
        except InterruptedError:
            raise
        except YouTubeDiscoveryRestricted as exc:
            search_totals["provider_restricted"] += 1
            search_totals["provider_blocker"] = exc.reason
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            errors.append(f"YouTube length recheck unavailable: {type(exc).__name__}. No unknown-length source was downloaded.")

    recheck_lengths()
    if (not any(is_reaction_source_candidate(item) for item in by_id.values())
            and search_totals["queries"] and not search_totals["failed_queries"]
            and not search_totals["provider_restricted"]
            and (search_totals["duration_filtered"] or search_totals["live_or_upcoming"]
                 or search_totals["duration_unknown"])):
        for index, query in enumerate(YT_DURATION_FALLBACK_QUERIES):
            search_totals["fallback_queries"] += 1
            search(query, "relevance", index, len(YT_DURATION_FALLBACK_QUERIES))
            if (search_totals["failed_queries"] or search_totals["provider_restricted"]
                    or any(is_reaction_source_candidate(item) for item in by_id.values())):
                break
        recheck_lengths()

    if search_totals["provider_blocker"]:
        # Even previously eligible rows would result in additional YouTube
        # requests at download, so return no YouTube work for this scan.
        by_id.clear()
        errors.insert(0, _youtube_provider_message(search_totals["provider_blocker"]))

    ordered = sorted(
        by_id.values(),
        # Only uploads passing the 30-day gate reach this list. Lead with the
        # newest first, then use measured trend evidence for similar dates.
        key=lambda row: (
            str(row.get("published_at") or ""),
            row.get("trend_score") or 0,
            row.get("views_per_hour") or 0,
            row.get("query_coverage") or 0,
        ),
        reverse=True,
    )
    creator_counts: dict[str, int] = {}
    diversified: list[dict[str, Any]] = []
    for item in ordered:
        creator = str(item.get("creator") or "unknown").casefold()
        if creator_counts.get(creator, 0) >= 3:
            continue
        creator_counts[creator] = creator_counts.get(creator, 0) + 1
        diversified.append(item)

    if not diversified and not search_totals["provider_blocker"]:
        if search_totals["entries_seen"] == 0:
            errors.append(
                f"YouTube discovery returned no search entries across {search_totals['queries']} "
                "successful query/queries. Check the bundled Deno runtime, yt-dlp version, "
                "network access, or the detailed extractor errors below."
            )
        else:
            errors.append(
                f"YouTube returned {search_totals['entries_seen']} search entries, but none passed "
                f"SOE's GTA VI and 8-second-to-20-minute filters "
                f"(invalid IDs: {search_totals['invalid_id']}; "
                f"known lengths outside the limit: {search_totals['duration_filtered']}; "
                f"length not reported: {search_totals['duration_unknown']}; "
                f"live/upcoming: {search_totals['live_or_upcoming']}; "
                f"unavailable: {search_totals['unavailable_entries']}; "
                f"title rejected: {search_totals['title_filtered']}; "
                f"older than {MAX_YOUTUBE_AGE_DAYS} days: {search_totals['stale_filtered']}; "
                f"missing upload date: {search_totals['missing_date_filtered']})."
                f" Exact-length recheck: {search_totals['duration_recheck_returned']}/{search_totals['duration_recheck_attempted']} returned metadata."
            )
    reaction_ready = [
        item for item in diversified if is_reaction_source_candidate(item)
    ]
    search_totals["reaction_intent_filtered"] = len(diversified) - len(reaction_ready)
    search_totals["reaction_intent_accepted"] = len(reaction_ready)
    if diversified and not reaction_ready:
        errors.append(
            "GTA VI videos were found, but none indicated streamer reactions, facecam, "
            "funny moments, or reaction-focused roleplay in their title/description. "
            "SOE skipped them instead of downloading generic story/gameplay footage."
        )
    with LOCK:
        STATE["youtube_discovery_diagnostics"] = dict(search_totals)
        if errors:
            STATE["errors"] = (STATE.get("errors") or []) + errors[:12]
    return reaction_ready

def update_youtube_reference_feed(videos: list[dict[str, Any]]) -> None:
    existing = load_json(REFERENCE_FILE, [])
    if not isinstance(existing, list):
        existing = []
    by_id = {
        str(x.get("id")): x for x in existing
        if isinstance(x, dict) and x.get("id")
        and not (
            str(x.get("platform", "")).casefold() == "youtube"
            and not is_gta6_candidate_title(str(x.get("title", "")))
        )
        and not (
            str(x.get("platform", "")).casefold() == "twitch"
            and "grand theft auto v" in str(x.get("description", "")).casefold()
        )
    }
    for item in videos:
        by_id[item["id"]] = item
    save_json(REFERENCE_FILE, list(by_id.values()))


DIRECT_SOURCE_FOLDER = "direct-youtube"
DIRECT_SOURCE_MAX_SECONDS = 30 * 60
DIRECT_SECTION_MAX_SECONDS = 10 * 60
DIRECT_SECTION_MAX_BYTES = 300_000_000
_DIRECT_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")


def parse_direct_youtube_link(raw: Any) -> tuple[str, str]:
    """Normalize explicitly allowlisted YouTube video links before any I/O."""
    error = "Paste one public YouTube video URL (watch, Shorts, or youtu.be), not a channel, playlist, or live link."
    if not isinstance(raw, str) or len(raw) > 2048 or any(ord(char) < 32 for char in raw):
        raise ValueError(error)
    try:
        link = urllib.parse.urlsplit(raw.strip())
        if link.scheme not in {"https", "http"} or link.netloc.casefold() not in {
            "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
        }:
            raise ValueError(error)
        if link.hostname == "youtu.be":
            video_id = link.path.removeprefix("/")
        elif link.path == "/watch":
            values = urllib.parse.parse_qs(link.query, keep_blank_values=True, max_num_fields=30).get("v", [])
            video_id = values[0] if len(values) == 1 else ""
        elif link.path.startswith("/shorts/"):
            video_id = link.path.removeprefix("/shorts/")
        else:
            raise ValueError(error)
        if not _DIRECT_VIDEO_ID.fullmatch(video_id):
            raise ValueError(error)
    except ValueError:
        raise ValueError(error) from None
    return video_id, f"https://www.youtube.com/watch?v={video_id}"


def inspect_exact_youtube_source(
    item: dict[str, str], requested_range: tuple[int, int] | None = None,
) -> tuple[int, int] | None:
    """Check identity, replay status and duration without fetching media."""
    video_id, url = parse_direct_youtube_link(item["url"])
    if video_id != item["external_id"]:
        raise RuntimeError("The YouTube source ID does not match the link.")
    command = yt_dlp_command() + ["--ignore-config"] + youtube_runtime_args() + [
        "--no-playlist", "--skip-download", "--dump-single-json", "--socket-timeout", "15",
        "--retries", "0", "--", url,
    ]
    result = run_cancellable(command, timeout=45)
    if result.returncode:
        detail = (result.stderr or "Public video metadata is unavailable.").strip()
        raise RuntimeError(detail[-500:])
    try:
        fields = json.loads(result.stdout)
        if not isinstance(fields, dict) or fields.get("id") != video_id or fields.get("entries") is not None:
            raise ValueError
    except (ValueError, TypeError):
        raise RuntimeError("The provider did not confirm that exact video. No media was downloaded.") from None
    status = fields.get("live_status")
    if status == "is_live" or fields.get("is_live") is True:
        raise RuntimeError("This video is live now. Exact-link editing does not record live video; wait for the replay.")
    if status == "is_upcoming":
        raise RuntimeError("This video has not started yet. Try the completed replay.")
    if status == "post_live":
        raise RuntimeError("YouTube is preparing the replay. Try again after processing finishes.")
    if status not in {"not_live", "was_live"}:
        raise RuntimeError("SOE could not confirm this is a completed public video. No media was downloaded.")
    if (fields.get("availability") not in {None, "public", "unlisted"}
            or (fields.get("age_limit") or 0) >= 18):
        raise RuntimeError("This video requires special access. Exact-link editing only opens accessible videos without sign-in.")
    duration = fields.get("duration")
    if type(duration) not in {int, float} or not math.isfinite(duration) or duration < 5:
        raise RuntimeError("A readable duration of at least five seconds is required. No media was downloaded.")
    if requested_range is not None:
        start, requested_end = requested_range
        end = min(int(duration), requested_end)
        if end - start < 5:
            raise RuntimeError("That range does not contain five seconds in the completed video. No media was downloaded.")
        return start, end
    if duration > DIRECT_SOURCE_MAX_SECONDS:
        hours, rest = divmod(int(duration), 3600)
        minutes, _ = divmod(rest, 60)
        length = f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"
        raise RuntimeError(
            f"This video is {length}. Full-video edits are capped at 30 minutes. "
            "Nothing was downloaded. Enter a time range of up to 10 minutes, or choose a shorter public video."
        )


def download_exact_youtube_section(
    item: dict[str, str], section: tuple[int, int], directory: Path,
) -> Path:
    """Request only the specified time section; never fall back to the full file."""
    video_id, url = parse_direct_youtube_link(item["url"])
    start, end = section
    if video_id != item["external_id"] or not 5 <= end - start <= DIRECT_SECTION_MAX_SECONDS:
        raise RuntimeError("The exact video section did not pass validation.")
    command = yt_dlp_command() + ["--ignore-config"] + youtube_runtime_args() + [
        "--no-playlist", "--quiet", "--no-progress",
        "--match-filters", "live_status = not_live", "--match-filters", "live_status = was_live",
        "--socket-timeout", "15", "--retries", "0", "--fragment-retries", "0",
        "--downloader", "ffmpeg", "--downloader-args", f"ffmpeg_o:-fs {DIRECT_SECTION_MAX_BYTES}",
        "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
        "--format", "b[height<=720]/bv*[height<=720]+ba/b[height<=1080]",
        "--merge-output-format", "mp4", "--output", str(directory / f"{video_id}.%(ext)s"),
        "--print", "after_move:filepath", "--", url,
    ]
    result = run_cancellable(command, timeout=240)
    paths = [Path(line.strip().strip('"')) for line in result.stdout.splitlines() if line.strip()]
    targets = [path for path in paths if not path.is_symlink() and path.resolve().parent == directory.resolve()
               and path.stem == video_id and path.suffix.casefold() in {".mp4", ".mkv", ".webm", ".mov"}
               and path.is_file() and 0 < path.stat().st_size < DIRECT_SECTION_MAX_BYTES]
    if result.returncode or len(targets) != 1:
        detail = (result.stderr or "YouTube did not return a usable media section.").strip()
        raise RuntimeError(detail[-500:] + " SOE did not try the full video.")
    from soe_clip_factory import ffprobe_duration
    duration = ffprobe_duration(targets[0])
    if not math.isfinite(duration) or abs(duration - (end - start)) > .75:
        raise RuntimeError("The returned section did not match the requested length. SOE did not try the full video.")
    return targets[0]


def download_youtube_video(item: dict[str, Any], *, exact_public: bool = False) -> Path:
    """Download a public video through yt-dlp's standard extractor path."""
    YT_DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    video_id = str(item["external_id"])
    url = str(item["url"])
    if exact_public:
        canonical_id, url = parse_direct_youtube_link(url)
        if canonical_id != video_id:
            raise RuntimeError("The YouTube source ID does not match the requested public link.")
    def exact_media(path: Path) -> bool:
        return (
            not path.is_symlink() and path.resolve().parent == YT_DOWNLOAD_ROOT.resolve()
            and path.stem == video_id and path.suffix.casefold() in {".mp4", ".webm", ".mkv", ".mov"}
        )
    existing = sorted(YT_DOWNLOAD_ROOT.glob(video_id + ".*"))
    existing = [p for p in existing if p.is_file() and not p.name.endswith((".part", ".ytdl"))]
    if exact_public:
        existing = [path for path in existing if exact_media(path)]
    if existing and existing[0].stat().st_size > 100_000:
        return existing[0]
    public_only = (
        ["--ignore-config", "--match-filters", "live_status = not_live",
         "--match-filters", "live_status = was_live"] if exact_public else []
    )
    command = yt_dlp_command() + public_only + youtube_runtime_args() + [
        "--quiet", "--no-progress",
        "--no-playlist", "--socket-timeout", "20", "--retries", "1", "--fragment-retries", "1",
        "--format", "bv*[height<=1080]+ba/b[height<=1080]/best",
        "--merge-output-format", "mp4", "--max-filesize", "1G",
        "--output", str(YT_DOWNLOAD_ROOT / "%(id)s.%(ext)s"),
        "--print", "after_move:filepath", url,
    ]
    result = run_cancellable(command, timeout=240)
    printed = [Path(line.strip().strip('"')) for line in result.stdout.splitlines() if line.strip()]
    candidates = [p for p in printed if p.is_file()]
    if exact_public:
        candidates = [path for path in candidates if exact_media(path)]
    elif not candidates:
        candidates = sorted(YT_DOWNLOAD_ROOT.glob(video_id + ".*"))
        candidates = [p for p in candidates if p.is_file() and not p.name.endswith((".part", ".ytdl"))]
    if result.returncode != 0 or not candidates:
        detail = (result.stderr or result.stdout or "yt-dlp could not retrieve this public video").strip()
        raise RuntimeError(detail[-800:])
    target = candidates[-1]
    if target.stat().st_size < 100_000:
        raise RuntimeError("The downloaded video was unexpectedly small; skipping it.")
    return target


def prioritize_recent_short_source(queue: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Move one comparable-age short to the front without replacing any pick."""
    def is_short(item: dict[str, Any]) -> bool:
        try:
            return 8 <= float(item.get("duration") or 0) <= YT_SHORT_EDITOR_MAX_SECONDS
        except (TypeError, ValueError, OverflowError):
            return False

    def published_at(item: dict[str, Any]) -> datetime | None:
        try:
            timestamp = datetime.fromisoformat(str(item.get("published_at") or ""))
            return timestamp if timestamp.tzinfo is not None else None
        except (TypeError, ValueError, OverflowError):
            return None

    if len(queue) < 2 or is_short(queue[0]):
        return queue
    first_published = published_at(queue[0])
    if first_published is None:
        return queue
    for index, item in enumerate(queue[1:], 1):
        if not is_short(item):
            continue
        published = published_at(item)
        if published is not None and abs(published - first_published) <= YT_SHORT_PRIORITY_FRESHNESS:
            return [item, *queue[:index], *queue[index + 1:]]
    return queue


def run_edit_with_chime(processor, *args, **kwargs):
    """Only a newly committed, successfully registered edit can trigger a sound."""
    registration = soe_edit_chime.begin_registration()
    try:
        outcome = processor(*args, **kwargs)
    finally:
        new_export = soe_edit_chime.end_registration(registration)
    if outcome is True and new_export:
        soe_edit_chime.notify_edit_ready(NOTIFICATION_SETTINGS, APP_SHUTTING_DOWN)
    return outcome


def run_scanned_edit(platform: str, processor, *args, **kwargs):
    """Publish evidence only for a definitive content miss, not a failed edit."""
    with soe_review_miss.capture() as draft:
        outcome = run_edit_with_chime(processor, *args, **kwargs)
    if outcome is ContentRejection.NO_VERIFIED_CORNER_FACECAM:
        with SCAN_CONTROL_LOCK:
            if not cancel_requested():
                soe_review_miss.publish(draft, platform)
    return outcome


def process_youtube_item(item: dict[str, Any], video: Path) -> bool | ContentRejection:
    from soe_clip_factory import ffprobe_duration, process_twitch_clip, process_video
    duration = ffprobe_duration(video)
    creator = str(item.get("creator") or "YouTube")
    source_meta = {
        "platform": "YouTube", "url": item.get("url"), "title": item.get("title"),
        "creator": creator, "video_id": item.get("external_id"),
        "views_at_discovery": item.get("views"), "trend_score_at_discovery": item.get("trend_score")
    }
    if duration <= YT_SHORT_EDITOR_MAX_SECONDS:
        return process_twitch_clip(
            video, creator, str(item.get("external_id") or video.stem),
            str(item.get("url") or ""), str(item.get("title") or ""),
            source_platform="YouTube"
        )
    return process_video(video, clip_seconds=45, clip_count=3, source_metadata=source_meta)


def read_editor_failure(item: dict[str, Any], video: Path) -> str:
    """Return the detailed failure written by the local clip factory, if present."""
    creator = str(item.get("creator") or "YouTube")
    external_id = str(item.get("external_id") or video.stem)
    safe = lambda value: re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or "source"
    candidates = [
        CLIPS_ROOT / f"YouTube_{safe(creator)}_{safe(external_id)}" / "processing_error.txt",
        CLIPS_ROOT / video.stem / "processing_error.txt",
    ]
    for path in candidates:
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8", errors="replace")[-1800:].strip()
        except OSError:
            continue
    return ""


def load_youtube_archive() -> set[str]:
    data = load_json(YT_ARCHIVE_FILE, [])
    return {str(x) for x in data} if isinstance(data, list) else set()


def save_youtube_archive(ids: set[str]) -> None:
    save_json(YT_ARCHIVE_FILE, sorted(ids))


def load_twitch_clip_archive() -> set[str]:
    data = load_json(TWITCH_CLIP_ARCHIVE_FILE, [])
    return {str(item) for item in data} if isinstance(data, list) else set()


def save_twitch_clip_archive(ids: set[str]) -> None:
    save_json(TWITCH_CLIP_ARCHIVE_FILE, sorted(ids))


def load_twitch_reviewed_clips() -> list[str]:
    data = load_json(TWITCH_REVIEWED_FILE, {})
    if not isinstance(data, dict) or data.get("schema") != TWITCH_REVIEW_SCHEMA:
        return []
    ids = data.get("ids")
    return [str(item) for item in ids] if isinstance(ids, list) else []


def save_twitch_reviewed_clips(ids: list[str]) -> None:
    save_json(TWITCH_REVIEWED_FILE, {"schema": TWITCH_REVIEW_SCHEMA, "ids": ids[-TWITCH_REVIEWED_LIMIT:]})


# A review that never ran is not a verdict: the clip stays eligible next scan.
UNFINISHED_SHORT_REVIEWS = {
    ShortReviewOutcome.BUDGET_EXHAUSTED, ShortReviewOutcome.LOCAL_ENDPOINT_REQUIRED,
    ShortReviewOutcome.MODEL_UNAVAILABLE, ShortReviewOutcome.CAMERA_UNAVAILABLE,
    ShortReviewOutcome.CANCELLED,
}


def twitch_review_was_definite(outcome: Any, short_review: ShortReviewOutcome | None) -> bool:
    """Only a completed content verdict counts; errors and skipped reviews retry."""
    return isinstance(outcome, ContentRejection) and short_review not in UNFINISHED_SHORT_REVIEWS


def configured_shorts_music_mode() -> str:
    preferences = load_json(REVIEW_DIR / "preferences.json", {})
    mode = str(preferences.get("music_mode", "original"))
    return mode if mode in {"shorts_library", "local", "original"} else "original"


def enqueue_processed_outputs(platform: str, external_id: str, source_url: str,
                              source_title: str, creator: str = "") -> int:
    """Create researched metadata and hold third-party sources for rights review."""
    if configured_shorts_music_mode() == "shorts_library":
        set_state(youtube_upload_status="Finished clip ready for the official Shorts Audio Picker. Choose a trending song in YouTube before publishing.")
        return 0
    clips_root = CLIPS_ROOT
    if not clips_root.exists():
        return 0
    UPLOAD_QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    queued = 0
    autopilot_settings = load_autopilot_settings(AUTOPILOT_SETTINGS_FILE)
    autopilot_jobs: list[Path] = []
    for manifest in clips_root.rglob("selected_clips.json"):
        if manifest.relative_to(clips_root).parts[0] == DIRECT_SOURCE_FOLDER:
            continue  # an exact-link job is local-only, including future automatic scans
        try:
            records = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, dict):
                continue
            if record.get("short_speech_recheck") is True:
                # Natural-speech fallback edits are local review-only; no
                # background publishing job is created for them.
                continue
            nested = record.get("source") if isinstance(record.get("source"), dict) else {}
            record_platform = str(record.get("source_platform") or nested.get("platform") or "")
            record_id = str(record.get("source_id") or nested.get("video_id") or "")
            record_url = str(record.get("source_url") or nested.get("url") or "")
            if record_platform.lower() != platform.lower():
                continue
            if external_id and record_id != str(external_id):
                if not source_url or record_url != source_url:
                    continue
            elif not external_id and source_url and record_url != source_url:
                continue

            output = Path(str(record.get("file") or "")).expanduser()
            if not output.is_absolute():
                output = ROOT / output
            if not output.is_file():
                continue
            job_id = hashlib.sha256(str(output.resolve()).encode("utf-8")).hexdigest()[:24]
            job = UPLOAD_QUEUE_DIR / f"{job_id}.json"
            if any((UPLOAD_QUEUE_DIR / f"{job_id}{suffix}").exists()
                   for suffix in (".uploaded.json", ".failed.json")) or job.exists():
                continue

            original_title = str(record.get("source_title") or nested.get("title") or source_title or output.stem)
            source_link = source_url or record_url or str(nested.get("url") or "")
            try:
                clip_duration = max(0.0, float(record.get("end", 0)) - float(record.get("start", 0)))
            except (TypeError, ValueError):
                clip_duration = None
            from soe_ai_text import write_clip_copy
            from soe_growth import apply_ai_copy, build_publish_package
            package = build_publish_package(
                source_title=original_title,
                transcript=str(record.get("transcript") or ""),
                style_tags=record.get("style_tags") if isinstance(record.get("style_tags"), list) else [],
                source_url=source_link,
                creator=str(record.get("creator") or creator),
                topic="GTA 6",
                clip_duration=clip_duration,
                platform="YouTube",
            )
            package = apply_ai_copy(package, write_clip_copy(
                transcript=str(record.get("transcript") or ""),
                source_title=original_title,
                style_tags=record.get("style_tags") if isinstance(record.get("style_tags"), list) else [],
            ))
            caption_file = str(record.get("captions_file") or "")
            if caption_file and not Path(caption_file).is_file():
                caption_file = ""
            payload = {
                "file": str(output.resolve()),
                "clip_id": str(record.get("clip_id") or job_id),
                **package,
                "captions_file": caption_file,
                "source_platform": platform,
                "source_url": source_link,
                "creator": str(record.get("creator") or creator),
                "style_tags": record.get("style_tags") if isinstance(record.get("style_tags"), list) else [],
                "clip_duration": clip_duration,
                "editorial_score": record.get("editorial_potential_score"),
                "rights_review_required": bool(source_link),
                "rights_confirmed": False,
                "editorial_review_required": True,
                "approved_for_publish": False,
                "_attempts": 0
            }
            if apply_autopilot(payload, autopilot_settings):
                autopilot_jobs.append(job)
            temp = job.with_suffix(".tmp")
            temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            temp.replace(job)
            queued += 1
    if queued:
        held = queued - len(autopilot_jobs)
        message = f"Queued {queued} finished clip(s) for publishing."
        if autopilot_jobs:
            message += f" Autopilot cleared {len(autopilot_jobs)} to post"
            message += f"; {held} wait for your review." if held else "."
        set_state(youtube_upload_status=message)
    if autopilot_jobs:
        send_autopilot_jobs_to_upload_post(autopilot_jobs)
    return queued


def send_autopilot_jobs_to_upload_post(jobs: list[Path]) -> int:
    """Hand Autopilot-cleared clips to Upload-Post when it is the connected publisher.

    When Upload-Post is not set up, the native YouTube worker picks the cleared
    jobs up on its own, so nothing is sent twice.
    """
    try:
        from soe_upload_post import get_api_key, load_settings, start_queue_item
        settings = load_settings()
        if not (settings["enabled"] and settings["profile"] and get_api_key()):
            return 0
    except Exception:
        return 0
    started = 0
    for job in jobs:
        try:
            if start_queue_item(job):
                started += 1
        except Exception as exc:
            set_state(youtube_upload_status=f"Autopilot could not send a clip to Upload-Post: {str(exc)[:200]}")
    if started:
        set_state(youtube_upload_status=f"Autopilot sent {started} clip(s) to your Upload-Post platforms.")
    return started


def youtube_analytics_worker_main() -> None:
    """Refresh linked video performance in the background after channel consent."""
    while True:
        try:
            from soe_youtube_analytics import analytics_summary, sync_analytics
            from soe_youtube_uploader import TOKEN_FILE, SCOPES, youtube_analytics_service

            summary = analytics_summary()
            if summary.get("linked_videos") and TOKEN_FILE.is_file():
                # Do not open a surprise browser window from a background worker.
                # The upload/connection flow requests missing consent interactively.
                from google.oauth2.credentials import Credentials
                credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE))
                if credentials and credentials.has_scopes(SCOPES):
                    result = sync_analytics(youtube_analytics_service())
                    set_state(youtube_upload_status=(
                        "Automatic YouTube Analytics sync: "
                        f"{result['completed_windows']} reporting windows complete, "
                        f"{result['pending_windows']} waiting, {result['errors']} errors."
                    ))
                elif credentials:
                    set_state(youtube_upload_status=(
                        "YouTube Analytics is waiting for read-only channel permission. "
                        "Reconnect Google once from SOE to enable automatic learning."
                    ))
        except Exception as exc:
            set_state(youtube_upload_status=(
                "Automatic YouTube Analytics sync will retry: " + str(exc)[:220]
            ))
        # Reporting data is day-based and may be delayed; a daily refresh is sufficient.
        time.sleep(24 * 60 * 60)


def youtube_upload_worker_main() -> None:
    try:
        from soe_youtube_uploader import upload_queue_worker
        upload_queue_worker(
            status_callback=lambda message: set_state(youtube_upload_status=message),
            connect_event=YOUTUBE_CONNECT_REQUEST
        )
    except Exception as exc:
        set_state(youtube_upload_status=f"YouTube upload worker stopped: {str(exc)[:240]}")



def reserve_scan() -> bool:
    """Acquire a fresh scan slot without racing the previous scan's cancellation."""
    with SCAN_CONTROL_LOCK:
        if APP_SHUTTING_DOWN.is_set() or UPDATE_IN_PROGRESS.is_set() or not SCAN_MUTEX.acquire(blocking=False):
            return False
        try:
            CANCEL_FILE.unlink(missing_ok=True)
            SCAN_FINISHED.clear()
            set_state(
                status="starting",
                message="SOE is preparing your recent GTA VI scan…",
                found=0, downloaded=0, processed=0, errors=[], cancel_requested=False,
                twitch_reused_inputs=0, twitch_new_inputs=0, direct_source=None,
            )
            soe_review_miss.clear()
        except BaseException:
            SCAN_FINISHED.set()
            SCAN_MUTEX.release()
            raise
        return True


def finish_scan(**state: Any) -> None:
    """Publish final state and free the scan slot as one lifecycle transition."""
    global SCAN_RUNNING
    with SCAN_CONTROL_LOCK:
        try:
            # Cancel may arrive between the last worker checkpoint and this transition.
            if cancel_requested():
                state.update(
                    status="cancelled",
                    message=(
                        "Exact-video edit cancelled. No other source was opened."
                        if STATE.get("direct_source") else "Scan cancelled. Completed clips and downloads were kept."
                    ),
                    cancel_requested=True,
                )
            if state.get("status") in {"cancelled", "error"}:
                soe_review_miss.clear()
            set_state(**state)
        finally:
            try:
                CANCEL_FILE.unlink(missing_ok=True)
            finally:
                with LOCK:
                    SCAN_RUNNING = False
                configure_process_control()
                SCAN_FINISHED.set()
                SCAN_MUTEX.release()


def scan_visual_ai_preflight(*, manual: bool) -> dict[str, Any]:
    """Allow a manual scan to wake installed Ollama, never to pull a model."""
    raise_if_cancelled()
    visual = inspect_visual_ai(timeout=SCAN_VISUAL_PROBE_TIMEOUT)
    raise_if_cancelled()
    if visual.get("ready") or visual.get("server_ready") or not manual or not visual.get("ollama_installed"):
        return visual

    # Reuse the separately synchronized setup worker. A manual scan can start
    # the installed local service but must not authorize a model download.
    set_state(status="starting", message="Starting installed Ollama and checking Visual AI…")
    deadline = time.monotonic() + SCAN_VISUAL_START_TIMEOUT
    queue_visual_ai_setup(allow_download=False)
    while time.monotonic() < deadline:
        raise_if_cancelled()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        visual = inspect_visual_ai(timeout=min(SCAN_VISUAL_PROBE_TIMEOUT, remaining))
        raise_if_cancelled()
        if visual.get("ready") or visual.get("server_ready"):
            return visual
        if visual_ai_setup_snapshot().get("status") == "error":
            break
        # Wake quickly on app exit; manual cancellation is checked after this
        # short wait rather than polling through a full scanner timeout.
        APP_SHUTTING_DOWN.wait(timeout=max(0.0, min(0.25, deadline - time.monotonic())))
    return visual


def update_scan_processing_progress(source: str, stage: str) -> None:
    # Progress heartbeats are for the live dashboard, not the on-disk scan
    # journal. Never replace Cancel or update work from another edit thread.
    with LOCK:
        if STATE.get("status") != "processing" or STATE.get("cancel_requested"):
            return
        STATE["message"] = f"{stage} · {source}"
        STATE["updated_at"] = datetime.now(timezone.utc).isoformat()


def edit_exact_youtube_source(
    item: dict[str, str], limit: int, requested_range: tuple[int, int] | None = None,
) -> None:
    """Own the reserved editor slot; never discover, archive, or queue uploads."""
    global SCAN_RUNNING
    out_dir = None
    section_dir: tempfile.TemporaryDirectory | None = None
    found, downloaded, processed = 1, 0, 0
    final_state = {"status": "error", "message": "The exact-link job ended before it could finish."}
    errors: list[str] = []
    stage = "check the exact public video"
    try:
        with SCAN_CONTROL_LOCK:
            raise_if_cancelled()
            with LOCK:
                SCAN_RUNNING = True
            configure_process_control(
                cancel_checker=cancel_requested, process_observer=observe_active_process,
                isolate_transcription=True, short_recheck_budget=1,
                progress_reporter=lambda text: update_scan_processing_progress("Selected YouTube video", text),
            )
            set_state(status="starting", message="Checking this exact video’s replay status and length…",
                      youtube_discovery_diagnostics={}, short_review_diagnostics={})
        section = (
            inspect_exact_youtube_source(item, requested_range)
            if requested_range is not None else inspect_exact_youtube_source(item)
        )
        if requested_range is not None:
            if section is None:
                raise RuntimeError("The provider did not verify the requested time range.")
            set_state(direct_source={"video_id": item["external_id"], "limit": limit,
                                     "section_start_seconds": section[0], "section_end_seconds": section[1]})
        raise_if_cancelled()
        stage = "verify the local visual editor"
        set_state(status="starting", message="Checking Visual AI for this exact YouTube video…")
        visual = scan_visual_ai_preflight(manual=True)
        if not visual.get("ready"):
            raise RuntimeError(str(visual.get("error") or "Visual AI is not ready."))
        raise_if_cancelled()
        stage = "retrieve that exact public YouTube video"
        if section is None:
            set_state(status="downloading", message="Opening only the requested public YouTube video…", found=1)
            video = download_youtube_video(item, exact_public=True)
        else:
            set_state(status="downloading", message="Requesting only the selected time range from YouTube…", found=1)
            YT_DOWNLOAD_ROOT.mkdir(parents=True, exist_ok=True)
            section_dir = tempfile.TemporaryDirectory(prefix="exact-section-", dir=YT_DOWNLOAD_ROOT)
            video = download_exact_youtube_section(item, section, Path(section_dir.name))
        raise_if_cancelled()
        downloaded = 1
        stage = "review or render the requested video"
        set_state(status="processing", message="Reviewing this video for verified moments…", downloaded=1)
        output_root = CLIPS_ROOT / DIRECT_SOURCE_FOLDER
        output_root.mkdir(parents=True, exist_ok=True)
        out_dir = Path(tempfile.mkdtemp(prefix=item["external_id"] + "-", dir=output_root))
        from soe_clip_factory import ffprobe_duration, process_twitch_clip, process_video
        duration = ffprobe_duration(video)
        if not math.isfinite(duration) or not 5 <= duration <= DIRECT_SOURCE_MAX_SECONDS:
            raise RuntimeError("Local media length does not match the supported 5-second to 30-minute window.")
        if duration < 36 or (duration <= YT_SHORT_EDITOR_MAX_SECONDS and limit == 1):
            outcome = run_edit_with_chime(
                process_twitch_clip, video, "YouTube", item["external_id"], item["url"],
                source_platform="YouTube", output_dir=out_dir,
            )
        else:
            # A cap, not a quota. Smaller candidate windows can expose more
            # independent moments; ranking, exact speech, camera, and quality don't change.
            seconds = min(45, max(12, int(duration / (limit + 1))))
            outcome = run_edit_with_chime(
                process_video, video, clip_seconds=seconds, clip_count=limit, output_dir=out_dir,
                source_metadata={"platform": "YouTube", "video_id": item["external_id"], "url": item["url"]},
            )
        if outcome is True:
            records = load_json(out_dir / "selected_clips.json", [])
            if not isinstance(records, list) or not 1 <= len(records) <= limit:
                raise RuntimeError("The local export list could not be verified.")
            outputs = {Path(record["file"]).resolve() for record in records}
            if len(outputs) != len(records) or not all(
                path.parent == out_dir.resolve() and path.is_file() and path.stat().st_size > 0
                for path in outputs
            ):
                raise RuntimeError("The local export files could not be verified.")
            if section is not None:
                for record in records:
                    start, end = float(record["start"]), float(record["end"])
                    if not 0 <= start < end <= section[1] - section[0] + .75:
                        raise RuntimeError("An export fell outside the verified section.")
                    # Keep local clip/ASS times intact. Source link metadata points
                    # back to the exact place in the original completed replay.
                    record["source_video_start_seconds"] = round(section[0] + start, 3)
                    record["source_video_end_seconds"] = round(min(section[1], section[0] + end), 3)
                manifest = out_dir / "selected_clips.json"
                staged_manifest = manifest.with_suffix(".tmp")
                save_json(staged_manifest, records)
                staged_manifest.replace(manifest)
            processed = len(records)
            final_state = {"status": "complete", "message":
                           f"Made {processed} verified clip(s) from this exact video. Nothing was uploaded."}
        elif isinstance(outcome, ContentRejection):
            final_state = {"status": "complete", "message":
                           "No verified creator-reaction clips from this video. Nothing else was searched or uploaded."}
            detail = load_exact_editor_failure(out_dir)
            if detail:
                errors.append(detail)
        else:
            raise RuntimeError(load_exact_editor_failure(out_dir) or "The editor did not finish.")
    except InterruptedError:
        final_state = {"status": "cancelled", "message": "Exact-video edit cancelled. No other source was opened."}
    except Exception as exc:
        errors.append(str(exc)[:360])
        final_state = {"status": "error", "message": f"SOE could not {stage}. Check the details and try the same link again."}
    finally:
        if section_dir is not None:
            try:
                section_dir.cleanup()
            except OSError:
                errors.append("SOE could not remove the temporary downloaded section.")
        finish_scan(**final_state, found=found, downloaded=downloaded, processed=processed, errors=errors)


def load_exact_editor_failure(directory: Path) -> str:
    try:
        return (directory / "processing_error.txt").read_text(encoding="utf-8").strip()[-600:]
    except OSError:
        return ""



def scan_and_process(*, mutex_acquired: bool = False, manual: bool = False) -> None:
    """Discover, download and edit sources with single-run and cancel protection."""
    global SCAN_RUNNING
    if not mutex_acquired and not reserve_scan():
        return
    errors: list[str] = []
    downloaded = processed = total_found = 0
    processing_source = ""
    short_review_counts: dict[str, int] = {}
    last_short_review: list[ShortReviewOutcome | None] = [None]

    def count_short_review(outcome: ShortReviewOutcome) -> None:
        key = outcome.value
        short_review_counts[key] = short_review_counts.get(key, 0) + 1
        last_short_review[0] = outcome

    final_state: dict[str, Any] = {"status": "error", "message": "SOE scan stopped unexpectedly."}
    try:
        with SCAN_CONTROL_LOCK:
            raise_if_cancelled()
            with LOCK:
                SCAN_RUNNING = True
            configure_process_control(
                cancel_checker=cancel_requested, process_observer=observe_active_process,
                isolate_transcription=True,
                short_recheck_budget=2,
                short_review_observer=count_short_review,
                progress_reporter=lambda stage: update_scan_processing_progress(processing_source, stage),
            )
            set_state(status="starting", message="Checking Visual AI before scanning…",
                      youtube_discovery_diagnostics={}, short_review_diagnostics={})
        visual = scan_visual_ai_preflight(manual=manual)
        if not visual.get("ready"):
            reason = visual.get("error") or "The local Ollama model could not be verified."
            errors.append(str(reason))
            final_state = dict(
                status="error", cancel_requested=False,
                message=f"Visual AI setup required. {reason} Open Discover → Set up Visual AI, then scan again. "
                        "No sources were downloaded or transcribed.",
            )
            return
        set_state(status="running", message="SOE is scouting YouTube for GTA 6 clips and highlights…")
        # A scan you start yourself always gets one try; scheduled scans wait out the pause.
        paused_until = None if manual else youtube_access_paused_until()
        try:
            if paused_until is not None:
                youtube_videos = []
                set_state(youtube_discovery_diagnostics={"provider_blocker": "paused"})
                errors.append(
                    "YouTube asked SOE for an access check earlier, so scheduled scans leave YouTube alone until "
                    f"{paused_until.astimezone().strftime('%a %H:%M')}. Twitch clips are still scanned."
                )
            else:
                youtube_videos = discover_youtube_videos()
                with LOCK:
                    blocker = (STATE.get("youtube_discovery_diagnostics") or {}).get("provider_blocker")
                if blocker:
                    pause_youtube_access(blocker)
        except InterruptedError:
            raise
        except Exception as exc:
            youtube_videos = []
            errors.append(f"YouTube public source: {str(exc)[:350]}")
        raise_if_cancelled()
        try:
            from soe_learning import record_scan_observations, personalize_scan_candidates
            scan_learning = record_scan_observations(youtube_videos)
            youtube_videos = personalize_scan_candidates(youtube_videos)
            set_state(
                learning_status=f"Scan learning updated: {scan_learning['candidates_observed']} candidates observed across {scan_learning['features_observed']} feature groups. Scan exposure is not counted as a Keep vote.",
                learning_scan_count=scan_learning["scan_count"],
                learning_candidates_observed=scan_learning["candidates_observed"],
            )
        except Exception as exc:
            print(f"[SOE learning] Scan observation skipped safely: {str(exc)[:220]}")
        with LOCK: errors.extend([x for x in (STATE.get("errors") or []) if x not in errors])
        update_youtube_reference_feed(youtube_videos)
        total_found = len(youtube_videos)
        set_state(status="downloading", message=f"Found {total_found} YouTube candidates. Fetching up to {YT_MAX_DOWNLOADS_PER_SCAN} new videos…", found=total_found)
        archive = load_youtube_archive()
        unprocessed = [x for x in youtube_videos if str(x["external_id"]) not in archive]
        # This is automatic source selection even when Scan is user-initiated.
        # An explicitly supplied file/source goes directly through the editor.
        cooldowns = load_youtube_cooldowns(YT_CONTENT_COOLDOWN_FILE)
        ready = [x for x in unprocessed if str(x["external_id"]) not in cooldowns]
        deferred = len(unprocessed) - len(ready)
        ranked_queue = ready[:YT_MAX_DOWNLOADS_PER_SCAN]
        queue = prioritize_recent_short_source(ranked_queue)
        short_source_prioritized = queue is not ranked_queue
        already_processed = len(youtube_videos) - len(unprocessed)
        with LOCK:
            discovery_diagnostics = dict(STATE.get("youtube_discovery_diagnostics") or {})
        discovery_diagnostics.update(
            already_processed=already_processed,
            new_candidates=len(unprocessed),
            content_cooldown_deferred=deferred,
            ready_candidates=len(ready),
            queued_for_download=len(queue),
            short_source_prioritized=short_source_prioritized,
        )
        if youtube_videos and not unprocessed:
            errors.append(
                f"YouTube found {len(youtube_videos)} eligible source(s), but all were already edited "
                "and skipped by the download archive. No new YouTube source was downloaded."
            )
        if deferred:
            errors.append(
                f"{deferred} previously checked YouTube source(s) had no verified creator facecam "
                "and are deferred for at most 24 hours. SOE selects other eligible sources when available."
            )
        set_state(youtube_discovery_diagnostics=discovery_diagnostics, errors=errors[-12:])
        for index, item in enumerate(queue, 1):
            raise_if_cancelled()
            source_kind = "short " if index == 1 and short_source_prioritized else ""
            set_state(status="downloading", message=f"Downloading {source_kind}YouTube source {index}/{len(queue)}: {item.get('title','')[:100]}",
                      found=total_found, downloaded=downloaded, processed=processed, errors=errors[-8:])
            try:
                video = download_youtube_video(item)
                raise_if_cancelled()
                downloaded += 1
                processing_source = f"YouTube source {index}/{len(queue)}: {item.get('title','')[:100]}"
                set_state(status="processing", message=f"Preparing to edit · {processing_source}",
                          found=total_found, downloaded=downloaded, processed=processed, errors=errors[-8:])
                ok = run_scanned_edit("YouTube", process_youtube_item, item, video)
                raise_if_cancelled()
                if ok:
                    processed += 1
                    archive.add(str(item["external_id"]))
                    save_youtube_archive(archive)
                    queued = enqueue_processed_outputs(
                        "YouTube", str(item.get("external_id") or ""),
                        str(item.get("url") or ""), str(item.get("title") or ""),
                        str(item.get("creator") or "")
                    )
                    if queued:
                        set_state(youtube_upload_status=f"Queued {queued} YouTube edit(s) for automatic upload.")
                else:
                    detail = read_editor_failure(item, video)
                    retry = "Source remains eligible for retry."
                    if ok is ContentRejection.NO_VERIFIED_CORNER_FACECAM:
                        try:
                            with SCAN_CONTROL_LOCK:
                                raise_if_cancelled()
                                recorded = record_youtube_facecam_rejection(
                                    YT_CONTENT_COOLDOWN_FILE, str(item["external_id"]),
                                )
                            if recorded:
                                retry = "Automatic source selection will try other candidates for up to 24 hours."
                        except InterruptedError:
                            raise
                        except OSError:
                            # Read-only/unavailable storage must not block a scan.
                            pass
                    errors.append(
                        f"YouTube {item.get('external_id')}: "
                        f"{detail or 'editor returned no output and did not write a diagnostic'} "
                        f"{retry}"
                    )
            except InterruptedError: raise
            except Exception as exc:
                errors.append(f"YouTube {item.get('external_id')}: {str(exc)[:350]}")
                print(f"[SOE] Skipping failed YouTube source {item.get('external_id')}: {exc}")
                blocker = _youtube_provider_blocker(str(exc))
                if blocker:
                    pause_youtube_access(blocker)
                    errors.append(_youtube_provider_message(blocker))
                    break
        raise_if_cancelled()
        # Twitch is a public clip source. Discover the GTA VI public category feed
        # and download each clip URL through yt-dlp; no Twitch account sign-in,
        # editor permission, or creator authorization is part of this workflow.
        try:
            set_state(
                status="searching",
                message="Discovering public GTA VI Twitch clips (no Twitch login required)…",
                found=total_found,
            )
            twitch_clips = discover_twitch_clips()
            update_reference_feed(twitch_clips)
            twitch_archive = load_twitch_clip_archive()
            try:
                from soe_learning import record_scan_observations
                twitch_learning = record_scan_observations(twitch_clips)
                set_state(learning_twitch_candidates_observed=twitch_learning["candidates_observed"])
            except Exception as exc:
                print(f"[SOE learning] Twitch scan observation skipped: {str(exc)[:180]}")
            total_found += len(twitch_clips)
            twitch_reviewed = load_twitch_reviewed_clips()
            reviewed_ids = set(twitch_reviewed)
            unexported = [clip for clip in twitch_clips if str(clip.get("id") or "") not in twitch_archive]
            unreviewed = [clip for clip in unexported if str(clip.get("id") or "") not in reviewed_ids]
            eligible = unreviewed[:MAX_DOWNLOADS_PER_SCAN]
            set_state(twitch_previously_reviewed=len(unexported) - len(unreviewed))
            if unexported and not unreviewed:
                errors.append(
                    f"All {len(unexported)} Twitch clip(s) found were already reviewed and turned down. "
                    "SOE will pick up new clips on the next scan."
                )
            from soe_clip_factory import process_twitch_clip
            counted_twitch_ids: set[str] = set()
            for index, clip in enumerate(eligible, 1):
                raise_if_cancelled()
                clip_id = str(clip["id"])
                slug = re.sub(r"[^A-Za-z0-9_-]+", "_", str(clip.get("slug") or clip_id))
                broadcaster = re.sub(r"[^A-Za-z0-9_-]+", "_", str(clip.get("broadcaster_name") or "channel"))
                target = INBOX / f"Twitch_{broadcaster}_{slug}.mp4"
                try:
                    reused_twitch_input = target.is_file() and target.stat().st_size >= 80_000
                    if not reused_twitch_input:
                        target.unlink(missing_ok=True)
                        download_twitch_public_clip(clip, target)
                        downloaded += 1
                    processing_source = f"Twitch clip {index}/{len(eligible)}: {clip.get('title','')[:100]}"
                    set_state(
                        status="processing",
                        message=f"Preparing to edit · {processing_source}",
                        found=total_found, downloaded=downloaded, processed=processed, errors=errors[-8:],
                    )
                    raise_if_cancelled()
                    if clip_id not in counted_twitch_ids:
                        counted_twitch_ids.add(clip_id)
                        # This counts only inputs handed to the editor, independently of the verdict.
                        key = "twitch_reused_inputs" if reused_twitch_input else "twitch_new_inputs"
                        with LOCK:
                            STATE[key] = int(STATE.get(key) or 0) + 1
                    last_short_review[0] = None
                    ok = run_scanned_edit(
                        "Twitch", process_twitch_clip,
                        target,
                        str(clip.get("broadcaster_name") or "Twitch"),
                        clip_id,
                        str(clip.get("url") or ""),
                        str(clip.get("title") or ""),
                        source_platform="Twitch",
                    )
                    raise_if_cancelled()
                    if ok:
                        processed += 1
                        queued = enqueue_processed_outputs(
                            "Twitch", clip_id, str(clip.get("url") or ""),
                            str(clip.get("title") or ""),
                            str(clip.get("broadcaster_name") or "Twitch"),
                        )
                        twitch_archive.add(clip_id)
                        save_twitch_clip_archive(twitch_archive)
                        if queued:
                            set_state(youtube_upload_status=f"Queued {queued} Twitch edit(s) for automatic YouTube upload.")
                    elif twitch_review_was_definite(ok, last_short_review[0]):
                        if clip_id not in reviewed_ids:
                            reviewed_ids.add(clip_id)
                            twitch_reviewed.append(clip_id)
                            save_twitch_reviewed_clips(twitch_reviewed)
                        errors.append(f"Twitch {clip_id}: reviewed and turned down; the next scan moves on.")
                    else:
                        errors.append(f"Twitch {clip_id}: editor did not create an output; it stays eligible for retry.")
                except InterruptedError:
                    raise
                except Exception as exc:
                    errors.append(f"Twitch {clip_id}: {str(exc)[:250]}")
        except InterruptedError:
            raise
        except Exception as exc:
            errors.append(f"Twitch public clip source: {str(exc)[:350]}")
        provider_blocker = discovery_diagnostics.get("provider_blocker")
        if total_found == 0 and errors and not provider_blocker:
            raise RuntimeError(
                "No source returned usable clips. First issue: " + errors[0][:420]
            )
        final_state = dict(
            status="complete",
            message=(f"Scan complete. Found {total_found} public GTA 6 videos/clips, downloaded {downloaded}, "
                     f"and generated {processed} edited output(s)."
                     + (f" {_youtube_provider_message(provider_blocker)}" if provider_blocker else "")),
            cancel_requested=False,
        )
    except InterruptedError:
        final_state = dict(
            status="cancelled", message="Scan cancelled. Completed clips and downloads were kept.",
            cancel_requested=True,
        )
    except Exception as exc:
        errors.append(str(exc)[:700])
        final_state = dict(status="error", message=f"SOE scan failed: {exc}")
    finally:
        if short_review_counts:
            print("[SOE] Short creator review outcomes: " + json.dumps(short_review_counts, sort_keys=True))
        finish_scan(**final_state, found=total_found, downloaded=downloaded, processed=processed,
                    errors=errors[-12:], short_review_diagnostics=dict(short_review_counts))


def scheduler() -> None:
    """Run scheduled scans only after an explicit opt-in; startup never scans immediately.

    Manual Scan is always available. When scheduling is explicitly enabled, the
    first run waits the full configured interval rather than starting on launch.
    """
    last_scan_at: float | None = None
    previous_settings: dict[str, Any] | None = None
    due_at: float | None = None

    while not APP_SHUTTING_DOWN.is_set():
        settings = load_automation_settings(AUTOMATION_SETTINGS_FILE)
        if settings != previous_settings:
            due_at = (
                time.monotonic() + settings["interval_hours"] * 3600.0
                if settings["enabled"] else None
            )
            previous_settings = dict(settings)

        if not settings["enabled"]:
            set_state(
                auto_scan_enabled=False,
                auto_scan_interval_hours=settings["interval_hours"],
                next_auto_scan_at=None,
            )
            AUTO_SCAN_WAKE.wait(timeout=30)
            AUTO_SCAN_WAKE.clear()
            continue

        if due_at is None:
            due_at = time.monotonic() + settings["interval_hours"] * 3600.0

        remaining = max(0.0, due_at - time.monotonic())
        next_run = datetime.now(timezone.utc) + timedelta(seconds=remaining)
        set_state(
            auto_scan_enabled=True,
            auto_scan_interval_hours=settings["interval_hours"],
            next_auto_scan_at=next_run.isoformat(),
        )

        if remaining > 0:
            AUTO_SCAN_WAKE.wait(timeout=min(remaining, 30.0))
            AUTO_SCAN_WAKE.clear()
            continue

        scan_and_process()
        last_scan_at = time.monotonic()
        previous_settings = None
        due_at = None


def _unlink_with_lock_retry(path: Path, *, attempts: int = 7) -> None:
    """Remove a generated file, retrying short Windows media-player locks."""
    for attempt in range(attempts):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            sharing_violation = getattr(exc, "winerror", None) in {32, 33}
            retryable = isinstance(exc, PermissionError) or sharing_violation
            if not retryable or attempt == attempts - 1:
                if sharing_violation or (os.name == "nt" and isinstance(exc, PermissionError)):
                    raise PermissionError(
                        f"{path.name} is still open in another app. Close the SOE preview, "
                        "any media player, or File Explorer preview pane, then try Delete again."
                    ) from exc
                raise
            time.sleep(min(0.18 * (attempt + 1), 0.7))


def delete_output_clip(clip_id: str) -> dict[str, Any] | None:
    """Delete only the selected rendered export and its generated sidecars."""
    clip = find_output_clip(clip_id)
    if not clip:
        return None
    output_path = Path(clip["file_path"]).resolve()
    clips_root = CLIPS_ROOT.resolve()
    try:
        output_path.relative_to(clips_root)
    except ValueError:
        raise ValueError("The selected output is outside the SOE clips directory.")
    if not output_path.is_file():
        return None

    # Unlink the main MP4 before touching related files. A locked video must
    # never leave behind a half-deleted export with missing captions/metadata.
    _unlink_with_lock_retry(output_path)
    deleted_names = [output_path.name]
    sidecars = [
        Path(clip["captions_file"]) if clip.get("captions_file") else None,
        output_path.with_suffix(".srt"),
        output_path.with_suffix(".render.json"),
        output_path.with_suffix(".publish.json"),
        output_path.with_suffix(".ass"),
        output_path.with_name(output_path.stem.replace("SOE_clip_", "clip_") + ".ass"),
    ]
    seen_sidecars: set[Path] = set()
    for sidecar in sidecars:
        if not sidecar:
            continue
        try:
            resolved = sidecar.resolve()
            resolved.relative_to(clips_root)
            if resolved == output_path or resolved in seen_sidecars:
                continue
            seen_sidecars.add(resolved)
            if resolved.is_file():
                try:
                    _unlink_with_lock_retry(resolved)
                    deleted_names.append(resolved.name)
                except OSError:
                    # The MP4 is gone; a secondary locked sidecar can be cleaned later.
                    continue
        except (OSError, ValueError):
            continue

    # Remove only the pending upload job associated with this clip.
    for job in UPLOAD_QUEUE_DIR.glob("*.json") if UPLOAD_QUEUE_DIR.exists() else []:
        try:
            data = json.loads(job.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and str(data.get("clip_id") or "") == clip_id:
            job.unlink(missing_ok=True)
    for manifest in clips_root.rglob("selected_clips.json"):
        try:
            records = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(records, list):
            continue
        kept = [
            record for record in records
            if not isinstance(record, dict) or str(record.get("clip_id") or "") != clip_id
        ]
        if len(kept) != len(records):
            manifest.write_text(json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"clip_id": clip_id, "deleted": deleted_names}

def find_output_clip(clip_id: str) -> dict[str, Any] | None:
    """Find a rendered output under the configured clips folder."""
    clips_root = CLIPS_ROOT.resolve()
    if not clips_root.exists():
        return None
    for manifest in clips_root.rglob("selected_clips.json"):
        try:
            records = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, dict):
                continue
            raw_path = Path(str(record.get("file") or "")).expanduser()
            if not str(raw_path):
                continue
            output_path = raw_path if raw_path.is_absolute() else manifest.parent / raw_path
            try:
                resolved_path = output_path.resolve()
                resolved_path.relative_to(clips_root)
            except (OSError, ValueError):
                continue
            generated_id = str(record.get("clip_id") or hashlib.sha256(
                str(resolved_path).encode("utf-8")
            ).hexdigest()[:24])
            if generated_id != clip_id or not resolved_path.is_file():
                continue
            try:
                duration = max(0.0, float(record.get("end", 0)) - float(record.get("start", 0)))
            except (TypeError, ValueError):
                duration = None
            nested_source = record.get("source") if isinstance(record.get("source"), dict) else {}
            captions = Path(str(record.get("captions_file") or "")).expanduser()
            if not captions.is_file():
                captions = Path(str(resolved_path.with_suffix(".srt")))
            return {
                "clip_id": generated_id,
                "file_path": resolved_path,
                "captions_file": captions if captions.is_file() else None,
                "style_tags": record.get("style_tags") if isinstance(record.get("style_tags"), list) else [],
                "clip_duration": duration,
                "editorial_score": record.get("editorial_potential_score"),
                "transcript": record.get("transcript") or "",
                "source_title": str(record.get("source_title") or nested_source.get("title") or ""),
                "source_url": str(record.get("source_url") or nested_source.get("url") or ""),
                "creator": str(record.get("creator") or nested_source.get("creator") or ""),
                "source": nested_source,
                "record": record,
            }
    return None


def process_live_capture_clip(
    video_path: Path, channel: str, clip_id: str, source_url: str, source_title: str,
    reaction_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send a speech-confirmed live reaction through SOE's editor and review queue."""
    from soe_clip_factory import process_twitch_clip

    def observe_live_process(proc: subprocess.Popen, active: bool) -> None:
        with PROCESS_LOCK:
            if active:
                LIVE_EDIT_PROCESSES[proc.pid] = proc
            else:
                LIVE_EDIT_PROCESSES.pop(proc.pid, None)

    # Normal Scan Cancel must not touch a Live Monitor edit; app exit stops both.
    configure_process_control(
        cancel_checker=APP_SHUTTING_DOWN.is_set, process_observer=observe_live_process,
    )
    try:
        processed = run_edit_with_chime(
            process_twitch_clip,
            video_path,
            channel,
            clip_id,
            source_url,
            source_title,
            source_platform="Twitch",
            reaction_context=reaction_context or {},
        )
    finally:
        configure_process_control()
    if not processed:
        raise RuntimeError(f"SOE could not finish editing live moment {clip_id}. Check the clip diagnostics.")
    queued = enqueue_processed_outputs(
        "Twitch", clip_id, source_url, source_title, channel
    )
    return {"processed": True, "queued": queued}


def installed_app_dir() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else SOURCE_ROOT


def can_install_update() -> bool:
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def begin_confirmed_update(token: str) -> tuple[int, dict[str, Any]]:
    from soe_app_updates import check_for_update, run_confirmed_installer

    # Coordinate reservations with both Scan and Live Monitor start. Do not
    # hold either lock while fetching a release or starting the native wizard.
    with SCAN_CONTROL_LOCK, LIVE_SESSION_LOCK, PROCESS_LOCK, UPDATE_LOCK:
        if (APP_SHUTTING_DOWN.is_set() or UPDATE_IN_PROGRESS.is_set() or SCAN_MUTEX.locked()
                or bool(LIVE_EDIT_PROCESSES) or (LIVE_SESSION is not None and
                    (LIVE_SESSION.is_active() or LIVE_SESSION.is_finishing_clips()))):
            return 409, {"error": "Finish the scan, Live Monitor, or current update before installing."}
        if not can_install_update():
            return 409, {"error": "Open the release page to update this build manually."}
        ticket = dict(UPDATE_TICKET)
        if (not ticket or time.monotonic() > ticket["expires"]
                or not secrets.compare_digest(token.encode(), ticket["token"].encode())):
            return 409, {"error": "The update confirmation expired. Check for updates again."}
        UPDATE_TICKET.clear()
        UPDATE_IN_PROGRESS.set()
        UPDATE_STATUS.update(state="checking", message="Rechecking the confirmed release…",
                             downloaded_bytes=0, total_bytes=None)

    def update_worker():
        def note(state: str, message: str) -> None:
            with UPDATE_LOCK:
                UPDATE_STATUS.update(state=state, message=message)

        last_publish = 0.0

        def progress(state: str, downloaded: int, total: int | None) -> None:
            nonlocal last_publish
            now = time.monotonic()
            with UPDATE_LOCK:
                if (state == "downloading" and UPDATE_STATUS["state"] == state
                        and downloaded != total and now - last_publish < 0.15):
                    return
                last_publish = now
                messages = {
                    "preparing": "Preparing the installer download…",
                    "downloading": "Downloading the installer. Keep SOE open.",
                    "verifying": "Verifying the installer’s SHA-256 checksum…",
                }
                UPDATE_STATUS.update(state=state, message=messages[state],
                                     downloaded_bytes=downloaded, total_bytes=total)

        def ready_to_launch() -> None:
            if APP_SHUTTING_DOWN.is_set():
                raise RuntimeError("SOE closed before launching the update.")
            note("installer", "Opening Windows Setup. Follow its prompts to finish or cancel.")

        try:
            root = installed_app_dir()
            installed, candidate = check_for_update(root)
            if installed != ticket["installed"] or candidate != ticket["candidate"]:
                raise RuntimeError("The installed build or available release changed. Check for updates again.")
            run_confirmed_installer(candidate, root, ROOT / "update_backups",
                                    before_launch=ready_to_launch, progress=progress)
            note("done", "The installer confirmed the requested update. Restart SOE if needed.")
        except Exception as exc:
            note("error", str(exc)[:320])
        finally:
            UPDATE_IN_PROGRESS.clear()

    try:
        threading.Thread(target=update_worker, daemon=True, name="SOE-confirmed-update").start()
    except Exception:
        UPDATE_IN_PROGRESS.clear()
        with UPDATE_LOCK:
            UPDATE_STATUS.update(state="error", message="Could not start the update worker.")
        return 503, {"error": "Could not start the update worker."}
    return 202, {"ok": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        print("[SOE Twitch] " + (fmt % args))

    def send_json(self, status: int, value: Any) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 100_000:
            raise ValueError("Invalid request size.")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid request.")
        return data

    def cache_request_is_local(self, *, confirm: bool = False) -> bool:
        local_host = f"127.0.0.1:{PORT}"
        local_origin = f"http://{local_host}"
        if (self.headers.get("Host") != local_host
                or self.headers.get("Origin") not in {None, local_origin}
                or self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}):
            return False
        return not confirm or (
            self.headers.get("Origin") == local_origin
            and self.headers.get("X-SOE-Cleanup-Intent") == "confirmed"
            and self.headers.get_content_type() == "application/json"
        )

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            configured_dashboard = os.environ.get("SOE_DASHBOARD_FILE")
            dashboard_file = Path(configured_dashboard).expanduser() if configured_dashboard else (
                SOURCE_ROOT / "assets" / "twitch_auto.html"
            )
            if not dashboard_file.is_file():
                self.send_error(500, "SOE dashboard asset is missing.")
                return
            body = dashboard_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/brand.svg":
            brand_file = SOURCE_ROOT / "assets" / "soe-mark.svg"
            if not brand_file.is_file():
                self.send_error(404, "SOE brand mark is missing.")
                return
            body = brand_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path.startswith("/media/"):
            clip_id = urllib.parse.unquote(parsed.path[len("/media/"):]).strip("/")
            clip = find_output_clip(clip_id)
            if not clip and clip_id.startswith("itt-"):
                from soe_in_this_town import project as in_this_town
                clip = in_this_town.find_video(clip_id)
            if not clip:
                self.send_error(404, "Edited video not found.")
                return
            video_path = Path(clip["file_path"])
            file_size = video_path.stat().st_size
            start_byte, end_byte = 0, file_size - 1
            range_header = self.headers.get("Range")
            partial = False
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
                if not match:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return
                first, last = match.groups()
                if first:
                    start_byte = int(first)
                    end_byte = min(int(last), file_size - 1) if last else file_size - 1
                elif last:
                    suffix_length = int(last)
                    start_byte = max(0, file_size - suffix_length)
                    end_byte = file_size - 1
                if start_byte > end_byte or start_byte >= file_size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return
                partial = True
            content_type = mimetypes.guess_type(video_path.name)[0] or "video/mp4"
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end_byte - start_byte + 1))
            self.send_header("Cache-Control", "no-store")
            if partial:
                self.send_header("Content-Range", f"bytes {start_byte}-{end_byte}/{file_size}")
            self.end_headers()
            try:
                with video_path.open("rb") as stream:
                    stream.seek(start_byte)
                    remaining = end_byte - start_byte + 1
                    while remaining:
                        chunk = stream.read(min(1024 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if parsed.path == "/api/learning":
            from soe_learning import learning_summary, list_learning_snapshots
            from soe_youtube_analytics import analytics_summary
            summary = learning_summary()
            summary["youtube_analytics"] = analytics_summary()
            summary["snapshots"] = list_learning_snapshots()
            self.send_json(200, summary)
            return
        if parsed.path == "/api/skills":
            from soe_skills import list_skills
            skills = list_skills()
            self.send_json(200, {"skills": skills, "count": len(skills)})
            return
        if parsed.path == "/api/trends":
            from soe_growth import analyze_trends
            references = load_json(REFERENCE_FILE, [])
            self.send_json(200, analyze_trends(references if isinstance(references, list) else []))
            return
        if parsed.path == "/api/publishing/queue":
            jobs = []
            if UPLOAD_QUEUE_DIR.exists():
                for job in sorted(UPLOAD_QUEUE_DIR.glob("*.json")):
                    try:
                        item = json.loads(job.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if not isinstance(item, dict):
                        continue
                    review_ready = (not item.get("rights_review_required") or item.get("rights_confirmed") is True) and (not item.get("editorial_review_required") or item.get("approved_for_publish") is True)
                    upload_post_state = item.get("upload_post") if isinstance(item.get("upload_post"), dict) else {}
                    if job.name.endswith(".uploaded.json") or upload_post_state.get("status") == "completed":
                        pipeline_status = "posted"
                    elif job.name.endswith(".failed.json") or upload_post_state.get("status") == "failed":
                        pipeline_status = "failed"
                    elif upload_post_state.get("status") in {"submitting", "submitted", "scheduled", "uncertain"}:
                        pipeline_status = "posting"
                    else:
                        pipeline_status = "ready" if review_ready else "needs review"
                    jobs.append({
                        "pipeline_status": pipeline_status,
                        "posted_url": str(item.get("posted_url") or ""),
                        "autopilot": item.get("autopilot") if isinstance(item.get("autopilot"), dict) else {},
                        "job_id": job.stem, "clip_id": str(item.get("clip_id") or ""),
                        "title": str(item.get("title") or job.stem),
                        "rights_review_required": bool(item.get("rights_review_required")),
                        "rights_confirmed": item.get("rights_confirmed") is True,
                        "editorial_review_required": bool(item.get("editorial_review_required")),
                        "approved_for_publish": item.get("approved_for_publish") is True,
                        "source_url": str(item.get("source_url") or ""),
                        "status": "ready" if ((not item.get("rights_review_required") or item.get("rights_confirmed") is True) and (not item.get("editorial_review_required") or item.get("approved_for_publish") is True)) else "needs review",
                        "upload_post": item.get("upload_post") if isinstance(item.get("upload_post"), dict) else {},
                    })
            self.send_json(200, {"jobs": jobs, "count": len(jobs)})
            return
        if parsed.path == "/api/settings/notifications":
            if not self.cache_request_is_local():
                self.send_json(403, {"error": "Open notifications in the local SOE app."})
                return
            self.send_json(200, {"edit_ready_chime": soe_edit_chime.enabled(NOTIFICATION_SETTINGS)})
            return
        if parsed.path == "/api/storage/download-cache":
            if not self.cache_request_is_local():
                self.send_json(403, {"error": "Open Storage in the local SOE app."})
                return
            from soe_download_cache import automatic_enabled, inventory
            result = inventory(YT_DOWNLOAD_ROOT, load_youtube_archive())
            result["auto_cleanup_enabled"] = automatic_enabled(CACHE_CLEANUP_SETTINGS)
            with LIVE_SESSION_LOCK:
                if cache_cleanup_busy():
                    result.update(blocked=True, plan_token=None)
            self.send_json(200, result)
            return
        if parsed.path == "/api/updates/check":
            # A hostile Host is not allowed to read an install confirmation ticket.
            local_origin = f"http://127.0.0.1:{PORT}"
            if (self.headers.get("Host") != f"127.0.0.1:{PORT}"
                    or self.headers.get("Origin") not in {None, local_origin}
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_json(403, {"error": "Open Updates in the local SOE app."})
                return
            try:
                from soe_app_updates import PUBLIC, check_for_update
                installed, candidate = check_for_update(installed_app_dir())
                token = None
                with UPDATE_LOCK:
                    UPDATE_TICKET.clear()
                    if candidate and can_install_update() and not UPDATE_IN_PROGRESS.is_set():
                        token = secrets.token_urlsafe(32)
                        UPDATE_TICKET.update(token=token, expires=time.monotonic() + 300,
                                             installed=installed, candidate=candidate)
                self.send_json(200, {
                    "ok": True, "channel": installed.channel,
                    "current_tag": installed.tag or "Unknown",
                    "latest_tag": candidate.tag if candidate else None,
                    "version_known": installed.known,
                    "update_available": candidate is not None,
                    "install_token": token,
                    "release_url": candidate.page if candidate else PUBLIC,
                })
            except Exception as exc:
                self.send_json(502, {"error": f"Could not check GitHub Releases: {str(exc)[:260]}"})
            return
        if parsed.path == "/api/updates/status":
            with UPDATE_LOCK:
                update_status = dict(UPDATE_STATUS)
            self.send_json(200, update_status)
            return
        if parsed.path == "/api/live/tracker":
            from soe_live_tracker import snapshot_live_tracker
            from soe_twitch_creator_hints import snapshot_creator_hints

            scope = urllib.parse.parse_qs(parsed.query, keep_blank_values=True).get("scope", ["gta"])[0]
            if scope not in {"gta", "all"}:
                self.send_json(400, {"error": "Choose GTA VI or All Twitch for the live tracker."})
                return
            result = snapshot_live_tracker(scope)
            result["auto_found"] = snapshot_creator_hints(REFERENCE_FILE)
            self.send_json(200, result)
            return
        if parsed.path == "/api/live":
            with LIVE_SESSION_LOCK:
                live_session = LIVE_SESSION
            self.send_json(200, live_session.snapshot() if live_session else {
                "active": False, "status": "idle", "message": "Live monitor is ready.",
                "channel": "", "title": "", "elapsed_seconds": 0, "buffer_seconds": 0,
                "buffer_limit_seconds": 300, "chat_connected": False, "chat_messages": 0,
                "clips_created": 0, "clips_pending": 0, "trigger_count": 0,
                "last_trigger": "", "last_clip_at": None, "last_clip_error": "", "error": "",
            })
            return
        if parsed.path == "/api/automation":
            settings = load_automation_settings(AUTOMATION_SETTINGS_FILE)
            with LOCK:
                next_run = STATE.get("next_auto_scan_at")
            self.send_json(200, {
                "enabled": settings["enabled"],
                "interval_hours": settings["interval_hours"],
                "next_scan_at": next_run,
            })
            return
        if parsed.path == "/api/autopilot":
            self.send_json(200, load_autopilot_settings(AUTOPILOT_SETTINGS_FILE))
            return
        if parsed.path == "/api/in-this-town" or parsed.path.startswith("/api/in-this-town/"):
            from soe_in_this_town import project as in_this_town
            self.send_json(*in_this_town.handle_get(parsed.path))
            return
        if parsed.path == "/api/upload-post/settings":
            try:
                from soe_upload_post import load_settings
                self.send_json(200, load_settings())
            except Exception as exc:
                self.send_json(503, {"enabled": False, "has_api_key": False, "error": str(exc)[:300]})
            return
        if parsed.path == "/api/upload-post/jobs":
            jobs = []
            if UPLOAD_QUEUE_DIR.exists():
                for job in sorted(UPLOAD_QUEUE_DIR.glob("*.json")):
                    try:
                        item = json.loads(job.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if not isinstance(item, dict) or not isinstance(item.get("upload_post"), dict):
                        continue
                    jobs.append({
                        "clip_id": str(item.get("clip_id") or ""),
                        "title": str(item.get("title") or job.stem),
                        "upload_post": item.get("upload_post") or {},
                    })
            self.send_json(200, {"jobs": jobs})
            return
        if parsed.path == "/api/upload-post/status":
            query = urllib.parse.parse_qs(parsed.query)
            clip_id = str((query.get("clip_id") or [""])[0])
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", clip_id):
                self.send_json(400, {"error": "Select a valid SOE clip first."})
                return
            try:
                from soe_upload_post import refresh_queue_item_status
                match = None
                if UPLOAD_QUEUE_DIR.exists():
                    for job in UPLOAD_QUEUE_DIR.glob("*.json"):
                        try:
                            item = json.loads(job.read_text(encoding="utf-8"))
                        except (OSError, json.JSONDecodeError):
                            continue
                        if isinstance(item, dict) and str(item.get("clip_id") or "") == clip_id:
                            match = job
                            break
                if match is None:
                    self.send_json(404, {"error": "No Upload-Post queue item exists for this clip."})
                    return
                state = refresh_queue_item_status(match)
                self.send_json(200, {"ok": True, "upload_post": state})
            except Exception as exc:
                self.send_json(502, {"error": str(exc)[:500]})
            return
        if parsed.path == "/api/youtube/settings":
            from soe_youtube_uploader import load_upload_settings, youtube_destination_owner
            settings = load_upload_settings(REVIEW_DIR / "youtube_settings.json")
            self.send_json(200, {
                "auto_upload": settings["auto_upload"],
                "auto_upload_reconfirmation_required": settings["auto_upload_reconfirmation_required"],
                "privacy": settings["privacy"],
                "destination": youtube_destination_owner(),
            })
            return
        if parsed.path == "/api/music/trends":
            from soe_music_trends import get_chart
            query = urllib.parse.parse_qs(parsed.query)
            country = str(query.get("country", ["US"])[0]).upper()
            period = str(query.get("period", ["daily"])[0]).lower()
            force = query.get("refresh", ["0"])[0] == "1"
            chart = get_chart(country=country, period=period, force=force)
            self.send_json(200, chart)
            return
        if parsed.path == "/api/setup":
            import soe_setup
            self.send_json(200, soe_setup.plan(sys.modules[__name__]))
            return
        if parsed.path == "/api/visual-ai/setup":
            state = visual_ai_setup_snapshot()
            self.send_json(200, {"setup": state, "visual_ai": inspect_visual_ai()})
            return
        if parsed.path == "/api/model-diagnostics":
            if not self.cache_request_is_local() or self.headers.get("X-SOE-Diagnostics") != "local":
                self.send_json(403, {"error": "Run diagnostics in the local SOE setup view."})
                return
            from soe_clip_factory import VISUAL_REVIEW_CONTEXT_TOKENS
            from soe_model_diagnostics import read_model_diagnostics
            result = read_model_diagnostics(ROOT, local_ollama_address(), DEFAULT_VISUAL_AI_MODEL,
                                            VISUAL_REVIEW_CONTEXT_TOKENS)
            self.send_json(200, result) if result is not None else self.send_json(
                503, {"error": "The local diagnostics check is busy or took too long. Try again in a moment."}
            )
            return
        if parsed.path == "/api/health":
            tool_paths = {
                "yt_dlp": next((TOOLS_ROOT / name for name in (
                    ("yt-dlp.exe", "yt-dlp", "yt-dlp_macos") if os.name == "nt"
                    else ("yt-dlp", "yt-dlp_macos", "yt-dlp.exe")
                ) if (TOOLS_ROOT / name).is_file()), None),
                "deno": deno_runtime_path(),
                "ffmpeg": TOOLS_ROOT / "ffmpeg" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"),
                "ffprobe": TOOLS_ROOT / "ffmpeg" / ("ffprobe.exe" if os.name == "nt" else "ffprobe"),
            }
            tools_status = {
                name: inspect_runtime_tool(name, candidate)
                for name, candidate in tool_paths.items()
            }
            self.send_json(200, {
                "platform": sys.platform,
                "packaged": bool(getattr(sys, "frozen", False)),
                "data_dir": str(ROOT),
                "log_file": str(ROOT / "logs" / "soe.log"),
                "tools": tools_status,
                "visual_ai": inspect_visual_ai(),
                "core": engine_status(),
                "first_run_note": (
                    "SOE is self-contained. Deno is bundled for current YouTube challenge solving. "
                    "First launch offers one-click setup of Ollama and the speech and vision models. "
                    "Creator-reaction visual verification requires the local Ollama vision model shown above."
                ),
            })
            return
        if parsed.path == "/api/youtube/oauth-client":
            self.send_json(200, {"configured": YOUTUBE_CLIENT_FILE.is_file()})
            return
        if parsed.path == "/api/music/settings":
            preferences = load_json(REVIEW_DIR / "preferences.json", {})
            try:
                volume = float(preferences.get("music_volume", 0.22))
            except (TypeError, ValueError):
                volume = 0.22
            volume = max(0.0, min(0.5, volume))
            music_root = ROOT / "music"
            extensions = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
            track_count = len(scan_media_files(music_root, extensions))
            mode = str(preferences.get("music_mode", "original"))
            if mode not in {"shorts_library", "local", "original"}:
                mode = "original"
            self.send_json(200, {"volume": volume, "track_count": track_count, "mode": mode})
            return
        if parsed.path == "/api/review-miss/frame-sheet":
            if not self.cache_request_is_local():
                self.send_json(403, {"error": "Review frames are available only in the local SOE app."})
                return
            case_id = urllib.parse.parse_qs(parsed.query).get("case", [""])[0]
            payload = soe_review_miss.image(case_id) if re.fullmatch(r"[a-f0-9]{16}", case_id) else None
            if payload is None:
                self.send_json(404, {"error": "This review case is no longer available."})
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)
            return
        if parsed.path == "/api/status":
            with LOCK:
                current = dict(STATE)
            self.send_json(200, {
                "twitch_source": "public",
                "twitch_login_required": False,
                "state": current,
                "review_miss": soe_review_miss.summary() if self.cache_request_is_local()
                    and current.get("status") not in {"starting", "cancelling", "cancelled", "error"} else None,
                "can_cancel": current.get("status") in {"running", "searching", "downloading", "processing", "cancelling"}
            })
            return
        if parsed.path == "/api/references":
            refs = load_json(REFERENCE_FILE, [])
            items = [x for x in refs if isinstance(x, dict) and x.get("platform") in {"Twitch", "YouTube"}
                     and (x.get("kind") in {"youtube_auto_discovered", "twitch_auto_discovered"}
                          or str(x.get("id", "")).startswith(("youtube:", "twitch:")))]
            items.sort(key=lambda x: x.get("trend_score") or 0, reverse=True)
            self.send_json(200, {"clips": items})
            return
        if parsed.path == "/api/outputs":
            outputs: list[dict[str, Any]] = []
            clips_root = CLIPS_ROOT
            if clips_root.exists():
                for manifest in clips_root.rglob("selected_clips.json"):
                    try:
                        records = json.loads(manifest.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    for record in records if isinstance(records, list) else []:
                        if not isinstance(record, dict):
                            continue
                        raw_path = Path(str(record.get("file") or manifest.parent.name)).expanduser()
                        candidate_path = raw_path if raw_path.is_absolute() else manifest.parent / raw_path
                        try:
                            output_path = candidate_path.resolve()
                            output_path.relative_to(clips_root.resolve())
                        except (OSError, ValueError):
                            continue
                        if not output_path.is_file():
                            continue
                        clip_id = str(record.get("clip_id") or hashlib.sha256(
                            str(output_path).encode("utf-8")
                        ).hexdigest()[:24])
                        try:
                            clip_duration = max(0.0, float(record.get("end", 0)) - float(record.get("start", 0)))
                        except (TypeError, ValueError):
                            clip_duration = None
                        output_stat = output_path.stat()
                        render_report = load_json(output_path.with_suffix(".render.json"), {})
                        if not isinstance(render_report, dict):
                            render_report = {}
                        technical_qa = record.get("technical_qa") or render_report.get("technical_qa") or {}
                        captions_path = Path(str(record.get("captions_file") or "")).expanduser()
                        if not captions_path.is_file():
                            captions_path = output_path.with_suffix(".srt")
                        outputs.append({
                            "captions_file": str(captions_path) if captions_path.is_file() else None,
                            "publish_package": str(output_path.with_suffix(".publish.json")) if output_path.with_suffix(".publish.json").is_file() else None,
                            "name": output_path.name,
                            "path": str(output_path),
                            "size_bytes": output_stat.st_size,
                            "modified_ns": output_stat.st_mtime_ns,
                            "clip_id": clip_id,
                            "video_url": f"/media/{urllib.parse.quote(clip_id, safe='')}",
                            "duration": clip_duration,
                            "score": record.get("editorial_potential_score"),
                            "source_video_start_seconds": record.get("source_video_start_seconds"),
                            "source_video_end_seconds": record.get("source_video_end_seconds"),
                            "source": record.get("source") or {
                                "platform": record.get("source_platform", "Local"),
                                "title": record.get("source_title", "")
                            },
                            "folder": manifest.parent.name,
                            "style_tags": record.get("style_tags") or [],
                            "transcript": record.get("transcript") or "",
                            "reason": record.get("reason") or "",
                            "score_breakdown": record.get("score_breakdown") or {},
                            "visual_category": record.get("visual_category") or "unverified",
                            "visual_confidence": record.get("visual_confidence") or 0,
                            "visual_reason": record.get("visual_reason") or "",
                            "facecam": record.get("facecam") or {},
                            "reaction_timeline": record.get("reaction_timeline") or [],
                            "music": record.get("music") or render_report.get("music") or {},
                            "technical_qa": technical_qa if isinstance(technical_qa, dict) else {},
                            "edit_recipe": record.get("edit_recipe") or render_report.get("edit_recipe") or {}
                        })
            outputs.sort(key=lambda x: Path(x.get("path") or "").stat().st_mtime if Path(x.get("path") or "").is_file() else 0, reverse=True)
            self.send_json(200, {"clips": outputs[:100], "output_dir": str(CLIPS_ROOT)})
            return
        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        try:
            data = self.body()
        except Exception as exc:
            self.send_json(400, {"error": str(exc)})
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/setup":
            import soe_setup
            if not self.cache_request_is_local():
                self.send_json(403, {"error": "Run setup from the SOE window."})
                return
            if data.get("dismiss") is True:
                soe_setup.dismiss()
                self.send_json(200, {"ok": True})
                return
            if data.get("confirm") is not True:
                self.send_json(400, {"error": "Setup downloads only after you press Set up everything."})
                return
            soe_setup.start(sys.modules[__name__])
            self.send_json(202, {"ok": True, "run": soe_setup.snapshot()})
            return
        if path == "/api/visual-ai/setup":
            state = visual_ai_setup_snapshot()
            if inspect_visual_ai().get("ready"):
                set_visual_ai_setup_state(
                    status="ready", progress=100,
                    message=f"{DEFAULT_VISUAL_AI_MODEL} is already installed and ready.",
                    model=DEFAULT_VISUAL_AI_MODEL, error=None,
                )
                self.send_json(200, {"ok": True, "setup": visual_ai_setup_snapshot()})
                return
            allow_download = data.get("confirm_download") is True
            if allow_download and state.get("status") not in {"model_missing", "downloading"}:
                self.send_json(409, {"error": "Check installed Visual AI models before requesting a download."})
                return
            started = queue_visual_ai_setup(allow_download=allow_download)
            if not started:
                self.send_json(202, {"ok": True, "setup": visual_ai_setup_snapshot()})
                return
            self.send_json(202, {"ok": True, "setup": visual_ai_setup_snapshot()})
            return
        if path == "/api/upload-post/settings":
            try:
                from soe_upload_post import (
                    delete_api_key, save_settings, set_api_key, validate_api_key
                )
                raw_key = data.get("api_key")
                if raw_key:
                    set_api_key(str(raw_key))
                if data.get("remove_api_key") is True:
                    delete_api_key()
                settings = save_settings({
                    "enabled": data.get("enabled", False),
                    "profile": data.get("profile", ""),
                    "platforms": data.get("platforms", ["youtube"]),
                })
                account = validate_api_key() if data.get("test_connection") is True else None
                self.send_json(200, {
                    "ok": True, **settings,
                    "account": account,
                    "message": "Upload-Post connection verified and settings saved." if account
                               else "Upload-Post settings saved securely on this device.",
                })
            except (ValueError, RuntimeError) as exc:
                self.send_json(400, {"error": str(exc)[:500]})
            except Exception as exc:
                self.send_json(502, {"error": f"Upload-Post setup failed: {str(exc)[:400]}"})
            return
        if path == "/api/upload-post/publish":
            clip_id = str(data.get("clip_id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", clip_id):
                self.send_json(400, {"error": "Select a valid finished SOE clip first."})
                return
            scheduled_date = str(data.get("scheduled_date") or "").strip()
            if scheduled_date:
                try:
                    parsed_date = datetime.fromisoformat(scheduled_date.replace("Z", "+00:00"))
                    if parsed_date.tzinfo is None:
                        parsed_date = parsed_date.replace(tzinfo=timezone.utc)
                    if parsed_date <= datetime.now(timezone.utc):
                        raise ValueError("Choose a future scheduled date and time.")
                    scheduled_date = parsed_date.astimezone(timezone.utc).isoformat()
                except ValueError as exc:
                    self.send_json(400, {"error": str(exc) or "Choose a valid future schedule time."})
                    return
            match = None
            if UPLOAD_QUEUE_DIR.exists():
                for job in UPLOAD_QUEUE_DIR.glob("*.json"):
                    try:
                        item = json.loads(job.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if isinstance(item, dict) and str(item.get("clip_id") or "") == clip_id:
                        match = (job, item)
                        break
            if match is None:
                self.send_json(404, {"error": "This clip has no publishing queue record. Refresh the queue or reprocess the clip."})
                return
            job, item = match
            if item.get("rights_review_required") and item.get("rights_confirmed") is not True:
                self.send_json(403, {"error": "Confirm source rights in the Publishing review queue before sending this clip."})
                return
            if item.get("editorial_review_required") and item.get("approved_for_publish") is not True:
                self.send_json(403, {"error": "Approve the final edit in the Publishing review queue before sending this clip."})
                return
            try:
                from soe_upload_post import load_settings, start_queue_item, get_api_key
                settings = load_settings()
                if not settings["enabled"] or not settings["profile"]:
                    raise RuntimeError("Enable Upload-Post and set its profile name in SOE Publishing first.")
                if not get_api_key():
                    raise RuntimeError("Add your Upload-Post API key in SOE Publishing first.")
                state = item.get("upload_post") if isinstance(item.get("upload_post"), dict) else {}
                if state.get("status") == "uncertain":
                    raise RuntimeError("This request has an uncertain outcome. Check its Upload-Post status before retrying.")
                started = start_queue_item(job, scheduled_date=scheduled_date)
                if not started:
                    raise RuntimeError("This clip is already being submitted or has already been submitted through Upload-Post.")
                self.send_json(202, {
                    "ok": True, "clip_id": clip_id,
                    "message": "Upload-Post accepted the local job. SOE is submitting it in the background with duplicate protection.",
                })
            except Exception as exc:
                self.send_json(400, {"error": str(exc)[:500]})
            return
        if path == "/api/upload-post/retry":
            clip_id = str(data.get("clip_id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", clip_id):
                self.send_json(400, {"error": "Select a valid finished SOE clip first."})
                return
            match = None
            if UPLOAD_QUEUE_DIR.exists():
                for job in UPLOAD_QUEUE_DIR.glob("*.json"):
                    try:
                        item = json.loads(job.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if isinstance(item, dict) and str(item.get("clip_id") or "") == clip_id:
                        match = (job, item)
                        break
            if match is None:
                self.send_json(404, {"error": "No publishing queue item exists for this clip."})
                return
            job, item = match
            state = item.get("upload_post") if isinstance(item.get("upload_post"), dict) else {}
            if state.get("status") not in {"uncertain", "not_found"}:
                self.send_json(409, {"error": "Only an uncertain Upload-Post submission can be retried with its original request key."})
                return
            try:
                from soe_upload_post import load_settings, get_api_key, start_queue_item
                settings = load_settings()
                if not settings["enabled"] or not get_api_key():
                    raise RuntimeError("Enable Upload-Post and reconnect your API key before retrying.")
                started = start_queue_item(job, scheduled_date=str(state.get("scheduled_date") or ""), retry=True)
                if not started:
                    raise RuntimeError("The same Upload-Post request is already running.")
                self.send_json(202, {"ok": True, "message": "Retrying the same request with the original Idempotency-Key."})
            except Exception as exc:
                self.send_json(400, {"error": str(exc)[:500]})
            return
        if path == "/api/settings/notifications":
            if (not self.cache_request_is_local() or self.headers.get("Origin") != f"http://127.0.0.1:{PORT}"
                    or self.headers.get("X-SOE-Notification-Intent") != "save"
                    or self.headers.get_content_type() != "application/json"):
                self.send_json(403, {"error": "Save notification settings only in the local SOE app."})
                return
            value = data.get("edit_ready_chime")
            if set(data) != {"edit_ready_chime"} or type(value) is not bool:
                self.send_json(400, {"error": "Choose whether the edit-ready chime is on or off."})
                return
            try:
                soe_edit_chime.save_enabled(NOTIFICATION_SETTINGS, value)
            except OSError:
                self.send_json(500, {"error": "Could not save notification settings."})
                return
            self.send_json(200, {"edit_ready_chime": value})
            return
        if path == "/api/storage/download-cache/automatic":
            if not self.cache_request_is_local(confirm=True):
                self.send_json(403, {"error": "Change automatic cleanup only in the local SOE app."})
                return
            enabled = data.get("enabled")
            if (set(data) != {"confirm", "enabled"} or type(enabled) is not bool
                    or data.get("confirm") is not enabled):
                self.send_json(400, {"error": "Explicitly confirm enabling automatic cleanup."})
                return
            from soe_download_cache import save_automatic
            try:
                with SCAN_CONTROL_LOCK:
                    save_automatic(CACHE_CLEANUP_SETTINGS, enabled)
            except OSError:
                self.send_json(500, {"error": "Could not save automatic cleanup settings."})
                return
            self.send_json(200, {"ok": True, "auto_cleanup_enabled": enabled})
            return
        if path == "/api/storage/download-cache":
            if not self.cache_request_is_local(confirm=True):
                self.send_json(403, {"error": "Confirm cleanup in the local SOE app."})
                return
            token = data.get("plan_token")
            if (set(data) != {"confirm", "plan_token"} or data.get("confirm") is not True
                    or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token)):
                self.send_json(400, {"error": "Review and confirm a cleanup plan first."})
                return
            from soe_download_cache import clean
            with SCAN_CONTROL_LOCK, LIVE_SESSION_LOCK:
                if cache_cleanup_busy():
                    status, result = 409, {"error": "Wait for SOE to finish scans, live work, and updates before cleanup."}
                else:
                    try:
                        result = clean(YT_DOWNLOAD_ROOT, load_youtube_archive(), token)
                        status = 200 if result["ok"] else 409
                    except (OSError, ValueError):
                        status, result = 409, {"error": "The cleanup plan changed or is unavailable. Review storage again."}
            self.send_json(status, result)
            return
        if path == "/api/updates/install":
            if (self.headers.get("Host") != f"127.0.0.1:{PORT}" or
                    self.headers.get("Origin") != f"http://127.0.0.1:{PORT}" or
                    self.headers.get("X-SOE-Update-Intent") != "confirmed" or
                    self.headers.get_content_type() != "application/json"):
                self.send_json(403, {"error": "Confirm the update in the local SOE app."})
                return
            if (set(data) != {"token", "confirm"} or data.get("confirm") is not True or
                    not isinstance(data.get("token"), str) or len(data["token"]) > 100):
                self.send_json(400, {"error": "Confirm the checked release first."})
                return
            status, result = begin_confirmed_update(data["token"])
            self.send_json(status, result)
            return
        if path == "/api/live/start":
            if data.get("confirm_rights") is not True:
                self.send_json(400, {"error": "Confirm that you own or have permission to record and edit this live stream."})
                return
            try:
                channel, channel_url = normalize_twitch_channel(str(data.get("channel_url") or ""))
                buffer_minutes = int(data.get("buffer_minutes", 5))
                if buffer_minutes not in {3, 5, 10}:
                    raise ValueError("Choose a 3, 5, or 10 minute rolling buffer.")
                with LIVE_SESSION_LOCK:
                    if APP_SHUTTING_DOWN.is_set() or UPDATE_IN_PROGRESS.is_set():
                        self.send_json(503, {"error": "SOE is closing or installing an update."})
                        return
                    if LIVE_SESSION is not None and LIVE_SESSION.is_active():
                        self.send_json(409, {"error": "A live stream is already being monitored."})
                        return
                    live_session = LiveTwitchSession(
                        channel,
                        channel_url,
                        process_live_capture_clip,
                        buffer_seconds=buffer_minutes * 60,
                        max_clips_per_hour=6,
                    )
                    LIVE_SESSION = live_session
                    live_session.start()
                self.send_json(202, {
                    "ok": True,
                    "channel": channel,
                    "message": f"Live monitor started for {channel}. SOE is connecting to the public Twitch stream.",
                })
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not start live monitor: {str(exc)[:350]}"})
            return
        if path == "/api/live/stop":
            with LIVE_SESSION_LOCK:
                live_session = LIVE_SESSION
            if live_session is None or not live_session.is_active():
                self.send_json(200, {"ok": True, "message": "No live stream is being monitored."})
                return
            live_session.stop()
            self.send_json(202, {"ok": True, "message": "Stopping live capture. Any clips already processing will finish."})
            return
        if path == "/api/automation":
            try:
                settings = normalize_automation_settings({
                    "enabled": data.get("enabled"),
                    "interval_hours": data.get("interval_hours"),
                })
                save_automation_settings(AUTOMATION_SETTINGS_FILE, settings)
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
                return
            AUTO_SCAN_WAKE.set()
            set_state(
                auto_scan_enabled=settings["enabled"],
                auto_scan_interval_hours=settings["interval_hours"],
                next_auto_scan_at=None,
                message=(
                    f"Automatic scouting enabled. SOE will scan every {settings['interval_hours']} hour(s)."
                    if settings["enabled"] else
                    "Automatic scouting paused. You can still start a scan manually."
                ),
            )
            self.send_json(200, {"ok": True, **settings})
            return
        if path.startswith("/api/in-this-town/"):
            if not self.cache_request_is_local():
                self.send_json(403, {"error": "Use In This Town from the SOE window."})
                return
            from soe_in_this_town import project as in_this_town
            self.send_json(*in_this_town.handle_post(path, data))
            return
        if path == "/api/autopilot":
            try:
                settings = save_autopilot_settings(AUTOPILOT_SETTINGS_FILE, data)
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
                return
            set_state(message=(
                "Autopilot is on. Cleared clips post automatically; others wait for your review."
                if settings["enabled"] else
                "Autopilot is off. Every clip waits for your review before posting."
            ))
            self.send_json(200, {"ok": True, **settings})
            return
        if path == "/api/diagnostics/youtube":
            try:
                results, diagnostics = search_youtube_with_diagnostics(
                    "GTA 6 gameplay highlights", sort_by="relevance"
                )
                self.send_json(200, {
                    "ok": True,
                    "query": "GTA 6 gameplay highlights",
                    "candidate_count": len(results),
                    "titles": [str(item.get("title") or "") for item in results[:5]],
                    "diagnostics": diagnostics,
                    "yt_dlp": yt_dlp_command()[0],
                    "deno": str(deno_runtime_path() or ""),
                })
            except Exception as exc:
                self.send_json(502, {
                    "ok": False,
                    "error": f"YouTube discovery test failed: {str(exc)[:650]}",
                    "deno": str(deno_runtime_path() or ""),
                })
            return
        if path == "/api/search":
            query = str(data.get("query") or "").strip()
            if not 2 <= len(query) <= 100:
                self.send_json(400, {"error": "Enter a search topic between 2 and 100 characters."})
                return
            sort_by = str(data.get("sort_by") or "date").lower()
            if sort_by not in {"date", "relevance"}:
                self.send_json(400, {"error": "Choose newest or relevance sorting."})
                return
            search_query = query if GTA_VI_TITLE_RE.search(query) else f"GTA 6 {query}"
            try:
                results = search_youtube(search_query, sort_by=sort_by)
                for item in results:
                    item["matched_queries"] = [search_query]
                    item["query_coverage"] = 1
                update_youtube_reference_feed(results)
                self.send_json(200, {"ok": True, "query": search_query, "sort_by": sort_by, "count": len(results), "results": results, "message": f"Found {len(results)} candidates. Search did not download or edit any video; click Scan when ready."})
            except Exception as exc:
                self.send_json(502, {"error": f"YouTube search failed: {str(exc)[:360]}"})
            return
        if path == "/api/outputs/delete":
            clip_id = str(data.get("clip_id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", clip_id):
                self.send_json(400, {"error": "Select a valid finished clip first."})
                return
            try:
                deleted = delete_output_clip(clip_id)
                if not deleted:
                    self.send_json(404, {"error": "That finished SOE clip was not found."})
                    return
                self.send_json(200, {"ok": True, **deleted, "message": "Finished export deleted. The original source video was not changed."})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not delete this export: {str(exc)[:260]}"})
            return
        if path == "/api/publishing/metadata":
            clip_id = str(data.get("clip_id") or "").strip()
            clip = find_output_clip(clip_id)
            if not clip:
                self.send_json(404, {"error": "Finished clip not found."})
                return
            try:
                from soe_growth import build_publish_package
                source = clip.get("source") if isinstance(clip.get("source"), dict) else {}
                package = build_publish_package(source_title=clip.get("source_title") or source.get("title") or "", transcript=clip.get("transcript") or "", style_tags=clip.get("style_tags") or [], source_url=clip.get("source_url") or source.get("url") or "", creator=clip.get("creator") or source.get("creator") or "", topic="GTA 6", clip_duration=clip.get("clip_duration"))
                sidecar = Path(str(clip["file_path"])).with_suffix(".publish.json")
                sidecar.write_text(json.dumps(package, indent=2, ensure_ascii=False), encoding="utf-8")
                self.send_json(200, {"ok": True, **package})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not generate publishing metadata: {str(exc)[:300]}"})
            return
        if path == "/api/publishing/approve":
            clip_id = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("clip_id") or ""))[:64]
            if not clip_id or data.get("rights_confirmed") is not True or data.get("approved_for_publish") is not True:
                self.send_json(400, {"error": "Confirm both source rights and final editorial approval before queuing publication."})
                return
            match = None
            if UPLOAD_QUEUE_DIR.exists():
                for job in UPLOAD_QUEUE_DIR.glob("*.json"):
                    try:
                        item = json.loads(job.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if isinstance(item, dict) and str(item.get("clip_id") or "") == clip_id:
                        match = (job, item)
                        break
            if not match:
                self.send_json(404, {"error": "No pending publishing job was found for that clip."})
                return
            job, item = match
            item["rights_confirmed"] = True
            item["approved_for_publish"] = True
            item["rights_confirmed_at"] = datetime.now(timezone.utc).isoformat()
            job.write_text(json.dumps(item, indent=2, ensure_ascii=False), encoding="utf-8")
            set_state(youtube_upload_status=f"Publishing approved for {str(item.get('title') or clip_id)[:80]}. This clip is ready in the review queue.")
            self.send_json(200, {"ok": True, "clip_id": clip_id, "message": "Rights and final editorial approval recorded. Automatic YouTube upload only runs if enabled in Publishing settings."})
            return
        if path == "/api/learning/feedback":
            from soe_learning import record_feedback
            choice = str(data.get("choice", "")).lower()
            tags = data.get("tags", [])
            if not isinstance(tags, list):
                self.send_json(400, {"error": "Clip tags must be a list."})
                return
            try:
                result = record_feedback(
                    tags, choice, str(data.get("reason", "")),
                    clip_id=data.get("clip_id")
                )
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
                return
            self.send_json(200, result)
            return
        if path == "/api/learning/link-youtube":
            clip_id = str(data.get("clip_id") or "").strip()
            raw_video = str(data.get("video_id") or "").strip()
            parsed_url = urllib.parse.urlparse(raw_video)
            video_id = raw_video
            if parsed_url.scheme or parsed_url.netloc:
                host = (parsed_url.hostname or "").lower()
                if host in {"youtu.be", "www.youtu.be"}:
                    video_id = parsed_url.path.strip("/").split("/")[0]
                elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
                    query_id = urllib.parse.parse_qs(parsed_url.query).get("v", [""])[0]
                    path_parts = [part for part in parsed_url.path.split("/") if part]
                    video_id = query_id or (path_parts[1] if len(path_parts) > 1 and path_parts[0] in {"shorts", "embed"} else "")
                else:
                    video_id = ""
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                self.send_json(400, {"error": "Enter a valid YouTube video URL or 11-character video ID."})
                return
            clip = find_output_clip(clip_id)
            if not clip:
                self.send_json(404, {"error": "That SOE clip could not be found in the local clips folder."})
                return
            try:
                from soe_youtube_uploader import youtube_service
                service = youtube_service()
                video_response = service.videos().list(part="snippet,status", id=video_id).execute()
                videos = video_response.get("items") or []
                if not videos:
                    self.send_json(404, {"error": "YouTube did not return that video for the connected account."})
                    return
                channels_response = service.channels().list(part="id", mine=True).execute()
                channels = channels_response.get("items") or []
                channel_ids = {str(item.get("id") or "") for item in channels}
                snippet = videos[0].get("snippet") or {}
                if not snippet.get("channelId") or snippet.get("channelId") not in channel_ids:
                    self.send_json(403, {"error": "That video does not belong to the currently connected YouTube channel."})
                    return
                from soe_youtube_analytics import record_uploaded_video
                linked = record_uploaded_video(
                    clip["clip_id"],
                    video_id,
                    style_tags=clip["style_tags"],
                    clip_duration=clip["clip_duration"],
                    editorial_score=clip["editorial_score"],
                    uploaded_at=snippet.get("publishedAt"),
                )
                self.send_json(200, {
                    **linked,
                    "message": "Verified and linked your channel video to this SOE clip."
                })
            except Exception as exc:
                self.send_json(400, {"error": str(exc)[:360]})
            return
        if path == "/api/learning/snapshot":
            try:
                from soe_learning import create_learning_snapshot
                label = str(data.get("label") or "Manual dashboard snapshot")[:100]
                result = create_learning_snapshot(label=label)
                self.send_json(201, {"ok": True, **result, "message": "Learning snapshot saved locally."})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not save learning snapshot: {str(exc)[:260]}"})
            return
        if path == "/api/learning/rollback":
            if data.get("confirm") is not True:
                self.send_json(400, {"error": "Confirm the learning-profile restore before continuing."})
                return
            try:
                from soe_learning import restore_learning_snapshot
                snapshot_id = str(data.get("snapshot_id") or "")
                result = restore_learning_snapshot(snapshot_id)
                self.send_json(200, {
                    "ok": True,
                    **result,
                    "message": "Learning profile restored. A recovery snapshot of the previous profile was saved first.",
                })
            except (ValueError, FileNotFoundError) as exc:
                self.send_json(400, {"error": str(exc)[:260]})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not restore learning snapshot: {str(exc)[:260]}"})
            return
        if path == "/api/learning/analytics/sync":
            try:
                from soe_youtube_analytics import analytics_summary, sync_analytics
                before = analytics_summary()
                if not before.get("linked_videos"):
                    self.send_json(200, {
                        **before,
                        "message": "No linked YouTube videos yet. Use Link YouTube video on a finished SOE clip after publishing it."
                    })
                    return
                from soe_youtube_uploader import youtube_analytics_service
                service = youtube_analytics_service()
                result = sync_analytics(service)
                self.send_json(200, result)
            except Exception as exc:
                self.send_json(400, {"error": str(exc)[:360]})
            return
        if path == "/api/youtube/oauth-client":
            raw_client = data.get("client_json")
            if not isinstance(raw_client, str):
                self.send_json(400, {"error": "Choose your downloaded Google OAuth Desktop JSON file first."})
                return
            try:
                from soe_youtube_uploader import save_oauth_client_json
                save_oauth_client_json(raw_client, YOUTUBE_CLIENT_FILE)
            except Exception as exc:
                self.send_json(400, {"error": str(exc)[:300]})
                return
            message = "Google OAuth Desktop JSON saved locally. This is a one-time import; click Connect saved Google account when you are ready to sign in."
            # The page shows a local success toast; do not persist another toast in server state.
            set_state(youtube_upload_status=message, notification=None)
            self.send_json(200, {"ok": True, "configured": True, "message": message})
            return
        if path == "/api/youtube/connect":
            if not YOUTUBE_CLIENT_FILE.is_file() and not YOUTUBE_TOKEN_FILE.is_file():
                self.send_json(400, {"error": "Import your Google OAuth Desktop app JSON in SOE first."})
                return
            YOUTUBE_CONNECT_REQUEST.set()
            message = "Google sign-in request sent to the publishing worker. SOE will show the result here."
            # Account progress belongs in the status panel, not the persistent toast slot.
            set_state(youtube_upload_status=message, notification=None)
            self.send_json(202, {"ok": True, "message": message})
            return
        if path == "/api/youtube/settings":
            from soe_youtube_uploader import (
                AUTO_UPLOAD_CONSENT_KEY, AUTO_UPLOAD_CONSENT_VERSION, auto_upload_opted_in,
            )
            path = REVIEW_DIR / "youtube_settings.json"
            stored = load_json(path, {})
            if not isinstance(stored, dict):
                stored = {}
            privacy = data.get("privacy", stored.get("privacy") or "private")
            if privacy not in ("private", "unlisted", "public"):
                self.send_json(400, {"error": "Privacy must be private, unlisted, or public."})
                return
            if "auto_upload" in data:
                enabled = data["auto_upload"]
                if type(enabled) is not bool:
                    self.send_json(400, {"error": "Automatic uploads must be explicitly enabled or disabled."})
                    return
                if enabled and not auto_upload_opted_in(stored) and data.get("confirm_auto_upload") is not True:
                    self.send_json(409, {"error": "Confirm that SOE may automatically send approved clips before enabling uploads."})
                    return
                stored["auto_upload"] = enabled
                if enabled:
                    stored[AUTO_UPLOAD_CONSENT_KEY] = AUTO_UPLOAD_CONSENT_VERSION
                else:
                    stored.pop(AUTO_UPLOAD_CONSENT_KEY, None)
            stored["privacy"] = privacy
            save_json(path, stored)
            effective = auto_upload_opted_in(stored)
            set_state(youtube_upload_status=(
                f"Automatic uploads are {'on for approved clips' if effective else 'off'}; new uploads will be {privacy}."
            ))
            self.send_json(200, {
                "ok": True,
                "auto_upload": effective,
                "auto_upload_reconfirmation_required": stored.get("auto_upload") is True and not effective,
                "privacy": privacy,
            })
            return
        if path == "/api/music/recommendations":
            from soe_music_trends import get_chart, recommend_songs
            tags = data.get("style_tags") if isinstance(data.get("style_tags"), list) else []
            transcript = str(data.get("transcript") or "")[:4000]
            chart = get_chart(
                country=str(data.get("country") or "US").upper(),
                period=str(data.get("period") or "daily").lower(),
                force=bool(data.get("refresh", False))
            )
            picks = recommend_songs(chart.get("songs", []), tags, transcript, limit=5)
            self.send_json(200, {
                "recommendations": picks,
                "chart_url": chart.get("chart_url"),
                "updated_at": chart.get("updated_at"),
                "warning": chart.get("warning"),
                "stale": bool(chart.get("stale")),
            })
            return
        if path == "/api/music/settings":
            try:
                volume = float(data.get("volume", 0.14))
            except (TypeError, ValueError):
                self.send_json(400, {"error": "Music volume must be a number from 0 to 0.5."})
                return
            if not 0.0 <= volume <= 0.5:
                self.send_json(400, {"error": "Music volume must be between 0 and 0.5."})
                return
            mode = str(data.get("mode") or "original")
            if mode not in {"shorts_library", "local", "original"}:
                self.send_json(400, {"error": "Choose Shorts audio library, local music, or original instrumental."})
                return
            preferences = load_json(REVIEW_DIR / "preferences.json", {})
            preferences["music_volume"] = round(volume, 3)
            preferences["music_mode"] = mode
            save_json(REVIEW_DIR / "preferences.json", preferences)
            self.send_json(200, {"ok": True, "volume": round(volume, 3), "mode": mode})
            return
        if path == "/api/open-clips-folder":
            try:
                CLIPS_ROOT.mkdir(parents=True, exist_ok=True)
                if os.name == "nt":
                    os.startfile(str(CLIPS_ROOT))
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(CLIPS_ROOT)])
                else:
                    subprocess.Popen(["xdg-open", str(CLIPS_ROOT)])
                self.send_json(200, {"ok": True, "path": str(CLIPS_ROOT)})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not open the clips folder: {exc}"})
            return
        if path == "/api/open-music-folder":
            try:
                music_root = ROOT / "music"
                music_root.mkdir(parents=True, exist_ok=True)
                if os.name == "nt":
                    os.startfile(str(music_root))
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(music_root)])
                else:
                    subprocess.Popen(["xdg-open", str(music_root)])
                self.send_json(200, {"ok": True, "path": str(music_root)})
            except Exception as exc:
                self.send_json(500, {"error": f"Could not open the music folder: {exc}"})
            return
        if path == "/api/youtube/edit-exact":
            if not self.cache_request_is_local() or self.headers.get_content_type() != "application/json":
                self.send_json(403, {"error": "Start an exact-video edit from the local SOE app."})
                return
            try:
                video_id, canonical_url = parse_direct_youtube_link(data.get("url"))
                limit = data.get("limit", 3)
                if type(limit) is not int or not 1 <= limit <= 5:
                    raise ValueError("Choose a maximum of 1 to 5 clips.")
                start, end = data.get("start_seconds"), data.get("end_seconds")
                requested_range = None
                if start is not None or end is not None:
                    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= 604_800
                            or not 5 <= end - start <= DIRECT_SECTION_MAX_SECONDS):
                        raise ValueError("Enter both timestamps for a range of 5 seconds to 10 minutes.")
                    requested_range = (start, end)
            except (AttributeError, ValueError) as exc:
                self.send_json(400, {"error": str(exc)})
                return
            if not reserve_scan():
                self.send_json(409, {"error": "An edit or scan is already active. Stop it or wait for it to finish."})
                return
            try:
                set_state(direct_source={"video_id": video_id, "limit": limit},
                          message="Preparing to edit the exact YouTube link…")
                worker = threading.Thread(
                    target=edit_exact_youtube_source,
                    args=({"external_id": video_id, "url": canonical_url}, limit, requested_range),
                    daemon=True, name="SOE-exact-youtube",
                )
                worker.start()
            except Exception:
                finish_scan(status="error", message="SOE could not start the exact-video editor.")
                self.send_json(500, {"error": "SOE could not start the exact-video editor."})
                return
            self.send_json(202, {"ok": True, "video_id": video_id, "limit": limit})
            return
        if path == "/api/scan":
            if not reserve_scan():
                self.send_json(409, {"ok": False, "message": "A scan is already running."})
                return
            try:
                worker = threading.Thread(
                    target=scan_and_process,
                    kwargs={"mutex_acquired": True, "manual": True},
                    daemon=True,
                    name="SOE-scan",
                )
                worker.start()
            except Exception:
                finish_scan(status="error", message="SOE could not start the scan worker.")
                raise
            self.send_json(202, {"ok": True, "message": "SOE scan started."})
            return
        if path == "/api/cancel":
            with SCAN_CONTROL_LOCK:
                if not SCAN_MUTEX.locked():
                    CANCEL_FILE.unlink(missing_ok=True)
                    self.send_json(200, {"ok": True, "cancelled": False, "message": "No scan is running. You can start a new scan."})
                    return
                CANCEL_FILE.parent.mkdir(parents=True, exist_ok=True)
                CANCEL_FILE.write_text("cancel", encoding="utf-8")
                soe_review_miss.clear()
                with LOCK:
                    STATE["status"] = "cancelling"
                    STATE["message"] = "Stopping the active search, download, transcription or render…"
                    STATE["cancel_requested"] = True
                    # Dismiss any stale dashboard toast (including old Google OAuth notices).
                    STATE["notification"] = None
                    STATE["updated_at"] = datetime.now(timezone.utc).isoformat()
                    snapshot = dict(STATE)
                save_json(STATUS_FILE, snapshot)
                # Signal the worker and terminate the exact currently-running media
                # process now. The background worker still handles cleanup and state.
                stopped_processes = request_stop_active_process()
            self.send_json(202, {
                "ok": True,
                "cancel_requested": True,
                "processes_stopped": stopped_processes,
                "message": (
                    f"Cancel requested. Terminating {stopped_processes} active media process(es); "
                    "completed downloads and clips are preserved."
                ),
            })
            return
        self.send_error(404, "Not found")


def cache_cleanup_busy() -> bool:
    """Check active work while holding LIVE_SESSION_LOCK."""
    return (
        SCAN_MUTEX.locked() or APP_SHUTTING_DOWN.is_set() or UPDATE_IN_PROGRESS.is_set()
        or (LIVE_SESSION is not None and (LIVE_SESSION.is_active() or LIVE_SESSION.is_finishing_clips()))
    )


def automatic_cache_maintenance() -> dict[str, Any] | None:
    """Return None when busy/disabled and don't touch the cache while off."""
    from soe_download_cache import AUTO_BATCH, automatic_enabled, clean, inventory
    with SCAN_CONTROL_LOCK, LIVE_SESSION_LOCK:
        if cache_cleanup_busy() or not automatic_enabled(CACHE_CLEANUP_SETTINGS):
            return None
        archive = load_youtube_archive()
        plan = inventory(YT_DOWNLOAD_ROOT, archive, limit=AUTO_BATCH)
        token = plan["plan_token"]
        if not token:
            return {"ok": not plan["blocked"], "removed_files": 0, "removed_bytes": 0}
        try:
            return clean(YT_DOWNLOAD_ROOT, archive, token, limit=AUTO_BATCH)
        except (OSError, ValueError):
            return {"ok": False, "removed_files": 0, "removed_bytes": 0}


def automatic_cache_scheduler() -> None:
    # Never delete at startup. Opted-in devices try once per day, deferring
    # idle work on busy devices without delaying a scan or live monitor.
    next_run = time.monotonic()
    while not APP_SHUTTING_DOWN.wait(timeout=15 * 60):
        now = time.monotonic()
        if now < next_run:
            continue
        result = automatic_cache_maintenance()
        if result is not None:
            next_run = now + 24 * 60 * 60
            if result["removed_files"] or not result["ok"]:
                print(f"SOE automatic download cleanup: removed {result['removed_files']} "
                      f"completed file(s), {result['removed_bytes']} byte(s); "
                      f"{'complete' if result['ok'] else 'stopped safely'}.")


def shutdown_local_activity(scan_timeout: float = 2.0) -> None:
    """Stop owned work when the desktop window closes; never wait on an edit indefinitely."""
    APP_SHUTTING_DOWN.set()
    AUTO_SCAN_WAKE.set()
    stopped = request_stop_active_process()
    with PROCESS_LOCK:
        live_processes = list(LIVE_EDIT_PROCESSES.values())
    stopped += request_stop_owned_processes(live_processes)
    if stopped:
        print(f"SOE closing: stopped {stopped} registered media process(es).")
    with LIVE_SESSION_LOCK:
        live_session = LIVE_SESSION
    if live_session is not None:
        try:
            live_session.stop()
        except Exception as exc:
            print(f"SOE closing: Live Monitor could not stop cleanly: {exc}")
    # A scan may be inside a native model call with no child process. Don't
    # keep the app/installer locked indefinitely; the scan thread is a daemon.
    if SCAN_MUTEX.locked() and not SCAN_FINISHED.wait(timeout=scan_timeout):
        print("SOE closing: scan did not acknowledge shutdown in time.")


def main() -> None:
    APP_SHUTTING_DOWN.clear()
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    CLIPS_ROOT.mkdir(parents=True, exist_ok=True)
    CANCEL_FILE.unlink(missing_ok=True)
    # Remove cached GTA V-only discoveries before the dashboard's first render.
    update_youtube_reference_feed([])
    automation = load_automation_settings(AUTOMATION_SETTINGS_FILE)
    set_state(
        auto_scan_enabled=automation["enabled"],
        auto_scan_interval_hours=automation["interval_hours"],
        next_auto_scan_at=None,
        # Clear any OAuth toast left behind by an older installed build.
        notification=None,
    )
    print("\nSOE — STREAM OPTIMIZATION ENGINE · YaKo")
    core = engine_status()
    print(f"SOE Core: {core['backend']}" + (f" · v{core['version']}" if core.get("version") else ""))
    print(f"Finished edits: {CLIPS_ROOT}")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True, name="SOE-local-api")
    server_thread.start()
    try:
        # Release CI launches the packaged executable without opening a native
        # window, then verifies the actual local dashboard and API before publishing.
        if os.environ.get("SOE_HEADLESS_SMOKE_TEST") == "1":
            base_url = f"http://127.0.0.1:{PORT}"
            with urllib.request.urlopen(base_url + "/", timeout=15) as response:
                dashboard = response.read().decode("utf-8", errors="replace")
                if response.status != 200 or "SOE" not in dashboard:
                    raise RuntimeError("Packaged dashboard did not return valid SOE HTML.")
            with urllib.request.urlopen(base_url + "/api/health", timeout=60) as response:
                health = json.loads(response.read().decode("utf-8"))
            if not health.get("packaged"):
                raise RuntimeError("The packaged-app smoke test did not run from a frozen executable.")
            from soe_native_facecam_smoke import verify_native_facecam_runtime
            print(verify_native_facecam_runtime(require_frozen=True))
            from soe_transcription_worker import verify_transcription_worker
            verify_transcription_worker()
            required_tools = ("yt_dlp", "deno", "ffmpeg", "ffprobe")
            tools = health.get("tools") or {}
            failed_tools = [
                name for name in required_tools
                if not (tools.get(name) or {}).get("ready")
            ]
            if failed_tools:
                details = "; ".join(
                    f"{name}: {(tools.get(name) or {}).get('error') or 'unavailable'}"
                    for name in failed_tools
                )
                raise RuntimeError("Bundled runtime check failed: " + details)
            with urllib.request.urlopen(base_url + "/api/status", timeout=15) as response:
                status = json.loads(response.read().decode("utf-8"))
            state = status.get("state") or {}
            if state.get("status") != "idle":
                raise RuntimeError(f"SOE unexpectedly started work on launch (status={state.get('status')!r}).")
            if state.get("auto_scan_enabled") is not False:
                raise RuntimeError("SOE must leave scheduled scanning disabled on first launch.")
            with urllib.request.urlopen(base_url + "/api/live/tracker", timeout=15) as response:
                tracker = json.loads(response.read().decode("utf-8"))
            auto_found = tracker.get("auto_found") or {}
            if (not isinstance(tracker.get("streams"), list)
                    or auto_found.get("source") != "recent_public_clip_history"
                    or auto_found.get("status") not in {"empty", "ready"}
                    or not isinstance(auto_found.get("creators"), list)):
                raise RuntimeError("The packaged Live Tracker did not return verified streams and separate creator hints.")
            print("SOE packaged startup smoke test passed: dashboard/API healthy, Live Tracker available, bundled tools runnable, and no scan started.")
            return

        threading.Thread(target=scheduler, daemon=True).start()
        threading.Thread(target=automatic_cache_scheduler, daemon=True, name="SOE-cache-cleanup").start()
        threading.Thread(target=youtube_upload_worker_main, daemon=True, name="SOE-YouTube-upload").start()
        threading.Thread(target=youtube_analytics_worker_main, daemon=True, name="SOE-YouTube-analytics").start()
        # Render the dashboard inside a native desktop window instead of a browser tab.
        import webview
        webview.create_window(
            "SOE · YaKo",
            f"http://127.0.0.1:{PORT}",
            width=1480,
            height=940,
            min_size=(1080, 720),
            background_color="#0b1018",
        )
        gui_backend = "cocoa" if sys.platform == "darwin" else ("edgechromium" if os.name == "nt" else None)
        webview.start(gui=gui_backend, debug=False)
    except Exception as exc:
        print(f"SOE desktop window could not start: {exc}")
        raise
    finally:
        try:
            shutdown_local_activity()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()