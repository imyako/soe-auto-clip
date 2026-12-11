from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from soe_core import _python_scan, engine_backend, scan_media_files


class CoreEngineTests(unittest.TestCase):
    def test_python_fallback_scans_supported_top_level_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "b.MP4").write_bytes(b"video")
            (root / "notes.txt").write_text("ignore", encoding="utf-8")
            (root / "nested").mkdir()
            (root / "nested" / "inside.mp4").write_bytes(b"ignore")
            files = _python_scan(root, {".mp4"})
            self.assertEqual([path.name for path in files], ["b.MP4"])

    def test_scan_returns_empty_for_missing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(scan_media_files(Path(temporary) / "missing", {".mp4"}), [])

    def test_rust_engine_is_used_when_binary_is_built(self) -> None:
        from soe_core import _engine_executable
        if _engine_executable() is None:
            self.skipTest("Rust executable is not built in this environment.")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "capture.MP4").write_bytes(b"video")
            (root / "notes.txt").write_text("ignore", encoding="utf-8")
            files = scan_media_files(root, {".mp4"})
            self.assertEqual([path.name for path in files], ["capture.MP4"])
            self.assertEqual(engine_backend(), "Rust")

    def test_falls_back_when_native_binary_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "capture.mp4").write_bytes(b"video")
            with patch("soe_core._engine_executable", return_value=Path("missing-soe-core")):
                files = scan_media_files(root, {".mp4"})
            self.assertEqual([path.name for path in files], ["capture.mp4"])


if __name__ == "__main__":
    unittest.main()
