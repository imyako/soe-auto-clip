"""AI-written titles and captions for finished SOE clips.

Fully local: copy is written by the same local Ollama model SOE already uses
for visual review, so it costs nothing and nothing leaves the device.

Every AI result is grounded and checked: it may only use the clip's transcript,
source title and style tags, URLs are stripped, lengths are capped, and any
failure falls back to SOE's template metadata so a scan never stalls on copy.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any
from urllib.error import URLError

from soe_paths import ROOT

SETTINGS_FILE = ROOT / "review_data" / "ai_settings.json"
DEFAULT_AI_SETTINGS: dict[str, Any] = {"write_copy": True}
TITLE_LIMIT = 100
CAPTION_LIMIT = 300
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
HASHTAG_RE = re.compile(r"^#[A-Za-z0-9_]{2,30}$")

PROMPT = """You write short-form video copy for a gaming clip.
Use ONLY facts in the transcript, source title and tags below. Do not invent
events, names, quotes or claims. No clickbait that the clip doesn't deliver,
no links, and at most one emoji.
Return JSON only: {{"title": str (max 70 chars, hooky but truthful),
"caption": str (1-2 sentences, max 200 chars), "hashtags": [3 hashtags]}}.

Topic: {topic}
Source title: {source_title}
Style tags: {tags}
Transcript: {transcript}
"""


def normalize_ai_settings(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("AI settings must be an object.")
    write_copy = value.get("write_copy", True)
    if not isinstance(write_copy, bool):
        raise ValueError("AI titles must be on or off.")
    return {"write_copy": write_copy}


def load_ai_settings(path: Path | None = None) -> dict[str, Any]:
    try:
        return normalize_ai_settings(json.loads(Path(path or SETTINGS_FILE).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValueError):
        return dict(DEFAULT_AI_SETTINGS)


def save_ai_settings(value: Any, path: Path | None = None) -> dict[str, Any]:
    settings = normalize_ai_settings(value)
    target = Path(path or SETTINGS_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(target)
    return settings


def _clean(text: Any, limit: int) -> str:
    value = URL_RE.sub("", str(text or ""))
    value = " ".join(value.split()).strip(" \"'")
    if len(value) > limit:
        value = value[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.-") + "…"
    return value


def validate_copy(raw: Any) -> dict[str, Any] | None:
    """Accept only well-formed, bounded copy from a model; otherwise None."""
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
    title = _clean(raw.get("title"), TITLE_LIMIT)
    caption = _clean(raw.get("caption"), CAPTION_LIMIT)
    if len(title) < 4 or not caption:
        return None
    hashtags: list[str] = []
    for tag in raw.get("hashtags") or []:
        tag = "#" + str(tag).strip().lstrip("#").replace(" ", "")
        if HASHTAG_RE.match(tag) and tag.casefold() not in {h.casefold() for h in hashtags}:
            hashtags.append(tag)
    return {"title": title, "caption": caption, "hashtags": hashtags[:3]}


def _ask_local(prompt: str) -> str:
    url = os.environ.get("SOE_OLLAMA_URL", "http://localhost:11434/api/generate")
    model = os.environ.get("SOE_OLLAMA_MODEL", "qwen3.5:9b")
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json",
                       "think": False, "options": {"temperature": 0.6}}).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return str(json.loads(response.read().decode("utf-8")).get("response") or "")


def write_clip_copy(*, transcript: str, source_title: str, style_tags: list[str] | None,
                    topic: str = "GTA 6", settings: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return local AI copy {title, caption, hashtags, provider} or None to use the template."""
    settings = settings or load_ai_settings()
    if not settings.get("write_copy", True):
        return None
    if not (transcript or source_title):
        return None
    prompt = PROMPT.format(
        topic=_clean(topic, 40), source_title=_clean(source_title, 180),
        tags=", ".join(str(t) for t in (style_tags or [])[:8]), transcript=_clean(transcript, 2500),
    )
    try:
        copy = validate_copy(_ask_local(prompt))
    except (URLError, OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        copy = None
    return {**copy, "provider": "local"} if copy else None
