from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evaluate_reaction_models as models


def synthetic_png(value: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes((0, value))))
        + chunk(b"IEND", b"")
    )


class ReactionModelEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rows = [
            {"id": "hidden-a", "start_seconds": 10, "end_seconds": 25, "label": "creator",
             "storyboard": "a.png", "transcript": "No way!"},
            {"id": "hidden-b", "start_seconds": 30, "end_seconds": 45, "label": "game",
             "storyboard": "b.png", "transcript": "No way!"},
        ]
        for i, row in enumerate(self.rows):
            (self.root / row["storyboard"]).write_bytes(synthetic_png(i))
        self.manifest = self.root / "cases.json"
        self.save_manifest()
        self.baseline = models.BASELINE_MODEL
        self.challenger = "gemma3:4b"

    def save_manifest(self, cleared=True):
        self.manifest.write_text(json.dumps({"rights_cleared": cleared, "fixtures": self.rows}))

    @contextlib.contextmanager
    def fake_server(self, *, omit_challenger=False, remote_challenger=False, invalid=False):
        requests = []
        baseline, challenger = self.baseline, self.challenger

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, payload):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())

            def do_GET(self):
                requests.append((self.path, {}))
                entries = [{"model": baseline, "digest": "local-a"}]
                if not omit_challenger:
                    entries.append({"model": challenger, "digest": "local-b"})
                self.reply({"models": entries})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, body))
                if self.path == "/api/show":
                    if body["model"] == challenger and remote_challenger:
                        self.reply({"capabilities": ["vision"], "remote_host": "https://example.test"})
                    else:
                        self.reply({"capabilities": ["vision"]})
                    return
                if body.get("keep_alive") == 0:
                    self.reply({"done": True})
                    return
                window = json.loads(body["prompt"].rsplit("Source evidence (JSON): ", 1)[1])
                if body["model"] == baseline:
                    answer = {"verdict": "creator", "evidence": "Baseline-only visible evidence."}
                elif window["start_seconds"] == 10:
                    answer = {"verdict": "creator", "evidence": "Synthetic webcam cue."}
                else:
                    answer = {"verdict": "oops" if invalid else "game", "evidence": "Synthetic game cue."}
                self.reply({"response": json.dumps(answer)})

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.server_port, requests
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_blinded_serial_local_comparison(self):
        with self.fake_server() as (port, requests):
            result = models.evaluate(models.Ollama(port, 3), models.load_fixtures(self.manifest),
                                     self.baseline, self.challenger)
        self.assertTrue(result["complete"])
        self.assertEqual(result["models"][self.baseline]["hard_negative_false_accepts"], 1)
        self.assertEqual(result["models"][self.challenger]["hard_negative_false_accepts"], 0)
        self.assertEqual(result["models"][self.challenger]["positive_recall"], 1)
        self.assertEqual(result["disagreements"], 1)
        calls = [body for path, body in requests if path == "/api/generate"]
        self.assertEqual([body["model"] for body in calls], [self.baseline] * 3 + [self.challenger] * 3)
        self.assertEqual([body["keep_alive"] for body in calls], ["2m", "2m", 0] * 2)
        for a, b in zip(calls[:2], calls[3:5]):
            self.assertEqual(a["prompt"], b["prompt"])
            self.assertEqual(a["images"], b["images"])
            self.assertNotIn("hidden-", a["prompt"])
            self.assertNotIn("Baseline-only", b["prompt"])
            source = json.loads(a["prompt"].rsplit("Source evidence (JSON): ", 1)[1])
            self.assertEqual(set(source), {"start_seconds", "end_seconds", "transcript"})
        self.assertNotIn("/api/pull", [path for path, _ in requests])

    def test_missing_or_remote_model_never_receives_evidence(self):
        for options in ({"omit_challenger": True}, {"remote_challenger": True}):
            with self.subTest(**options), self.fake_server(**options) as (port, requests):
                with self.assertRaises(ValueError):
                    models.evaluate(models.Ollama(port, 3), models.load_fixtures(self.manifest),
                                    self.baseline, self.challenger)
                self.assertFalse(any(path == "/api/generate" for path, _ in requests))

    def test_invalid_response_is_incomplete_not_unknown_or_disagreement(self):
        output = io.StringIO()
        with self.fake_server(invalid=True) as (port, _), contextlib.redirect_stdout(output):
            code = models.main([str(self.manifest), "--challenger", self.challenger, "--port", str(port)])
        self.assertEqual(code, 1)
        result = json.loads(output.getvalue())
        self.assertFalse(result["complete"])
        self.assertEqual(result["paired_valid"], 1)
        challenger = result["models"][self.challenger]
        self.assertEqual(challenger["errors"], 1)
        self.assertEqual(challenger["unknown_verdicts"], 0)
        self.assertEqual(challenger["hard_negatives_valid"], 0)

    def test_manifest_checks_consent_bytes_and_timestamps(self):
        self.save_manifest(cleared=False)
        with self.assertRaisesRegex(ValueError, "rights_cleared"):
            models.load_fixtures(self.manifest)
        self.rows[1]["storyboard"] = "a.png"
        self.save_manifest()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            models.load_fixtures(self.manifest)
        self.rows[1]["storyboard"] = "b.png"
        self.rows[1]["end_seconds"] = self.rows[1]["start_seconds"]
        self.save_manifest()
        with self.assertRaisesRegex(ValueError, "later end"):
            models.load_fixtures(self.manifest)

    def test_storyboard_cannot_change_between_models(self):
        fixtures = models.load_fixtures(self.manifest)
        fixtures[0].storyboard.write_bytes(synthetic_png(14))
        with self.fake_server() as (port, requests):
            with self.assertRaisesRegex(ValueError, "changed"):
                models.Ollama(port, 3).classify(self.baseline, fixtures[0])
        self.assertFalse(requests)
