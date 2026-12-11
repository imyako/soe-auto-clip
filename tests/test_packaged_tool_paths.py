from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as ingest


class PackagedToolPathTests(unittest.TestCase):
    def test_uses_extensionless_macos_yt_dlp_binary(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            tools = Path(folder)
            executable = tools / "yt-dlp"
            executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            executable.chmod(executable.stat().st_mode | 0o111)
            with patch.object(ingest, "TOOLS_ROOT", tools), patch.object(
                ingest.sys, "frozen", True, create=True
            ):
                self.assertEqual(ingest.yt_dlp_command(), [str(executable)])

    def test_packaged_build_reports_missing_yt_dlp(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ingest, "TOOLS_ROOT", Path(folder)), patch.object(
                ingest.sys, "frozen", True, create=True
            ):
                with self.assertRaisesRegex(RuntimeError, "bundled yt-dlp tool is missing"):
                    ingest.yt_dlp_command()

    def test_source_mode_keeps_python_module_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ingest, "TOOLS_ROOT", Path(folder)), patch.object(
                ingest.sys, "frozen", False, create=True
            ):
                self.assertEqual(
                    ingest.yt_dlp_command(),
                    [ingest.sys.executable, "-m", "yt_dlp"],
                )


if __name__ == "__main__":
    unittest.main()