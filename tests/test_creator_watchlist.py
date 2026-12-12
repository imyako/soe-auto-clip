from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from soe_creator_watchlist import change_watchlist, get_watchlist
import soe_twitch_auto_ingest as app


class CreatorWatchlistTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.watchlist = self.root / "creator_watchlist.json"

    def test_seeds_and_save_are_explicit_local_and_independent(self):
        initial = get_watchlist(self.watchlist)
        self.assertEqual(initial["mode"], "saved_source_links_only")
        self.assertEqual(initial["saved_count"], 0)
        self.assertFalse(self.watchlist.exists())
        self.assertEqual([r["name"] for r in initial["creators"]],
                         ["Kai Cenat Live", "IShowSpeed", "Lacy", "UR Cristiano", "CaseOh",
                          "Jynxzi", "Clix", "xQc"])
        self.assertEqual(initial["creators"][4]["url"], "https://www.youtube.com/channel/UC63anZxfVGHUEmfBAf5w7pw")
        self.assertEqual(initial["creators"][-1]["url"], "https://www.youtube.com/@xQcOW")
        self.assertTrue(all("viewers" not in r and "is_live" not in r for r in initial["creators"]))
        prefs = self.root / "preferences.json"
        prefs.write_text('{"existing":123}', encoding="utf-8")
        change_watchlist(self.watchlist, {"action": "save", "creator_id": "caseoh"})
        self.assertEqual([r["name"] for r in get_watchlist(self.watchlist)["creators"] if r["saved"]], ["CaseOh"])
        change_watchlist(self.watchlist, {"action": "add_starters"})
        self.assertEqual(get_watchlist(self.watchlist)["saved_count"], 8)
        change_watchlist(self.watchlist, {"action": "remove", "creator_id": "ishowspeed"})
        self.assertEqual(get_watchlist(self.watchlist)["saved_count"], 7)
        self.assertEqual(prefs.read_text(encoding="utf-8"), '{"existing":123}')
        self.assertCountEqual(self.root.iterdir(), [prefs, self.watchlist])

    def test_invalid_actions_cannot_submit_external_links_or_modify_existing_data(self):
        change_watchlist(self.watchlist, {"action": "save", "creator_id": "caseoh"})
        before = self.watchlist.read_bytes()
        for payload in (
            {"action": "save", "creator_id": "https://www.youtube.com/@anything"},
            {"action": "save", "creator_id": "caseoh", "url": "https://example.test/"},
            {"action": "add_starters", "confirm": "unexpected"},
            {"action": "monitor", "creator_id": "caseoh"},
        ):
            with self.assertRaises(ValueError):
                change_watchlist(self.watchlist, payload)
        self.assertEqual(self.watchlist.read_bytes(), before)

    def test_http_read_and_local_write_use_no_discovery_no_network_to_sources(self):
        web = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        address = f"http://127.0.0.1:{web.server_port}"
        url = address + "/api/creator-watchlist"
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        with (
            patch.object(app, "PORT", web.server_port),
            patch.object(app, "REVIEW_DIR", self.root),
            patch.object(app, "discover_youtube_videos") as youtube,
            patch.object(app, "discover_twitch_clips") as twitch,
            patch.object(app, "download_youtube_video") as download,
        ):
            with urlopen(url, timeout=3) as reply:
                self.assertEqual(json.load(reply)["saved_count"], 0)
                self.assertEqual(reply.headers["Cache-Control"], "no-store")
            self.assertFalse(self.watchlist.exists())
            common = {"Content-Type": "application/json", "X-SOE-Watchlist-Intent": "save"}
            payload = b'{"action":"save","creator_id":"caseoh"}'
            for headers in (common, {**common, "Origin": "https://other.test"}):
                with self.assertRaises(HTTPError) as blocked:
                    urlopen(Request(url, data=payload, headers=headers), timeout=3)
                self.assertEqual(blocked.exception.code, 403)
                blocked.exception.close()
            with urlopen(Request(url, data=payload, headers={**common, "Origin": address}), timeout=3) as reply:
                self.assertEqual(json.load(reply)["saved_count"], 1)
            with urlopen(url, timeout=3) as reply:
                self.assertEqual(json.load(reply)["saved_count"], 1)
            for source_call in (youtube, twitch, download):
                source_call.assert_not_called()
