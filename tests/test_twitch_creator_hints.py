from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen

import soe_live_tracker as tracker
import soe_twitch_auto_ingest as dashboard
from soe_twitch_creator_hints import CACHE_MAX_BYTES, CreatorHints, RESULT_LIMIT, rank_clip_creators


NOW = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)


def clip(channel, slug, *, days_ago=0, views=10, **extra):
    return {
        "platform": "Twitch", "kind": "twitch_auto_discovered",
        "query": "Automatic Twitch discovery · Grand Theft Auto VI",
        "creator": channel.upper(), "url": f"https://www.twitch.tv/{channel}/clip/{slug}",
        "published_at": (NOW - timedelta(days=days_ago)).isoformat(), "views": views,
        **extra,
    }


class TwitchCreatorHintsTests(unittest.TestCase):
    def test_strict_recency_dedup_and_evidence_rank_no_live_claims(self):
        result = rank_clip_creators([
            clip("creatorA", "GoodOne", days_ago=.25, views=100),
            clip("CREATORa", "GoodOne", days_ago=.25, views=999),  # same recorded clip
            clip("creatorA", "GoodTwo", days_ago=1, views=300),
            clip("creatorB", "Next", days_ago=7, views=40),
            clip("old", "TooOld", days_ago=7.001, views=10000),
            clip("future", "Ahead", days_ago=-.1, views=10000),
            clip("unsafe", "url", url="https://www.twitch.tv.evil.example/unsafe/clip/url"),
            clip("unsafe", "credentials", url="https://www.twitch.tv@other.example/unsafe/clip/x"),
            clip("imported", "Manual", kind="manual_reference"),
            clip("other", "Game", query="Automatic Twitch discovery · Grand Theft Auto V"),
            clip("naive", "Stamp", published_at="2026-12-12T02:59:58"),
        ], now=NOW)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["source"], "recent_public_clip_history")
        first, second = result["creators"]
        self.assertEqual(first["login"], "creatora")
        self.assertEqual(first["recent_clip_count"], 2)
        self.assertEqual(first["top_clip_views"], 300)
        self.assertEqual(first["example_clip_url"], "https://www.twitch.tv/creatora/clip/GoodTwo")
        self.assertEqual(second["login"], "creatorb")
        self.assertTrue(all(row["status"] == "live_unverified" and "viewers" not in row for row in result["creators"]))

    def test_cap_and_bad_shape(self):
        rows = [clip(f"creator{i}", f"clip{i}", views=i) for i in range(20)]
        result = rank_clip_creators(rows, now=NOW)
        self.assertEqual(len(result["creators"]), RESULT_LIMIT)
        self.assertEqual(result["creators"][0]["login"], "creator19")
        self.assertEqual(rank_clip_creators({"data": rows}, now=NOW)["status"], "empty")

    def test_cache_rereads_when_changed_expires_without_write_and_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reference_videos.json"
            snapshot = CreatorHints()
            self.assertEqual(snapshot.snapshot(path, now=NOW)["status"], "empty")
            path.write_text(json.dumps([clip("one", "Edge", days_ago=7)]), encoding="utf-8")
            self.assertEqual(snapshot.snapshot(path, now=NOW)["creators"][0]["login"], "one")
            with patch.object(Path, "open", side_effect=AssertionError("unchanged file reopened")):
                self.assertEqual(snapshot.snapshot(path, now=NOW + timedelta(seconds=1))["status"], "empty")
            path.write_text(json.dumps([clip("two", "New")]), encoding="utf-8")
            self.assertEqual(snapshot.snapshot(path, now=NOW)["creators"][0]["login"], "two")
            path.write_bytes(b" " * (CACHE_MAX_BYTES + 1))
            self.assertEqual(snapshot.snapshot(path, now=NOW)["status"], "empty")
            path.write_bytes(b"{")
            self.assertEqual(snapshot.snapshot(path, now=NOW)["status"], "empty")

    def test_real_endpoint_with_no_credentials_no_network_and_helix_remains_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reference_videos.json"
            path.write_text(json.dumps([clip("cached", "Example")]), encoding="utf-8")
            server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}/api/live/tracker?scope=all"
            try:
                with (
                    patch.object(dashboard, "REFERENCE_FILE", path),
                    patch.dict(os.environ, {tracker.CLIENT_ID_ENV: "", tracker.ACCESS_TOKEN_ENV: ""}),
                    patch.object(tracker, "_helix_get") as helix,
                    patch.object(dashboard, "discover_twitch_clips") as undiscovered,
                    patch("soe_twitch_creator_hints.datetime", wraps=datetime) as clock,
                ):
                    clock.now.return_value = NOW
                    with urlopen(base, timeout=3) as response:
                        payload = json.load(response)
                    self.assertEqual(payload["status"], "not_configured")
                    self.assertEqual(payload["streams"], [])
                    self.assertEqual(payload["auto_found"]["creators"][0]["login"], "cached")
                    helix.assert_not_called()
                    undiscovered.assert_not_called()
                    helix_result = {"status": "ready", "scope": "all", "streams": [{"login": "known", "status": "live"}]}
                    with patch.object(tracker, "snapshot_live_tracker", return_value=helix_result):
                        with urlopen(base, timeout=3) as response:
                            payload = json.load(response)
                    self.assertEqual(payload["streams"], [{"login": "known", "status": "live"}])
                    self.assertEqual(payload["auto_found"]["creators"][0]["status"], "live_unverified")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)
