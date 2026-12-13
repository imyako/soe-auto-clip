"""Temporary retry backoff for a completed, strict YouTube content verdict."""
from __future__ import annotations

import json
import math
import re
import tempfile
import time
from pathlib import Path

COOLDOWN_SECONDS = 24 * 60 * 60
MAX_RECORDS = 200
# Clear old decisions if a future build changes what conclusive absence means.
SCHEMA = "creator-facecam-verdict-v3-shot-review"


def _valid_id(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", value) is not None


def load_youtube_cooldowns(path: Path, *, now: float | None = None) -> dict[str, float]:
    now = time.time() if now is None else now
    try:
        if path.stat().st_size > 30_000:
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return {}
    records = payload.get("retry_after")
    if not isinstance(records, dict):
        return {}
    valid = [
        (key, float(value)) for key, value in records.items()
        if _valid_id(key) and type(value) in {int, float}
        and now < value <= now + COOLDOWN_SECONDS and math.isfinite(value)
    ]
    return dict(sorted(valid, key=lambda item: item[1], reverse=True)[:MAX_RECORDS])


def record_youtube_facecam_rejection(
    path: Path, source_id: str, *, now: float | None = None,
) -> bool:
    if not _valid_id(source_id):
        return False
    now = time.time() if now is None else now
    records = load_youtube_cooldowns(path, now=now)
    records[source_id] = now + COOLDOWN_SECONDS
    records = dict(sorted(records.items(), key=lambda item: item[1], reverse=True)[:MAX_RECORDS])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix="soe-cooldown-", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump({"schema": SCHEMA, "retry_after": records}, handle)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True
