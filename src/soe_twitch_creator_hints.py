"""Rank recent local clip evidence without making a Twitch request or asserting live status."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading
import urllib.parse
from typing import Any

CACHE_MAX_BYTES = 4 * 1024 * 1024
RESULT_LIMIT = 8
CLIP_MAX_AGE = timedelta(days=7)
_CLIP_PATH = re.compile(r"/([a-zA-Z0-9_]{1,25})/clip/([a-zA-Z0-9_-]{1,120})/?")
_MISSING = object()


def rank_clip_creators(rows: Any, *, now: datetime) -> dict[str, Any]:
    by_channel: dict[str, dict[str, Any]] = {}
    seen: set[tuple[str, str]] = set()
    for row in rows if isinstance(rows, list) else []:
        if (not isinstance(row, dict) or row.get("platform") != "Twitch"
                or row.get("kind") != "twitch_auto_discovered"
                or row.get("query") != "Automatic Twitch discovery · Grand Theft Auto VI"):
            continue
        url, created = row.get("url"), row.get("published_at")
        if not isinstance(url, str) or not isinstance(created, str) or len(url) > 512:
            continue
        try:
            parsed = urllib.parse.urlsplit(url)
            if (parsed.scheme != "https" or parsed.netloc not in {"www.twitch.tv", "twitch.tv"}
                    or parsed.query or parsed.fragment):
                continue
            match = _CLIP_PATH.fullmatch(parsed.path)
            stamp = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if not match or stamp.tzinfo is None or not now - CLIP_MAX_AGE <= stamp <= now:
                continue
            stamp = stamp.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            continue
        login, slug = match[1].lower(), match[2]
        if (login, slug) in seen:
            continue
        seen.add((login, slug))
        published = stamp.isoformat()
        views = row.get("views")
        views = views if type(views) is int and 0 <= views < 2**53 else 0
        display = row.get("creator")
        display = re.sub(r"[\x00-\x1f\x7f]", "", display).strip()[:100] if isinstance(display, str) else ""
        channel = by_channel.setdefault(login, {
            "platform": "Twitch", "status": "live_unverified", "login": login,
            "display_name": display or login, "channel_url": f"https://www.twitch.tv/{login}",
            "recent_clip_count": 0, "latest_clip_at": published, "top_clip_views": 0, "example_clip_url": None,
        })
        channel["recent_clip_count"] += 1
        if published > channel["latest_clip_at"]:
            channel["latest_clip_at"] = published
            if display:
                channel["display_name"] = display
        if not channel["example_clip_url"] or views > channel["top_clip_views"]:
            channel["top_clip_views"] = views
            channel["example_clip_url"] = f"https://www.twitch.tv/{login}/clip/{slug}"

    creators = sorted(by_channel.values(), key=lambda row: (
        -row["top_clip_views"], -row["recent_clip_count"], -datetime.fromisoformat(row["latest_clip_at"]).timestamp(),
        row["login"],
    ))[:RESULT_LIMIT]
    return {
        "status": "ready" if creators else "empty",
        "as_of": now.isoformat() if creators else None,
        "scope": "gta", "source": "recent_public_clip_history", "max_age_days": CLIP_MAX_AGE.days,
        "creators": creators,
    }


class CreatorHints:
    """Keep the last bounded parsed reference file in memory, not a second data store."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._identity = _MISSING
        self._rows = []

    def snapshot(self, reference: Path, *, now: datetime | None = None) -> dict[str, Any]:
        with self._lock:
            try:
                info = reference.stat()
                identity = (reference, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                if identity != self._identity:
                    with reference.open("rb") as stream:
                        raw = stream.read(CACHE_MAX_BYTES + 1)
                    if len(raw) > CACHE_MAX_BYTES:
                        raise ValueError("Reference cache exceeds the tracker read limit.")
                    candidate = json.loads(raw)
                    self._rows = candidate if isinstance(candidate, list) else []
                    self._identity = identity
            except (OSError, ValueError, RecursionError):
                self._rows = []
                self._identity = _MISSING
            # Recheck ages every poll so rows expire even when the file is unchanged.
            return rank_clip_creators(self._rows, now=now if now is not None else datetime.now(timezone.utc))


_CREATOR_HINTS = CreatorHints()


def snapshot_creator_hints(reference: Path) -> dict[str, Any]:
    return _CREATOR_HINTS.snapshot(reference)
