from __future__ import annotations

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import soe_twitch_auto_ingest as server


class ScanReadinessTests(unittest.TestCase):
    def setUp(self):
        self.original_state = dict(server.STATE)
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server, "STATUS_FILE", Path(self.temp) / "state.json"))
        self.cancel_file = Path(self.temp) / "cancel"
        self.enterContext(patch.object(server, "CANCEL_FILE", self.cancel_file))
        self.enterContext(patch.object(server, "VISUAL_AI_SETUP_STATE", {"status": "idle"}))
        self.start = self.enterContext(patch.object(server, "queue_visual_ai_setup", return_value=True))
        self.discover_youtube = self.enterContext(patch.object(server, "discover_youtube_videos", return_value=[]))
        self.discover_twitch = self.enterContext(patch.object(server, "discover_twitch_clips", return_value=[]))
        self.download = self.enterContext(patch.object(server, "download_youtube_video"))
        self.edit = self.enterContext(patch.object(server, "process_youtube_item"))
        for name in ("update_youtube_reference_feed", "update_reference_feed"):
            self.enterContext(patch.object(server, name))
        self.enterContext(patch("soe_learning.record_scan_observations", return_value={
            "candidates_observed": 0, "features_observed": 0, "scan_count": 0,
        }))
        self.enterContext(patch("soe_learning.personalize_scan_candidates", side_effect=lambda items: items))

    def tearDown(self):
        with server.LOCK:
            server.STATE.clear()
            server.STATE.update(self.original_state)

    def post(self, path, data):
        # Run the actual dashboard handler and scan worker, without user data.
        dashboard = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        request = Request(
            f"http://127.0.0.1:{dashboard.server_port}{path}",
            data=json.dumps(data).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        thread = threading.Thread(target=dashboard.handle_request, daemon=True)
        thread.start()
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read())
        finally:
            thread.join(timeout=3)
            dashboard.server_close()

    def assert_blocked_without_media_work(self):
        self.discover_youtube.assert_not_called()
        self.discover_twitch.assert_not_called()
        self.download.assert_not_called()
        self.edit.assert_not_called()
        self.assertEqual(server.STATE["downloaded"], 0)
        self.assertEqual(server.STATE["processed"], 0)
        self.assertFalse(server.SCAN_MUTEX.locked())

    def test_manual_api_reports_missing_model_without_media_or_pull(self):
        model_missing = {"ready": False, "server_ready": True, "error": "The model is not installed."}
        with patch.object(server, "inspect_visual_ai", return_value=model_missing):
            status, _ = self.post("/api/scan", {})
            self.assertEqual(status, 202)
            self.assertTrue(server.SCAN_FINISHED.wait(3))
        self.assert_blocked_without_media_work()
        self.start.assert_not_called()
        self.assertEqual(server.STATE["status"], "error")
        self.assertIn("Visual AI setup required", server.STATE["message"])
        self.assertIn("The model is not installed", server.STATE["message"])

    def test_manual_api_starts_installed_service_then_scans(self):
        offline = {"ready": False, "server_ready": False, "ollama_installed": True}
        with patch.object(server, "inspect_visual_ai", side_effect=[offline, {"ready": True}]):
            self.assertEqual(self.post("/api/scan", {})[0], 202)
            self.assertTrue(server.SCAN_FINISHED.wait(3))
        self.start.assert_called_once_with(allow_download=False)
        self.discover_youtube.assert_called_once()
        self.discover_twitch.assert_called_once()
        self.assertEqual(server.STATE["status"], "complete")

    def test_unreachable_service_deadline_releases_manual_scan_slot(self):
        offline = {"ready": False, "server_ready": False, "ollama_installed": True,
                   "error": "Ollama is not responding."}
        with patch.object(server, "inspect_visual_ai", return_value=offline), patch.object(
            server, "SCAN_VISUAL_START_TIMEOUT", 0,
        ):
            server.scan_and_process(manual=True)
        self.start.assert_called_once_with(allow_download=False)
        self.assert_blocked_without_media_work()
        self.assertEqual(server.STATE["status"], "error")
        self.assertIn("No sources were downloaded or transcribed", server.STATE["message"])

    def test_scheduled_scan_does_not_start_offline_ollama(self):
        offline = {"ready": False, "server_ready": False, "ollama_installed": True}
        with patch.object(server, "inspect_visual_ai", return_value=offline):
            server.scan_and_process()
        self.start.assert_not_called()
        self.assert_blocked_without_media_work()

    def test_cancel_during_preflight_takes_priority_over_ready(self):
        def probe(**_):
            self.cancel_file.touch()
            return {"ready": True}
        with patch.object(server, "inspect_visual_ai", side_effect=probe):
            server.scan_and_process(manual=True)
        self.assert_blocked_without_media_work()
        self.assertEqual(server.STATE["status"], "cancelled")

    def test_remote_configuration_neither_requests_nor_starts_anything(self):
        with patch.object(server, "DEFAULT_OLLAMA_GENERATE_URL", "http://localhost.example.org/api/generate"), patch.object(
            server.urllib.request, "urlopen",
        ) as request, patch.object(server.subprocess, "Popen") as spawn:
            server.scan_and_process(manual=True)
            server.run_visual_ai_setup()
        request.assert_not_called()
        spawn.assert_not_called()
        self.start.assert_not_called()
        self.assert_blocked_without_media_work()
        self.assertIn("Use a local Ollama HTTP endpoint", server.STATE["message"])

    def test_delete_does_not_replace_the_active_scan_message(self):
        server.set_state(status="processing", message="Processing source 2 of 3…")
        with patch.object(server, "delete_output_clip", return_value={"deleted": ["fixture.mp4"]}):
            status, result = self.post("/api/outputs/delete", {"clip_id": "fixture01"})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertIn("source video was not changed", result["message"])
        self.assertEqual(server.STATE["message"], "Processing source 2 of 3…")
