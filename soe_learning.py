"""Local adaptive clipping preferences for SOE.

This is lightweight online preference learning, not model-weight training.
It starts in GTA mode and stores all feedback locally.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
PROFILE_FILE = ROOT / "review_data" / "clipping_learning.json"
PROFILE_VERSION = 1
MAX_TAG_ADJUSTMENT = 8.0


def _empty_profile() -> dict[str, Any]:
    return {
        "version": PROFILE_VERSION,
        "scope": "gta",
        "feedback_count": 0,
        "tags": {},
        "experiments": [],
        "feedback_by_clip": {},
        "last_updated": None,
    }


def load_profile(path: Path = PROFILE_FILE) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != PROFILE_VERSION:
            return _empty_profile()
        if data.get("scope") != "gta":
            data["scope"] = "gta"
        if not isinstance(data.get("tags"), dict):
            data["tags"] = {}
        if not isinstance(data.get("experiments"), list):
            data["experiments"] = []
        if not isinstance(data.get("feedback_by_clip"), dict):
            data["feedback_by_clip"] = {}
        return data
    except (OSError, json.JSONDecodeError, TypeError):
        return _empty_profile()


def save_profile(profile: dict[str, Any], path: Path = PROFILE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profile["last_updated"] = datetime.now(timezone.utc).isoformat()
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _safe_count(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_tags(tags: list[str]) -> list[str]:
    if not isinstance(tags, list):
        return []
    cleaned = []
    for raw_tag in tags:
        if not str(raw_tag).strip():
            continue
        tag = re.sub(r"[^a-z0-9_-]", "", str(raw_tag).lower())[:48]
        if tag and tag not in cleaned:
            cleaned.append(tag)
        if len(cleaned) >= 12:
            break
    return cleaned


def score_adjustment(tags: list[str], profile: dict[str, Any]) -> tuple[float, list[str]]:
    """Return a small smoothed preference adjustment; sparse feedback has little effect."""
    total_adjustment = 0.0
    evidence: list[str] = []
    stats = profile.get("tags", {})
    for tag in _clean_tags(tags):
        stat = stats.get(tag, {}) if isinstance(stats, dict) else {}
        if not isinstance(stat, dict):
            continue
        positive = _safe_count(stat.get("positive", 0))
        negative = _safe_count(stat.get("negative", 0))
        n = positive + negative
        if n < 2:
            continue
        # Beta(2,2) smoothing prevents a tiny sample from dominating.
        preference = (positive + 2) / (n + 4)
        confidence = n / (n + 8)
        total_adjustment += (preference - 0.5) * 2 * 4.0 * confidence
        evidence.append(tag)
    return max(-MAX_TAG_ADJUSTMENT, min(MAX_TAG_ADJUSTMENT, total_adjustment)), evidence

def record_feedback(tags: list[str], choice: str, reason: str = "",
                    path: Path = PROFILE_FILE, clip_id: str | None = None) -> dict[str, Any]:
    if choice not in {"keep", "reject"}:
        raise ValueError("Feedback choice must be keep or reject.")
    clean_tags = _clean_tags(tags)
    if not clean_tags:
        raise ValueError("No clip style tags were supplied.")

    clip_key = None
    if clip_id is not None:
        clip_key = re.sub(r"[^A-Za-z0-9_-]", "", str(clip_id))[:64]
        if not clip_key:
            raise ValueError("Clip ID is invalid.")

    profile = load_profile(path)
    previous = profile["feedback_by_clip"].get(clip_key) if clip_key else None
    if isinstance(previous, dict):
        if previous.get("choice") == choice and previous.get("tags") == clean_tags:
            adjustment, learned = score_adjustment(clean_tags, profile)
            return {
                "feedback_count": profile["feedback_count"],
                "adjustment": round(adjustment, 2),
                "learned_tags": learned,
                "scope": "gta",
                "duplicate": True,
            }
        # A changed vote replaces the previous contribution instead of counting
        # the same finished clip twice.
        old_choice = previous.get("choice")
        old_key = "positive" if old_choice == "keep" else "negative"
        for tag in previous.get("tags", []):
            stat = profile["tags"].get(tag, {})
            if isinstance(stat, dict):
                stat[old_key] = max(0, _safe_count(stat.get(old_key, 0)) - 1)

    for tag in clean_tags:
        stat = profile["tags"].setdefault(tag, {"positive": 0, "negative": 0})
        if not isinstance(stat, dict):
            stat = {"positive": 0, "negative": 0}
            profile["tags"][tag] = stat
        key = "positive" if choice == "keep" else "negative"
        stat[key] = _safe_count(stat.get(key, 0)) + 1

    if clip_key is None or previous is None:
        profile["feedback_count"] = _safe_count(profile.get("feedback_count", 0)) + 1

    if clip_key:
        profile["feedback_by_clip"][clip_key] = {
            "choice": choice,
            "tags": clean_tags,
            "reason": str(reason)[:240],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    profile["experiments"].append({
        "kind": "creator_feedback",
        "clip_id": clip_key,
        "choice": choice,
        "tags": clean_tags,
        "reason": str(reason)[:240],
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    profile["experiments"] = profile["experiments"][-500:]
    save_profile(profile, path)
    adjustment, learned = score_adjustment(clean_tags, profile)
    return {
        "feedback_count": profile["feedback_count"],
        "adjustment": round(adjustment, 2),
        "learned_tags": learned,
        "scope": "gta",
        "duplicate": False,
    }

def record_analytics(tags: list[str], metrics: dict[str, Any],
                    path: Path = PROFILE_FILE) -> dict[str, Any]:
    """Store creator-owned performance evidence; missing metrics are never treated as zero."""
    allowed = {"engagedViews", "averageViewDuration", "averageViewPercentage",
               "likes", "comments", "shares", "subscribersGained", "views"}
    clean: dict[str, float] = {}
    for key in allowed:
        value = metrics.get(key)
        if value is None:
            continue
        number = float(value)
        if math.isfinite(number) and number >= 0:
            clean[key] = number
    if not clean:
        raise ValueError("No supported, valid YouTube Analytics metrics were supplied.")
    profile = load_profile(path)
    profile["experiments"].append({
        "kind": "youtube_analytics",
        "tags": list(dict.fromkeys(str(t)[:48] for t in tags))[:12],
        "metrics": clean,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    profile["experiments"] = profile["experiments"][-500:]
    save_profile(profile, path)
    return {"stored": True, "metrics": sorted(clean), "scope": "gta",
            "note": "Analytics evidence is stored for comparisons; it is not yet used as a training label until clip-level outcome matching is validated."}


def learning_summary(profile: dict[str, Any] | None = None) -> dict[str, Any]:
    profile = profile or load_profile()
    tags = []
    for tag, stat in profile.get("tags", {}).items():
        positive = max(0, int(stat.get("positive", 0)))
        negative = max(0, int(stat.get("negative", 0)))
        tags.append({"tag": tag, "kept": positive, "rejected": negative,
                     "samples": positive + negative})
    tags.sort(key=lambda x: x["samples"], reverse=True)
    return {"scope": "gta", "feedback_count": int(profile.get("feedback_count", 0)),
            "tags": tags[:20], "last_updated": profile.get("last_updated"),
            "mode": "local_preference_learning"}
