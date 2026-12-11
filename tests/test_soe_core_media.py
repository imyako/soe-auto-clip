from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import soe_core


class NativeMediaProbeTests(unittest.TestCase):
    def test_probe_media_falls_back_to_ffprobe_when_rust_is_unavailable(self) -> None:
        payload = {"streams": [{"codec_type": "video", "width": 1080, "height": 1920}]}
        completed = SimpleNamespace(stdout=json.dumps(payload))
        with tempfile.TemporaryDirectory() as folder:
            media = Path(folder) / "clip.mp4"
            media.write_bytes(b"test")
            with patch.object(soe_core, "_engine_executable", return_value=None), patch.object(
                soe_core.subprocess, "run", return_value=completed
            ) as run:
                self.assertEqual(soe_core.probe_media(media), payload)
                self.assertEqual(run.call_args.args[0][0], "ffprobe")


    def test_score_candidates_uses_python_fallback_when_rust_is_missing(self) -> None:
        candidate = {
            "id": 4,
            "duration": 15.0,
            "scene_changes": 2,
            "transcript": (
                "Bro wait what happened? We found the secret and then everything changed! "
                "You need to see this right now."
            ),
        }
        with patch.object(soe_core, "_engine_executable", return_value=None):
            result = soe_core.score_candidates([candidate])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], 4)
        self.assertGreater(result[0]["score"], 35.0)
        self.assertIn("strong hook language", result[0]["reason"])

    def test_score_candidates_sends_entire_batch_to_rust_in_one_process(self) -> None:
        candidates = [
            {"id": 1, "duration": 12.0, "scene_changes": 1, "transcript": "Bro wait what happened and then we found it!"},
            {"id": 2, "duration": 20.0, "scene_changes": 0, "transcript": "This is a second candidate with enough words to pass scoring."},
        ]
        output = [
            {"id": 1, "score": 72.0, "reason": "strong hook language"},
            {"id": 2, "score": 43.0, "reason": "dialogue density and pacing"},
        ]
        completed = SimpleNamespace(stdout=json.dumps(output))
        with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
            soe_core.subprocess, "run", return_value=completed
        ) as run:
            result = soe_core.score_candidates(candidates)
        self.assertEqual(result, output)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], "score-candidates")
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), candidates)

    def test_score_candidates_falls_back_when_rust_returns_invalid_data(self) -> None:
        candidate = {
            "id": 8,
            "duration": 15.0,
            "scene_changes": 1,
            "transcript": "Bro wait until we found the secret and then the entire plan changed right away!",
        }
        with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
            soe_core.subprocess, "run", return_value=SimpleNamespace(stdout="not-json")
        ):
            result = soe_core.score_candidates([candidate])
        self.assertEqual(result, [soe_core._python_score_candidate(candidate)])



    def test_build_candidate_windows_sends_segments_and_audio_profile_to_rust(self) -> None:
        rows = [{
            "id": 1, "start": 0.0, "end": 45.0, "transcript": "Bro wait",
            "scene_changes": 2, "audio_score": 3.5, "score": 63.5,
            "reason": "strong hook language",
        }]
        completed = SimpleNamespace(stdout=json.dumps(rows))
        segments = [SimpleNamespace(start=0.0, end=2.0, text="Bro wait")]
        with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
            soe_core.subprocess, "run", return_value=completed
        ) as run:
            result = soe_core.build_candidate_windows(
                segments, 100.0, 45, [2.0, 10.0], {"rms": [10.0, 20.0], "p90": 18.0}
            )
        self.assertEqual(result, rows)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], "build-candidate-windows")
        payload = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(payload["segments"], [{"start": 0.0, "end": 2.0, "text": "Bro wait"}])
        self.assertEqual(payload["scene_times"], [2.0, 10.0])
        self.assertEqual(payload["audio_profile"]["rms"], [10.0, 20.0])

    def test_build_candidate_windows_returns_none_when_rust_is_missing(self) -> None:
        with patch.object(soe_core, "_engine_executable", return_value=None):
            self.assertIsNone(
                soe_core.build_candidate_windows([], 100.0, 45, [], {"rms": [], "p90": 0.0})
            )

    def test_build_candidate_windows_uses_fallback_for_invalid_native_response(self) -> None:
        completed = SimpleNamespace(stdout='[{"id": 1, "score": 101}]')
        with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
            soe_core.subprocess, "run", return_value=completed
        ):
            self.assertIsNone(soe_core.build_candidate_windows([], 100.0, 45, []))

    def test_run_ffmpeg_command_uses_rust_core_first(self) -> None:
        payload = {"returncode": 0, "stdout": "", "stderr": ""}
        completed = SimpleNamespace(returncode=0, stdout=json.dumps(payload))
        with tempfile.TemporaryDirectory() as folder:
            working = Path(folder)
            with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
                soe_core.subprocess, "run", return_value=completed
            ) as run:
                result = soe_core.run_ffmpeg_command(["ffmpeg", "-y", "-i", "input.mp4"], working)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(run.call_args.args[0][-1], "run-ffmpeg")
        request = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(request["args"], ["-y", "-i", "input.mp4"])
        self.assertEqual(request["cwd"], str(working.resolve()))

    def test_run_ffmpeg_command_uses_python_subprocess_when_rust_is_missing(self) -> None:
        completed = subprocess.CompletedProcess(
            ["ffmpeg", "-version"], 0, "ffmpeg version test", ""
        )
        with patch.object(soe_core, "_engine_executable", return_value=None), patch.object(
            soe_core.subprocess, "run", return_value=completed
        ) as run:
            result = soe_core.run_ffmpeg_command(["ffmpeg", "-version"])
        self.assertEqual(result.stdout, "ffmpeg version test")
        self.assertEqual(run.call_args.args[0], ["ffmpeg", "-version"])

    def test_probe_media_rejects_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.mp4"
            with self.assertRaises(FileNotFoundError):
                soe_core.probe_media(missing)


if __name__ == "__main__":
    unittest.main()
