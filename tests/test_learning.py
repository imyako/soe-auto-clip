from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from soe_learning import load_profile, record_feedback, score_adjustment, learning_summary, record_analytics


class LearningTests(unittest.TestCase):
    def test_profile_starts_empty_and_gta_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = load_profile(Path(folder) / "learning.json")
            self.assertEqual(profile["scope"], "gta")
            self.assertEqual(profile["feedback_count"], 0)

    def test_single_feedback_does_not_dominate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            result = record_feedback(["funny", "high_energy"], "keep", path=path)
            profile = load_profile(path)
            adjustment, tags = score_adjustment(["funny", "high_energy"], profile)
            self.assertGreaterEqual(adjustment, 0)
            self.assertLessEqual(adjustment, 8)
            self.assertEqual(result["feedback_count"], 1)

    def test_repeated_positive_and_negative_feedback_moves_score(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            record_feedback(["funny"], "keep", path=path)
            record_feedback(["funny"], "keep", path=path)
            positive, _ = score_adjustment(["funny"], load_profile(path))
            record_feedback(["rage"], "reject", path=path)
            record_feedback(["rage"], "reject", path=path)
            negative, _ = score_adjustment(["rage"], load_profile(path))
            self.assertGreater(positive, 0)
            self.assertLess(negative, 0)

    def test_invalid_feedback_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                record_feedback(["funny"], "maybe", path=Path(folder) / "learning.json")

    def test_clip_feedback_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            first = record_feedback(["funny"], "keep", path=path, clip_id="clip-123")
            second = record_feedback(["funny"], "keep", path=path, clip_id="clip-123")
            profile = load_profile(path)
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(profile["feedback_count"], 1)
            self.assertEqual(profile["tags"]["funny"]["positive"], 1)

    def test_clip_feedback_can_be_changed_without_double_counting(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            record_feedback(["funny"], "keep", path=path, clip_id="clip-123")
            record_feedback(["rage"], "reject", path=path, clip_id="clip-123")
            profile = load_profile(path)
            self.assertEqual(profile["feedback_count"], 1)
            self.assertEqual(profile["tags"]["funny"]["positive"], 0)
            self.assertEqual(profile["tags"]["rage"]["negative"], 1)

    def test_analytics_missing_values_are_not_zero_filled(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            result = record_analytics(["funny"], {"engagedViews": 10, "likes": None}, path=path)
            self.assertEqual(result["metrics"], ["engagedViews"])
            self.assertEqual(learning_summary(load_profile(path))["feedback_count"], 0)


if __name__ == "__main__":
    unittest.main()
