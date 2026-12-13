from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from email.message import Message
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import soe_download_cache as cache
import soe_twitch_auto_ingest as ingest

ID = "Ab123_Yz-01"
OTHER = "Ab123_Yz-02"


class DownloadCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "downloads" / "YouTube"
        self.root.mkdir(parents=True)
        self.now = time.time() + 16 * cache.DAY

    def file(self, name, data=b"x" * 120_000, root=None):
        path = (self.root if root is None else root) / name
        path.write_bytes(data)
        return path

    def test_only_archived_completed_media_and_exact_snapshots(self):
        eligible = self.file(ID + ".mp4")
        preserved = [self.file(OTHER + ".webm"), self.file(ID + ".mp4.part"),
                     self.file(ID + ".json"), self.file(ID + ".f137.mp4"),
                     self.file("not-an-id.mp4"), self.file(ID + ".mov", root=self.home)]
        link = self.root / (ID + ".webm")
        os.link(eligible, link)
        self.assertIsNone(cache.inventory(self.root, {ID}, now=self.now)["plan_token"])
        link.unlink()
        self.assertIsNone(cache.inventory(self.root, {ID}, now=time.time())["plan_token"])
        plan = cache.inventory(self.root, {ID, "not-an-id"}, now=self.now)
        self.assertEqual(plan["eligible_files"], 1)
        self.assertEqual(plan["eligible_bytes"], 120_000)
        self.assertEqual(plan["total_files"], 2)
        result = cache.clean(self.root, {ID}, plan["plan_token"], now=self.now)
        self.assertEqual(result, {"ok": True, "removed_files": 1, "removed_bytes": 120_000})
        self.assertFalse(eligible.exists())
        self.assertTrue(all(p.exists() for p in preserved))
        with self.assertRaises(ValueError):
            cache.clean(self.root, {ID}, plan["plan_token"], now=self.now)

    def test_changed_file_invalidates_entire_plan(self):
        first = self.file(ID + ".mp4")
        changed = self.file(OTHER + ".webm")
        plan = cache.inventory(self.root, {ID, OTHER}, now=self.now)
        changed.write_bytes(b"y" * 130_000)
        with self.assertRaises(ValueError):
            cache.clean(self.root, {ID, OTHER}, plan["plan_token"], now=self.now)
        self.assertTrue(first.exists())
        self.assertTrue(changed.exists())

    def test_symlink_file_and_directory_untouched(self):
        original = self.file(ID + ".mp4", root=self.home)
        link = self.root / original.name
        redirected = self.home / "redirected"
        try:
            link.symlink_to(original)
            redirected.symlink_to(self.root, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Symlink support unavailable: {exc}")
        self.assertIsNone(cache.inventory(self.root, {ID}, now=self.now)["plan_token"])
        self.assertTrue(cache.inventory(redirected, {ID}, now=self.now)["blocked"])
        self.assertTrue(original.exists())

    def test_windows_reparse_attribute_is_rejected(self):
        from types import SimpleNamespace
        import stat
        self.assertTrue(cache.is_link(SimpleNamespace(
            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
        )))

    def test_api_requires_local_confirmation_and_blocks_starting_and_active_scan(self):
        target = self.file(ID + ".mp4")
        with patch.object(ingest, "YT_DOWNLOAD_ROOT", self.root), patch.object(
            ingest, "load_youtube_archive", return_value={ID}
        ), patch.object(cache.time, "time", return_value=self.now):
            handler = object.__new__(ingest.Handler)
            handler.path = "/api/storage/download-cache"
            handler.headers = Message()
            handler.headers["Host"] = f"127.0.0.1:{ingest.PORT}"
            replies = []
            handler.send_json = lambda status, body: replies.append((status, body))
            handler.do_GET()
            status, plan = replies[-1]
            self.assertEqual(status, 200)
            self.assertTrue(plan["plan_token"])
            handler.body = lambda: {"confirm": True, "plan_token": plan["plan_token"]}
            handler.do_POST()
            self.assertEqual(replies[-1][0], 403)
            self.assertTrue(target.exists())
            handler.headers["Origin"] = f"http://127.0.0.1:{ingest.PORT}"
            handler.headers["X-SOE-Cleanup-Intent"] = "confirmed"
            handler.headers["Content-Type"] = "application/json"
            with ingest.SCAN_MUTEX:
                handler.do_GET()
                self.assertTrue(replies[-1][1]["blocked"])
                handler.do_POST()
                self.assertEqual(replies[-1][0], 409)
                self.assertTrue(target.exists())
            handler.do_POST()
            self.assertEqual(replies[-1][0], 200)
            self.assertFalse(target.exists())

    def test_manual_cleanup_blocks_while_live_clip_drains(self):
        target = self.file(ID + ".mp4")
        with patch.object(ingest, "YT_DOWNLOAD_ROOT", self.root), patch.object(
            ingest, "load_youtube_archive", return_value={ID}
        ), patch.object(cache.time, "time", return_value=self.now), patch.object(
            ingest, "LIVE_SESSION"
        ) as live:
            live.is_active.return_value = False
            live.is_finishing_clips.return_value = True
            token = cache.inventory(self.root, {ID}, now=self.now)["plan_token"]
            handler = object.__new__(ingest.Handler)
            handler.path = "/api/storage/download-cache"
            handler.headers = Message()
            handler.headers["Host"] = f"127.0.0.1:{ingest.PORT}"
            handler.headers["Origin"] = f"http://127.0.0.1:{ingest.PORT}"
            handler.headers["X-SOE-Cleanup-Intent"] = "confirmed"
            handler.headers["Content-Type"] = "application/json"
            responses = []
            handler.send_json = lambda status, body: responses.append((status, body))
            handler.do_GET()
            self.assertTrue(responses[-1][1]["blocked"])
            self.assertIsNone(responses[-1][1]["plan_token"])
            handler.body = lambda: {"confirm": True, "plan_token": token}
            handler.do_POST()
            self.assertEqual(responses[-1][0], 409)
            self.assertTrue(target.exists())

    def test_shipped_cleanup_ui_sends_required_local_intent_header(self):
        dashboard = (Path(__file__).resolve().parents[1] / "assets" / "twitch_auto.html").read_text(encoding="utf-8")
        for endpoint in ("/api/storage/download-cache", "/api/storage/download-cache/automatic"):
            request = (f'fetch("{endpoint}",{{method:"POST",'
                       'headers:{"Content-Type":"application/json","X-SOE-Cleanup-Intent":"confirmed"},')
            self.assertIn(request, dashboard)

    def test_automatic_default_off_and_explicit_preference_pauses_for_work(self):
        target = self.file(ID + ".mp4")
        pref = self.home / "automatic.json"
        with patch.object(ingest, "YT_DOWNLOAD_ROOT", self.root), patch.object(
            ingest, "CACHE_CLEANUP_SETTINGS", pref
        ), patch.object(ingest, "load_youtube_archive", return_value={ID}), patch.object(
            cache.time, "time", return_value=self.now
        ):
            self.assertIsNone(ingest.automatic_cache_maintenance())
            pref.write_text('{"enabled":true}', encoding="utf-8")
            self.assertIsNone(ingest.automatic_cache_maintenance())
            pref.write_text('{"enabled":"true","consent_version":1}', encoding="utf-8")
            self.assertIsNone(ingest.automatic_cache_maintenance())
            cache.save_automatic(pref, True)
            self.assertTrue(cache.automatic_enabled(pref))
            with ingest.SCAN_MUTEX:
                self.assertIsNone(ingest.automatic_cache_maintenance())
            with patch.object(ingest, "LIVE_SESSION") as live:
                live.is_active.return_value = False
                live.is_finishing_clips.return_value = True
                self.assertIsNone(ingest.automatic_cache_maintenance())
            self.assertTrue(target.exists())
            self.assertEqual(ingest.automatic_cache_maintenance()["removed_files"], 1)
            self.assertFalse(target.exists())
            cache.save_automatic(pref, False)
            self.assertFalse(cache.automatic_enabled(pref))

    def test_automatic_endpoint_only_confirms_explicit_enable_and_never_deletes(self):
        target = self.file(ID + ".mp4")
        pref = self.home / "automatic.json"
        with patch.object(ingest, "CACHE_CLEANUP_SETTINGS", pref):
            handler = object.__new__(ingest.Handler)
            handler.path = "/api/storage/download-cache/automatic"
            handler.headers = Message()
            handler.headers["Host"] = f"127.0.0.1:{ingest.PORT}"
            handler.headers["Origin"] = f"http://127.0.0.1:{ingest.PORT}"
            handler.headers["X-SOE-Cleanup-Intent"] = "confirmed"
            handler.headers["Content-Type"] = "application/json"
            replies = []
            handler.send_json = lambda status, body: replies.append((status, body))
            handler.body = lambda: {"enabled": True, "confirm": False}
            handler.do_POST()
            self.assertEqual(replies[-1][0], 400)
            self.assertFalse(pref.exists())
            handler.body = lambda: {"enabled": True, "confirm": True}
            handler.do_POST()
            self.assertEqual(replies[-1], (200, {"ok": True, "auto_cleanup_enabled": True}))
            self.assertTrue(target.exists())
            handler.body = lambda: {"enabled": False, "confirm": False}
            handler.do_POST()
            self.assertEqual(replies[-1], (200, {"ok": True, "auto_cleanup_enabled": False}))
            self.assertTrue(target.exists())
