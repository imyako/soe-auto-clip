from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import soe_bootstrap as updater
import soe_twitch_auto_ingest as server


class AppShutdownTests(unittest.TestCase):
    def test_native_window_close_stops_owned_children_and_closes_server(self) -> None:
        process_options = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
            else {"start_new_session": True}
        )
        owned = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **process_options)
        live_owned = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **process_options)
        unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **process_options)
        fake_server = Mock()
        live_session = Mock()
        fake_webview = SimpleNamespace(create_window=Mock(), start=Mock(return_value=None))
        initial_state = dict(server.STATE)
        real_thread = threading.Thread
        try:
            with (
                tempfile.TemporaryDirectory() as tmp,
                patch.dict(sys.modules, {"webview": fake_webview}),
                patch.dict(os.environ, {"SOE_HEADLESS_SMOKE_TEST": "0"}),
                patch.object(server, "ThreadingHTTPServer", return_value=fake_server),
                patch.object(server.threading, "Thread") as thread,
                patch.object(server, "update_youtube_reference_feed"),
                patch.object(server, "load_automation_settings", return_value={"enabled": False, "interval_hours": 6}),
                patch.object(server, "save_json"),
                patch.object(server, "ACTIVE_PROCESSES", {owned.pid: owned}),
                patch.object(server, "ACTIVE_PROCESS", None),
                patch.object(server, "LIVE_EDIT_PROCESSES", {live_owned.pid: live_owned}),
                patch.object(server, "LIVE_SESSION", live_session),
            ):
                # Workers are tested separately; a native window returning is the trigger here.
                def launch_worker(*args, **kwargs):
                    if kwargs.get("name") == "SOE-cancel-escalation":
                        return real_thread(*args, **kwargs)
                    return Mock()
                thread.side_effect = launch_worker
                path = Path(tmp)
                with (
                    patch.object(server, "REVIEW_DIR", path / "review"),
                    patch.object(server, "INBOX", path / "inbox"),
                    patch.object(server, "CLIPS_ROOT", path / "clips"),
                    patch.object(server, "CANCEL_FILE", path / "cancel.flag"),
                ):
                    server.main()
                fake_webview.start.assert_called_once()
                live_session.stop.assert_called_once()
                fake_server.shutdown.assert_called_once()
                fake_server.server_close.assert_called_once()
                self.assertTrue(server.APP_SHUTTING_DOWN.is_set())
                self.assertFalse(server.reserve_scan())
                owned.wait(timeout=4)
                live_owned.wait(timeout=4)
                self.assertIsNone(unrelated.poll(), "An unowned process was touched.")
        finally:
            server.APP_SHUTTING_DOWN.clear()
            server.AUTO_SCAN_WAKE.clear()
            with server.LOCK:
                server.STATE.clear()
                server.STATE.update(initial_state)
            for process in (owned, live_owned, unrelated):
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=4)

    def test_shutdown_wait_for_scan_is_bounded(self) -> None:
        try:
            acquired = server.SCAN_MUTEX.acquire(blocking=False)
            self.assertTrue(acquired)
            with (
                patch.object(server, "request_stop_active_process", return_value=0),
                patch.object(server.SCAN_FINISHED, "wait", return_value=False) as wait,
                patch("builtins.print") as output,
            ):
                server.shutdown_local_activity(scan_timeout=0.2)
            wait.assert_called_once_with(timeout=0.2)
            output.assert_called_with("SOE closing: scan did not acknowledge shutdown in time.")
        finally:
            if acquired:
                server.SCAN_MUTEX.release()
            server.APP_SHUTTING_DOWN.clear()
            server.AUTO_SCAN_WAKE.clear()


class InstallerCompletionTests(unittest.TestCase):
    def test_zero_exit_with_stale_marker_reports_incomplete_update(self) -> None:
        payload = b"test installer, never executed"
        release = {
            "tag_name": "soe-build-next",
            "assets": [
                {"name": updater.SETUP_NAME, "browser_download_url": "installer"},
                {"name": updater.HASH_NAME, "browser_download_url": "hash"},
            ],
        }
        responses = {
            updater.API: json.dumps(release).encode(),
            "installer": payload,
            "hash": hashlib.sha256(payload).hexdigest().encode(),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "SOE-release.txt"
            marker.write_text("soe-build-old", encoding="utf-8")
            with patch.object(updater, "fetch", side_effect=responses.__getitem__), patch.object(
                updater.subprocess, "run"
            ) as run:
                with self.assertRaisesRegex(RuntimeError, "without confirming soe-build-next"):
                    updater.update_if_needed(root)
                args = run.call_args.args[0]
                self.assertIn("/CLOSEAPPLICATIONS", args)
                self.assertNotIn("/FORCECLOSEAPPLICATIONS", args)
                run.side_effect = lambda *_args, **_kwargs: marker.write_text(
                    "soe-build-next", encoding="utf-8"
                )
                updater.update_if_needed(root)
