"""Persistent settings and validation for SOE's automatic scan scheduler."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_AUTOMATION_SETTINGS = {"enabled": False, "interval_hours": 6}
ALLOWED_SCAN_INTERVALS = (1, 3, 6, 12, 24)


def normalize_automation_settings(value: Any) -> dict[str, Any]:
    """Validate scheduler settings from the dashboard or local configuration."""
    if not isinstance(value, dict):
        raise ValueError("Automation settings must be an object.")
    enabled = value.get("enabled", DEFAULT_AUTOMATION_SETTINGS["enabled"])
    if not isinstance(enabled, bool):
        raise ValueError("Automatic scouting must be enabled or paused.")
    raw_interval = value.get("interval_hours", DEFAULT_AUTOMATION_SETTINGS["interval_hours"])
    if isinstance(raw_interval, bool):
        raise ValueError("Scan interval must be 1, 3, 6, 12, or 24 hours.")
    try:
        interval = int(raw_interval)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Scan interval must be 1, 3, 6, 12, or 24 hours.") from exc
    if not isinstance(raw_interval, int) and str(raw_interval).strip() not in {str(interval), f"{interval}.0"}:
        raise ValueError("Scan interval must be a whole number of hours.")
    if interval not in ALLOWED_SCAN_INTERVALS:
        raise ValueError("Scan interval must be 1, 3, 6, 12, or 24 hours.")
    return {"enabled": enabled, "interval_hours": interval}


def load_automation_settings(path: Path) -> dict[str, Any]:
    """Load settings; use enabled defaults if the file is missing or invalid."""
    try:
        return normalize_automation_settings(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValueError):
        return dict(DEFAULT_AUTOMATION_SETTINGS)


def save_automation_settings(path: Path, value: Any) -> dict[str, Any]:
    """Validate and atomically persist scheduler settings."""
    settings = normalize_automation_settings(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(path)
    return settings
