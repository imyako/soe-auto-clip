from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from soe_twitch_auto_ingest import inspect_runtime_tool


class RuntimeToolDiagnosticsTests(unittest.TestCase):
    def test_missing_tool_is_not_ready(self) -> None:
        result = inspect_runtime_tool("deno", None)
        self.assertFalse(result["ready"])
        self.assertEqual(result["error"], "File is missing.")

    def test_non_executable_tool_is_not_ready(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX executable permission check.")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "deno"
            path.write_text("not an executable", encoding="utf-8")
            path.chmod(0o600)
            result = inspect_runtime_tool("deno", path)
            self.assertFalse(result["ready"])
            self.assertEqual(result["error"], "File is not executable.")

    def test_tool_must_execute_successfully(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ffmpeg"
            path.write_text("placeholder", encoding="utf-8")
            path.chmod(0o700)
            with patch("soe_twitch_auto_ingest.subprocess.run", return_value=SimpleNamespace(
                returncode=0, stdout="ffmpeg version 7.0\nbuild details\n", stderr=""
            )) as run:
                result = inspect_runtime_tool("ffmpeg", path)
            self.assertTrue(result["ready"])
            self.assertEqual(result["version"], "ffmpeg version 7.0")
            self.assertEqual(run.call_args.args[0][-1], "-version")

    def test_failed_runtime_returns_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "yt-dlp"
            path.write_text("placeholder", encoding="utf-8")
            path.chmod(0o700)
            with patch("soe_twitch_auto_ingest.subprocess.run", return_value=SimpleNamespace(
                returncode=1, stdout="", stderr="dyld: Library not loaded"
            )):
                result = inspect_runtime_tool("yt_dlp", path)
            self.assertFalse(result["ready"])
            self.assertIn("dyld", result["error"])


if __name__ == "__main__":
    unittest.main()
