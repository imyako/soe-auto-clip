"""Grounded publishing metadata and discovery-trend helpers for SOE."""
from __future__ import annotations

import html
import re
import statistics
from collections import defaultdict
from typing import Any

STOP_WORDS = {
    "the", "and", "for", "with", "this", "that", "from", "into", "when", "what",
    "why", "how", "you", "your", "they", "them", "then", "just", "really", "very",
    "was", "were", "are", "is", "it", "its", "but", "not", "have", "has", "had",
    "gta", "grand", "theft", "auto", "vi", "6", "gaming", "game", "video",
}
TAG_LIMIT = 15
TAG_CHAR_LIMIT = 30
TAG_TOTAL_LIMIT = 500
TITLE_LIMIT = 100
DESCRIPTION_LIMIT = 5000


def clean_text(value: Any, limit: int = 4000) -> str:
    value = html.unescape(str(value or ""))
    value = re.sub(r"https?://\S+", "", value)
    return re.sub(r"\s+", " ", value).strip()[:limit]


def tokens(value: str) -> list[str]:
    return [w.casefold() for w in re.findall(r"[\w']+", value, flags=re.UNICODE)
            if len(w) >= 3 and w.casefold() not in STOP_WORDS]


def _summary(transcript: str, limit: int = 240) -> str:
    text = clean_text(transcript, 3000)
    if not text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentences[:2]).strip()[:limit].rstrip(" ,;:-")


def build_publish_package(
    *, source_title: str = "", transcript: str = "", style_tags: list[str] | None = None,
    source_url: str = "", creator: str = "", topic: str = "GTA 6",
    clip_duration: float | None = None, platform: str = "YouTube",
) -> dict[str, Any]:
    """Create conservative, clip-specific metadata from evidence in the source."""
    try:
        from soe_skills import load_skill
        metadata_skill = load_skill("metadata-packager")
        rights_skill = load_skill("rights-and-publishing")
        applied_skills = ["metadata-packager", "rights-and-publishing"]
    except (ImportError, OSError, ValueError, FileNotFoundError):
        metadata_skill = rights_skill = ""
        applied_skills = []
    source_title = clean_text(source_title, 180)
    transcript = clean_text(transcript, 4000)
    creator = clean_text(creator, 100)
    topic = clean_text(topic, 40) or "Gaming"
    tags_in = [clean_text(tag, 40).lower() for tag in (style_tags or []) if clean_text(tag, 40)]
    base_title = source_title or _summary(transcript, 84) or f"{topic} highlight"
    title = base_title.strip(" -|•")
    if len(title) > TITLE_LIMIT:
        title = title[:TITLE_LIMIT - 1].rsplit(" ", 1)[0].rstrip(" -|") + "…"
    summary = _summary(transcript)
    description_parts = []
    if summary:
        description_parts.append(summary)
    elif source_title:
        description_parts.append(f"A short {topic} moment: {source_title}.")
    else:
        description_parts.append(f"A selected {topic} highlight.")
    description_parts.append("Edited with SOE — Stream Optimization Engine.")
    if creator or source_url:
        attribution = "Source"
        if creator:
            attribution += f": {creator}"
        if source_url:
            attribution += f" · {source_url}"
        description_parts.append(attribution)
    description_parts.append(
        "Source use and music rights must be confirmed before public release."
    )
    hashtags = ["#GTA6", "#GamingShorts"]
    hashtag_map = {
        "funny": "#FunnyGaming", "reaction": "#GamerReaction",
        "clutch": "#GamingClutch", "fail": "#GamingFails",
        "roleplay": "#GamingRoleplay", "discovery": "#GamingDiscoveries",
    }
    for tag in tags_in:
        candidate = hashtag_map.get(tag)
        if candidate and candidate not in hashtags:
            hashtags.append(candidate)
        if len(hashtags) >= 3:
            break
    description_parts.append(" ".join(hashtags[:3]))
    description = "\n\n".join(description_parts)[:DESCRIPTION_LIMIT]

    candidates = [topic, "Grand Theft Auto VI", "GTA 6", "gaming highlights", "gaming clips"]
    synonyms = {
        "funny": "funny gaming", "reaction": "streamer reaction",
        "clutch": "gaming clutch", "fail": "gaming fail",
        "rage": "streamer rage", "suspense": "gameplay moment",
        "story": "gaming story", "roleplay": "GTA roleplay",
        "discovery": "GTA secrets", "high_energy": "intense gameplay",
    }
    candidates.extend(synonyms[tag] for tag in tags_in if tag in synonyms)
    candidates.extend(tokens(source_title)[:5])
    candidates.extend(tokens(transcript)[:5])
    tags: list[str] = []
    used_chars = 0
    for raw in candidates:
        tag = clean_text(raw, TAG_CHAR_LIMIT).strip(" #,.-")
        if not tag or tag.casefold() in {t.casefold() for t in tags}:
            continue
        cost = len(tag) + (1 if tags else 0)
        if len(tags) >= TAG_LIMIT or used_chars + cost > TAG_TOTAL_LIMIT:
            continue
        tags.append(tag)
        used_chars += cost
    return {
        "title": title,
        "description": description,
        "tags": tags,
        "hashtags": hashtags[:3],
        "category_id": "20",
        "language": "en",
        "platform": platform,
        "metadata_source": "grounded_local_generator",
        "skills_applied": applied_skills,
        "rights_review_required": bool(source_url),
        "rights_confirmed": False,
        "qa": {
            "title_within_limit": len(title) <= TITLE_LIMIT,
            "description_within_limit": len(description) <= DESCRIPTION_LIMIT,
            "tag_count": len(tags),
            "tag_characters": used_chars,
            "has_source_attribution": bool(creator or source_url),
            "requires_rights_confirmation": bool(source_url and creator),
            "notes": [
                "Metadata is generated from source title/transcript and style tags; verify before publishing.",
                "Tags are supplementary; use a truthful title, description and representative cover.",
                "Third-party source rights are not inferred from a public URL or attribution.",
            ],
        },
    }


def apply_ai_copy(package: dict[str, Any], copy: dict[str, Any] | None) -> dict[str, Any]:
    """Overlay checked AI title/caption/hashtags on a template package, keeping attribution."""
    if not copy:
        return package
    result = dict(package)
    result["title"] = clean_text(copy.get("title"), TITLE_LIMIT) or package["title"]
    hashtags = [h for h in copy.get("hashtags") or [] if h] or package.get("hashtags") or []
    parts = str(package.get("description") or "").split("\n\n")
    # Template layout: summary, SOE credit, optional attribution, rights note, hashtags.
    body = [clean_text(copy.get("caption"), 300)] + [p for p in parts[1:-1]] + [" ".join(hashtags[:3])]
    result["description"] = "\n\n".join(part for part in body if part)[:DESCRIPTION_LIMIT]
    result["hashtags"] = hashtags[:3]
    result["caption"] = clean_text(copy.get("caption"), 300)
    result["metadata_source"] = f"ai_{copy.get('provider') or 'local'}_checked"
    return result


def analyze_trends(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize observed content clusters; no unsupported extrapolation."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        if not isinstance(item, dict):
            continue
        tags = item.get("style_tags") or item.get("learning_tags") or []
        if not tags:
            tags = tokens(clean_text(item.get("title", ""), 180))[:4]
        for tag in tags:
            tag = clean_text(tag, 40).lower()
            if tag:
                groups[tag].append(item)
    trends = []
    for topic, rows in groups.items():
        unique = {clean_text(row.get("creator") or row.get("channel") or "unknown").casefold()
                  for row in rows}
        velocities = []
        ages = []
        for row in rows:
            try:
                velocity = float(row.get("views_per_hour"))
                if velocity >= 0:
                    velocities.append(velocity)
            except (TypeError, ValueError):
                pass
            age = row.get("published_at") or row.get("upload_date")
            if age:
                ages.append(str(age))
        confidence = "high" if len(rows) >= 10 and len(unique) >= 5 else (
            "medium" if len(rows) >= 5 and len(unique) >= 3 else "low"
        )
        trends.append({
            "topic": topic, "sample_size": len(rows), "independent_creators": len(unique),
            "median_views_per_hour": round(statistics.median(velocities), 1) if velocities else None,
            "observed_upload_dates": sorted(ages)[-5:],
            "confidence": confidence,
            "suggested_angles": [
                f"Build an original breakdown of why the {topic} moment works, with fresh commentary.",
                f"Compare different creators' approaches to {topic} without copying their edits.",
                f"Use {topic} as a prompt for a new challenge, explanation, or audience question.",
            ],
            "examples": [
                {"title": clean_text(row.get("title"), 120), "url": str(row.get("url") or "")}
                for row in rows[:3]
            ],
        })
    trends.sort(key=lambda row: (row["independent_creators"], row["sample_size"],
                                 row["median_views_per_hour"] or 0), reverse=True)
    try:
        from soe_skills import load_skill
        trend_skill_loaded = bool(load_skill("trend-analyzer"))
    except (ImportError, OSError, ValueError, FileNotFoundError):
        trend_skill_loaded = False
    return {
        "topics": trends[:12],
        "sample_size": len(items),
        "skill_loaded": trend_skill_loaded,
        "note": "Trend confidence describes observed sample breadth, not predicted future views.",
    }
