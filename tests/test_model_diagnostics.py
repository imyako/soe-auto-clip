from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import soe_model_diagnostics as diagnostics
import soe_twitch_auto_ingest as app


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(diagnostics, "_CACHE", None))
        self.enterContext(patch.object(diagnostics, "_LAST_WHISPER_FALLBACK", None))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def local_server(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_nvidia_reads_only_the_fixed_command_and_skips_invalid_measurements(self):
        trusted = self.root / "nvidia-smi.exe"
        trusted.touch()
        output = 'RTX Fixture, 8192, 12288\nMissing, N/A, 12288\nBad, 8, 4\n'
        with (
            patch.object(diagnostics, "_nvidia_smi_paths", return_value=(Path("relative.exe"), trusted)),
            patch.object(diagnostics, "_run_readonly", return_value=output) as probe,
        ):
            result = diagnostics._nvidia()
        self.assertEqual(result["status"], "detected")
        self.assertEqual(result["devices"], [{"name": "RTX Fixture", "free_bytes": 8192 * diagnostics.MIB,
                                              "total_bytes": 12288 * diagnostics.MIB}])
        probe.assert_called_once_with([str(trusted), "--query-gpu=name,memory.free,memory.total",
                                       "--format=csv,noheader,nounits"])

    def test_unverified_or_remote_ollama_is_not_contacted(self):
        with patch.object(diagnostics, "_models") as probe:
            value = diagnostics._ollama(("example.com", 80), "qwen3.5:9b", 8192)
        self.assertEqual(value["status"], "not_tested")
        probe.assert_not_called()

    def test_cache_no_extra_collections_and_separate_previous_fallback(self):
        with patch.object(diagnostics, "_collect", return_value={"checked_at": "now"}) as collect:
            first = diagnostics.read_model_diagnostics(self.root, None, "qwen3.5:9b", 8192)
            diagnostics.note_whisper_cuda_load_failure()
            second = diagnostics.read_model_diagnostics(self.root, None, "qwen3.5:9b", 8192)
        collect.assert_called_once()
        self.assertEqual(first["whisper_cuda"]["status"], "not_tested")
        self.assertIsNone(first["whisper_cuda"]["last_confirmed_cublas_fallback_at"])
        self.assertEqual(second["whisper_cuda"]["status"], "not_tested")
        self.assertIsNotNone(second["whisper_cuda"]["last_confirmed_cublas_fallback_at"])

    def test_concurrent_check_does_not_start_a_second_probe(self):
        started, release = threading.Event(), threading.Event()
        result = []

        def held_probe(*_args):
            started.set()
            if not release.wait(4):
                raise AssertionError("Fixture did not release")
            return {"checked_at": "done"}

        with patch.object(diagnostics, "_collect", side_effect=held_probe) as collect:
            first = threading.Thread(target=lambda: result.append(
                diagnostics.read_model_diagnostics(self.root, None, "qwen3.5:9b", 8192)))
            first.start()
            try:
                self.assertTrue(started.wait(2))
                self.assertIsNone(diagnostics.read_model_diagnostics(self.root, None, "qwen3.5:9b", 8192))
            finally:
                release.set()
                first.join(timeout=3)
            self.assertFalse(first.is_alive())
        collect.assert_called_once()
        self.assertEqual(result[0]["checked_at"], "done")

    def test_real_app_endpoint_and_real_ollama_fixture_metadata_gets_only(self):
        paths = []
        class OllamaFixture(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                model = {"name": "qwen3.5:9b", "size": 5000000000}
                if self.path == "/api/ps":
                    model.update(context_length=4096, size_vram=123456)
                raw = json.dumps({"models": [model]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(raw)

        model_server = self.local_server(OllamaFixture)
        web = self.local_server(app.Handler)
        url = f"http://127.0.0.1:{web.server_port}/api/model-diagnostics"
        with (
            patch.object(app, "PORT", web.server_port),
            patch.object(app, "ROOT", self.root),
            patch.object(app, "local_ollama_address", return_value=("127.0.0.1", model_server.server_port)),
            patch.object(app, "DEFAULT_VISUAL_AI_MODEL", "qwen3.5:9b"),
            patch.object(diagnostics, "_nvidia", return_value={"status": "detected", "devices": []}),
            patch.object(app, "queue_visual_ai_setup") as setup,
        ):
            with self.assertRaises(HTTPError) as denied:
                urlopen(url, timeout=3)
            self.assertEqual(denied.exception.code, 403)
            denied.exception.close()
            self.assertFalse(paths)
            with self.assertRaises(HTTPError) as cross:
                urlopen(Request(url, headers={"X-SOE-Diagnostics": "local", "Origin": "https://other.test"}), timeout=3)
            self.assertEqual(cross.exception.code, 403)
            cross.exception.close()
            with urlopen(Request(url, headers={"X-SOE-Diagnostics": "local"}), timeout=5) as response:
                payload = json.load(response)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            setup.assert_not_called()
        self.assertEqual(paths, ["/api/tags", "/api/ps"])
        self.assertEqual(payload["ollama"]["loaded_context_tokens"], 4096)
        self.assertEqual(payload["ollama"]["review_context_tokens"], 8192)
        self.assertEqual(payload["ollama"]["loaded_vram_bytes"], 123456)
        self.assertTrue(payload["soe_data_disk"]["free_bytes"] > 0)
        self.assertEqual(payload["whisper_cuda"]["status"], "not_tested")
        self.assertEqual(list(self.root.iterdir()), [])
