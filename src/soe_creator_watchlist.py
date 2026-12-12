"""Opt-in bookmarks for known public creator channels; never contacts YouTube."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading

_STARTERS = (
    ("kai-cenat-live", "Kai Cenat Live", "channel/UCvCfpQXRXdJdL07pzTIA6Cw"),
    ("ishowspeed", "IShowSpeed", "channel/UCWsDFcIhY2DBi3GB5uykGXA"),
    ("lacy", "Lacy", "channel/UCeoZXkaJDtdTHafgoZeDcAA"),
    ("ur-cristiano", "UR Cristiano", "channel/UCtxD0x6AuNNqdXO9Wp5GHew"),
    ("caseoh", "CaseOh", "channel/UC63anZxfVGHUEmfBAf5w7pw"),
    ("jynxzi", "Jynxzi", "channel/UCjiXtODGCCulmhwypZAWSag"),
    ("clix", "Clix", "channel/UCym0XKpmoSl594oT9yhEk0Q"),
    ("xqc", "xQc", "@xQcOW"),
)
_ALLOWED = frozenset(row[0] for row in _STARTERS)
_LOCK = threading.Lock()


def _load(path: Path) -> set[str]:
    try:
        with path.open("rb") as stream:
            raw = stream.read(4097)
    except FileNotFoundError:
        return set()
    if len(raw) > 4096:
        raise ValueError("The creator watchlist file is too large.")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("saved"), list):
        raise ValueError("The creator watchlist file could not be read.")
    return {item for item in data["saved"] if isinstance(item, str) and item in _ALLOWED}


def _snapshot(saved: set[str]) -> dict:
    return {
        "mode": "saved_source_links_only", "saved_count": len(saved),
        "creators": [{"id": key, "name": name, "platform": "YouTube",
                      "url": f"https://www.youtube.com/{source}", "saved": key in saved}
                     for key, name, source in _STARTERS],
    }


def get_watchlist(path: Path) -> dict:
    with _LOCK:
        return _snapshot(_load(path))


def change_watchlist(path: Path, data: dict) -> dict:
    action = data.get("action")
    if action == "add_starters" and set(data) == {"action"}:
        target = _ALLOWED
    elif action in ("save", "remove") and set(data) == {"action", "creator_id"}:
        key = data.get("creator_id")
        if not isinstance(key, str) or key not in _ALLOWED:
            raise ValueError("Choose one of the listed creators.")
        target = {key}
    else:
        raise ValueError("Choose an explicit watchlist action.")

    with _LOCK:
        saved = _load(path)
        updated = saved - target if action == "remove" else saved | target
        if updated != saved:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
                temporary = Path(output.name)
                try:
                    json.dump({"version": 1, "saved": sorted(updated)}, output)
                    output.close()
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
        return _snapshot(updated)
