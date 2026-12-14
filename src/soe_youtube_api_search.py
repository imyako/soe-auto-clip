"""Find YouTube sources through the official YouTube Data API when SOE has a
connected Google account (the same one used for publishing).

The API is YouTube's own supported way to search, so it never trips the
"confirm you're not a bot" check. It returns rows shaped like yt-dlp's
metadata so SOE's existing eligibility gates apply unchanged. Each search
costs about 101 of the account's 10,000 free daily quota units.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

_ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


class YouTubeApiQuotaExhausted(RuntimeError):
    """The connected account used up today's YouTube Data API quota."""


def iso_duration_seconds(value: Any) -> float | None:
    match = _ISO_DURATION.fullmatch(str(value or ""))
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return float(((days * 24 + hours) * 60 + minutes) * 60 + seconds)


def _count(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def to_ytdlp_entry(item: dict[str, Any]) -> dict[str, Any]:
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    details = item.get("contentDetails") or {}
    published = str(snippet.get("publishedAt") or "")
    thumbs = snippet.get("thumbnails") or {}
    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    live = str(snippet.get("liveBroadcastContent") or "none")
    return {
        "id": str(item.get("id") or ""),
        "title": snippet.get("title"),
        "channel": snippet.get("channelTitle"),
        "description": snippet.get("description") or "",
        "duration": iso_duration_seconds(details.get("duration")),
        "upload_date": published[:10].replace("-", "") or None,
        "view_count": _count(stats.get("viewCount")),
        "like_count": _count(stats.get("likeCount")),
        "comment_count": _count(stats.get("commentCount")),
        "thumbnail": thumb,
        "live_status": "is_live" if live == "live" else "is_upcoming" if live == "upcoming" else "not_live",
        "availability": "public",
    }


def connected_service():
    """Return the YouTube API client, or None when no account is connected."""
    try:
        from soe_youtube_uploader import youtube_service
        return youtube_service(interactive=False)
    except (ImportError, RuntimeError, OSError, ValueError):
        return None


def official_search_entries(
    query: str, *, max_results: int = 10, days: int = 7, service: Any = None,
) -> list[dict[str, Any]] | None:
    """Search recent uploads with the API; None means fall back to yt-dlp."""
    service = service or connected_service()
    if service is None:
        return None
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        found = service.search().list(
            part="id", q=query, type="video", order="date", publishedAfter=after,
            maxResults=max(1, min(50, max_results)), safeSearch="none",
        ).execute()
        ids = [
            str((row.get("id") or {}).get("videoId") or "")
            for row in found.get("items") or []
        ]
        ids = [video_id for video_id in ids if video_id]
        if not ids:
            return []
        details = service.videos().list(
            part="snippet,contentDetails,statistics", id=",".join(ids), maxResults=len(ids),
        ).execute()
    except Exception as exc:
        text = str(exc)
        if "quotaExceeded" in text or "dailyLimitExceeded" in text or "rateLimitExceeded" in text:
            raise YouTubeApiQuotaExhausted(text[:200]) from exc
        raise
    return [to_ytdlp_entry(item) for item in details.get("items") or []]
