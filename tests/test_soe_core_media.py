from __future__ import annotations

import json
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

    def test_probe_media_rejects_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing.mp4"
            with self.assertRaises(FileNotFoundError):
                soe_core.probe_media(missing)


if __name__ == "__main__":
    unittest.main()
