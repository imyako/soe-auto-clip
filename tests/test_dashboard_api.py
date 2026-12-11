from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))

import soe_twitch_auto_ingest as soe_server  # noqa: E402


class DashboardApiSmokeTests(unittest.TestCase):
    """Exercise the real local HTTP handler without opening the desktop GUI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), soe_server.Handler)
        cls.thread = threading.Thread(
            target=cls.httpd.serve_forever,
            name="soe-dashboard-api-smoke-test",
            daemon=True,
        )
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def get_json(self, path: str) -> tuple[int, dict]:
        with urlopen(self.base_url + path, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_dashboard_serves_manual_first_studio(self) -> None:
        with urlopen(self.base_url + "/", timeout=5) as response:
            html = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.headers.get("Content-Type", ""))
        self.assertIn('id="scan"', html)
        self.assertIn('id="testYoutube"', html)
        self.assertIn("Scanning starts only when you press Scan", html)
        self.assertIn('data-view-button="studio"', html)
        self.assertIn('data-view-button="discover"', html)
        self.assertIn("Public clip sources", html)
        self.assertIn("No Twitch account", html)
        self.assertNotIn("Connect Twitch", html)
        self.assertNotIn("editor:manage:clips", html)
        self.assertIn('class="studio-library-rail"', html)
        self.assertIn('class="studio-player-column"', html)
        self.assertIn('class="studio-inspector"', html)
        self.assertIn('id="workspaceGrid"', html)
        self.assertIn('function initWorkspaceNavigation()', html)
        self.assertIn('initWorkspaceNavigation();', html)
        self.assertIn('aspect-ratio:9/16', html)
        self.assertIn('width:min(100%,42vh,365px)', html)

    def test_source_dashboard_does_not_use_a_stale_user_data_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "twitch_auto.html").write_text(
                "<!doctype html><title>STALE DASHBOARD</title>", encoding="utf-8"
            )
            with patch.object(soe_server, "ROOT", root), patch.dict(
                os.environ, {"SOE_DASHBOARD_FILE": ""}
            ):
                with urlopen(self.base_url + "/", timeout=5) as response:
                    html = response.read().decode("utf-8")
        self.assertIn("Public clip sources", html)
        self.assertIn("Twitch · Public source ready", html)
        self.assertNotIn("STALE DASHBOARD", html)

    def test_health_endpoint_reports_runtime_contract(self) -> None:
        with patch.object(soe_server, "inspect_visual_ai", return_value={
            "ready": False, "server_ready": False, "model_installed": False,
            "model": "qwen3.5:9b", "error": "Ollama is not running.",
            "setup_command": "ollama pull qwen3.5:9b",
            "download_url": "https://ollama.com/download",
        }):
            status, payload = self.get_json("/api/health")
        self.assertEqual(status, 200)
        self.assertIn("platform", payload)
        self.assertIn("packaged", payload)
        self.assertIn("data_dir", payload)
        self.assertIn("log_file", payload)
        self.assertEqual(
            set(payload.get("tools", {})),
            {"yt_dlp", "deno", "ffmpeg", "ffprobe"},
        )
        self.assertIn("backend", payload.get("core", {}))
        self.assertEqual(payload["visual_ai"]["model"], "qwen3.5:9b")
        self.assertFalse(payload["visual_ai"]["ready"])

    def test_visual_ai_inspector_reports_model_missing(self) -> None:
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return None
            def read(self):
                return json.dumps({"models": [{"name": "llama3.2:latest"}]}).encode("utf-8")

        with patch("soe_twitch_auto_ingest.urllib.request.urlopen", return_value=FakeResponse()):
            result = soe_server.inspect_visual_ai()
        self.assertTrue(result["server_ready"])
        self.assertFalse(result["model_installed"])
        self.assertFalse(result["ready"])
        self.assertEqual(result["setup_command"], "ollama pull qwen3.5:9b")

    def test_visual_ai_inspector_reports_installed_model(self) -> None:
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return None
            def read(self):
                return json.dumps({"models": [{"name": "qwen3.5:9b"}]}).encode("utf-8")

        with patch("soe_twitch_auto_ingest.urllib.request.urlopen", return_value=FakeResponse()):
            result = soe_server.inspect_visual_ai()
        self.assertTrue(result["ready"])
        self.assertTrue(result["model_installed"])

    def test_visual_ai_setup_startup_finds_installed_ollama(self) -> None:
        with patch("soe_twitch_auto_ingest.shutil.which", return_value="/usr/bin/ollama"):
            self.assertEqual(soe_server.ollama_binary_path(), "/usr/bin/ollama")

    def test_visual_ai_setup_uses_ollama_pull_model_request_field(self) -> None:
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return None
            def readline(self):
                if getattr(self, "_sent", False):
                    return b""
                self._sent = True
                return b'{"status":"success"}\\n'

        with patch.object(soe_server, "ollama_api_tags", return_value={"models": []}), patch.object(
            soe_server.urllib.request, "urlopen", return_value=FakeResponse()
        ) as open_url, patch.object(soe_server, "inspect_visual_ai", return_value={"ready": True}):
            soe_server.run_visual_ai_setup(allow_download=True)
        request = open_url.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "qwen3.5:9b")
        self.assertTrue(payload["stream"])
        self.assertNotIn("name", payload)
        self.assertEqual(soe_server.visual_ai_setup_snapshot()["status"], "ready")

    def test_visual_ai_setup_first_pass_never_pulls_missing_model(self) -> None:
        with patch.object(soe_server, "ollama_api_tags", return_value={"models": []}), patch.object(
            soe_server.urllib.request, "urlopen"
        ) as open_url:
            soe_server.run_visual_ai_setup()
        open_url.assert_not_called()
        self.assertEqual(soe_server.visual_ai_setup_snapshot()["status"], "model_missing")

    def test_visual_ai_setup_starts_service_and_detects_existing_model_without_pull(self) -> None:
        tags = {"models": [{"name": soe_server.DEFAULT_VISUAL_AI_MODEL}]}
        with patch.object(soe_server, "ollama_api_tags", side_effect=[OSError("offline"), tags]), patch.object(
            soe_server, "ollama_binary_path", return_value="/tmp/fixture-ollama"
        ), patch.object(soe_server.time, "sleep"), patch.object(soe_server.subprocess, "Popen") as start, patch.object(
            soe_server.urllib.request, "urlopen"
        ) as open_url:
            soe_server.run_visual_ai_setup()
        start.assert_called_once()
        open_url.assert_not_called()
        self.assertEqual(soe_server.visual_ai_setup_snapshot()["status"], "ready")

    def test_visual_ai_setup_offline_never_offers_download(self) -> None:
        with patch.object(soe_server, "ollama_api_tags", side_effect=OSError("offline")), patch.object(
            soe_server, "ollama_binary_path", return_value="/tmp/fixture-ollama"
        ), patch.object(soe_server.time, "sleep"), patch.object(soe_server.subprocess, "Popen"), patch.object(
            soe_server.urllib.request, "urlopen"
        ) as open_url:
            soe_server.run_visual_ai_setup()
        open_url.assert_not_called()
        state = soe_server.visual_ai_setup_snapshot()
        self.assertEqual(state["status"], "error")
        self.assertIn("did not start", state["error"])

    def test_visual_ai_setup_api_requires_missing_model_state_before_download(self) -> None:
        previous = soe_server.visual_ai_setup_snapshot()
        request = Request(
            self.base_url + "/api/visual-ai/setup", data=b'{"confirm_download":true}',
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            soe_server.set_visual_ai_setup_state(status="idle")
            with patch.object(soe_server, "inspect_visual_ai", return_value={"ready": False}), patch.object(
                soe_server, "queue_visual_ai_setup", return_value=False
            ) as queue:
                with self.assertRaises(HTTPError) as caught:
                    urlopen(request, timeout=3)
                self.assertEqual(caught.exception.code, 409)
                queue.assert_not_called()
                soe_server.set_visual_ai_setup_state(status="model_missing")
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 202)
                queue.assert_called_once_with(allow_download=True)
        finally:
            soe_server.set_visual_ai_setup_state(**previous)

    def test_visual_ai_setup_api_returns_current_state_without_duplicate_worker(self) -> None:
        previous = soe_server.visual_ai_setup_snapshot()
        try:
            soe_server.set_visual_ai_setup_state(
                status="downloading", progress=32, message="Downloading layer…"
            )
            request = Request(
                self.base_url + "/api/visual-ai/setup",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with patch.object(soe_server, "inspect_visual_ai", return_value={"ready": False}), patch.object(
                soe_server, "queue_visual_ai_setup", return_value=False
            ):
                with urlopen(request, timeout=3) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    self.assertEqual(response.status, 202)
            self.assertEqual(payload["setup"]["status"], "downloading")
            self.assertEqual(payload["setup"]["progress"], 32)
        finally:
            soe_server.set_visual_ai_setup_state(**previous)

    def test_learning_endpoint_exposes_versioned_snapshot_metadata(self) -> None:
        status, payload = self.get_json("/api/learning")
        self.assertEqual(status, 200)
        self.assertIsInstance(payload.get("snapshots"), list)
        self.assertIn("youtube_analytics", payload)

    def test_status_endpoint_reports_scan_state(self) -> None:
        status, payload = self.get_json("/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(payload.get("twitch_source"), "public")
        self.assertIs(payload.get("twitch_login_required"), False)
        self.assertNotIn("connected", payload)
        self.assertIn("state", payload)
        self.assertIn("status", payload["state"])
        self.assertIn("can_cancel", payload)

    def test_cancel_endpoint_acknowledges_immediately_without_waiting_for_worker(self) -> None:
        previous_state = dict(soe_server.STATE)
        acquired = soe_server.SCAN_MUTEX.acquire(blocking=False)
        self.assertTrue(acquired, "No other test scan should be running.")
        try:
            with tempfile.TemporaryDirectory() as temporary:
                cancel_file = Path(temporary) / "soe_cancel.flag"
                body = b"{}"
                request = Request(
                    self.base_url + "/api/cancel",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with patch.object(soe_server, "CANCEL_FILE", cancel_file), patch.object(
                    soe_server, "ACTIVE_PROCESS", None
                ), patch.object(soe_server.SCAN_FINISHED, "wait", side_effect=AssertionError(
                    "The HTTP cancel handler must not wait for scan completion."
                )), patch.object(soe_server, "stop_process_tree") as stop_tree:
                    with urlopen(request, timeout=2) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                        self.assertEqual(response.status, 202)
                    self.assertTrue(payload.get("cancel_requested"))
                    self.assertTrue(cancel_file.is_file())
                    self.assertTrue(soe_server.SCAN_MUTEX.locked())
                    stop_tree.assert_not_called()
        finally:
            soe_server.SCAN_MUTEX.release()
            with soe_server.LOCK:
                soe_server.STATE.clear()
                soe_server.STATE.update(previous_state)

    def test_cancel_endpoint_terminates_the_active_media_process(self) -> None:
        previous_state = dict(soe_server.STATE)
        acquired = soe_server.SCAN_MUTEX.acquire(blocking=False)
        self.assertTrue(acquired, "No other test scan should be running.")
        class FakeProcess:
            def poll(self):
                return None

        fake_process = FakeProcess()
        try:
            with tempfile.TemporaryDirectory() as temporary:
                cancel_file = Path(temporary) / "soe_cancel.flag"
                request = Request(
                    self.base_url + "/api/cancel",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with patch.object(soe_server, "CANCEL_FILE", cancel_file), patch.object(
                    soe_server, "ACTIVE_PROCESS", fake_process
                ), patch.object(soe_server, "request_stop_process_tree") as stop_process:
                    with urlopen(request, timeout=2) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                        self.assertEqual(response.status, 202)
                    self.assertTrue(payload.get("cancel_requested"))
                    stop_process.assert_called_once_with(fake_process)
        finally:
            soe_server.SCAN_MUTEX.release()
            with soe_server.LOCK:
                soe_server.STATE.clear()
                soe_server.STATE.update(previous_state)

    def test_cancel_stops_a_real_scan_child_then_allows_a_fresh_scan(self) -> None:
        state = dict(soe_server.STATE)
        entered = threading.Event()
        child = []
        scans = []

        def source():
            scans.append(soe_server.cancel_requested())
            if len(scans) == 1:
                soe_server.run_cancellable(
                    [sys.executable, "-c", "import time; time.sleep(30)"], timeout=35,
                )
            return []

        observe = soe_server.observe_active_process

        def capture_process(proc, active):
            observe(proc, active)
            if active:
                child.append(proc)
                entered.set()

        def post(path):
            request = Request(self.base_url + path, data=b"{}", method="POST")
            with urlopen(request, timeout=5) as response:
                return response.status

        try:
            with (
                tempfile.TemporaryDirectory() as temporary,
                patch.object(soe_server, "CANCEL_FILE", Path(temporary) / "cancel.flag"),
                patch.object(soe_server, "STATUS_FILE", Path(temporary) / "status.json"),
                patch.object(soe_server, "inspect_visual_ai", return_value={"ready": True}),
                patch.object(soe_server, "discover_youtube_videos", side_effect=source),
                patch.object(soe_server, "discover_twitch_clips", return_value=[]),
                patch.object(soe_server, "load_youtube_archive", return_value=set()),
                patch.object(soe_server, "load_twitch_clip_archive", return_value=set()),
                patch.object(soe_server, "update_reference_feed"),
                patch.object(soe_server, "update_youtube_reference_feed"),
                patch.object(soe_server, "observe_active_process", side_effect=capture_process),
                patch("soe_learning.record_scan_observations", return_value={
                    "candidates_observed": 0, "features_observed": 0, "scan_count": 0,
                }),
                patch("soe_learning.personalize_scan_candidates", side_effect=lambda items: items),
            ):
                self.assertEqual(post("/api/scan"), 202)
                self.assertTrue(entered.wait(5), "The first scan never launched a child.")
                start = time.monotonic()
                self.assertEqual(post("/api/cancel"), 202)
                self.assertTrue(soe_server.SCAN_FINISHED.wait(5), "Cancel left the scan slot blocked.")
                elapsed = time.monotonic() - start
                self.assertLess(elapsed, 5, "The child should stop far sooner than its 30-second sleep.")
                self.assertIsNotNone(child[0].poll(), "Cancel left the child running.")
                self.assertEqual(soe_server.STATE["status"], "cancelled")

                self.assertEqual(post("/api/scan"), 202)
                self.assertTrue(soe_server.SCAN_FINISHED.wait(5))
                self.assertEqual(soe_server.STATE["status"], "complete")
                self.assertEqual(scans, [False, False])
                self.assertFalse(soe_server.cancel_requested())
                print(f"Test scan released the slot {elapsed:.3f}s after Cancel.")
        finally:
            for proc in child:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            with soe_server.LOCK:
                soe_server.STATE.clear()
                soe_server.STATE.update(state)

    def test_late_cancel_does_not_leave_dashboard_stuck_in_cancelling(self) -> None:
        state = dict(soe_server.STATE)
        try:
            with (
                tempfile.TemporaryDirectory() as temporary,
                patch.object(soe_server, "CANCEL_FILE", Path(temporary) / "cancel.flag"),
                patch.object(soe_server, "STATUS_FILE", Path(temporary) / "status.json"),
            ):
                self.assertTrue(soe_server.reserve_scan())
                try:
                    request = Request(self.base_url + "/api/cancel", data=b"{}", method="POST")
                    with urlopen(request, timeout=5) as response:
                        self.assertEqual(response.status, 202)
                finally:
                    soe_server.finish_scan(status="complete", message="Work looked finished.")
                self.assertEqual(soe_server.STATE["status"], "cancelled")
                self.assertFalse(soe_server.SCAN_MUTEX.locked())
        finally:
            with soe_server.LOCK:
                soe_server.STATE.clear()
                soe_server.STATE.update(state)

    def test_cancel_process_registry_stops_every_registered_child(self) -> None:
        class FakeProcess:
            def __init__(self, pid):
                self.pid = pid
            def poll(self):
                return None

        first = FakeProcess(9101)
        second = FakeProcess(9102)
        with patch.object(soe_server, "ACTIVE_PROCESSES", {9101: first, 9102: second}), patch.object(
            soe_server, "ACTIVE_PROCESS", None
        ), patch.object(soe_server, "request_stop_process_tree") as stop_tree:
            stopped = soe_server.request_stop_active_process()
        self.assertEqual(stopped, 2)
        self.assertEqual(
            [call.args[0] for call in stop_tree.call_args_list],
            [first, second],
        )

    def test_observer_removing_one_child_does_not_clear_another(self) -> None:
        class FakeProcess:
            def __init__(self, pid):
                self.pid = pid
            def poll(self):
                return None

        first = FakeProcess(9201)
        second = FakeProcess(9202)
        with patch.object(soe_server, "ACTIVE_PROCESSES", {}), patch.object(
            soe_server, "ACTIVE_PROCESS", None
        ):
            soe_server.observe_active_process(first, True)
            soe_server.observe_active_process(second, True)
            soe_server.observe_active_process(first, False)
            with patch.object(soe_server, "request_stop_process_tree") as stop_tree:
                stopped = soe_server.request_stop_active_process()
        self.assertEqual(stopped, 1)
        stop_tree.assert_called_once_with(second)

    def test_invalid_automation_settings_are_rejected(self) -> None:
        body = json.dumps({"enabled": "yes", "interval_hours": 6}).encode("utf-8")
        request = Request(
            self.base_url + "/api/automation",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=5)
        self.assertEqual(raised.exception.code, 400)
        payload = json.loads(raised.exception.read().decode("utf-8"))
        self.assertIn("error", payload)
        self.assertIn("enabled or paused", payload["error"])


if __name__ == "__main__":
    unittest.main()
