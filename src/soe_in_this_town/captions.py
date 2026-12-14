"""One-word-at-a-time captions, yellow for the words that matter and white for the rest."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

WORD_RE = re.compile(r"[A-Za-z0-9'’]+[.,!?…]*")
STOP = {"the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "of", "is", "are", "was", "be",
        "it", "this", "that", "town", "you", "your", "i", "my", "me", "we", "they", "for", "with", "if"}
WHITE, YELLOW = "&H00FFFFFF", "&H0000E6FF"

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Word,Arial Black,118,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,9,3,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _bare(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def keywords(rule: str) -> set[str]:
    return {_bare(w) for w in WORD_RE.findall(rule or "") if _bare(w) and _bare(w) not in STOP}


def even_words(lines: list[str], lengths: list[float], gap: float) -> list[dict[str, Any]]:
    """Fallback timing: spread each beat's words over its spoken time by word length."""
    words, start = [], 0.0
    for line, length in zip(lines, lengths):
        tokens = WORD_RE.findall(line)
        spoken = max(0.2, length - gap)
        weights = [len(t) + 2 for t in tokens]
        total, at = float(sum(weights) or 1), start
        for token, weight in zip(tokens, weights):
            span = spoken * weight / total
            words.append({"word": token, "start": at, "end": at + span})
            at += span
        start += length
    return words


def whisper_words(audio: Path, script: str) -> list[dict[str, Any]]:
    """Word timings from the local Whisper model; empty if it isn't available."""
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("SOE_WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(audio), language="en", word_timestamps=True,
                                       initial_prompt=script[:800], vad_filter=False)
        out = []
        for segment in segments:
            for w in segment.words or []:
                token = w.word.strip()
                if token:
                    out.append({"word": token, "start": float(w.start), "end": float(w.end)})
        return out
    except Exception:
        return []


def _ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(words: list[dict[str, Any]], rule: str, path: Path) -> Path:
    keys = keywords(rule)
    lines = [HEADER]
    for index, word in enumerate(words):
        text = re.sub(r"[{}\\]", "", word["word"]).upper()
        if not _bare(text):
            continue
        start = word["start"]
        nxt = words[index + 1]["start"] if index + 1 < len(words) else word["end"] + 0.3
        end = max(start + 0.12, min(nxt, word["end"] + 0.35))
        bare = _bare(text)
        colour = YELLOW if bare in keys or bare.isdigit() else WHITE
        tags = r"{\an5\pos(540,1180)\c" + colour + r"&\fscx82\fscy82\t(0,90,\fscx100\fscy100)}"
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Word,,0,0,0,,{tags}{text}\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path
