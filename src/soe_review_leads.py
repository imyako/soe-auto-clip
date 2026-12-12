"""Extract local, timestamp-only reviewer pointers; never editorial evidence."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

MAX_NOTE_BYTES = 64 * 1024
MAX_LEADS = 32
_TIMESTAMP = re.compile(r"^\s*(?:([0-9]{1,2}):)?([0-9]{1,3}):([0-5][0-9])(?=$|[ \t])")


@dataclass(frozen=True)
class ReviewLeads:
    timestamps_seconds: tuple[int, ...]
    truncated: bool


def parse_review_leads(note_bytes: bytes, source_duration_seconds: float) -> ReviewLeads:
    """Read offset-prefixed lines; drop all trailing free text before returning."""
    if not math.isfinite(source_duration_seconds) or source_duration_seconds <= 0:
        raise ValueError("A finite, positive source duration is required.")
    if len(note_bytes) > MAX_NOTE_BYTES:
        raise ValueError("The notes file exceeds the 64 KiB limit.")
    try:
        lines = note_bytes.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise ValueError("The notes file must be UTF-8 text.") from None
    times = set()
    for line in lines:
        match = _TIMESTAMP.match(line)
        if match is None:
            continue
        hours, minutes, seconds = match.groups()
        if hours is not None and (len(minutes) != 2 or int(minutes) > 59):
            continue
        offset = 3600 * int(hours or 0) + 60 * int(minutes) + int(seconds)
        # Exactly EOF is not a playable seek position.
        if offset < source_duration_seconds:
            times.add(offset)
    ordered = sorted(times)
    return ReviewLeads(tuple(ordered[:MAX_LEADS]), len(ordered) > MAX_LEADS)
