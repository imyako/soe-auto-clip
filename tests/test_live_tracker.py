from __future__ import annotations

import io
import json
import os
import threading
import unittest
import urllib.error
import urllib.parse
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch
from urllib.request import urlopen

import soe_live_tracker as tracker
from soe_twitch_auto_ingest import Handler


class LiveTrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = tracker.LiveTracker()
        environment = patch.dict(os.environ, {
            tracker.CLIENT_ID_ENV: "fixture-client",
            tracker.ACCESS_TOKEN_ENV: "fixture-app-token",
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.now = 1000.0
        monotonic = patch.object(tracker.time, "monotonic", side_effect=lambda: self.now)
        monotonic.start()
        self.addCleanup(monotonic.stop)
        self.games = [{"id": "the-gta-id", "name": tracker.GTA_CATEGORY}]
        self.rows = [
            self.stream("small_stream", 20),
            self.stream("BIG_Stream", 420),
            self.stream("unrelated", 1000, game="another-game"),
            self.stream("offline", 1000, status="offline"),
            self.stream("big_stream", 50),
            self.stream("../unsafe", 10000),
        ]

    @staticmethod
    def stream(login, viewers, *, game="the-gta-id", status="live"):
        return {
            "user_login": login, "user_name": login, "viewer_count": viewers,
            "game_id": game, "type": status, "title": "GTA reaction streams",
            "started_at": "2026-12-11T21:20:00Z",
        }

    def test_no_configuration_does_not_contact_twitch(self):
        with (
            patch.dict(os.environ, {tracker.CLIENT_ID_ENV: "", tracker.ACCESS_TOKEN_ENV: ""}),
            patch.object(tracker, "_helix_get") as helix,
        ):
            data = self.client.snapshot()
        helix.assert_not_called()
        self.assertEqual(data["status"], "not_configured")
        self.assertFalse(data["stale"])
        self.assertEqual(data["streams"], [])

    def test_exact_gta_category_then_rank_live_streams_by_concurrent_viewers(self):
        with patch.object(tracker, "_helix_get", side_effect=[(self.games, {}), (self.rows, {})]) as helix:
            result = self.client.snapshot()
            cached = self.client.snapshot()
        self.assertEqual(helix.call_args_list[0].args[:2], ("games", {"name": "Grand Theft Auto VI"}))
        self.assertEqual(helix.call_args_list[1].args[:2], ("streams", {"first": "20", "game_id": "the-gta-id"}))
        self.assertEqual(helix.call_count, 2)
        self.assertEqual(result["category"], self.games[0])
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["as_of"], cached["as_of"])
        self.assertEqual([row["viewers"] for row in result["streams"]], [420, 20])
        self.assertEqual(result["streams"][0], {
            "login": "big_stream", "display_name": "BIG_Stream", "viewers": 420,
            "started_at": "2026-12-11T21:20:00+00:00", "platform": "Twitch", "status": "live",
            "title": "GTA reaction streams", "channel_url": "https://www.twitch.tv/big_stream",
        })

    def test_global_scope_uses_only_get_streams_and_does_not_apply_game_filter(self):
        with patch.object(tracker, "_helix_get", return_value=(self.rows, {})) as helix:
            result = self.client.snapshot("all")
        self.assertEqual(helix.call_args.args[:2], ("streams", {"first": "20"}))
        self.assertEqual(result["scope"], "all")
        self.assertIsNone(result["category"])
        self.assertEqual([row["login"] for row in result["streams"]], ["unrelated", "big_stream", "small_stream"])

    def test_does_not_substitute_older_gta_category_if_exact_name_missing(self):
        wrong = [{"id": "old", "name": "Grand Theft Auto V"}]
        with patch.object(tracker, "_helix_get", return_value=(wrong, {})) as helix:
            result = self.client.snapshot()
        self.assertEqual(helix.call_count, 1)
        self.assertEqual(result["status"], "category_unavailable")
        self.assertEqual(result["streams"], [])

    def test_missing_category_does_not_block_explicit_all_and_empty_is_valid(self):
        with patch.object(tracker, "_helix_get", return_value=([], {})) as helix:
            for _ in range(2):
                self.assertEqual(self.client.snapshot("gta")["status"], "category_unavailable")
            result = self.client.snapshot("all")
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["streams"], [])
        self.assertEqual([call.args[0] for call in helix.call_args_list], ["games", "streams"])

    def test_auth_rejection_and_network_are_distinct_without_upstream_details(self):
        auth = urllib.error.HTTPError("https://api.twitch.tv", 401, "bad credential", {}, io.BytesIO(b"secret-fixture"))
        with patch.object(tracker, "_helix_get", side_effect=[auth, urllib.error.URLError("local sensitive error")]):
            denied = self.client.snapshot("all")
            self.now += 61
            unreachable = self.client.snapshot("all")
        self.assertEqual(denied["status"], "auth_rejected")
        self.assertIn("expired", denied["message"])
        self.assertEqual(unreachable["status"], "network_error")
        self.assertNotIn("secret-fixture", json.dumps(denied))
        self.assertNotIn("sensitive", json.dumps(unreachable))

    def test_rate_limit_is_shared_across_scopes_and_stale_results_expire(self):
        throttled = urllib.error.HTTPError(
            "https://api.twitch.tv/helix/streams", 429, "limited",
            {"Ratelimit-Reset": "1700000400"}, io.BytesIO(b"sensitive upstream detail"),
        )
        with (
            patch.object(tracker.time, "time", return_value=1700000000),
            patch.object(tracker, "_helix_get", side_effect=[
                (self.games, {}), (self.rows, {}), throttled,
            ]) as helix,
        ):
            ready = self.client.snapshot()
            self.now += 31
            result = self.client.snapshot()
            other_scope = self.client.snapshot("all")
            self.now += tracker.STALE_SECONDS
            expired = self.client.snapshot()
        self.assertEqual(helix.call_count, 3)
        self.assertEqual(result["status"], "rate_limited")
        self.assertTrue(result["stale"])
        self.assertEqual(result["as_of"], ready["as_of"])
        self.assertEqual(result["retry_after_seconds"], 400)
        self.assertEqual(other_scope["status"], "rate_limited")
        self.assertEqual(other_scope["streams"], [])
        self.assertNotIn("sensitive upstream detail", json.dumps(result))
        self.assertEqual(expired["streams"], [])
        self.assertFalse(expired["stale"])

    def test_http_auth_headers_are_sent_only_to_official_helix(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        response.read.return_value = b'{"data":[]}'
        response.headers = {}
        opener = Mock()
        opener.open.return_value = response
        with patch.object(tracker.urllib.request, "build_opener", return_value=opener) as build:
            tracker._helix_get("games", {"name": tracker.GTA_CATEGORY}, "compiled-test-client", "mock-secret")
        request = opener.open.call_args.args[0]
        parsed = urllib.parse.urlsplit(request.full_url)
        self.assertEqual((parsed.scheme, parsed.netloc, parsed.path), ("https", "api.twitch.tv", "/helix/games"))
        self.assertNotIn("mock-secret", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer mock-secret")
        self.assertEqual(request.get_header("Client-id"), "compiled-test-client")
        self.assertIsInstance(build.call_args.args[0], tracker._NoRedirect)


class LiveTrackerEndpointTests(unittest.TestCase):
    def test_real_dashboard_handler_exposes_explicit_tracker_scope(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        base = f"http://127.0.0.1:{server.server_port}/api/live/tracker"
        try:
            with patch.object(tracker, "snapshot_live_tracker", side_effect=lambda scope: {"scope": scope}) as fetch:
                with urlopen(base, timeout=3) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.load(response)["scope"], "gta")
                with urlopen(base + "?scope=all", timeout=3) as response:
                    self.assertEqual(json.load(response)["scope"], "all")
                with self.assertRaises(urllib.error.HTTPError) as exc:
                    urlopen(base + "?scope=invalid", timeout=3)
                self.assertEqual(exc.exception.code, 400)
                exc.exception.close()
            self.assertEqual(fetch.call_count, 2)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=3)
