from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from soe_automation import (
    DEFAULT_AUTOMATION_SETTINGS,
    load_automation_settings,
    normalize_automation_settings,
    save_automation_settings,
)


class AutomationSettingsTests(unittest.TestCase):
    def test_missing_file_defaults_to_manual_scans(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(DEFAULT_AUTOMATION_SETTINGS["enabled"])
            self.assertEqual(DEFAULT_AUTOMATION_SETTINGS["interval_hours"], 6)
            self.assertEqual(load_automation_settings(Path(folder) / "automation.json"), DEFAULT_AUTOMATION_SETTINGS)

    def test_settings_round_trip_and_pause_are_persistent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "automation.json"
            saved = save_automation_settings(path, {"enabled": False, "interval_hours": "3"})
            self.assertEqual(saved, {"enabled": False, "interval_hours": 3})
            self.assertEqual(load_automation_settings(path), saved)
            self.assertEqual(json.loads(path.read_text()), saved)

    def test_only_supported_intervals_are_accepted(self):
        for interval in (0, 2, 5, 25, "3.5", True, None):
            with self.subTest(interval=interval):
                with self.assertRaises(ValueError):
                    normalize_automation_settings({"enabled": True, "interval_hours": interval})

    def test_enabled_requires_a_boolean(self):
        for enabled in ("true", 1, None):
            with self.subTest(enabled=enabled):
                with self.assertRaises(ValueError):
                    normalize_automation_settings({"enabled": enabled, "interval_hours": 6})

    def test_corrupt_config_recovers_to_safe_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "automation.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(load_automation_settings(path), DEFAULT_AUTOMATION_SETTINGS)


if __name__ == "__main__":
    unittest.main()
