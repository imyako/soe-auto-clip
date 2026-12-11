"""Optional Upload-Post publishing adapter for SOE.

API keys are stored in the operating-system credential vault (Keychain /
Windows Credential Manager through keyring), never in SOE JSON settings.
Every submission persists its request id and Idempotency-Key before sending
media, so an interrupted request can be reconciled or retried safely.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from soe_paths import ROOT

API_BASE = "https://api.upload-post.com/api"
KEYRING_SERVICE = "YaKo SOE Upload-Post"
PREVIEW_KEYRING_SERVICE = "YaKo SOE Preview Upload-Post"
KEYRING_ACCOUNT = "api-key"
SETTINGS_FILE = ROOT / "review_data" / "upload_post_settings.json"
QUEUE_DIR = ROOT / "upload_queue"
SUPPORTED_PLATFORMS = {
    "tiktok", "instagram", "linkedin", "youtube", "facebook", "x", "threads",
    "pinterest", "bluesky", "discord", "telegram", "google_business",
    "mastodon", "wordpress",
}


class UploadPostError(RuntimeError):
    """A documented Upload-Post request failed."""


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _keyring():
    try:
        import keyring
    except ImportError as exc:
        raise UploadPostError(
            "Secure credential storage is unavailable. Install the SOE update with keyring support."
        ) from exc
    return keyring


def _keyring_service() -> str:
    # In preview, never fall back to the stable namespace even if no key exists.
    if os.environ.get("SOE_RUNTIME_CHANNEL") == "preview":
        return PREVIEW_KEYRING_SERVICE
    return KEYRING_SERVICE


def get_api_key() -> str:
    try:
        value = _keyring().get_password(_keyring_service(), KEYRING_ACCOUNT)
    except Exception as exc:
        raise UploadPostError(
            "SOE could not access the operating-system credential vault. Check Keychain or Windows Credential Manager."
        ) from exc
    return str(value or "").strip()


def set_api_key(value: str) -> None:
    value = str(value or "").strip()
    if not value or len(value) > 4096:
        raise ValueError("Enter a valid Upload-Post API key.")
    try:
        service = _keyring_service()
        _keyring().set_password(service, KEYRING_ACCOUNT, value)
        if _keyring().get_password(service, KEYRING_ACCOUNT) != value:
            raise UploadPostError("The API key could not be verified in secure storage.")
    except UploadPostError:
        raise
    except Exception as exc:
        raise UploadPostError(
            "SOE could not save the API key in the operating-system credential vault."
        ) from exc


def delete_api_key() -> None:
    try:
        _keyring().delete_password(_keyring_service(), KEYRING_ACCOUNT)
    except Exception:
        # A missing key and an unavailable vault both leave SOE disconnected.
        pass


def normalize_platforms(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        raise ValueError("Choose at least one publishing platform.")
    platforms = list(dict.fromkeys(str(value).strip().lower() for value in values if str(value).strip()))
    if not platforms:
        raise ValueError("Choose at least one publishing platform.")
    unsupported = sorted(set(platforms) - SUPPORTED_PLATFORMS)
    if unsupported:
        raise ValueError("Unsupported platform(s): " + ", ".join(unsupported))
    return platforms


def load_settings() -> dict[str, Any]:
    raw = _read_json(SETTINGS_FILE, {})
    if not isinstance(raw, dict):
        raw = {}
    try:
        platforms = normalize_platforms(raw.get("platforms", ["youtube"]))
    except ValueError:
        platforms = ["youtube"]
    return {
        "enabled": raw.get("enabled") is True,
        "profile": str(raw.get("profile") or "").strip()[:120],
        "platforms": platforms,
        "has_api_key": bool(get_api_key()),
    }


def save_settings(value: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Upload-Post settings must be an object.")
    enabled = value.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("Upload-Post must be enabled or disabled.")
    profile = str(value.get("profile") or "").strip()
    if len(profile) > 120:
        raise ValueError("Upload-Post profile names must be 120 characters or fewer.")
    platforms = normalize_platforms(value.get("platforms", ["youtube"]))
    _write_json(SETTINGS_FILE, {
        "enabled": enabled,
        "profile": profile,
        "platforms": platforms,
    })
    return load_settings()


def _api_json(path: str, api_key: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if not api_key:
        raise UploadPostError("Upload-Post is not connected. Add your API key in SOE Publishing.")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        API_BASE + path,
        data=body,
        method=method,
        headers={
            "Authorization": "Apikey " + api_key,
            "Accept": "application/json",
            "User-Agent": "SOE-YaKo/1.0",
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
    )
    try:
        with urlopen(request, timeout=25) as response:
            decoded = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read(4096).decode("utf-8", errors="replace")
        raise UploadPostError(f"Upload-Post returned HTTP {exc.code}: {detail[:700]}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise UploadPostError(f"Upload-Post connection failed: {str(exc)[:400]}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UploadPostError("Upload-Post returned an invalid JSON response.") from exc
    if not isinstance(decoded, dict):
        raise UploadPostError("Upload-Post returned an unexpected response.")
    return decoded


def validate_api_key(api_key: str | None = None) -> dict[str, Any]:
    key = str(api_key or get_api_key()).strip()
    result = _api_json("/uploadposts/me", key)
    return {
        "ok": result.get("success", True) is not False,
        "email": str(result.get("email") or ""),
        "plan": str(result.get("plan") or ""),
        "api_usage": result.get("api_usage") if isinstance(result.get("api_usage"), dict) else {},
    }


def build_submission_identity(
    clip_id: str, platforms: list[str], scheduled_date: str = ""
) -> dict[str, str]:
    stable_id = str(clip_id or "").strip()
    normalized = normalize_platforms(platforms)
    if not stable_id or len(stable_id) > 255:
        raise ValueError("A stable SOE clip ID is required for duplicate protection.")
    identity = "\n".join((stable_id, ",".join(sorted(normalized)), str(scheduled_date or "").strip()))
    digest = hashlib.sha256(("soe-upload-post-v1\n" + identity).encode("utf-8")).hexdigest()
    return {
        "request_id": "soe_" + digest[:32],
        "idempotency_key": digest,
        "external_id": stable_id,
    }


def _multipart_upload(
    *, api_key: str, video_path: Path, fields: list[tuple[str, str]], idempotency_key: str
) -> dict[str, Any]:
    parsed = urlsplit(API_BASE)
    if parsed.scheme != "https" or not parsed.hostname:
        raise UploadPostError("The Upload-Post API endpoint is not a valid HTTPS URL.")
    if not video_path.is_file():
        raise FileNotFoundError(f"SOE could not find the edited clip: {video_path}")
    boundary = "----SOEUploadPost" + uuid.uuid4().hex
    filename = video_path.name.replace('"', "")
    mime = "video/mp4"
    prefix = bytearray()
    for name, value in fields:
        prefix.extend(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    prefix.extend(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
    )
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    total_length = len(prefix) + video_path.stat().st_size + len(suffix)
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=90)
    path = parsed.path.rstrip("/") + "/upload"
    try:
        connection.putrequest("POST", path)
        connection.putheader("Authorization", "Apikey " + api_key)
        connection.putheader("Accept", "application/json")
        connection.putheader("User-Agent", "SOE-YaKo/1.0")
        connection.putheader("Content-Type", "multipart/form-data; boundary=" + boundary)
        connection.putheader("Content-Length", str(total_length))
        connection.putheader("Idempotency-Key", idempotency_key)
        connection.endheaders()
        connection.send(prefix)
        with video_path.open("rb") as media:
            while True:
                chunk = media.read(1024 * 1024)
                if not chunk:
                    break
                connection.send(chunk)
        connection.send(suffix)
        response = connection.getresponse()
        raw = response.read(1024 * 1024)
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UploadPostError("Upload-Post returned an invalid JSON response.") from exc
        if response.status < 200 or response.status >= 300:
            raise UploadPostError(
                f"Upload-Post returned HTTP {response.status}: {str(decoded)[:700]}"
            )
        if not isinstance(decoded, dict):
            raise UploadPostError("Upload-Post returned an unexpected upload response.")
        return decoded
    except (OSError, http.client.HTTPException, TimeoutError) as exc:
        raise UploadPostError(
            "The upload connection ended before SOE received confirmation. "
            "The saved request ID and Idempotency-Key are unchanged; check status before retrying. "
            + str(exc)[:300]
        ) from exc
    finally:
        connection.close()


def submit_video(
    *,
    api_key: str,
    video_path: Path,
    profile: str,
    platforms: list[str],
    clip_id: str,
    title: str,
    description: str = "",
    scheduled_date: str = "",
    request_id: str = "",
    idempotency_key: str = "",
) -> dict[str, Any]:
    platforms = normalize_platforms(platforms)
    profile = str(profile or "").strip()
    if not profile:
        raise ValueError("Enter the Upload-Post profile name in SOE Publishing.")
    identity = build_submission_identity(clip_id, platforms, scheduled_date)
    request_id = str(request_id or identity["request_id"])
    idempotency_key = str(idempotency_key or identity["idempotency_key"])
    if request_id != identity["request_id"] or idempotency_key != identity["idempotency_key"]:
        raise ValueError("Saved Upload-Post request identity does not match this clip and target.")
    fields = [
        ("user", profile),
        *[("platform[]", platform) for platform in platforms],
        ("title", str(title or Path(video_path).stem)[:100]),
        ("description", str(description or "")[:5000]),
        ("async_upload", "true"),
        ("external_id", identity["external_id"]),
        ("request_id", request_id),
    ]
    if scheduled_date:
        fields.append(("scheduled_date", str(scheduled_date)))
    return _multipart_upload(
        api_key=api_key,
        video_path=Path(video_path),
        fields=fields,
        idempotency_key=idempotency_key,
    )


def get_upload_status(
    *, api_key: str, request_id: str = "", job_id: str = ""
) -> dict[str, Any]:
    if not request_id and not job_id:
        raise ValueError("A saved Upload-Post request ID or scheduled job ID is required.")
    query = urlencode({"request_id": request_id} if request_id else {"job_id": job_id})
    try:
        return _api_json("/uploadposts/status?" + query, api_key)
    except UploadPostError as exc:
        if "HTTP 404" in str(exc):
            return {"status": "not_found", "request_id": request_id, "job_id": job_id}
        raise


def _save_queue_item(path: Path, item: dict[str, Any]) -> None:
    _write_json(path, item)


def submit_queue_item(path: Path, *, scheduled_date: str = "") -> None:
    """Worker entry point. The local queue is checkpointed before network I/O."""
    path = Path(path)
    item = _read_json(path, None)
    if not isinstance(item, dict):
        raise UploadPostError("SOE publishing queue item is missing or invalid.")
    if item.get("rights_review_required") and item.get("rights_confirmed") is not True:
        raise UploadPostError("This clip is held until its source rights are confirmed.")
    if item.get("editorial_review_required") and item.get("approved_for_publish") is not True:
        raise UploadPostError("This clip is held until its final editorial review is approved.")
    settings = load_settings()
    if not settings["enabled"]:
        raise UploadPostError("Upload-Post is disabled in SOE Publishing.")
    api_key = get_api_key()
    identity = build_submission_identity(str(item.get("clip_id") or ""), settings["platforms"], scheduled_date)
    previous = item.get("upload_post") if isinstance(item.get("upload_post"), dict) else {}
    saved_identity = previous.get("identity") if isinstance(previous.get("identity"), dict) else {}
    if saved_identity and saved_identity != identity:
        raise UploadPostError("A different Upload-Post request is already recorded for this clip.")
    state = {
        "status": "submitting",
        "identity": identity,
        "platforms": settings["platforms"],
        "profile": settings["profile"],
        "scheduled_date": scheduled_date,
        "updated_at": time.time(),
        "last_error": "",
    }
    item["upload_post"] = state
    _save_queue_item(path, item)
    try:
        result = submit_video(
            api_key=api_key,
            video_path=Path(str(item.get("file") or "")),
            profile=settings["profile"],
            platforms=settings["platforms"],
            clip_id=str(item.get("clip_id") or ""),
            title=str(item.get("title") or ""),
            description=str(item.get("description") or ""),
            scheduled_date=scheduled_date,
            request_id=identity["request_id"],
            idempotency_key=identity["idempotency_key"],
        )
        state["status"] = "submitted"
        state["response"] = result
        state["request_id"] = str(result.get("request_id") or identity["request_id"])
        state["job_id"] = str(result.get("job_id") or "")
    except Exception as exc:
        # A timeout may happen after the server accepted the media. Never
        # generate a fresh request identity or silently create a second post.
        state["status"] = "uncertain"
        state["last_error"] = str(exc)[:800]
    state["updated_at"] = time.time()
    item["upload_post"] = state
    _save_queue_item(path, item)


def start_queue_item(path: Path, *, scheduled_date: str = "", retry: bool = False) -> bool:
    """Start one submission or an explicit same-key retry in a daemon worker."""
    path = Path(path)
    item = _read_json(path, None)
    if not isinstance(item, dict):
        raise UploadPostError("SOE publishing queue item is missing or invalid.")
    status = (item.get("upload_post") or {}).get("status")
    if status in {"submitting", "submitted", "scheduled"}:
        return False
    if status == "uncertain" and not retry:
        raise UploadPostError("This upload has an uncertain result. Check Upload-Post status before retrying.")
    worker = threading.Thread(
        target=submit_queue_item,
        kwargs={"path": path, "scheduled_date": scheduled_date},
        name="SOE-Upload-Post",
        daemon=True,
    )
    worker.start()
    return True


def refresh_queue_item_status(path: Path) -> dict[str, Any]:
    path = Path(path)
    item = _read_json(path, None)
    if not isinstance(item, dict):
        raise UploadPostError("SOE publishing queue item is missing or invalid.")
    state = item.get("upload_post")
    if not isinstance(state, dict):
        raise UploadPostError("This clip has not been submitted through Upload-Post.")
    request_id = str(state.get("request_id") or (state.get("identity") or {}).get("request_id") or "")
    job_id = str(state.get("job_id") or "")
    if job_id and state.get("scheduled_date"):
        result = get_upload_status(api_key=get_api_key(), job_id=job_id)
    else:
        result = get_upload_status(api_key=get_api_key(), request_id=request_id)
    state["status_response"] = result
    state["updated_at"] = time.time()
    status = str(result.get("status") or result.get("state") or "").lower()
    if status in {"completed", "success", "published", "published_successfully"}:
        state["status"] = "completed"
    elif status in {"failed", "error", "cancelled"}:
        state["status"] = "failed"
        state["last_error"] = str(result.get("error") or result.get("message") or status)[:800]
    elif status == "not_found":
        state["status"] = "not_found"
    elif status in {"scheduled", "queued", "processing", "in_progress", "pending", "pending_approval", "draft", "approving", "retryable"}:
        state["status"] = status
    item["upload_post"] = state
    _save_queue_item(path, item)
    return state
