from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from soe_paths import ROOT
REVIEW_DIR = ROOT / "review_data"
QUEUE_DIR = ROOT / "upload_queue"
TOKEN_FILE = REVIEW_DIR / "youtube_token.json"
SETTINGS_FILE = REVIEW_DIR / "youtube_settings.json"
CLIENT_FILE = ROOT / "youtube_client_secret.json"
# Upload permission is required for publishing; read-only channel permission is
# required by the current YouTube Analytics reports.query endpoint.
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def validate_oauth_client_json(raw: str) -> dict[str, Any]:
    """Validate a Google Desktop OAuth client JSON without storing arbitrary settings."""
    if not isinstance(raw, str) or not raw.strip() or len(raw.encode("utf-8")) > 64_000:
        raise ValueError("Choose a Google OAuth Desktop client JSON file smaller than 64 KB.")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("That file is not valid JSON. Choose the downloaded Google OAuth client file.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("installed"), dict):
        raise ValueError("Choose an OAuth client created as a Desktop app, not a Web application.")
    installed = data["installed"]
    required = ("client_id", "client_secret", "auth_uri", "token_uri")
    if any(not isinstance(installed.get(key), str) or not installed[key].strip() for key in required):
        raise ValueError("The Google Desktop OAuth file is missing required client details.")
    if not installed["client_id"].endswith(".apps.googleusercontent.com"):
        raise ValueError("The Google OAuth client ID does not look like a valid Google client ID.")
    if installed["auth_uri"] != "https://accounts.google.com/o/oauth2/auth":
        raise ValueError("The OAuth authorization URL is not Google's official endpoint.")
    if installed["token_uri"] != "https://oauth2.googleapis.com/token":
        raise ValueError("The OAuth token URL is not Google's official endpoint.")
    return data


def save_oauth_client_json(raw: str, destination: Path | None = None) -> Path:
    """Save a validated Desktop OAuth client locally; do not send it to a server."""
    data = validate_oauth_client_json(raw)
    target = destination or CLIENT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return target


def youtube_credentials(*, interactive: bool = False):
    """Reuse local credentials silently; open Google only after explicit Connect."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise RuntimeError(
            "YouTube upload/Analytics dependencies missing. Install requirements-youtube.txt."
        ) from exc

    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    creds = None
    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))
        except (OSError, ValueError, json.JSONDecodeError):
            creds = None

    if creds and not creds.has_scopes(SCOPES):
        if not interactive:
            raise RuntimeError(
                "Saved Google authorization needs updated YouTube read permission. "
                "Click Connect saved Google account in SOE to approve it once."
            )
        creds = None

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:
            if not interactive:
                raise RuntimeError(
                    "The saved Google session could not refresh automatically. "
                    "Click Connect saved Google account in SOE to sign in again."
                ) from exc
            creds = None

    if not creds or not creds.valid:
        if not interactive:
            if not CLIENT_FILE.is_file():
                raise RuntimeError(
                    "Google Desktop OAuth is not connected yet. Import the JSON once, "
                    "then click Connect saved Google account. SOE will not open Google by itself."
                )
            raise RuntimeError(
                "Google Desktop OAuth is saved but this channel is not connected. "
                "Click Connect saved Google account in SOE to sign in."
            )
        if not CLIENT_FILE.is_file():
            raise RuntimeError(
                "No Google OAuth Desktop client is saved. Import the downloaded JSON "
                "in SOE's YouTube publishing panel first."
            )
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=True, prompt="consent")
        if not creds.has_scopes(SCOPES):
            raise RuntimeError("Google did not grant all requested YouTube permissions.")

    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds


def youtube_service(*, interactive: bool = False):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=youtube_credentials(interactive=interactive))


def youtube_analytics_service(*, interactive: bool = False):
    """Build YouTube Analytics using the same locally saved OAuth grant."""
    from googleapiclient.discovery import build
    return build("youtubeAnalytics", "v2", credentials=youtube_credentials(interactive=interactive))


def upload_one(service, item: dict[str, Any], privacy: str) -> str:
    from googleapiclient.http import MediaFileUpload

    path = Path(str(item.get("file", ""))).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Queued video not found: {path}")
    title = str(item.get("title") or path.stem.replace("_", " "))[:100]
    description = str(item.get("description") or (
        "Edited gaming highlight. Music and source material should be used only "
        "when you have the necessary rights and permissions."
    ))[:5000]
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": item.get("tags") or ["gaming", "shorts"],
            "categoryId": str(item.get("category_id") or "20")
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload(str(path), chunksize=-1, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _status, response = request.next_chunk()
        if _status:
            print(f"Upload progress: {int(_status.progress() * 100)}%")
    video_id = response["id"]
    caption_file = Path(str(item.get("captions_file") or "")).expanduser()
    if caption_file.is_file():
        try:
            caption_request = service.captions().insert(
                part="snippet",
                body={"snippet": {
                    "videoId": video_id,
                    "language": str(item.get("language") or "en"),
                    "name": "SOE generated captions",
                    "isDraft": False,
                }},
                media_body=MediaFileUpload(
                    str(caption_file), mimetype="application/octet-stream", resumable=True
                ),
            )
            caption_request.execute()
            print(f"Uploaded timed captions: {caption_file.name}")
        except Exception as exc:
            # Video upload succeeded; optional caption failure must not trigger a duplicate video retry.
            print(f"Video uploaded, but timed caption upload failed: {str(exc)[:240]}")
    return f"https://www.youtube.com/watch?v={video_id}"




def _record_upload_mapping(item: dict[str, Any], url: str) -> None:
    """Persist the SOE output-to-YouTube-video mapping after a successful upload."""
    clip_id = str(item.get("clip_id") or "")
    if not clip_id:
        return
    try:
        from urllib.parse import parse_qs, urlparse
        from soe_youtube_analytics import record_uploaded_video
        video_id = (parse_qs(urlparse(url).query).get("v") or [""])[0]
        if not video_id:
            raise ValueError("The upload response did not contain a YouTube video ID.")
        record_uploaded_video(
            clip_id,
            video_id,
            style_tags=item.get("style_tags") if isinstance(item.get("style_tags"), list) else [],
            clip_duration=item.get("clip_duration"),
            editorial_score=item.get("editorial_score"),
        )
    except Exception as exc:
        # The upload succeeded; a local analytics-registry problem must not
        # cause the worker to retry and accidentally upload the same clip twice.
        print(f"[SOE Analytics] Upload succeeded, but video mapping was not saved: {exc}")


AUTO_UPLOAD_CONSENT_VERSION = 1
AUTO_UPLOAD_CONSENT_KEY = "auto_upload_consent_version"


def auto_upload_opted_in(settings: dict[str, Any]) -> bool:
    marker = settings.get(AUTO_UPLOAD_CONSENT_KEY)
    # Old UI versions checked the box by default, so even a stored boolean
    # true could have come from an ordinary visibility save.
    return settings.get("auto_upload") is True and type(marker) is int and marker == AUTO_UPLOAD_CONSENT_VERSION


def pending_upload_jobs() -> list[Path]:
    return sorted(
        job for job in QUEUE_DIR.glob("*.json")
        if not job.name.endswith((".uploaded.json", ".failed.json"))
    )


def load_upload_settings(settings_path: Path | None = None) -> dict[str, Any]:
    defaults = {"auto_upload": False, "privacy": "private", "music_mode": "original"}
    try:
        stored = json.loads((settings_path if settings_path is not None else SETTINGS_FILE).read_text(encoding="utf-8"))
        if isinstance(stored, dict):
            defaults.update(stored)
    except (OSError, json.JSONDecodeError):
        pass
    try:
        preferences = json.loads((REVIEW_DIR / "preferences.json").read_text(encoding="utf-8"))
        defaults["music_mode"] = preferences.get("music_mode", "original")
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    if defaults.get("privacy") not in ("private", "unlisted", "public"):
        defaults["privacy"] = "private"
    if defaults.get("music_mode") not in ("shorts_library", "local", "original"):
        defaults["music_mode"] = "original"
    effective = auto_upload_opted_in(defaults)
    defaults["auto_upload_reconfirmation_required"] = defaults.get("auto_upload") is True and not effective
    defaults["auto_upload"] = effective
    return defaults


def resolve_youtube_destination(upload_post_settings: dict[str, Any] | None) -> str:
    """Return exactly one provider for YouTube so a clip cannot be published twice."""
    if not isinstance(upload_post_settings, dict):
        return "youtube_api"
    platforms = upload_post_settings.get("platforms")
    if not isinstance(platforms, (list, tuple, set)):
        platforms = []
    normalized = {str(value).strip().lower() for value in platforms}
    if (
        upload_post_settings.get("enabled") is True
        and upload_post_settings.get("has_api_key") is True
        and bool(str(upload_post_settings.get("profile") or "").strip())
        and "youtube" in normalized
    ):
        return "upload_post"
    return "youtube_api"


def youtube_destination_owner() -> str:
    """Read the connected multi-platform provider, failing back safely if unavailable."""
    try:
        from soe_upload_post import load_settings
        return resolve_youtube_destination(load_settings())
    except Exception:
        # If Upload-Post is not connected/usable, the native official YouTube
        # Data API remains the only active publisher.
        return "youtube_api"


def publish_review_complete(item: dict[str, Any]) -> bool:
    """Require both rights confirmation and final editorial approval when flagged."""
    if item.get("rights_review_required") and item.get("rights_confirmed") is not True:
        return False
    if item.get("editorial_review_required") and item.get("approved_for_publish") is not True:
        return False
    return True


def _save_posted_url(job: Path, item: dict, url) -> None:
    """Keep the live link on the job so the Library can show it after upload."""
    if not isinstance(url, str) or not url:
        return
    item["posted_url"] = url
    try:
        job.write_text(json.dumps(item, indent=2, ensure_ascii=False), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass


def upload_queue_worker(status_callback=None, connect_event=None) -> None:
    """Continuously upload SOE-created queue jobs after user OAuth authorization."""
    def report(message: str) -> None:
        print("[SOE YouTube] " + message)
        if status_callback:
            try:
                status_callback(message)
            except Exception:
                pass

    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    report("YouTube publishing worker is ready. Finished clips wait in the review queue.")
    while True:
        settings = load_upload_settings()
        jobs = pending_upload_jobs()
        connect_requested = bool(connect_event and connect_event.is_set())
        destination_owner = youtube_destination_owner()
        if destination_owner == "upload_post":
            if jobs:
                report(
                    f"{len(jobs)} clip(s) held from native YouTube upload: "
                    "Upload-Post is the connected YouTube destination. "
                    "This prevents duplicate posts; use Send to platforms in SOE Publishing."
                )
            jobs = []
        if connect_requested:
            connect_event.clear()
        eligible_jobs = []
        held_jobs = 0
        for job in jobs:
            try:
                payload = json.loads(job.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                eligible_jobs.append(job)
                continue
            if not isinstance(payload, dict) or publish_review_complete(payload):
                eligible_jobs.append(job)
            else:
                held_jobs += 1
        if held_jobs:
            report(f"{held_jobs} clip(s) are held for source-rights and final editorial approval in SOE Publishing.")
        jobs = eligible_jobs
        if settings["music_mode"] == "shorts_library" and not connect_requested:
            report(f"{len(jobs)} upload job(s) held. Official Shorts-library mode requires adding the licensed song in YouTube before publishing.")
            if connect_event:
                connect_event.wait(8)
            else:
                time.sleep(8)
            continue
        if settings["auto_upload"] is not True and not connect_requested:
            report(f"Automatic uploads are paused. {len(jobs)} clip(s) waiting.")
            if connect_event:
                connect_event.wait(8)
            else:
                time.sleep(8)
            continue
        if not jobs and not connect_requested:
            if connect_event:
                connect_event.wait(5)
            else:
                time.sleep(5)
            continue
        if not TOKEN_FILE.is_file() and not connect_requested:
            if CLIENT_FILE.is_file():
                report("Google OAuth JSON is saved. Click Connect saved Google account once to authorize this channel.")
            else:
                report("Waiting for a Google OAuth Desktop JSON import in SOE. Import it once, then click Connect saved Google account.")
            if connect_event:
                connect_event.wait(15)
            else:
                time.sleep(15)
            continue

        try:
            service = youtube_service(interactive=connect_requested)
        except Exception as exc:
            report(f"YouTube authorization/setup needed: {str(exc)[:260]}")
            if connect_event:
                connect_event.wait(20)
            else:
                time.sleep(20)
            continue

        if connect_requested:
            report("YouTube channel authorization is complete.")
            # A connection is permission to use the account, not a publish
            # instruction. The next iteration independently checks opt-in.
            continue

        for job in jobs:
            # Recheck immediately before work on each approved job, since
            # settings can change while obtaining OAuth or uploading another.
            current_settings = load_upload_settings()
            if current_settings["auto_upload"] is not True or current_settings["music_mode"] == "shorts_library":
                break
            item = {}
            try:
                item = json.loads(job.read_text(encoding="utf-8"))
                if not isinstance(item, dict):
                    raise ValueError("Upload job must contain a JSON object.")
                if item.get("rights_review_required") and item.get("rights_confirmed") is not True:
                    report(f"{str(item.get('title') or job.stem)[:70]} is held for source-rights confirmation. Review the clip and approve it in SOE Publishing.")
                    continue
                if item.get("editorial_review_required") and item.get("approved_for_publish") is not True:
                    report(f"{str(item.get('title') or job.stem)[:70]} is held for final publish approval in SOE.")
                    continue
                privacy = current_settings["privacy"]
                url = upload_one(service, item, privacy)
                _record_upload_mapping(item, url)
                _save_posted_url(job, item, url)
                job.rename(job.with_suffix(".uploaded.json"))
                report(f"Uploaded {str(item.get('title') or job.stem)[:80]} ({privacy}): {url}")
            except Exception as exc:
                attempts = int(item.get("_attempts", 0)) + 1
                item["_attempts"] = attempts
                item["_last_error"] = str(exc)[:700]
                if attempts >= 3:
                    job.rename(job.with_suffix(".failed.json"))
                    report(f"{job.name} failed three times and was moved aside: {str(exc)[:220]}")
                else:
                    job.write_text(json.dumps(item, indent=2, ensure_ascii=False), encoding="utf-8")
                    report(f"Upload attempt {attempts}/3 failed for {job.name}: {str(exc)[:220]}")
                time.sleep(12)



def main() -> int:
    parser = argparse.ArgumentParser(description="SOE YouTube upload queue")
    parser.add_argument("--watch", action="store_true", help="Keep watching upload_queue for new approved JSON jobs.")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--once", action="store_true", help="Upload queued jobs once and exit.")
    args = parser.parse_args()

    QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"SOE YouTube uploader | privacy={args.privacy}")
    print("Only files with a matching .json job in upload_queue are uploaded.")
    print("First run opens Google sign-in and requests YouTube upload permission.")
    done: set[str] = set()
    while True:
        service = youtube_service()
        jobs = pending_upload_jobs()
        for job in jobs:
            if str(job.resolve()) in done:
                continue
            try:
                item = json.loads(job.read_text(encoding="utf-8"))
                url = upload_one(service, item, args.privacy)
                _record_upload_mapping(item, url)
                _save_posted_url(job, item, url)
                job.rename(job.with_suffix(".uploaded.json"))
                print(f"Uploaded: {url}")
            except Exception as exc:
                print(f"Upload failed for {job.name}: {exc}")
                done.add(str(job.resolve()))
        if args.once or not args.watch:
            break
        time.sleep(10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())