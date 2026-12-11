"""Per-output YouTube Analytics snapshots and confidence-aware learning.

Analytics are queried only for videos uploaded by SOE and explicitly linked to
an output clip. Daily reporting windows are used because the Analytics API
reports these metrics by reporting day, not by arbitrary elapsed-hour windows.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
UPLOADS_FILE = ROOT / "review_data" / "youtube_uploads.json"
METRICS = (
    "views", "engagedViews", "likes", "comments", "shares",
    "subscribersGained", "estimatedMinutesWatched",
    "averageViewDuration", "averageViewPercentage",
)
ADDITIVE_METRICS = {
    "views", "engagedViews", "likes", "comments", "shares",
    "subscribersGained", "estimatedMinutesWatched",
}
AVERAGE_METRICS = {"averageViewDuration", "averageViewPercentage"}
MIN_COHORT_VIDEOS = 5
MIN_ENGAGED_VIEWS = 30
MAX_PERFORMANCE_ADJUSTMENT = 4.0


def _empty_registry() -> dict[str, Any]:
    return {"version": 1, "videos": {}, "last_sync": None}


def load_registry(path: Path = UPLOADS_FILE) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return _empty_registry()
        if not isinstance(data.get("videos"), dict):
            data["videos"] = {}
        data.setdefault("version", 1)
        return data
    except (OSError, json.JSONDecodeError, TypeError):
        return _empty_registry()


def save_registry(data: dict[str, Any], path: Path = UPLOADS_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data["last_updated"] = datetime.now(timezone.utc).isoformat()
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def record_uploaded_video(
    clip_id: str,
    video_id: str,
    *,
    style_tags: list[str] | None = None,
    clip_duration: float | None = None,
    editorial_score: float | None = None,
    uploaded_at: str | None = None,
    path: Path = UPLOADS_FILE,
) -> dict[str, Any]:
    clip_key = re.sub(r"[^A-Za-z0-9_-]", "", str(clip_id))[:64]
    video_key = re.sub(r"[^A-Za-z0-9_-]", "", str(video_id))[:64]
    if not clip_key or not video_key:
        raise ValueError("A valid SOE clip ID and YouTube video ID are required.")
    try:
        published = datetime.fromisoformat(uploaded_at) if uploaded_at else datetime.now(timezone.utc)
    except ValueError as exc:
        raise ValueError("uploaded_at must be an ISO-8601 timestamp.") from exc
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    tags = list(dict.fromkeys(
        re.sub(r"[^a-z0-9_-]", "", str(tag).lower())[:48]
        for tag in (style_tags or []) if str(tag).strip()
    ))[:12]
    try:
        duration = float(clip_duration) if clip_duration is not None else None
        score = float(editorial_score) if editorial_score is not None else None
    except (TypeError, ValueError) as exc:
        raise ValueError("Clip duration and score must be numeric.") from exc
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        duration = None
    if score is not None and not math.isfinite(score):
        score = None

    registry = load_registry(path)
    existing = registry["videos"].get(clip_key, {})
    if not isinstance(existing, dict):
        existing = {}
    existing.update({
        "clip_id": clip_key,
        "video_id": video_key,
        "youtube_url": f"https://www.youtube.com/watch?v={video_key}",
        "uploaded_at": published.astimezone(timezone.utc).isoformat(),
        "style_tags": tags,
        "clip_duration": duration,
        "editorial_score": score,
    })
    existing.setdefault("windows", {})
    registry["videos"][clip_key] = existing
    save_registry(registry, path)
    return {"clip_id": clip_key, "video_id": video_key, "linked": True}


def reporting_windows(uploaded_at: str) -> dict[str, tuple[date, date]]:
    """Return first full reporting day and first seven full reporting days after upload day."""
    published = datetime.fromisoformat(uploaded_at)
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    first_day = published.astimezone(timezone.utc).date() + timedelta(days=1)
    return {
        "first_reporting_day": (first_day, first_day),
        "first_7_reporting_days": (first_day, first_day + timedelta(days=6)),
    }


def _parse_daily_rows(response: dict[str, Any]) -> tuple[dict[str, float], str | None]:
    headers = [str(item.get("name", "")) for item in response.get("columnHeaders", [])]
    if "day" not in headers:
        return {}, None
    rows = response.get("rows") or []
    parsed: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(headers):
            continue
        item = dict(zip(headers, row))
        day = str(item.get("day") or "")
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        parsed.append(item)
    if not parsed:
        return {}, None

    result: dict[str, float] = {}
    for key in ADDITIVE_METRICS:
        values = []
        for row in parsed:
            if key not in row or row[key] is None:
                continue
            try:
                value = float(row[key])
                if math.isfinite(value) and value >= 0:
                    values.append(value)
            except (TypeError, ValueError):
                continue
        if values:
            result[key] = round(sum(values), 4)

    weight_values = []
    for row in parsed:
        try:
            weight = float(row.get("views", 0) or 0)
        except (TypeError, ValueError):
            weight = 0.0
        weight_values.append(max(0.0, weight))
    for key in AVERAGE_METRICS:
        numerator = denominator = 0.0
        for row, weight in zip(parsed, weight_values):
            if key not in row or row[key] is None:
                continue
            try:
                value = float(row[key])
            except (TypeError, ValueError):
                continue
            if math.isfinite(value) and value >= 0:
                numerator += value * (weight if weight > 0 else 1.0)
                denominator += weight if weight > 0 else 1.0
        if denominator:
            result[key] = round(numerator / denominator, 4)

    reported_through = max(str(row["day"]) for row in parsed)
    return result, reported_through


def sync_analytics(
    service: Any,
    *,
    path: Path = UPLOADS_FILE,
    today: date | None = None,
) -> dict[str, Any]:
    """Import complete reporting windows; partial/missing metrics remain pending, not zero."""
    current_day = today or datetime.now(timezone.utc).date()
    registry = load_registry(path)
    completed = pending = errors = 0
    for clip_id, item in registry["videos"].items():
        if not isinstance(item, dict):
            continue
        video_id = str(item.get("video_id") or "")
        uploaded_at = str(item.get("uploaded_at") or "")
        if not video_id or not uploaded_at:
            continue
        try:
            windows = reporting_windows(uploaded_at)
        except (TypeError, ValueError):
            errors += 1
            continue
        if not isinstance(item.get("windows"), dict):
            item["windows"] = {}
        stored = item["windows"]
        for window_name, (start_day, end_day) in windows.items():
            current = stored.get(window_name)
            if isinstance(current, dict) and current.get("status") == "complete":
                continue
            # YouTube Analytics data may lag. Avoid querying windows before a
            # two-day finalization buffer, and verify the returned last day.
            if end_day > current_day - timedelta(days=2):
                pending += 1
                stored[window_name] = {
                    "status": "pending",
                    "start_date": start_day.isoformat(),
                    "end_date": end_day.isoformat(),
                    "reason": "Waiting for the reporting window and data finalization.",
                }
                continue
            try:
                response = service.reports().query(
                    ids="channel==MINE",
                    startDate=start_day.isoformat(),
                    endDate=end_day.isoformat(),
                    metrics=",".join(METRICS),
                    dimensions="day",
                    filters=f"video=={video_id}",
                    sort="day",
                ).execute()
                metrics, reported_through = _parse_daily_rows(response)
                if not reported_through or reported_through < end_day.isoformat():
                    pending += 1
                    stored[window_name] = {
                        "status": "pending",
                        "start_date": start_day.isoformat(),
                        "end_date": end_day.isoformat(),
                        "reported_through": reported_through,
                        "reason": "YouTube has not returned the complete reporting window yet.",
                    }
                    continue
                stored[window_name] = {
                    "status": "complete",
                    "start_date": start_day.isoformat(),
                    "end_date": end_day.isoformat(),
                    "reported_through": reported_through,
                    "metrics": metrics,
                    "snapshot_at": datetime.now(timezone.utc).isoformat(),
                }
                completed += 1
            except Exception as exc:
                errors += 1
                stored[window_name] = {
                    "status": "error",
                    "start_date": start_day.isoformat(),
                    "end_date": end_day.isoformat(),
                    "reason": str(exc)[:240],
                }
    registry["last_sync"] = datetime.now(timezone.utc).isoformat()
    save_registry(registry, path)
    return {
        "linked_videos": len(registry["videos"]),
        "completed_windows": completed,
        "pending_windows": pending,
        "errors": errors,
        "last_sync": registry.get("last_sync"),
    }


def _percentile(values: list[float], value: float) -> float:
    if len(values) <= 1:
        return 0.5
    below = sum(1 for item in values if item < value)
    equal = sum(1 for item in values if item == value)
    return (below + 0.5 * equal) / len(values)


def _clean_style_tags(tags: list[Any]) -> list[str]:
    result = []
    for raw in tags:
        tag = re.sub(r"[^a-z0-9_-]", "", str(raw).lower())[:48]
        if tag and tag not in result:
            result.append(tag)
    return result[:12]


def performance_adjustment(
    tags: list[str],
    path: Path = UPLOADS_FILE,
    registry_data: dict[str, Any] | None = None,
) -> tuple[float, list[str]]:
    """Use a minimum seven-day performance cohort to make bounded tag adjustments."""
    registry = registry_data if isinstance(registry_data, dict) else load_registry(path)
    cohort = []
    for clip_id, item in registry["videos"].items():
        if not isinstance(item, dict):
            continue
        windows = item.get("windows") if isinstance(item.get("windows"), dict) else {}
        snapshot = windows.get("first_7_reporting_days") or {}
        if not isinstance(snapshot, dict) or snapshot.get("status") != "complete":
            continue
        metrics = snapshot.get("metrics")
        if not isinstance(metrics, dict):
            continue
        engaged = metrics.get("engagedViews")
        retention = metrics.get("averageViewPercentage")
        try:
            engaged = float(engaged)
            retention = float(retention)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(engaged) or not math.isfinite(retention):
            continue
        if engaged < MIN_ENGAGED_VIEWS:
            continue
        retention = max(0.0, min(100.0, retention))
        raw_tags = item.get("style_tags")
        if not isinstance(raw_tags, list):
            raw_tags = []
        row = {
            "clip_id": clip_id,
            "tags": _clean_style_tags(raw_tags),
            "engaged": engaged,
            "retention": retention,
            "metrics": metrics,
        }
        cohort.append(row)

    if len(cohort) < MIN_COHORT_VIDEOS:
        return 0.0, []

    retention_values = [row["retention"] for row in cohort]
    likes_rates = []
    shares_rates = []
    for row in cohort:
        denominator = max(1.0, row["engaged"])
        likes = row["metrics"].get("likes")
        shares = row["metrics"].get("shares")
        try:
            like_value = float(likes) if likes is not None else None
        except (TypeError, ValueError):
            like_value = None
        try:
            share_value = float(shares) if shares is not None else None
        except (TypeError, ValueError):
            share_value = None
        row["like_rate"] = (
            like_value / denominator
            if like_value is not None and math.isfinite(like_value) and like_value >= 0 else None
        )
        row["share_rate"] = (
            share_value / denominator
            if share_value is not None and math.isfinite(share_value) and share_value >= 0 else None
        )
        if row["like_rate"] is not None:
            likes_rates.append(row["like_rate"])
        if row["share_rate"] is not None:
            shares_rates.append(row["share_rate"])

    cohort_scores = []
    for row in cohort:
        features = [(_percentile(retention_values, row["retention"]), 0.65)]
        if row["like_rate"] is not None and likes_rates:
            features.append((_percentile(likes_rates, row["like_rate"]), 0.25))
        if row["share_rate"] is not None and shares_rates:
            features.append((_percentile(shares_rates, row["share_rate"]), 0.10))
        weight = sum(w for _, w in features)
        score = sum(value * w for value, w in features) / weight
        confidence = row["engaged"] / (row["engaged"] + 150.0)
        row["outcome"] = 0.5 + (score - 0.5) * confidence
        cohort_scores.append(row["outcome"])

    baseline = sorted(cohort_scores)[len(cohort_scores) // 2]
    cleaned = list(dict.fromkeys(
        re.sub(r"[^a-z0-9_-]", "", str(tag).lower())[:48]
        for tag in tags if str(tag).strip()
    ))[:12]
    total_adjustment = 0.0
    learned = []
    for tag in cleaned:
        matching = [row for row in cohort if tag in row["tags"]]
        if len(matching) < 2:
            continue
        weights = [row["engaged"] / (row["engaged"] + 150.0) for row in matching]
        weight_total = sum(weights)
        if weight_total <= 0:
            continue
        difference = sum(
            weight * (row["outcome"] - baseline)
            for weight, row in zip(weights, matching)
        ) / weight_total
        confidence = len(matching) / (len(matching) + 4.0)
        total_adjustment += difference * 16.0 * confidence
        learned.append(tag)

    return round(max(-MAX_PERFORMANCE_ADJUSTMENT,
                     min(MAX_PERFORMANCE_ADJUSTMENT, total_adjustment)), 2), learned


def analytics_summary(path: Path = UPLOADS_FILE) -> dict[str, Any]:
    registry = load_registry(path)
    complete = pending = 0
    for item in registry["videos"].values():
        if not isinstance(item, dict):
            continue
        for snapshot in (item.get("windows") or {}).values():
            if not isinstance(snapshot, dict):
                continue
            if snapshot.get("status") == "complete":
                complete += 1
            elif snapshot.get("status") in {"pending", "error"}:
                pending += 1
    cohort_size = 0
    for item in registry["videos"].values():
        if not isinstance(item, dict):
            continue
        windows = item.get("windows") if isinstance(item.get("windows"), dict) else {}
        snapshot = windows.get("first_7_reporting_days") or {}
        if not isinstance(snapshot, dict) or snapshot.get("status") != "complete":
            continue
        metrics = snapshot.get("metrics")
        if not isinstance(metrics, dict):
            continue
        try:
            if float(metrics.get("engagedViews", 0)) >= MIN_ENGAGED_VIEWS and metrics.get("averageViewPercentage") is not None:
                cohort_size += 1
        except (TypeError, ValueError):
            pass
    return {
        "linked_videos": len(registry["videos"]),
        "completed_windows": complete,
        "pending_windows": pending,
        "performance_cohort": cohort_size,
        "minimum_cohort": MIN_COHORT_VIDEOS,
        "learning_ready": cohort_size >= MIN_COHORT_VIDEOS,
        "last_sync": registry.get("last_sync"),
    }
