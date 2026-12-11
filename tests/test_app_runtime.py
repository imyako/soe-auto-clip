from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from soe_app import append_startup_exception_log, repair_legacy_clip_manifest_paths


class StartupLogTests(unittest.TestCase):
    def test_startup_traceback_uses_real_line_breaks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            log_file = Path(temporary) / "logs" / "soe.log"
            append_startup_exception_log(log_file, "Traceback (most recent call last):\\nRuntimeError: startup failed\\n")
            content = log_file.read_text(encoding="utf-8")
            self.assertIn("Traceback (most recent call last):\\nRuntimeError", content)
            self.assertNotIn("\\\\n", content)
            self.assertTrue(content.endswith("\\n"))

    def test_legacy_manifest_paths_are_repaired_after_move(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy = root / "legacy"
            current = root / "Videos" / "clips"
            old_folder = legacy / "session"
            new_folder = current / "session"
            old_folder.mkdir(parents=True)
            new_folder.mkdir(parents=True)
            old_file = old_folder / "clip.mp4"
            new_file = new_folder / "clip.mp4"
            old_file.write_bytes(b"old")
            new_file.write_bytes(b"new")
            manifest = new_folder / "selected_clips.json"
            manifest.write_text(json.dumps([{"file": str(old_file)}]), encoding="utf-8")

            repaired = repair_legacy_clip_manifest_paths(legacy, current)

            self.assertEqual(repaired, 1)
            record = json.loads(manifest.read_text(encoding="utf-8"))[0]
            self.assertEqual(Path(record["file"]), new_file.resolve())


if __name__ == "__main__":
    unittest.main()
