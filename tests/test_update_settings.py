from __future__ import annotations

import hashlib
import io
import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import soe_app_updates as updates
import soe_bootstrap as launcher
import soe_twitch_auto_ingest as backend

OLD_SHA = "a" * 40
NEW_SHA = "b" * 40


def release(tag, *, preview=False, sha=NEW_SHA):
    name = "SOE-Preview-Setup.exe" if preview else "SOE-Setup.exe"
    return {
        "id": 123, "tag_name": tag, "target_commitish": sha, "draft": False,
        "prerelease": preview, "published_at": "2026-12-11T22:00:00Z",
        "assets": [
            {"name": asset, "size": 200, "state": "uploaded",
             "browser_download_url": f"{updates.PUBLIC}/download/{tag}/{asset}"}
            for asset in (name, name + ".sha256")
        ],
    }


def placement(root, tag, sha=None):
    (root / "SOE-release.txt").write_text(tag, encoding="utf-8")
    if sha:
        (root / "SOE-preview.txt").write_text(sha, encoding="utf-8")


class ChannelTests(unittest.TestCase):
    def test_stable_rejects_prerelease_downgrade_unknown_and_arbitrary_urls(self):
        installed = updates.Installed("stable", "soe-build-493")
        for item in (release("soe-build-492"), release("soe-preview-bbbbbbb", preview=True), release("v1.1.1")):
            self.assertIsNone(updates.candidate_from_release(item, installed))
        good = release("soe-build-494")
        self.assertEqual(updates.candidate_from_release(good, installed).tag, "soe-build-494")
        good["assets"][0]["browser_download_url"] = "https://github.com/other/account/releases/download/bad/setup.exe"
        self.assertIsNone(updates.candidate_from_release(good, installed))

    def test_preview_uses_installed_sha_not_tag_sort_and_requires_forward_ancestry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            placement(root, "soe-preview-48895390571-1", OLD_SHA)
            previews = [release("soe-build-494"), release("soe-preview-bbbbbbb", preview=True)]
            with patch.object(updates, "api_json", side_effect=[previews, {"status": "ahead", "ahead_by": 2, "behind_by": 0}]) as get:
                installed, match = updates.check_for_update(root)
                self.assertEqual((installed.channel, match.sha), ("preview", NEW_SHA))
                self.assertEqual(get.call_args.args[0], f"/compare/{OLD_SHA}...{NEW_SHA}?per_page=1")
            for info in ({"status":"behind", "ahead_by":0, "behind_by":2}, {"status":"diverged", "ahead_by":2, "behind_by":1}):
                with patch.object(updates, "api_json", side_effect=[previews, info]):
                    self.assertIsNone(updates.check_for_update(root)[1])

    def test_unknown_preview_does_not_fall_back_to_stable(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            placement(root, "soe-preview-48895390571-1", "invalid")
            with patch.object(updates, "api_json") as get:
                self.assertFalse(updates.check_for_update(root)[0].known)
                get.assert_not_called()


class MemoryResponse(io.BytesIO):
    headers = {}


class InstallerTests(unittest.TestCase):
    def test_checksum_failure_never_launches(self):
        target = updates.candidate_from_release(release("soe-build-494"), updates.Installed("stable", "soe-build-493"))
        with tempfile.TemporaryDirectory() as folder, patch.object(
            updates, "open_official", side_effect=[MemoryResponse(b"0"*64 + b"  SOE-Setup.exe"), MemoryResponse(b"bad")]
        ), patch.object(updates.subprocess, "run") as run:
            with self.assertRaisesRegex(updates.UpdateError, "SHA-256"):
                updates.run_confirmed_installer(target, Path(folder), Path(folder))
            run.assert_not_called()

    def test_verified_preview_launch_is_interactive_and_requires_new_marker(self):
        candidate = updates.candidate_from_release(release("soe-preview-bbbbbbb", preview=True), updates.Installed("preview", "soe-preview-1-1", OLD_SHA))
        self.assertIsNotNone(candidate)
        payload = b"synthetic fixture"
        encoded = f"{hashlib.sha256(payload).hexdigest()}  SOE-Preview-Setup.exe".encode()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            placement(root, "soe-preview-1-1", OLD_SHA)
            response = lambda _: MemoryResponse(encoded)
            with patch.object(updates, "open_official", side_effect=[response(0), MemoryResponse(payload)]), patch.object(updates.subprocess, "run") as run:
                with self.assertRaisesRegex(updates.UpdateError, "without confirming"):
                    updates.run_confirmed_installer(candidate, root, root)
                self.assertIn(f"/DIR={root}", run.call_args.args[0])
                self.assertNotIn("/VERYSILENT", run.call_args.args[0])
                self.assertNotIn("/FORCECLOSEAPPLICATIONS", run.call_args.args[0])
            with patch.object(updates, "open_official", side_effect=[response(0), MemoryResponse(payload)]), patch.object(
                updates.subprocess, "run", side_effect=lambda *a, **k: placement(root, "soe-preview-2-1", NEW_SHA)
            ):
                updates.run_confirmed_installer(candidate, root, root)

    def test_download_reports_only_staged_bytes_and_verifies_before_launch(self):
        target = updates.candidate_from_release(release("soe-build-494"), updates.Installed("stable", "soe-build-493"))
        payload = b"a" * (256 * 1024) + b"b" * 17
        sidecar = f"{hashlib.sha256(payload).hexdigest()}  SOE-Setup.exe".encode()
        for known_size in (True, False):
            with self.subTest(known_size=known_size), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                response = MemoryResponse(payload)
                response.headers = {"Content-Length": str(len(payload))} if known_size else {}
                seen = []
                with patch.object(updates, "open_official", side_effect=[MemoryResponse(sidecar), response]), patch.object(
                    updates.subprocess, "run", side_effect=lambda *a, **k: placement(root, "soe-build-494")
                ):
                    updates.run_confirmed_installer(target, root, root,
                        progress=lambda state, got, total: seen.append((state, got, total)),
                        before_launch=lambda: seen.append(("launch",)))
                total = len(payload) if known_size else None
                self.assertEqual(seen, [
                    ("preparing", 0, None), ("downloading", 0, total), ("downloading", 256 * 1024, total),
                    ("downloading", len(payload), total), ("verifying", len(payload), total), ("launch",),
                ])

    def test_start_menu_only_launches_app_no_update(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "SOE.exe").touch()
            with patch.object(launcher.sys, "executable", str(root / "SOE-Updater.exe")), patch.object(
                launcher.sys, "frozen", True, create=True
            ), patch.object(launcher.subprocess, "Popen") as popen:
                self.assertEqual(launcher.main(), 0)
                self.assertEqual(popen.call_args.args[0], [str(root / "SOE.exe")])


class UpdateApiTests(unittest.TestCase):
    def setUp(self):
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), backend.Handler)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.port}"
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.addCleanup(backend.UPDATE_TICKET.clear)
        self.addCleanup(backend.UPDATE_IN_PROGRESS.clear)

    def request(self, path, payload=None, origin=None):
        kwargs = {}
        if payload is not None:
            kwargs = {
                "data": json.dumps(payload).encode(),
                "headers": {"Content-Type": "application/json", "X-SOE-Update-Intent": "confirmed",
                            "Origin": origin or self.origin},
            }
        try:
            with urllib.request.urlopen(urllib.request.Request(self.origin + path, **kwargs), timeout=3) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_worker_status_tracks_bytes_and_terminal_error_without_stale_values(self):
        installed = updates.Installed("stable", "soe-build-493")
        candidate = updates.candidate_from_release(release("soe-build-494"), installed)
        arrived = threading.Event()
        proceed = threading.Event()
        def download(*args, progress, before_launch):
            progress("downloading", 0, 100)
            arrived.set()
            proceed.wait(timeout=3)
            progress("verifying", 100, 100)
            raise updates.UpdateError("Test checksum failed")

        self.addCleanup(backend.UPDATE_STATUS.update, state="idle", message="No update installation has started.",
                        downloaded_bytes=0, total_bytes=None)
        with patch.object(backend, "PORT", self.port), patch.object(backend, "can_install_update", return_value=True), patch.object(
            updates, "check_for_update", return_value=(installed, candidate)
        ), patch.object(updates, "run_confirmed_installer", side_effect=download):
            try:
                code, result = self.request("/api/updates/check")
                self.assertEqual(code, 200)
                code, _ = self.request("/api/updates/install", {"token": result["install_token"], "confirm": True})
                self.assertEqual(code, 202)
                self.assertTrue(arrived.wait(timeout=3))
                code, status = self.request("/api/updates/status")
                self.assertEqual(code, 200)
                self.assertEqual((status["state"], status["downloaded_bytes"], status["total_bytes"]), ("downloading", 0, 100))
            finally:
                proceed.set()
            for _ in range(30):
                _, status = self.request("/api/updates/status")
                if status["state"] == "error":
                    break
                threading.Event().wait(.02)
            self.assertEqual((status["state"], status["message"]), ("error", "Test checksum failed"))

    def test_check_never_installs_and_foreign_or_busy_confirm_is_denied(self):
        installed = updates.Installed("stable","soe-build-493")
        candidate = updates.candidate_from_release(release("soe-build-494"), installed)
        with patch.object(backend, "PORT", self.port), patch.object(backend, "can_install_update", return_value=True), patch.object(
            updates, "check_for_update", return_value=(installed,candidate)
        ), patch.object(updates, "run_confirmed_installer") as run:
            code, result = self.request("/api/updates/check")
            self.assertEqual(code, 200)
            self.assertTrue(result["install_token"])
            payload = {"token":result["install_token"],"confirm":True}
            self.assertEqual(self.request("/api/updates/install",payload,"https://example.com")[0],403)
            self.assertEqual(self.request("/api/updates/install",{**payload,"url":"https://example.com"})[0],400)
            self.assertEqual(self.request("/api/updates/install",{**payload,"confirm":False})[0],400)
            lock = backend.SCAN_MUTEX
            with lock:
                self.assertEqual(self.request("/api/updates/install",payload)[0],409)
            with patch.object(backend, "LIVE_SESSION", type("Active", (), {"is_active": lambda self: True})()):
                self.assertEqual(self.request("/api/updates/install",payload)[0],409)
            draining = type("Draining", (), {"is_active": lambda self: False, "is_finishing_clips": lambda self: True})()
            with patch.object(backend, "LIVE_SESSION", draining):
                self.assertEqual(self.request("/api/updates/install",payload)[0],409)
            with patch.object(backend, "can_install_update", return_value=False):
                self.assertEqual(self.request("/api/updates/install",payload)[0],409)
            run.assert_not_called()
            self.assertEqual(self.request("/api/updates/install",payload)[0],202)
            self.assertEqual(self.request("/api/updates/install",payload)[0],409)
            run.assert_called_once()
