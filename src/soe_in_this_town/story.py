"""Town-rule stories written by the local Ollama model, checked before use."""
from __future__ import annotations

import json
import re
from typing import Any, Callable

STYLES = ("suburb", "downtown", "farm", "beach")
SHOTS = ("aerial", "street", "house", "bedroom", "crowd", "closeup")
TIMES = ("day", "night")
MIN_BEATS, MAX_BEATS = 5, 12
LINE_LIMIT = 220
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)

PROMPT = """You write narration for a 45 to 75 second vertical video in the "In This Town" style.
The whole story hangs on ONE strange rule that everyone in a small Roblox town must follow.
Story shape: open with "In this town, <the rule>." Then show what daily life is like under the rule,
introduce the narrator ("I", first person) and why the rule matters to them, build a conflict
where the rule is tested or broken, and end on a twist or cliffhanger.
Use short, simple, spoken sentences. Keep it family friendly: no gore, no real people or brands.
{idea}
Pick the town style that suits the rule: suburb, downtown, farm or beach.
For each beat pick a camera shot: aerial (town from above), street (narrator on a road),
house (narrator in front of a house), bedroom (narrator inside a bedroom), crowd (narrator with
townspeople) or closeup (narrator's face). Pick time "day" or "night" for each beat.
Return JSON only:
{{"title": str (max 70 chars), "rule": str (max 90 chars), "town_style": str,
"beats": [{{"line": str (1-2 sentences, max 30 words), "shot": str, "time": str}}] (7 to 10 beats)}}
"""


def _clean(value: Any, limit: int) -> str:
    text = URL_RE.sub("", str(value or ""))
    text = " ".join(text.split()).strip(" \"'")
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.-") + "…"
    return text


def validate_story(raw: Any) -> dict[str, Any] | None:
    """Accept only a well-formed, bounded story from a model or the editor; otherwise None."""
    if isinstance(raw, str):
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return None
        try:
            raw = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, dict):
        return None
    rule = _clean(raw.get("rule"), 120)
    beats: list[dict[str, str]] = []
    for item in raw.get("beats") or []:
        if not isinstance(item, dict):
            continue
        line = _clean(item.get("line"), LINE_LIMIT)
        if len(line) < 3:
            continue
        shot = str(item.get("shot") or "").strip().lower()
        time = str(item.get("time") or "").strip().lower()
        beats.append({
            "line": line,
            "shot": shot if shot in SHOTS else SHOTS[len(beats) % len(SHOTS)],
            "time": time if time in TIMES else "day",
        })
    beats = beats[:MAX_BEATS]
    if not rule or len(beats) < MIN_BEATS:
        return None
    style = str(raw.get("town_style") or "").strip().lower()
    title = _clean(raw.get("title"), 80) or _clean("In This Town, " + rule, 80)
    return {"title": title, "rule": rule, "town_style": style if style in STYLES else "suburb", "beats": beats}


def edit_story(story: dict[str, Any], text: str, title: str | None = None,
               style: str | None = None) -> dict[str, Any]:
    """Apply the creator's edited lines (one beat per line), keeping each beat's shot where it can."""
    lines = [line for line in (text or "").splitlines() if line.strip()]
    old = story.get("beats") or []
    beats = []
    for index, line in enumerate(lines):
        base = old[index] if index < len(old) else {"shot": SHOTS[index % len(SHOTS)], "time": "day"}
        beats.append({**base, "line": line})
    edited = validate_story({**story, "beats": beats, "title": title or story.get("title"),
                             "town_style": style or story.get("town_style")})
    if not edited:
        raise ValueError(f"Keep between {MIN_BEATS} and {MAX_BEATS} lines, one per beat.")
    return edited


def write_story(idea: str, ask: Callable[[str], str]) -> dict[str, Any]:
    """Ask the local model for a story, retrying once on a malformed answer."""
    idea = _clean(idea, 200)
    prompt = PROMPT.format(idea=f"Base the rule on this idea: {idea}" if idea else
                           "Invent an original, surprising rule nobody has used before.")
    for _ in range(2):
        story = validate_story(ask(prompt))
        if story:
            return story
    raise RuntimeError("The local AI didn't return a usable story. Try again or change the idea.")
