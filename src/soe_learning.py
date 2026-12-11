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
        "agent_predictions": {},
        "agent_metrics": {},
        "agent_feedback_by_clip": {},
        "agent_learning_examples": {},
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
        for key in ("agent_predictions", "agent_metrics", "agent_feedback_by_clip", "agent_learning_examples"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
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



def _agent_identity(agent_id: Any, model: Any) -> tuple[str, str, str] | None:
    role = re.sub(r"[^A-Za-z0-9_-]", "", str(agent_id or ""))[:64]
    model_name = re.sub(r"[^A-Za-z0-9:_.-]", "", str(model or ""))[:100]
    if not role or not model_name:
        return None
    return role, model_name, f"{role}|{model_name}"


def _change_agent_metric(
    profile: dict[str, Any], metric_key: str, predicted_keep: bool,
    actual_keep: bool, delta: int,
) -> None:
    stat = profile["agent_metrics"].setdefault(
        metric_key, {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "samples": 0}
    )
    cell = (
        "tp" if predicted_keep and actual_keep else
        "fp" if predicted_keep and not actual_keep else
        "fn" if not predicted_keep and actual_keep else "tn"
    )
    stat[cell] = max(0, _safe_count(stat.get(cell)) + delta)
    stat["samples"] = max(0, _safe_count(stat.get("samples")) + delta)


def _refresh_agent_feedback(
    profile: dict[str, Any], clip_key: str, choice: str
) -> None:
    """Replace a clip's old AI labels before applying its current creator label."""
    previous = profile["agent_feedback_by_clip"].get(clip_key)
    if isinstance(previous, dict):
        old_actual = previous.get("choice") == "keep"
        for row in previous.get("predictions", []):
            if isinstance(row, dict):
                _change_agent_metric(
                    profile, str(row.get("metric_key") or ""),
                    row.get("predicted_keep") is True, old_actual, -1,
                )
    profile["agent_feedback_by_clip"].pop(clip_key, None)

    saved = profile["agent_predictions"].get(clip_key, {})
    reviews = saved.get("reviews", []) if isinstance(saved, dict) else []
    context = saved.get("context", {}) if isinstance(saved, dict) else {}
    actual_keep = choice == "keep"
    applied = []
    for review in reviews:
        if not isinstance(review, dict):
            continue
        identity = _agent_identity(review.get("agent_id"), review.get("model"))
        if not identity:
            continue
        role, model_name, metric_key = identity
        predicted_keep = review.get("accepted") is True
        _change_agent_metric(profile, metric_key, predicted_keep, actual_keep, 1)
        applied.append({
            "agent_id": role, "model": model_name,
            "metric_key": metric_key, "predicted_keep": predicted_keep,
        })
        example = {
            "clip_id": clip_key,
            "choice": choice,
            "predicted_keep": predicted_keep,
            "model": model_name,
            "tags": _clean_tags(context.get("tags", [])),
            "transcript": str(context.get("transcript") or "")[:420],
            "reason": str(review.get("reason") or "")[:220],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        examples = profile["agent_learning_examples"].setdefault(role, [])
        examples[:] = [item for item in examples if item.get("clip_id") != clip_key]
        examples.append(example)
        profile["agent_learning_examples"][role] = examples[-40:]
    if applied:
        profile["agent_feedback_by_clip"][clip_key] = {
            "choice": choice,
            "predictions": applied,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }


def record_agent_predictions(
    clip_id: str,
    reviews: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
    path: Path = PROFILE_FILE,
) -> dict[str, Any]:
    """Save model predictions by stable clip ID; predictions are not labels."""
    clip_key = re.sub(r"[^A-Za-z0-9_-]", "", str(clip_id or ""))[:64]
    if not clip_key:
        raise ValueError("Clip ID is invalid.")
    if not isinstance(reviews, list):
        raise ValueError("Agent reviews must be a list.")
    clean_reviews = []
    for review in reviews[:8]:
        if not isinstance(review, dict) or not isinstance(review.get("accepted"), bool):
            continue
        identity = _agent_identity(review.get("agent_id"), review.get("model"))
        if not identity:
            continue
        role, model_name, _metric_key = identity
        confidence = review.get("confidence")
        try:
            confidence = float(confidence) if confidence is not None else None
            if confidence is not None and (not math.isfinite(confidence) or not 0 <= confidence <= 1):
                confidence = None
        except (TypeError, ValueError, OverflowError):
            confidence = None
        clean_reviews.append({
            "agent_id": role, "model": model_name,
            "accepted": review["accepted"], "confidence": confidence,
            "visual_category": str(review.get("visual_category") or "")[:64],
            "reason": str(review.get("reason") or "")[:220],
        })
    if not clean_reviews:
        return {"stored": False, "reason": "No valid agent predictions were supplied."}
    details = context if isinstance(context, dict) else {}
    clean_context = {
        "tags": _clean_tags(details.get("tags", [])),
        "transcript": str(details.get("transcript") or "")[:420],
        "source_title": str(details.get("source_title") or "")[:180],
    }
    profile = load_profile(path)
    profile["agent_predictions"][clip_key] = {
        "reviews": clean_reviews,
        "context": clean_context,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    while len(profile["agent_predictions"]) > 1000:
        profile["agent_predictions"].pop(next(iter(profile["agent_predictions"])), None)
    # Reconcile predictions if a clip was reviewed before a regenerated export.
    previous_feedback = profile["feedback_by_clip"].get(clip_key)
    if isinstance(previous_feedback, dict):
        _refresh_agent_feedback(profile, clip_key, str(previous_feedback.get("choice") or "reject"))
    save_profile(profile, path)
    return {"stored": True, "clip_id": clip_key, "agent_count": len(clean_reviews)}


def agent_learning_context(agent_id: str, path: Path = PROFILE_FILE) -> str:
    """Return bounded creator-labelled examples and calibration for one agent role."""
    role = re.sub(r"[^A-Za-z0-9_-]", "", str(agent_id or ""))[:64]
    if not role:
        return ""
    profile = load_profile(path)
    examples = profile.get("agent_learning_examples", {}).get(role, [])
    metrics = [
        stat for key, stat in profile.get("agent_metrics", {}).items()
        if key.startswith(role + "|") and isinstance(stat, dict)
    ]
    totals = {key: sum(_safe_count(stat.get(key)) for stat in metrics) for key in ("tp", "fp", "tn", "fn", "samples")}
    parts = []
    if totals["samples"]:
        precision = totals["tp"] / max(1, totals["tp"] + totals["fp"])
        recall = totals["tp"] / max(1, totals["tp"] + totals["fn"])
        parts.append(
            f"Creator-labelled history for your role: {totals['samples']} reviews; "
            f"precision {precision:.2f}; recall {recall:.2f}; "
            f"false positives {totals['fp']}; false negatives {totals['fn']}."
        )
        if totals["samples"] >= 5 and totals["fp"] > totals["fn"]:
            parts.append("Your past reviews have over-approved clips. Be more skeptical and demand direct visual evidence.")
        elif totals["samples"] >= 5 and totals["fn"] > totals["fp"]:
            parts.append("Your past reviews have missed some creator-approved clips. Recheck subtle but clear facecam reactions without relaxing hard evidence gates.")
    if isinstance(examples, list) and examples:
        kept = [row for row in examples if isinstance(row, dict) and row.get("choice") == "keep"][-3:]
        rejected = [row for row in examples if isinstance(row, dict) and row.get("choice") == "reject"][-3:]
        chosen = kept + rejected
        if chosen:
            parts.append("Examples labelled by the creator (examples are guidance, never proof):")
            for row in chosen:
                parts.append(json.dumps({
                    "creator_label": row.get("choice"),
                    "your_previous_decision": "keep" if row.get("predicted_keep") else "reject",
                    "transcript": row.get("transcript", ""),
                    "tags": row.get("tags", []),
                    "your_previous_reason": row.get("reason", ""),
                }, ensure_ascii=False))
    return "\n".join(parts)[:2600]


def agent_learning_summary(profile: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    active = profile or load_profile()
    result = []
    for key, stat in active.get("agent_metrics", {}).items():
        if not isinstance(stat, dict):
            continue
        tp, fp, tn, fn = (_safe_count(stat.get(name)) for name in ("tp", "fp", "tn", "fn"))
        samples = _safe_count(stat.get("samples"))
        if not samples:
            continue
        result.append({
            "agent_id": key.split("|", 1)[0],
            "model": key.split("|", 1)[1] if "|" in key else "",
            "samples": samples, "true_positives": tp, "false_positives": fp,
            "true_negatives": tn, "false_negatives": fn,
            "accuracy": round((tp + tn) / samples, 3),
            "precision": round(tp / max(1, tp + fp), 3),
            "recall": round(tp / max(1, tp + fn), 3),
        })
    return sorted(result, key=lambda row: (row["agent_id"], row["model"]))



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
        _refresh_agent_feedback(profile, clip_key, choice)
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
        "learning_note": "Scans record features but never count as positive feedback. Only Keep/Reject and mature authorized channel results can change preference rankings.",
    }
