"""Conservative, evidence-bounded duration proposals for GTA local edits."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math
import re
from typing import Iterable

MIN_SECONDS = 12.0
PREFERRED_MIN = 20.0
PREFERRED_MAX = 45.0
HOOK = re.compile(r"\b(?:watch (?:this|what)|look at (?:this|that)|wait for it|can (?:i|we)|"
                  r"let(?:'s| us) see|here we go|if we can|i(?:'m| am) about to)\b", re.I)
OUTCOME = re.compile(r"\b(?:we (?:actually )?did it|i (?:actually )?did it|there (?:it is|we go)|"
                     r"we made it|i made it|got (?:him|her|it|them)|"
                     r"that was close|we won|we lost|i missed|i got out|we got out|it broke|"
                     r"we escaped|i escaped|mission complete|finally (?:made it|got it|escaped))\b", re.I)
UNCERTAIN = re.compile(r"\b(?:almost|nearly|not yet|maybe|might|probably|i think|if|hopefully)\b", re.I)
PENDING_END = re.compile(r"(?:\b(?:and then|because|so now|if we|i(?:'m| am) about to|"
                         r"wait for it|watch what happens)|\b(?:and|or|but|the|to))\s*$", re.I)
TERMINAL = re.compile(r"[.!?][\"'”’)]*$")
ABBREVIATION = re.compile(r"\b(?:mr|mrs|ms|dr|st|vs|etc|[a-z])\.[\"'”’)]*$", re.I)


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class DurationPlan:
    start: float
    end: float
    transcript: str


@dataclass(frozen=True)
class DurationDecision:
    plan: DurationPlan | None = None
    incomplete_ending: bool = False


class WordTimeline:
    """Index once so duration planning doesn't rescan a multi-hour recording."""
    def __init__(self, rows: Iterable[dict]) -> None:
        words = []
        for row in rows:
            try:
                left, right = float(row["start"]), float(row["end"])
                text = str(row.get("word") or "").strip()
            except (KeyError, TypeError, ValueError):
                continue
            if text and math.isfinite(left) and math.isfinite(right) and 0 <= left < right:
                words.append(Word(left, right, text))
        self.words = sorted(words, key=lambda word: (word.start, word.end))
        self.starts = [word.start for word in self.words]
        self.max_ends = []
        for word in self.words:
            self.max_ends.append(max(word.end, self.max_ends[-1]) if self.max_ends else word.end)

    def intersect(self, start: float, end: float) -> list[Word]:
        first = bisect_right(self.max_ends, start)
        last = bisect_left(self.starts, end)
        return [word for word in self.words[first:last] if word.end > start]


def _phrase(words: list[Word]) -> str:
    return " ".join(word.text for word in words).replace("’", "'")


def _sentences(words: list[Word]):
    start = 0
    for index, word in enumerate(words):
        if TERMINAL.search(word.text) and not ABBREVIATION.search(word.text):
            yield start, index, _phrase(words[start:index + 1])
            start = index + 1


def plan_duration(
    start: float, end: float, timeline: WordTimeline,
    reaction_intervals: Iterable[tuple[float, float]], cuts: Iterable[float],
) -> DurationDecision:
    """Propose only a full hook/reaction/outcome, never pad to reach a target.

    Timing comes from source words and optionally a corroborating cut after
    the completed outcome. This is a proposal, not a verified content verdict.
    """
    words = timeline.intersect(start, end + 1.0)
    local = [word for word in words if word.start < end]
    beats = [(left, right) for left, right in reaction_intervals if start <= left < right <= end]
    if not local or not beats:
        return DurationDecision()

    # Detect an explicit dangling phrase or a plainly split active word at the
    # end of the original. Missing punctuation alone is not proof of truncation.
    tail = local[-1]
    trailing = _phrase(local[-4:]).rstrip(".!?")
    reaction_finished = min(right for _, right in beats)
    incomplete = (
        tail.start >= reaction_finished - 0.1 and
        (tail.start + 0.07 < end < tail.end - 0.07
         or (end - tail.end <= 0.5 and PENDING_END.search(trailing) is not None))
    )

    sentences = list(_sentences(words))
    hooks = [(first, last) for first, last, text in sentences if HOOK.search(text)]
    proposals: list[tuple[float, DurationPlan]] = []
    for h0, h1 in hooks:
        hook = words[h0]
        if hook.start < start or words[h1].end - hook.start > 9.0:
            continue
        prior_end = words[h0 - 1].end if h0 else start
        if prior_end > hook.start:
            continue
        left = round(max(start, prior_end, hook.start - 0.22), 3)
        for first, last, outcome in sentences:
            if first <= h1 or not OUTCOME.search(outcome) or UNCERTAIN.search(outcome):
                continue
            finish = words[last].end
            if finish + 0.12 > end:
                continue
            # If another complete setup intervenes before the first reaction,
            # prefer its own window rather than attach an unrelated hook.
            valid = any(
                words[h1].end + 0.20 <= reaction_left < reaction_right <= finish
                and not any(h1 < newer < first and words[newer].start < reaction_left for newer, _ in hooks)
                and finish - reaction_right <= 24.0
                for reaction_left, reaction_right in beats
            )
            if not valid:
                continue
            next_start = words[last + 1].start if last + 1 < len(words) else end
            safe_cuts = [cut for cut in cuts if finish + 0.18 <= cut <= min(finish + 0.65, next_start, end)]
            pause = next_start - finish
            if pause < 0.42 and not safe_cuts:
                continue
            right = round(min(end, next_start - 0.08, (min(safe_cuts) - 0.05) if safe_cuts else finish + 0.33), 3)
            duration = right - left
            if not (left >= start and right <= end and right >= finish + 0.12 and duration >= MIN_SECONDS):
                continue
            if left - start < 0.35 and end - right < 0.35:
                continue  # already ends naturally; no redundant AI review
            if any(word.start < left - 0.002 or word.end > right + 0.002 for word in timeline.intersect(left, right)):
                continue
            # A near-target span is a search preference only. Keep all bounds
            # from narrative evidence; never add time to get into this band.
            distance = max(PREFERRED_MIN - duration, 0.0, duration - PREFERRED_MAX)
            proposals.append((distance, DurationPlan(left, right, _phrase(words[h0:last + 1]))))
            break  # stop at the first evidenced resolution for this hook
    if not proposals:
        return DurationDecision(incomplete_ending=incomplete)
    _, best = min(proposals, key=lambda item: (item[0], item[1].end - item[1].start, item[1].start))
    return DurationDecision(best, incomplete)
