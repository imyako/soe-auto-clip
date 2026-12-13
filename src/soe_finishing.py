"""Automatic finishing for SOE clips: the edits a person used to do by hand.

SOE used to export fixed-length windows (45 seconds by default) with a static
crop. A finished short is shaped by the moment instead: it opens on the line
that sets the reaction up, ends a breath after the reaction lands, drops dead
air, pushes in once on the peak, and plays at a consistent loudness.

Everything here is deterministic, local and dependency-free (FFmpeg only), so
it adds no model, no subscription and no new package.

Ideas adapted, with credit:
- Word/line snapping and the "finish the sentence, then a short breath" tail
  follow PeakSnip's ``studio/brain.py`` ``_snap``/``sentence_ends`` and
  OpenShorts' ``clip_selection.snap_clip_to_words`` (both MIT licensed).
- The asymmetric fast-in, hold, slow-out push follows OpenShorts'
  ``punch_in.py`` (MIT licensed).
- Cutting only gaps that are silent *and* wordless, and normalising to
  -14 LUFS, are ideas described in HotClip's README. HotClip is AGPL-3.0, so
  no HotClip code is used.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# Moment shape. A reaction short usually needs a few seconds of setup and
# a couple of seconds for the reaction to land; anything longer loses people.
MIN_SETUP_SECONDS = 3.0
TARGET_SETUP_SECONDS = 7.0
MAX_SETUP_SECONDS = 14.0
MIN_AFTER_PEAK_SECONDS = 1.5
MIN_MOMENT_SECONDS = 8.0
MAX_MOMENT_SECONDS = 35.0
LEAD_IN_SECONDS = 0.15
MAX_BREATH_SECONDS = 0.35

# Dead-air removal.
MIN_CUT_GAP_SECONDS = 0.9
KEEP_AROUND_CUT_SECONDS = 0.25
SILENCE_THRESHOLD_DB = -35
MAX_CUT_SHARE = 0.25

# Punch-in on the peak (OpenShorts' tested values).
PUNCH_ZOOM = 1.10
PUNCH_RISE = 0.25
PUNCH_HOLD = 1.30
PUNCH_FALL = 0.55

LOUDNESS_FILTER = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
EMPHASIS_COLOUR = "&H0000E5FF&"  # ASS is BGR: warm yellow


def _words(words: list[dict[str, Any]]) -> list[tuple[float, float, str]]:
    rows = []
    for item in words or []:
        try:
            start, end = float(item["start"]), float(item["end"])
            token = str(item.get("word") or "").strip()
        except (KeyError, TypeError, ValueError):
            continue
        if token and end > start:
            rows.append((start, end, token))
    rows.sort()
    return rows


def line_starts(rows: list[tuple[float, float, str]]) -> list[float]:
    """Where a spoken line begins: after a pause, or after a finished sentence."""
    starts = []
    for index, (start, _end, _token) in enumerate(rows):
        if index == 0:
            starts.append(start)
            continue
        prev_end, prev_token = rows[index - 1][1], rows[index - 1][2]
        if start - prev_end >= 0.7 or prev_token[-1:] in ".?!":
            starts.append(start)
    return starts


def sentence_ends(rows: list[tuple[float, float, str]]) -> list[float]:
    """Where a sentence finishes: punctuation, or a pause when there is none."""
    punctuated = sum(1 for row in rows if row[2][-1:] in ".?!") >= max(2, len(rows) // 80)
    ends = []
    for index, (_start, end, token) in enumerate(rows):
        gap = rows[index + 1][0] - end if index + 1 < len(rows) else 9.0
        if (punctuated and token[-1:] in ".?!") or gap >= (1.0 if punctuated else 0.5):
            ends.append(end)
    return ends


def _rms_at(profile: dict[str, Any] | None, seconds: float) -> float:
    rms = (profile or {}).get("rms") or []
    index = int(seconds)
    return float(rms[index]) if 0 <= index < len(rms) else 0.0


def peak_marker(
    markers: list[dict[str, Any]], clip_start: float, profile: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The reaction that carries the clip: the loudest one, the first on a tie."""
    if not markers:
        return None
    return max(
        enumerate(markers),
        key=lambda item: (_rms_at(profile, clip_start + float(item[1]["start"])), -item[0]),
    )[1]


@dataclass
class MomentFit:
    start: float
    end: float
    peak: float
    changed: bool
    note: str


def fit_moment(
    start: float,
    end: float,
    words: list[dict[str, Any]],
    markers: list[dict[str, Any]],
    duration: float,
    audio_profile: dict[str, Any] | None = None,
) -> MomentFit:
    """Shape a candidate window around its strongest reaction.

    ``markers`` are reaction phrases with times relative to ``start`` (as
    ``soe_clip_factory.reaction_timeline_markers`` returns them). The window
    is left alone when there is no reaction or no clean place to cut.
    """
    unchanged = MomentFit(start, end, start, False, "")
    peak = peak_marker(markers, start, audio_profile)
    if peak is None:
        return unchanged
    peak_start = start + float(peak["start"])
    peak_end = start + float(peak["end"])
    rows = _words(words)
    if not rows:
        return unchanged

    # Opening: the line start nearest to a comfortable setup before the peak.
    earliest = max(0.0, start - 5.0, peak_start - MAX_SETUP_SECONDS)
    latest = peak_start - MIN_SETUP_SECONDS
    openings = [value for value in line_starts(rows) if earliest <= value <= latest]
    if openings:
        new_start = min(openings, key=lambda value: abs(peak_start - TARGET_SETUP_SECONDS - value))
    else:
        new_start = max(start, peak_start - TARGET_SETUP_SECONDS)
        if peak_start - new_start < MIN_SETUP_SECONDS:
            return unchanged

    # Keep every reaction that still fits, so an escalation is not cut short.
    limit = new_start + MAX_MOMENT_SECONDS
    must_cover = max(
        [peak_end] + [
            start + float(marker["end"]) for marker in markers
            if start + float(marker["end"]) <= limit - MIN_AFTER_PEAK_SECONDS
        ]
    )
    lowest = max(must_cover + MIN_AFTER_PEAK_SECONDS, new_start + MIN_MOMENT_SECONDS)
    stops = [value for value in sentence_ends(rows) if lowest <= value <= min(limit, duration)]
    if stops:
        new_end = stops[0]
    else:
        whole_words = [row[1] for row in rows if lowest <= row[1] <= min(limit, duration)]
        new_end = whole_words[0] if whole_words else min(duration, lowest)
    following = next((row[0] for row in rows if row[0] > new_end - 0.01), None)
    breath = MAX_BREATH_SECONDS if following is None else min(MAX_BREATH_SECONDS, max(0.08, following - new_end - 0.05))
    new_start = round(max(0.0, new_start - LEAD_IN_SECONDS), 3)
    new_end = round(min(duration, new_end + breath), 3)
    length = new_end - new_start
    if not (MIN_MOMENT_SECONDS <= length <= MAX_MOMENT_SECONDS + 1.0):
        return unchanged
    changed = abs(new_start - start) > 0.05 or abs(new_end - end) > 0.05
    note = f"fitted to the moment: {length:.1f}s, opens {peak_start - new_start:.1f}s before the reaction"
    return MomentFit(new_start, new_end, peak_start, changed, note if changed else "")


# ---------------------------------------------------------------- dead air


def parse_silences(ffmpeg_log: str) -> list[tuple[float, float]]:
    silences: list[tuple[float, float]] = []
    pending: float | None = None
    for line in ffmpeg_log.splitlines():
        found = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if found:
            pending = max(0.0, float(found.group(1)))
            continue
        found = re.search(r"silence_end:\s*([\d.]+)", line)
        if found and pending is not None:
            silences.append((pending, float(found.group(1))))
            pending = None
    return silences


def detect_silences(video: Path, start: float, end: float, runner: Callable[..., Any] = subprocess.run) -> list[tuple[float, float]]:
    """Quiet stretches inside [start, end], relative to ``start``. Empty on any failure."""
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{start:.3f}", "-t", f"{max(0.1, end - start):.3f}",
        "-i", str(video), "-vn", "-af", f"silencedetect=noise={SILENCE_THRESHOLD_DB}dB:d={MIN_CUT_GAP_SECONDS}",
        "-f", "null", "-",
    ]
    try:
        result = runner(command, capture_output=True, text=True, timeout=120)
    except Exception:
        return []
    return parse_silences(getattr(result, "stderr", "") or "")


def keep_segments(
    clip_start: float,
    clip_end: float,
    words: list[dict[str, Any]],
    silences: list[tuple[float, float]],
    protect: list[tuple[float, float]] | None = None,
) -> list[tuple[float, float]]:
    """Clip-relative pieces to keep after dropping gaps that are wordless *and* silent.

    Loud gameplay with no talking is kept (it is often the action), and so is
    quiet speech the transcript missed, because a cut needs both signals.
    ``protect`` ranges (relative) are never cut, such as the reaction itself.
    """
    length = clip_end - clip_start
    rows = [(s - clip_start, e - clip_start) for s, e, _ in _words(words) if e > clip_start and s < clip_end]
    spoken_gaps = []
    previous_end = 0.0
    for s, e in rows:
        if s - previous_end >= MIN_CUT_GAP_SECONDS:
            spoken_gaps.append((previous_end, s))
        previous_end = max(previous_end, e)
    if length - previous_end >= MIN_CUT_GAP_SECONDS:
        spoken_gaps.append((previous_end, length))

    cuts = []
    for gap_start, gap_end in spoken_gaps:
        for quiet_start, quiet_end in silences:
            left = max(gap_start, quiet_start) + KEEP_AROUND_CUT_SECONDS
            right = min(gap_end, quiet_end) - KEEP_AROUND_CUT_SECONDS
            if right - left < MIN_CUT_GAP_SECONDS - 2 * KEEP_AROUND_CUT_SECONDS:
                continue
            # Never trim the very start or end: those were set on purpose.
            left, right = max(left, 0.3), min(right, length - 0.3)
            # Shrink the cut away from a protected range rather than dropping
            # it: the pause just before a reaction is usually the dead air.
            for p_start, p_end in protect or []:
                if left < p_end and right > p_start:
                    if p_start - left >= right - p_end:
                        right = min(right, p_start)
                    else:
                        left = max(left, p_end)
            if right - left >= 0.3:
                cuts.append((left, right))
    cuts.sort()
    budget = length * MAX_CUT_SHARE
    chosen = []
    for left, right in sorted(cuts, key=lambda item: item[1] - item[0], reverse=True):
        if budget < 0.3:
            break
        # A pause longer than the budget is trimmed, not skipped: it is the
        # dead air that most needs cutting. Keep its start, so the line before
        # it still lands, and cut the rest up to the next words.
        left = max(left, right - budget)
        chosen.append((left, right))
        budget -= right - left
    chosen.sort()
    pieces = []
    cursor = 0.0
    for left, right in chosen:
        if left > cursor:
            pieces.append((round(cursor, 3), round(left, 3)))
        cursor = right
    if cursor < length:
        pieces.append((round(cursor, 3), round(length, 3)))
    return pieces or [(0.0, round(length, 3))]


def remap_time(seconds: float, pieces: list[tuple[float, float]]) -> float | None:
    """Clip-relative source time to output time; None when it was cut."""
    offset = 0.0
    for left, right in pieces:
        if left <= seconds <= right:
            return round(offset + seconds - left, 3)
        offset += right - left
    return None


def remap_words(words: list[dict[str, Any]], clip_start: float, pieces: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """Words in output time (still offset by ``clip_start`` so existing writers work)."""
    out = []
    for start, end, token in _words(words):
        mapped_start = remap_time(start - clip_start, pieces)
        mapped_end = remap_time(end - clip_start, pieces)
        if mapped_start is None or mapped_end is None or mapped_end <= mapped_start:
            continue
        out.append({"start": clip_start + mapped_start, "end": clip_start + mapped_end, "word": token})
    return out


def output_length(pieces: list[tuple[float, float]]) -> float:
    return round(sum(right - left for left, right in pieces), 3)


def cut_filter(pieces: list[tuple[float, float]], with_audio: bool) -> str:
    """Filter graph that joins the kept pieces into [cv] (and [ca]).

    Each input stream is referenced once (then split), so later rewrites of
    the first ``[0:v]`` label, such as deinterlacing, still apply to all of it.
    """
    if len(pieces) <= 1:
        return "[0:v]null[cv]" + (";[0:a]anull[ca]" if with_audio else "")
    count = len(pieces)
    parts = ["[0:v]split=" + str(count) + "".join(f"[sv{n}]" for n in range(count))]
    if with_audio:
        parts.append("[0:a]asplit=" + str(count) + "".join(f"[sa{n}]" for n in range(count)))
    joined = ""
    for number, (left, right) in enumerate(pieces):
        parts.append(f"[sv{number}]trim=start={left:.3f}:end={right:.3f},setpts=PTS-STARTPTS[v{number}]")
        joined += f"[v{number}]"
        if with_audio:
            parts.append(f"[sa{number}]atrim=start={left:.3f}:end={right:.3f},asetpts=PTS-STARTPTS[a{number}]")
            joined += f"[a{number}]"
    parts.append(f"{joined}concat=n={count}:v=1:a={1 if with_audio else 0}[cv]" + ("[ca]" if with_audio else ""))
    return ";".join(parts)


# ---------------------------------------------------------------- punch-in


def punch_scale_filter(peak_seconds: float | None, width: int = 1080, height: int = 1920) -> str:
    """A per-frame scale+crop that pushes in once on the peak, about the centre."""
    if peak_seconds is None or peak_seconds < 0:
        return "null"
    rise_end = peak_seconds + PUNCH_RISE
    hold_end = rise_end + PUNCH_HOLD
    fall_end = hold_end + PUNCH_FALL
    amount = PUNCH_ZOOM - 1.0
    # smoothstep(x) = x*x*(3-2x); commas are escaped for the filter graph.
    def smooth(expression: str) -> str:
        return f"(({expression})*({expression})*(3-2*({expression})))"
    rise = smooth(f"(t-{peak_seconds:.3f})/{PUNCH_RISE}")
    fall = smooth(f"(t-{hold_end:.3f})/{PUNCH_FALL}")
    zoom = (
        f"(1+{amount:.3f}*("
        f"between(t,{peak_seconds:.3f},{rise_end:.3f})*{rise}"
        f"+gt(t,{rise_end:.3f})*lte(t,{hold_end:.3f})"
        f"+gt(t,{hold_end:.3f})*lt(t,{fall_end:.3f})*(1-{fall})))"
    ).replace(",", "\\,")
    half = width // 2
    return f"scale=w='2*trunc({half}*{zoom})':h=-2:eval=frame:flags=bicubic,crop={width}:{height}"


# ---------------------------------------------------------------- captions


def emphasis_spans(markers: list[dict[str, Any]], pieces: list[tuple[float, float]]) -> list[tuple[float, float]]:
    spans = []
    for marker in markers or []:
        left = remap_time(float(marker["start"]), pieces)
        right = remap_time(float(marker["end"]), pieces)
        if left is not None and right is not None:
            spans.append((left, right))
    return spans


def emphasise(text: str) -> str:
    """ASS override for a reaction word: warm colour and a small size bump."""
    return f"{{\\c{EMPHASIS_COLOUR}\\fscx112\\fscy112}}{text}{{\\r}}"


@dataclass
class FinishPlan:
    pieces: list[tuple[float, float]]
    peak_output_seconds: float | None
    emphasis: list[tuple[float, float]] = field(default_factory=list)

    @property
    def length(self) -> float:
        return output_length(self.pieces)

    @property
    def has_cuts(self) -> bool:
        return len(self.pieces) > 1

    def recipe(self, source_length: float) -> dict[str, Any]:
        return {
            "version": 1,
            "dead_air_removed_seconds": round(source_length - self.length, 3),
            "kept_pieces": [list(piece) for piece in self.pieces],
            "punch_in_at_seconds": self.peak_output_seconds,
            "punch_in_zoom": PUNCH_ZOOM if self.peak_output_seconds is not None else None,
            "loudness_target_lufs": -14,
            "emphasised_reactions": len(self.emphasis),
        }


def plan_finish(
    video: Path,
    clip_start: float,
    clip_end: float,
    words: list[dict[str, Any]],
    markers: list[dict[str, Any]],
    silences: list[tuple[float, float]] | None = None,
) -> FinishPlan:
    """Decide the dead-air cuts, punch-in and caption emphasis for one clip."""
    if silences is None:
        silences = detect_silences(video, clip_start, clip_end)
    protect = [(float(m["start"]) - 0.5, float(m["end"]) + 1.0) for m in markers or []]
    pieces = keep_segments(clip_start, clip_end, words, silences, protect)
    peak = peak_marker(markers, clip_start, None) if markers else None
    peak_out = remap_time(float(peak["start"]), pieces) if peak else None
    if peak_out is not None:
        peak_out = round(max(0.0, peak_out - 0.1), 3)
    return FinishPlan(pieces, peak_out, emphasis_spans(markers, pieces))
