from __future__ import annotations

import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import soe_core


def write_test_wav(path: Path) -> None:
    samples = [1000, 1000, 1000, 1000, 0, -2000, 0, 2000]
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(4)
        handle.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))


class AudioProfileBridgeTests(unittest.TestCase):
    def test_dependency_free_fallback_returns_one_second_rms_and_peak_windows(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "energy.wav"
            write_test_wav(path)
            with patch.object(soe_core, "_engine_executable", return_value=None):
                profile = soe_core.audio_profile(path)

        self.assertEqual(len(profile["rms"]), 2)
        self.assertAlmostEqual(profile["rms"][0], 1000.0, places=2)
        self.assertAlmostEqual(profile["rms"][1], 1414.21356, places=2)
        self.assertEqual(profile["peak"][1], 2000.0)
        self.assertGreater(profile["p90"], 1300.0)

    def test_native_rust_profiler_is_used_when_available(self) -> None:
        expected = {"rms": [1000.0, 1414.21356], "peak": [1000.0, 2000.0], "p90": 1372.8342}
        completed = SimpleNamespace(stdout=json.dumps(expected))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "energy.wav"
            write_test_wav(path)
            with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
                soe_core.subprocess, "run", return_value=completed
            ) as run:
                profile = soe_core.audio_profile(path)

        self.assertEqual(profile, expected)
        command = run.call_args.args[0]
        self.assertEqual(command[1], "audio-profile")
        self.assertEqual(command[2], str(path))

    def test_invalid_native_output_uses_dependency_free_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "energy.wav"
            write_test_wav(path)
            with patch.object(soe_core, "_engine_executable", return_value=Path("/fake/soe-core")), patch.object(
                soe_core.subprocess, "run", return_value=SimpleNamespace(stdout="not-json")
            ):
                profile = soe_core.audio_profile(path)

        self.assertEqual(len(profile["rms"]), 2)
        self.assertEqual(profile["peak"][1], 2000.0)

    def test_missing_audio_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.wav"
            with self.assertRaisesRegex(FileNotFoundError, "Audio file not found"):
                soe_core.audio_profile(missing)


if __name__ == "__main__":
    unittest.main()
