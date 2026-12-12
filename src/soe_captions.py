"""Shared timing for SOE's burned-in captions and sidecar track."""
from __future__ import annotations

import math
import unicodedata
from pathlib import Path
from typing import Any

# 1080×1920 edit master, deliberately biased away from the player action rail.
CAPTION_MARGIN_LEFT = 100
CAPTION_MARGIN_RIGHT = 200
CAPTION_MARGIN_BOTTOM = 360
CAPTION_FONT_SIZE = 59
CAPTION_WIDTH_EM = 12.4


def srt_time(seconds: float) -> str:
    millis = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milli = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{milli:03}"


def estimated_caption_width_em(text: str) -> float:
    """Budget each line conservatively without assuming any installed font."""
    width = 0.0
    for char in text:
        if unicodedata.category(char).startswith("M"):
            continue
        if char.isspace():
            width += 0.38
        elif unicodedata.east_asian_width(char) in {"W", "F"} or char in "WM@%&":
            width += 1.0
        else:
            width += 0.76 if char.isupper() else 0.67
    return width


def caption_groups(words: list[dict[str, Any]], start: float, end: float,
                   max_words: int = 4, max_gap: float = 0.55) -> list[list[dict[str, Any]]]:
    local = []
    for word in words:
        try:
            word_start, word_end = float(word["start"]), float(word["end"])
            token = " ".join(str(word.get("word") or "").split())
        except (KeyError, TypeError, ValueError):
            continue
        if (token and math.isfinite(word_start) and math.isfinite(word_end)
                and word_end > word_start and word_end > start and word_start < end):
            local.append({"start": max(0.0, word_start - start),
                          "end": min(end - start, word_end - start), "word": token})
    local.sort(key=lambda item: item["start"])
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in local:
        if current:
            gap = item["start"] - current[-1]["end"]
            previous = current[-1]["word"]
            phrase = " ".join([row["word"] for row in current] + [item["word"]])
            if (len(current) >= max_words or gap > max_gap or previous.endswith((".", "!", "?"))
                    or item["end"] - current[0]["start"] > 1.9
                    or estimated_caption_width_em(phrase) > CAPTION_WIDTH_EM):
                groups.append(current)
                current = []
        current.append(item)
    if current:
        groups.append(current)
    return groups


def caption_cues(words: list[dict[str, Any]], start: float, end: float) -> list[tuple[float, float, list[dict[str, Any]]]]:
    groups = caption_groups(words, start, end)
    cues = []
    for index, group in enumerate(groups):
        begin = group[0]["start"]
        next_begin = groups[index + 1][0]["start"] if index + 1 < len(groups) else end - start
        finish = min(next_begin, max(begin + 0.16, max(row["end"] for row in group)))
        if finish > begin:
            cues.append((begin, finish, group))
    return cues


def write_srt(words: list[dict[str, Any]], start: float, end: float, path: Path) -> Path:
    rows = []
    for index, (begin, finish, group) in enumerate(caption_cues(words, start, end), 1):
        text = " ".join(item["word"] for item in group)
        rows.append(f"{index}\n{srt_time(begin)} --> {srt_time(finish)}\n{text}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows), encoding="utf-8")
    return path
