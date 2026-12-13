"""SOE Autopilot: carry finished clips from scan to post without manual clicks.

Autopilot is off by default. When the creator turns it on, a finished clip is
approved for publishing automatically only when its source is one the creator
has said they own or are cleared to post:

* local footage with no public source link (the creator's own recordings), or
* a source whose creator/channel name is on the creator's cleared list.

Every other clip still waits in the Publishing review queue for the usual
rights confirmation and final approval. Autopilot never changes the YouTube
privacy setting; new native uploads keep their configured privacy.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_AUTOPILOT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "trust_local_files": True,
    "cleared_creators": [],
}
MAX_CLEARED_CREATORS = 50
MAX_CREATOR_LENGTH = 100


def _normalize_name(value: Any) -> str:
    text = " ".join(str(value or "").split()).strip().lstrip("@")
    return text[:MAX_CREATOR_LENGTH]


def normalize_autopilot_settings(value: Any) -> dict[str, Any]:
    """Validate Autopilot settings sent by the dashboard."""
    if not isinstance(value, dict):
        raise ValueError("Autopilot settings must be an object.")
    enabled = value.get("enabled", DEFAULT_AUTOPILOT_SETTINGS["enabled"])
    if not isinstance(enabled, bool):
        raise ValueError("Autopilot must be turned on or off.")
    trust_local = value.get("trust_local_files", DEFAULT_AUTOPILOT_SETTINGS["trust_local_files"])
    if not isinstance(trust_local, bool):
        raise ValueError("Choose whether your own local footage posts automatically.")
    raw = value.get("cleared_creators", [])
    if isinstance(raw, str):
        raw = raw.replace("\n", ",").split(",")
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Cleared channels must be a list of names.")
    names: list[str] = []
    seen: set[str] = set()
    for item in raw:
        name = _normalize_name(item)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    if len(names) > MAX_CLEARED_CREATORS:
        raise ValueError(f"Add up to {MAX_CLEARED_CREATORS} cleared channels.")
    return {"enabled": enabled, "trust_local_files": trust_local, "cleared_creators": names}


def load_autopilot_settings(path: Path) -> dict[str, Any]:
    try:
        return normalize_autopilot_settings(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValueError):
        return json.loads(json.dumps(DEFAULT_AUTOPILOT_SETTINGS))


def save_autopilot_settings(path: Path, value: Any) -> dict[str, Any]:
    settings = normalize_autopilot_settings(value)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return settings


def clearance_reason(item: dict[str, Any], settings: dict[str, Any]) -> str:
    """Return why a queued clip is cleared to post, or "" if it must wait."""
    if not settings.get("enabled"):
        return ""
    source_url = str(item.get("source_url") or "").strip()
    if not source_url:
        return "own_local_footage" if settings.get("trust_local_files") else ""
    creator = _normalize_name(item.get("creator")).casefold()
    cleared = {_normalize_name(name).casefold() for name in settings.get("cleared_creators") or []}
    if creator and creator in cleared:
        return "cleared_channel"
    return ""


def apply_autopilot(item: dict[str, Any], settings: dict[str, Any]) -> bool:
    """Mark a queue job approved when Autopilot covers its source. Returns True if approved."""
    reason = clearance_reason(item, settings)
    if not reason:
        return False
    now = datetime.now(timezone.utc).isoformat()
    item["rights_confirmed"] = True
    item["rights_confirmed_at"] = now
    item["approved_for_publish"] = True
    item["autopilot"] = {"approved": True, "reason": reason, "approved_at": now}
    return True
