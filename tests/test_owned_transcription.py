from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

import soe_clip_factory as editor
import soe_core as core
import soe_transcription_worker as worker
import soe_twitch_auto_ingest as server


class OwnedTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.audio = self.root / "fixture.wav"
        self.audio.touch()
        self.started = self.root / "native-started"
        self.attempts = self.root / "backend-attempts"
        package = self.root / "faster_whisper"
        package.mkdir()
        (package / "audio.py").write_text("def decode_audio(*args, **kwargs): return [0] * 100\n", encoding="utf-8")
        (package / "__init__.py").write_text(
            """import os
from pathlib import Path
from types import SimpleNamespace as Row
import time

class WhisperModel:
    def __init__(self, name, device, compute_type):
        with open(os.environ["SOE_TEST_BACKEND_ATTEMPTS"], "a") as attempts:
            attempts.write(device + "\\n")
        if os.environ.get("SOE_TEST_WHISPER_HANG") in {"1", device}:
            Path(os.environ["SOE_TEST_NATIVE_STARTED"]).write_text(str(os.getpid()))
            time.sleep(60)
        if device == "cuda":
            raise RuntimeError(os.environ.get("SOE_TEST_CUDA_ERROR", "fixture missing CUDA"))
    def transcribe(self, *args, **kwargs):
        return iter([Row(start=.1, end=.2, text="test speech", words=[
            Row(start=.1, end=.2, word="test")
        ])]), Row(language="en")
""", encoding="utf-8")
        (self.root / "ctranslate2.py").write_text("def get_cuda_device_count(): return 1\n", encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {
            "PYTHONPATH": str(self.root) + os.pathsep + os.environ.get("PYTHONPATH", ""),
            "SOE_TEST_NATIVE_STARTED": str(self.started),
            "SOE_TEST_BACKEND_ATTEMPTS": str(self.attempts),
        }))
        self.addCleanup(core.configure_process_control)

    def test_dispatch_round_trip_preserves_transcript_and_cpu_fallback(self):
        core.configure_process_control(cancel_checker=lambda: False, isolate_transcription=True)
        segments, words, language = editor.transcribe(self.audio)
        self.assertEqual(segments, [editor.SpeechSegment(.1, .2, "test speech")])
        self.assertEqual(words, [{"start": .1, "end": .2, "word": "test"}])
        self.assertEqual(language, "en")

    @unittest.skipIf(sys.platform == "darwin", "SOE does not attempt CUDA on macOS.")
    def test_confirmed_loader_failure_is_memoized_only_for_this_scan(self):
        stages = []
        self.enterContext(patch.dict(os.environ, {
            "SOE_TEST_CUDA_ERROR": "Library cublas64_12.dll is not found or cannot be loaded",
        }))
        core.configure_process_control(cancel_checker=lambda: False, isolate_transcription=True,
                                       progress_reporter=stages.append)
        editor.transcribe(self.audio)
        self.assertTrue(core.scan_cuda_runtime_unavailable())
        editor.transcribe(self.audio)
        self.assertEqual(self.attempts.read_text().splitlines(), ["cuda", "cpu", "cpu"])
        self.assertEqual(stages, ["Transcribing on CPU · NVIDIA CUDA library unavailable"])

        live_seen = []
        live = threading.Thread(target=lambda: live_seen.append(core.scan_cuda_runtime_unavailable()))
        live.start()
        live.join(timeout=2)
        self.assertEqual(live_seen, [False])
        core.configure_process_control(cancel_checker=lambda: False, isolate_transcription=True)
        self.assertFalse(core.scan_cuda_runtime_unavailable())
        editor.transcribe(self.audio)
        self.assertEqual(self.attempts.read_text().splitlines(), ["cuda", "cpu", "cpu", "cuda", "cpu"])

    @unittest.skipIf(sys.platform == "darwin", "SOE does not attempt CUDA on macOS.")
    def test_transient_backend_failure_does_not_disable_later_cuda_attempts(self):
        self.enterContext(patch.dict(os.environ, {"SOE_TEST_CUDA_ERROR": "CUDA out of memory"}))
        core.configure_process_control(cancel_checker=lambda: False, isolate_transcription=True)
        editor.transcribe(self.audio)
        self.assertFalse(core.scan_cuda_runtime_unavailable())
        editor.transcribe(self.audio)
        self.assertEqual(self.attempts.read_text().splitlines(), ["cuda", "cpu", "cuda", "cpu"])

    def test_cpu_only_child_is_still_cancelled_and_reaped(self):
        self.enterContext(patch.dict(os.environ, {"SOE_TEST_WHISPER_HANG": "cpu"}))
        cancel = threading.Event()
        children = []
        interrupted = []

        def run():
            core.configure_process_control(cancel_checker=cancel.is_set, isolate_transcription=True,
                                           process_observer=lambda proc, active: children.append(proc) if active else None)
            core.note_scan_cuda_runtime_unavailable()
            try:
                editor.transcribe(self.audio)
            except InterruptedError:
                interrupted.append(True)

        scan = threading.Thread(target=run, daemon=True)
        scan.start()
        deadline = time.monotonic() + 7
        while not self.started.is_file() and time.monotonic() < deadline:
            time.sleep(.025)
        self.assertTrue(self.started.is_file(), "CPU child never reached fixture native block")
        cancel.set()
        scan.join(4)
        self.assertFalse(scan.is_alive())
        self.assertEqual(interrupted, [True])
        self.assertEqual(self.attempts.read_text().splitlines(), ["cpu"])
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())

    def test_crash_and_missing_result_cannot_look_like_empty_success(self):
        core.configure_process_control(cancel_checker=lambda: False, isolate_transcription=True)
        for exit_code, message in [(3, "worker exited"), (0, "did not return a valid result")]:
            command = [sys.executable, "-c", f"raise SystemExit({exit_code})"]
            with patch.object(worker, "worker_command", return_value=command):
                with self.assertRaisesRegex(RuntimeError, message):
                    editor.transcribe(self.audio)

    def test_actual_scan_endpoint_kills_blocked_child_and_keeps_independent_worker(self):
        original_state = dict(server.STATE)
        self.addCleanup(lambda: server.STATE.update(original_state))
        self.enterContext(patch.dict(os.environ, {"SOE_TEST_WHISPER_HANG": "1"}))
        self.enterContext(patch.object(server, "STATUS_FILE", self.root / "state.json"))
        self.enterContext(patch.object(server, "CANCEL_FILE", self.root / "cancel"))
        self.enterContext(patch.object(server, "scan_visual_ai_preflight", return_value={"ready": True}))
        self.enterContext(patch.object(server, "discover_youtube_videos", return_value=[
            {"external_id": "sample-video", "title": "fixture"},
        ]))
        self.enterContext(patch.object(server, "load_youtube_archive", return_value=set()))
        archive = self.enterContext(patch.object(server, "save_youtube_archive"))
        self.enterContext(patch.object(server, "download_youtube_video", return_value=self.audio))
        self.enterContext(patch.object(server, "process_youtube_item", side_effect=lambda item, audio: editor.transcribe(audio)))
        for name in ("update_youtube_reference_feed", "update_reference_feed"):
            self.enterContext(patch.object(server, name))
        self.enterContext(patch("soe_learning.personalize_scan_candidates", side_effect=lambda items: items))
        self.enterContext(patch("soe_learning.record_scan_observations", return_value={
            "candidates_observed": 1, "features_observed": 0, "scan_count": 1,
        }))

        live_fixture = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(live_fixture.wait, 5)
        self.addCleanup(live_fixture.kill)
        dashboard = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.addCleanup(dashboard.server_close)
        threading.Thread(target=dashboard.serve_forever, daemon=True).start()
        self.addCleanup(dashboard.shutdown)

        def post(path):
            request = Request(f"http://127.0.0.1:{dashboard.server_port}{path}", data=b"{}",
                              headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(request, timeout=5) as reply:
                return reply.status, json.load(reply)

        self.assertEqual(post("/api/scan")[0], 202)
        deadline = time.monotonic() + 8
        while not self.started.is_file() and time.monotonic() < deadline:
            time.sleep(.025)
        if not self.started.is_file():
            post("/api/cancel")
            self.fail(f"Child never reached the blocked native phase: {server.STATE}")
        with server.PROCESS_LOCK:
            children = list(server.ACTIVE_PROCESSES.values())
        self.assertEqual(len(children), 1)
        child = children[0]
        self.addCleanup(lambda: child.poll() is not None or child.kill())
        self.assertIsNone(child.poll())
        started = time.monotonic()
        status, response = post("/api/cancel")
        self.assertEqual(status, 202)
        self.assertTrue(response["cancel_requested"])
        self.assertTrue(server.SCAN_FINISHED.wait(4))
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 4)
        self.assertIsNotNone(child.poll())
        self.assertIsNone(live_fixture.poll())
        self.assertFalse(server.SCAN_MUTEX.locked())
        self.assertEqual(server.STATE["status"], "cancelled")
        self.assertEqual(server.STATE["processed"], 0)
        self.assertTrue(self.audio.exists())
        archive.assert_not_called()
        print(f"Owned blocked transcription cancelled in {elapsed:.3f}s via dashboard.")
