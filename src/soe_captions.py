"""Timed sidecar caption export for SOE."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def srt_time(seconds: float) -> str:
    millis = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milli = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{milli:03}"


def caption_groups(words: list[dict[str, Any]], start: float, end: float,
                   max_words: int = 4, max_gap: float = 0.55) -> list[list[dict[str, Any]]]:
    local = []
    for word in words:
        try:
            word_start, word_end = float(word["start"]), float(word["end"])
            token = str(word.get("word") or "").strip()
        except (KeyError, TypeError, ValueError):
            continue
        if token and word_end > start and word_start < end:
            local.append({"start": max(0.0, word_start - start),
                          "end": min(end - start, word_end - start), "word": token})
    local.sort(key=lambda item: item["start"])
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in local:
        if current:
            gap = item["start"] - current[-1]["end"]
            previous = current[-1]["word"]
            if len(current) >= max_words or gap > max_gap or previous.endswith((".", "!", "?")):
                groups.append(current)
                current = []
        current.append(item)
    if current:
        groups.append(current)
    return [group for group in groups if group[-1]["end"] > group[0]["start"]]


def write_srt(words: list[dict[str, Any]], start: float, end: float, path: Path) -> Path:
    groups = caption_groups(words, start, end)
    rows = []
    for index, group in enumerate(groups, 1):
        text = " ".join(item["word"] for item in group)
        begin = group[0]["start"]
        finish = max(begin + 0.08, group[-1]["end"])
        rows.append(f"{index}\n{srt_time(begin)} --> {srt_time(finish)}\n{text}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows), encoding="utf-8")
    return path
