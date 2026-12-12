"""On-demand public Twitch live rankings through the official Helix API."""
from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

CLIENT_ID_ENV = "SOE_TWITCH_APP_CLIENT_ID"
ACCESS_TOKEN_ENV = "SOE_TWITCH_APP_ACCESS_TOKEN"
GTA_CATEGORY = "Grand Theft Auto VI"
HELIX_ROOT = "https://api.twitch.tv/helix"
STREAM_LIMIT = 20
FRESH_SECONDS = 30
STALE_SECONDS = 300
CATEGORY_SECONDS = 24 * 60 * 60
MAX_RESPONSE_BYTES = 256_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never send the app's Authorization header to a redirected host."""

    def redirect_request(self, *args, **kwargs):
        return None


def _helix_get(
    endpoint: str, params: dict[str, str], client_id: str, token: str,
) -> tuple[list[Any], Any]:
    url = f"{HELIX_ROOT}/{endpoint}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={
        "Client-ID": client_id,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    })
    with urllib.request.build_opener(_NoRedirect()).open(request, timeout=6) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Unexpectedly large Twitch response.")
        payload = json.loads(raw)
        headers = response.headers
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Unexpected Twitch response.")
    return payload["data"], headers


def _reset_delay(headers: Any, default: int = 0) -> int:
    # Twitch defines Ratelimit-Reset as epoch seconds, not a duration.
    try:
        reset = math.ceil(float(headers.get("Ratelimit-Reset")) - time.time())
        return max(1, min(reset, 24 * 60 * 60))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return default


def _started_at(value: object) -> str | None:
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc).isoformat() if stamp.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _rank_streams(rows: list[Any], category_id: str | None) -> list[dict[str, Any]]:
    ranked: dict[str, dict[str, Any]] = {}
    for row in rows[:100]:
        if not isinstance(row, dict) or row.get("type") != "live":
            continue
        if category_id is not None and row.get("game_id") != category_id:
            continue
        login = str(row.get("user_login") or "").strip().lower()
        viewers = row.get("viewer_count")
        if not re.fullmatch(r"[a-z0-9_]{1,25}", login) or type(viewers) is not int or viewers < 0:
            continue
        current = ranked.get(login)
        if current is not None and current["viewers"] >= viewers:
            continue
        ranked[login] = {
            "platform": "Twitch", "status": "live", "login": login,
            "display_name": str(row.get("user_name") or login)[:100],
            "title": str(row.get("title") or "")[:240],
            "viewers": viewers, "started_at": _started_at(row.get("started_at")),
            "channel_url": f"https://www.twitch.tv/{login}",
        }
    return sorted(ranked.values(), key=lambda stream: (-stream["viewers"], stream["login"]))[:STREAM_LIMIT]


class LiveTracker:
    """Short independent snapshots per scope, with a shared Helix cooldown."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._credential_fingerprint: bytes | None = None
        self._snapshots: dict[str, tuple[float, dict[str, Any]]] = {}
        self._category: dict[str, str] | None = None
        self._category_until = 0.0
        self._category_missing_until = 0.0
        self._blocked_until = 0.0
        self._blocked_status = "unavailable"
        self._blocked_message = ""

    def _reset_if_credentials_changed(self, client_id: str, token: str) -> None:
        fingerprint = hashlib.sha256(f"{client_id}\0{token}".encode()).digest()
        if fingerprint != self._credential_fingerprint:
            self._credential_fingerprint = fingerprint
            self._snapshots.clear()
            self._category = None
            self._category_until = 0.0
            self._category_missing_until = 0.0
            self._blocked_until = 0.0

    def _response(
        self, scope: str, status: str, message: str, now: float, *, retry: int | None = None,
    ) -> dict[str, Any]:
        cached = self._snapshots.get(scope)
        snapshot = cached[1] if cached and now - cached[0] < STALE_SECONDS else {}
        result = {
            "scope": scope, "platform": "Twitch", "status": status, "message": message,
            "category": snapshot.get("category"),
            "as_of": snapshot.get("as_of"), "stale": bool(snapshot) and status != "ready",
            "streams": snapshot.get("streams", []),
        }
        if retry is not None:
            result["retry_after_seconds"] = retry
        return result

    def _cooldown(self, status: str, message: str, seconds: int) -> None:
        self._blocked_status = status
        self._blocked_message = message
        self._blocked_until = time.monotonic() + seconds

    def _read(self, endpoint: str, params: dict[str, str], client_id: str, token: str) -> list[Any]:
        rows, headers = _helix_get(endpoint, params, client_id, token)
        if headers.get("Ratelimit-Remaining") == "0":
            self._cooldown("rate_limited", "Twitch's live tracker quota is cooling down.", _reset_delay(headers, 30))
        return rows

    def snapshot(self, scope: str = "gta") -> dict[str, Any]:
        if scope not in {"gta", "all"}:
            raise ValueError("Choose GTA VI or All Twitch for the live tracker.")
        client_id = os.environ.get(CLIENT_ID_ENV, "").strip()
        token = os.environ.get(ACCESS_TOKEN_ENV, "").strip()
        with self._lock:
            self._reset_if_credentials_changed(client_id, token)
            now = time.monotonic()
            if not client_id or not token:
                return self._response(
                    scope, "not_configured",
                    "Twitch Live Tracker is not configured. Public clip searches and Live Monitor are unchanged.",
                    now,
                )
            cached = self._snapshots.get(scope)
            if cached is not None and now - cached[0] < FRESH_SECONDS:
                return self._response(scope, "ready", "Twitch viewer counts at the last check.", now)
            if now < self._blocked_until:
                return self._response(
                    scope, self._blocked_status, self._blocked_message, now,
                    retry=math.ceil(self._blocked_until - now),
                )
            category = None
            missing_category = "Twitch did not list an exact GTA VI category. Try All Twitch instead."
            if scope == "gta" and now < self._category_missing_until:
                return self._response(scope, "category_unavailable", missing_category, now)
            try:
                params = {"first": str(STREAM_LIMIT)}
                if scope == "gta":
                    if self._category is None or now >= self._category_until:
                        games = self._read("games", {"name": GTA_CATEGORY}, client_id, token)
                        for game in games:
                            if (
                                isinstance(game, dict) and isinstance(game.get("id"), str) and game["id"]
                                and str(game.get("name") or "").casefold() == GTA_CATEGORY.casefold()
                            ):
                                self._category = {"id": game["id"], "name": game["name"]}
                                self._category_until = time.monotonic() + CATEGORY_SECONDS
                                break
                        else:
                            now = time.monotonic()
                            if now < self._blocked_until:
                                return self._response(scope, self._blocked_status, self._blocked_message, now,
                                                      retry=math.ceil(self._blocked_until - now))
                            # Cache GTA's absence briefly without blocking a deliberate All Twitch lookup.
                            self._category = None
                            self._category_missing_until = now + FRESH_SECONDS
                            return self._response(scope, "category_unavailable", missing_category, now)
                        now = time.monotonic()
                        if now < self._blocked_until:
                            return self._response(
                                scope, self._blocked_status, self._blocked_message, now,
                                retry=math.ceil(self._blocked_until - now),
                            )
                    category = self._category
                    params["game_id"] = category["id"]
                streams = self._read("streams", params, client_id, token)
            except urllib.error.HTTPError as exc:
                try:
                    if exc.code == 429:
                        self._cooldown(
                            "rate_limited", "Twitch is rate-limiting live tracker requests.",
                            _reset_delay(exc.headers, 30),
                        )
                    elif exc.code in {401, 403}:
                        self._cooldown(
                            "auth_rejected",
                            "Twitch rejected the tracker credentials. The token may be expired or may not match its client ID.", 60,
                        )
                    else:
                        self._cooldown("unavailable", "Twitch Live Tracker is temporarily unavailable.", 15)
                finally:
                    exc.close()
            except (OSError, http.client.HTTPException):
                self._cooldown("network_error", "SOE could not reach Twitch. Check your internet connection, then refresh.", 15)
            except ValueError:
                self._cooldown("unavailable", "Twitch returned a response the tracker could not read. Try again later.", 15)
            else:
                now = time.monotonic()
                self._snapshots[scope] = (now, {
                    "category": category,
                    "as_of": datetime.now(timezone.utc).isoformat(),
                    "streams": _rank_streams(streams, category["id"] if category else None),
                })
                return self._response(scope, "ready", "Twitch viewer counts at the last check.", now)
            now = time.monotonic()
            return self._response(
                scope, self._blocked_status, self._blocked_message, now,
                retry=max(0, math.ceil(self._blocked_until - now)),
            )


_TRACKER = LiveTracker()


def snapshot_live_tracker(scope: str = "gta") -> dict[str, Any]:
    return _TRACKER.snapshot(scope)
