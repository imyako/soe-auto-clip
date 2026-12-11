"""Local adaptive clipping preferences for SOE.

This is lightweight online preference learning, not model-weight training.
It starts in GTA mode and stores all feedback locally.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from soe_paths import ROOT
PROFILE_FILE = ROOT / "review_data" / "clipping_learning.json"
PROFILE_VERSION = 1
MAX_TAG_ADJUSTMENT = 8.0
SNAPSHOT_VERSION = 1
MAX_LEARNING_SNAPSHOTS = 50


def _empty_profile() -> dict[str, Any]:
    return {
        "version": PROFILE_VERSION,
        "scope": "gta",
        "feedback_count": 0,
        "tags": {},
        "experiments": [],
        "feedback_by_clip": {},
        "scan_observations": {},
        "scan_feature_counts": {},
        "scan_count": 0,
        "scan_candidate_count": 0,
        "last_scan_at": None,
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
        if not isinstance(data.get("scan_observations"), dict):
            data["scan_observations"] = {}
        if not isinstance(data.get("scan_feature_counts"), dict):
            data["scan_feature_counts"] = {}
        data.setdefault("scan_count", 0)
        data.setdefault("scan_candidate_count", 0)
        data.setdefault("last_scan_at", None)
        return data
    except (OSError, json.JSONDecodeError, TypeError):
        return _empty_profile()


def save_profile(profile: dict[str, Any], path: Path = PROFILE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profile["last_updated"] = datetime.now(timezone.utc).isoformat()
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _snapshot_root(path: Path = PROFILE_FILE, snapshot_dir: Path | None = None) -> Path:
    return snapshot_dir or (path.parent / "learning_snapshots")


def _write_learning_snapshot(
    profile: dict[str, Any],
    *,
    path: Path = PROFILE_FILE,
    snapshot_dir: Path | None = None,
    label: str = "Manual snapshot",
) -> dict[str, Any]:
    root = _snapshot_root(path, snapshot_dir)
    root.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).isoformat()
    digest_input = json.dumps(profile, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    snapshot_id = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        + "-"
        + hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:10]
    )
    payload = {
        "snapshot_version": SNAPSHOT_VERSION,
        "snapshot_id": snapshot_id,
        "label": str(label or "Manual snapshot")[:100],
        "created_at": created_at,
        "profile": profile,
    }
    destination = root / f"{snapshot_id}.json"
    temp = destination.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(destination)

    snapshots = sorted(root.glob("*.json"), key=lambda item: item.name, reverse=True)
    for stale in snapshots[MAX_LEARNING_SNAPSHOTS:]:
        try:
            stale.unlink()
        except OSError:
            pass
    return {
        "snapshot_id": snapshot_id,
        "label": payload["label"],
        "created_at": created_at,
        "feedback_count": _safe_count(profile.get("feedback_count")),
        "tag_count": len(profile.get("tags", {})) if isinstance(profile.get("tags"), dict) else 0,
    }


def create_learning_snapshot(
    path: Path = PROFILE_FILE,
    snapshot_dir: Path | None = None,
    label: str = "Manual snapshot",
) -> dict[str, Any]:
    """Save a versioned local copy of the GTA creator-preference profile."""
    return _write_learning_snapshot(
        load_profile(path),
        path=path,
        snapshot_dir=snapshot_dir,
        label=label,
    )


def list_learning_snapshots(
    path: Path = PROFILE_FILE,
    snapshot_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Return safe snapshot metadata only; profile contents remain local."""
    root = _snapshot_root(path, snapshot_dir)
    if not root.is_dir():
        return []
    results = []
    for file_path in sorted(root.glob("*.json"), key=lambda item: item.name, reverse=True):
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
            profile = payload.get("profile") if isinstance(payload, dict) else None
            snapshot_id = str(payload.get("snapshot_id") or "") if isinstance(payload, dict) else ""
            if (
                payload.get("snapshot_version") != SNAPSHOT_VERSION
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", snapshot_id)
                or not isinstance(profile, dict)
            ):
                continue
            results.append({
                "snapshot_id": snapshot_id,
                "label": str(payload.get("label") or "Snapshot")[:100],
                "created_at": str(payload.get("created_at") or ""),
                "feedback_count": _safe_count(profile.get("feedback_count")),
                "tag_count": len(profile.get("tags", {})) if isinstance(profile.get("tags"), dict) else 0,
            })
        except (OSError, json.JSONDecodeError, TypeError, AttributeError):
            continue
    return results[:MAX_LEARNING_SNAPSHOTS]


def restore_learning_snapshot(
    snapshot_id: str,
    path: Path = PROFILE_FILE,
    snapshot_dir: Path | None = None,
) -> dict[str, Any]:
    """Restore one validated local snapshot after creating an automatic recovery point."""
    key = str(snapshot_id or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key):
        raise ValueError("Snapshot ID is invalid.")
    root = _snapshot_root(path, snapshot_dir)
    source = root / f"{key}.json"
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FileNotFoundError("That learning snapshot no longer exists.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("That learning snapshot could not be read.") from exc

    profile = payload.get("profile") if isinstance(payload, dict) else None
    if (
        not isinstance(payload, dict)
        or payload.get("snapshot_version") != SNAPSHOT_VERSION
        or payload.get("snapshot_id") != key
        or not isinstance(profile, dict)
        or profile.get("version") != PROFILE_VERSION
        or profile.get("scope") != "gta"
        or not isinstance(profile.get("tags"), dict)
        or not isinstance(profile.get("feedback_by_clip"), dict)
    ):
        raise ValueError("That snapshot is invalid or is not a compatible GTA learning profile.")

    recovery = _write_learning_snapshot(
        load_profile(path),
        path=path,
        snapshot_dir=root,
        label="Automatic recovery point before rollback",
    )
    save_profile(dict(profile), path)
    return {
        "restored_snapshot_id": key,
        "recovery_snapshot_id": recovery["snapshot_id"],
        "feedback_count": _safe_count(profile.get("feedback_count")),
        "tag_count": len(profile.get("tags", {})),
    }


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

def infer_candidate_tags(candidate: dict[str, Any]) -> list[str]:
    """Infer cautious editorial/topic features from metadata visible at scan time."""
    text = " ".join(str(candidate.get(key) or "") for key in ("title", "description", "query")).lower()
    tags = candidate.get("style_tags") if isinstance(candidate.get("style_tags"), list) else []
    rules = {
        "funny": ("funny", "lol", "lmao", "haha", "hilarious", "bruh"),
        "reaction": ("reaction", "reacts", "no way", "oh my god", "bro", "wait"),
        "surprise": ("surprise", "unexpected", "insane", "unbelievable"),
        "story": ("story", "storyline", "mission", "turns out"),
        "clutch": ("clutch", "last second", "barely", "close call", "saved"),
        "fail": ("fail", "failed", "died", "crash", "mistake", "missed"),
        "rage": ("rage", "angry", "mad", "furious"),
        "suspense": ("suspense", "wait for it", "almost", "chase", "escape"),
        "high_energy": ("chaos", "intense", "crazy", "wild", "fight", "shootout"),
        "roleplay": ("roleplay", "role play", " rp "),
        "discovery": ("secret", "easter egg", "hidden", "discovered"),
        "heist": ("heist", "robbery", "bank job"),
    }
    for tag, terms in rules.items():
        if any(term in text for term in terms):
            tags.append(tag)
    try:
        duration = float(candidate.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if 0 < duration <= 60:
        tags.append("short_form")
    elif duration > 60:
        tags.append("long_form")
    platform = str(candidate.get("platform") or "").casefold()
    if platform == "youtube":
        tags.append("youtube_source")
    elif platform == "twitch":
        tags.append("twitch_source")
    return _clean_tags(tags)


def record_scan_observations(
    candidates: list[dict[str, Any]], path: Path = PROFILE_FILE
) -> dict[str, Any]:
    """Record scan exposure separately; seeing a video is never a positive vote."""
    profile = load_profile(path)
    observations = profile["scan_observations"]
    feature_counts = profile["scan_feature_counts"]
    now = datetime.now(timezone.utc).isoformat()
    observed = 0
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        clip_id = str(candidate.get("id") or candidate.get("external_id") or "").strip()[:100]
        if not clip_id:
            continue
        tags = infer_candidate_tags(candidate)
        previous = observations.get(clip_id, {})
        if not isinstance(previous, dict):
            previous = {}
        observations[clip_id] = {
            "title": str(candidate.get("title") or "")[:180],
            "creator": str(candidate.get("creator") or candidate.get("broadcaster_name") or "")[:100],
            "platform": str(candidate.get("platform") or "")[:24],
            "tags": tags,
            "seen_count": _safe_count(previous.get("seen_count")) + 1,
            "first_seen": previous.get("first_seen") or now,
            "last_seen": now,
            "trend_score": max(0.0, min(100.0, float(candidate.get("trend_score") or 0))),
        }
        for tag in tags:
            stat = feature_counts.setdefault(tag, {"seen": 0})
            if not isinstance(stat, dict):
                stat = {"seen": 0}
                feature_counts[tag] = stat
            stat["seen"] = _safe_count(stat.get("seen")) + 1
        observed += 1
    while len(observations) > 1000:
        observations.pop(next(iter(observations)), None)
    profile["scan_count"] = _safe_count(profile.get("scan_count")) + 1
    profile["scan_candidate_count"] = _safe_count(profile.get("scan_candidate_count")) + observed
    profile["last_scan_at"] = now
    profile["experiments"].append({"kind": "scan_observation", "candidate_count": observed, "created_at": now})
    profile["experiments"] = profile["experiments"][-500:]
    save_profile(profile, path)
    return {
        "scan_count": profile["scan_count"],
        "candidates_observed": observed,
        "unique_candidates_observed": len(observations),
        "features_observed": len(feature_counts),
        "last_scan_at": now,
    }


def personalize_scan_candidates(
    candidates: list[dict[str, Any]], profile: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Use creator Keep/Reject history to make small, evidence-gated scan adjustments."""
    active_profile = profile or load_profile()
    ranked: list[dict[str, Any]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        item = dict(candidate)
        tags = infer_candidate_tags(item)
        adjustment, evidence = score_adjustment(tags, active_profile)
        base = max(0.0, min(100.0, float(item.get("trend_score") or 0)))
        item["learning_tags"] = tags
        item["learning_adjustment"] = round(adjustment, 2)
        item["learning_evidence"] = evidence
        item["personalized_score"] = round(max(0.0, min(100.0, base + adjustment)), 1)
        ranked.append(item)
    ranked.sort(key=lambda row: (
        row.get("personalized_score", 0),
        row.get("views_per_hour") or 0,
        row.get("views") or row.get("view_count") or 0,
    ), reverse=True)
    return ranked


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
    if _safe_count(profile.get("feedback_count")) == 0 and not list_learning_snapshots(path=path):
        _write_learning_snapshot(
            profile,
            path=path,
            label="Initial empty learning profile",
        )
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
    create_learning_snapshot(
        path=path,
        label="Automatic backup after creator review",
    )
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



MIN_HOLDOUT_TRAIN_VOTES = 8
MIN_HOLDOUT_TEST_VOTES = 4
MAX_EVALUATION_VOTES = 500


def evaluate_preferences(profile: dict[str, Any]) -> dict[str, Any]:
    """Compare preference-only ranking to neutral on later explicit clip votes.

    Rebuild tag counts from earlier votes, not the live profile (which has seen
    the holdout). Model decisions, scan impressions and analytics aren't labels.
    """
    votes: list[tuple[datetime, str, list[str]]] = []
    feedback = profile.get("feedback_by_clip", {})
    for vote in feedback.values() if isinstance(feedback, dict) else ():
        if not isinstance(vote, dict) or vote.get("choice") not in {"keep", "reject"}:
            continue
        tags = _clean_tags(vote.get("tags"))
        try:
            timestamp = datetime.fromisoformat(str(vote.get("updated_at") or ""))
        except ValueError:
            continue
        if tags and timestamp.utcoffset() is not None:
            votes.append((timestamp, vote["choice"], tags))

    votes = sorted(votes, key=lambda vote: vote[0])[-MAX_EVALUATION_VOTES:]
    holdout_size = max(MIN_HOLDOUT_TEST_VOTES, (len(votes) + 4) // 5)
    cutoff = max(0, len(votes) - holdout_size)
    # A batch with an identical timestamp belongs to one side of the boundary.
    while cutoff > 0 and votes[cutoff - 1][0] == votes[cutoff][0]:
        cutoff -= 1
    train, holdout = votes[:cutoff], votes[cutoff:]
    train_kept = sum(choice == "keep" for _, choice, _ in train)
    held_kept = sum(choice == "keep" for _, choice, _ in holdout)
    held_rejected = len(holdout) - held_kept
    result = {
        "method": "chronological_explicit_clip_votes",
        "status": "collecting_feedback",
        "eligible_votes": len(votes),
        "training_votes": len(train),
        "holdout_kept": held_kept,
        "holdout_rejected": held_rejected,
        "neutral_pairwise_score": 0.5,
        "preference_pairwise_score": None,
        "delta_vs_neutral": None,
    }
    if (
        len(train) < MIN_HOLDOUT_TRAIN_VOTES
        or len(holdout) < MIN_HOLDOUT_TEST_VOTES
        or not (0 < train_kept < len(train))
        or not held_kept
        or not held_rejected
    ):
        return result

    counts: dict[str, dict[str, int]] = {}
    for _, choice, tags in train:
        for tag in tags:
            stat = counts.setdefault(tag, {"positive": 0, "negative": 0})
            stat["positive" if choice == "keep" else "negative"] += 1

    kept, rejected = [], []
    for _, choice, tags in holdout:
        adjustment, _ = score_adjustment(tags, {"tags": counts})
        (kept if choice == "keep" else rejected).append(round(adjustment, 2))
    points = sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in kept for b in rejected)
    score = points / (len(kept) * len(rejected))
    return {
        **result,
        "status": "measured",
        "preference_pairwise_score": round(score, 4),
        "delta_vs_neutral": round(score - 0.5, 4),
    }


def learning_summary(profile: dict[str, Any] | None = None) -> dict[str, Any]:
    profile = profile or load_profile()
    tags = []
    for tag, stat in profile.get("tags", {}).items():
        positive = max(0, int(stat.get("positive", 0)))
        negative = max(0, int(stat.get("negative", 0)))
        tags.append({"tag": tag, "kept": positive, "rejected": negative,
                     "samples": positive + negative})
    tags.sort(key=lambda x: x["samples"], reverse=True)
    scan_features = []
    for tag, stat in profile.get("scan_feature_counts", {}).items():
        seen = _safe_count(stat.get("seen")) if isinstance(stat, dict) else 0
        scan_features.append({"tag": tag, "seen": seen})
    scan_features.sort(key=lambda row: row["seen"], reverse=True)
    return {
        "scope": "gta", "feedback_count": int(profile.get("feedback_count", 0)),
        "tags": tags[:20], "scan_count": _safe_count(profile.get("scan_count")),
        "scan_candidate_count": _safe_count(profile.get("scan_candidate_count")),
        "unique_candidates_observed": len(profile.get("scan_observations", {})),
        "scan_features": scan_features[:12], "last_scan_at": profile.get("last_scan_at"),
        "last_updated": profile.get("last_updated"),
        "mode": "scan_exposure_plus_local_preference_learning",
        "evaluation": evaluate_preferences(profile),
        "learning_note": "Only explicit Keep/Reject changes preference rankings. Scans and analytics are recorded separately. Evaluation measures preference ranking, not creator-reaction accuracy.",
    }
