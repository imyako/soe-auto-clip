"""Small, local-only journal of observed editor milestones, never raw worker logs."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import re
import threading

MAX_EVENTS = 12
_state_lock = threading.Lock()
_events = deque(maxlen=MAX_EVENTS)
_sequence = 0
_open = False
_terminal = False

_PHASES = {
    "starting": "starting", "running": "search", "searching": "search",
    "downloading": "download", "processing": "source", "cancelling": "stopping",
    "cancelled": "stopped", "complete": "finished", "error": "failed",
}
_WORKER_STEPS = (
    (r"^(?:Preparing source audio|Transcribing|Measuring audio peaks)\b", "speech"),
    (r"^Finding scene changes and candidate moments\b", "candidate"),
    (r"^(?:Sampling candidate video frames|Sending \d+ candidate|Waiting for local |Local visual response)", "visual"),
    (r"^(?:Verifying (?:the )?creator facecam|Checking for a stable camera shot|Checking the shorter creator shot|Checking visible speech)", "camera"),
    (r"^Confirming exact creator speech with the local visual model\b", "speaker"),
    (r"^Rendering (?:the )?verified clip\b", "render"),
)
_SOURCE = re.compile(r"^(YouTube source|Twitch clip) ([1-9]\d{0,2})/([1-9]\d{0,2})(?::|$)")


def begin() -> None:
    global _sequence, _open, _terminal
    with _state_lock:
        _events.clear()
        _sequence = 0
        _open = True
        _terminal = False


def _source_label(source: str) -> str | None:
    match = _SOURCE.match(source or "")
    return " ".join((match[1], f"{match[2]}/{match[3]}")) if match else None


def _record(step: str, source: str = "", *, terminal: bool = False, edited_sources: int | None = None) -> None:
    global _sequence, _terminal
    label = _source_label(source)
    with _state_lock:
        if not _open or _terminal:
            return
        last = _events[-1] if _events else {}
        if last.get("step") == step and last.get("source") == label:
            return
        _sequence += 1
        row = {"sequence": _sequence, "step": step, "source": label,
               "at": datetime.now(timezone.utc).isoformat()}
        if type(edited_sources) is int and edited_sources >= 0:
            row["edited_sources"] = edited_sources
        _events.append(row)
        _terminal = terminal


def scan_status(status: str, message: str = "", *, edited_sources: int | None = None) -> None:
    phase = _PHASES.get(status)
    if not phase:
        return
    source = message.split(" · ", 1)[-1] if phase == "source" else ""
    terminal = status in {"complete", "cancelled", "error"}
    _record(phase, source, terminal=terminal, edited_sources=edited_sources if terminal else None)


def worker_stage(source: str, stage: str) -> None:
    for prefix, step in _WORKER_STEPS:
        if re.match(prefix, stage):
            _record(step, source)
            return


def edit_outcome(source: str, *, success: bool, rejected: bool) -> None:
    _record("edit_ready" if success else "skipped" if rejected else "no_edit", source)


def snapshot() -> list[dict]:
    with _state_lock:
        return [dict(event) for event in _events]
