from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from soe_bootstrap import automatic_updates_enabled


class AutomaticUpdatePreferenceTests(unittest.TestCase):
    def test_updates_are_enabled_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(automatic_updates_enabled(Path(folder)))

    def test_saved_pause_keeps_a_rollback_version_from_auto_upgrading(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            review = root / "review_data"
            review.mkdir()
            (review / "update_settings.json").write_text(
                json.dumps({"enabled": False}), encoding="utf-8"
            )
            self.assertFalse(automatic_updates_enabled(root))

    def test_explicit_enable_resumes_updates(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            review = root / "review_data"
            review.mkdir()
            (review / "update_settings.json").write_text(
                json.dumps({"enabled": True}), encoding="utf-8"
            )
            self.assertTrue(automatic_updates_enabled(root))


if __name__ == "__main__":
    unittest.main()
