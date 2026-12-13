from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from soe_learning import (
    create_learning_snapshot,
    evaluate_preferences,
    list_learning_snapshots,
    load_profile,
    record_feedback,
    restore_learning_snapshot,
    score_adjustment,
    learning_summary,
    record_analytics,
    record_scan_observations,
    personalize_scan_candidates,
)


class LearningTests(unittest.TestCase):
    def test_profile_starts_empty_and_gta_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = load_profile(Path(folder) / "learning.json")
            self.assertEqual(profile["scope"], "gta")
            self.assertEqual(profile["feedback_count"], 0)
            self.assertEqual(profile["scan_count"], 0)

    def test_creator_feedback_creates_an_automatic_versioned_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            record_feedback(["funny"], "keep", path=path, clip_id="clip-1")
            snapshots = list_learning_snapshots(path=path)
            self.assertEqual(len(snapshots), 2)
            self.assertEqual(snapshots[0]["feedback_count"], 1)
            self.assertEqual(snapshots[0]["label"], "Automatic backup after creator review")
            self.assertEqual(snapshots[1]["feedback_count"], 0)
            self.assertEqual(snapshots[1]["label"], "Initial empty learning profile")

    def test_manual_snapshot_and_rollback_create_recovery_point(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            record_feedback(["funny"], "keep", path=path, clip_id="clip-1")
            first = create_learning_snapshot(path=path, label="Known good")
            record_feedback(["rage"], "reject", path=path, clip_id="clip-2")
            before_restore = load_profile(path)
            self.assertEqual(before_restore["feedback_count"], 2)

            restored = restore_learning_snapshot(first["snapshot_id"], path=path)
            after_restore = load_profile(path)
            self.assertEqual(after_restore["feedback_count"], 1)
            self.assertIn("funny", after_restore["tags"])
            self.assertNotIn("rage", after_restore["tags"])
            self.assertEqual(restored["restored_snapshot_id"], first["snapshot_id"])

            snapshots = list_learning_snapshots(path=path)
            ids = {snapshot["snapshot_id"] for snapshot in snapshots}
            self.assertIn(restored["recovery_snapshot_id"], ids)
            recovery = next(item for item in snapshots if item["snapshot_id"] == restored["recovery_snapshot_id"])
            self.assertEqual(recovery["feedback_count"], 2)

    def test_rollback_rejects_invalid_or_missing_snapshot_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            with self.assertRaises(ValueError):
                restore_learning_snapshot("../outside", path=path)
            with self.assertRaises(FileNotFoundError):
                restore_learning_snapshot("unknown-snapshot", path=path)

    def test_snapshot_retention_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            snapshot_dir = Path(folder) / "snapshots"
            for index in range(55):
                create_learning_snapshot(
                    path=path,
                    snapshot_dir=snapshot_dir,
                    label=f"Snapshot {index}",
                )
            self.assertLessEqual(len(list_learning_snapshots(path=path, snapshot_dir=snapshot_dir)), 50)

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

    def test_scan_impressions_are_not_positive_feedback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            candidates = [
                {"id": "yt:abc", "title": "Funny GTA 6 streamer reaction", "platform": "YouTube", "duration": 34},
                {"id": "tw:def", "title": "Epic GTA 6 heist escape", "platform": "Twitch", "duration": 22},
            ]
            result = record_scan_observations(candidates, path=path)
            profile = load_profile(path)
            self.assertEqual(result["candidates_observed"], 2)
            self.assertEqual(profile["scan_count"], 1)
            self.assertEqual(profile["feedback_count"], 0)
            self.assertGreater(profile["scan_feature_counts"]["funny"]["seen"], 0)

    def test_repeated_scan_updates_seen_count_without_duplicate_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            candidate = {"id": "yt:abc", "title": "Funny GTA moment", "platform": "YouTube"}
            record_scan_observations([candidate], path=path)
            record_scan_observations([candidate], path=path)
            profile = load_profile(path)
            self.assertEqual(profile["scan_count"], 2)
            self.assertEqual(len(profile["scan_observations"]), 1)
            self.assertEqual(profile["scan_observations"]["yt:abc"]["seen_count"], 2)

    def test_scan_rank_uses_existing_keep_reject_feedback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning.json"
            for _ in range(3):
                record_feedback(["funny"], "keep", path=path)
                record_feedback(["rage"], "reject", path=path)
            candidates = [
                {"id": "a", "title": "Funny GTA moment", "trend_score": 50},
                {"id": "b", "title": "GTA rage moment", "trend_score": 50},
            ]
            ranked = personalize_scan_candidates(candidates, load_profile(path))
            self.assertGreater(ranked[0]["personalized_score"], ranked[1]["personalized_score"])


    def test_preference_evaluation_uses_only_earlier_explicit_clip_votes(self):
        votes = {}
        for i in range(12):
            choice = "keep" if i % 2 == 0 else "reject"
            votes[f"clip-{i}"] = {
                "choice": choice,
                "tags": ["funny" if choice == "keep" else "rage"],
                "updated_at": f"2026-12-11T12:{i:02d}:00+00:00",
            }
        profile = {
            "feedback_by_clip": votes,
            # The live counts intentionally give the opposite rankings.
            "tags": {"funny": {"negative": 99}, "rage": {"positive": 99}},
            "scan_observations": {"a": {"choice": "keep", "tags": ["rage"]}},
            "experiments": [{"kind": "youtube_analytics", "choice": "keep", "tags": ["rage"]}],
        }
        result = learning_summary(profile)["evaluation"]
        self.assertEqual(result["training_votes"], 8)
        self.assertEqual(result["holdout_kept"], 2)
        self.assertEqual(result["holdout_rejected"], 2)
        self.assertEqual(result["preference_pairwise_score"], 1.0)
        self.assertEqual(result["delta_vs_neutral"], 0.5)

        # These tags only appear in the holdout; using those votes to train
        # would look perfect. A truly unseen tag must be scored as neutral.
        for i in range(8, 12):
            votes[f"clip-{i}"]["tags"] = ["new_positive" if i % 2 == 0 else "new_negative"]
        result = evaluate_preferences(profile)
        self.assertEqual(result["preference_pairwise_score"], 0.5)
        self.assertEqual(result["delta_vs_neutral"], 0.0)

    def test_preference_evaluation_abstains_with_sparse_or_single_class_votes(self):
        self.assertIsNone(evaluate_preferences({})["preference_pairwise_score"])
        votes = {
            f"clip-{i}": {
                "choice": "keep",
                "tags": ["funny"],
                "updated_at": f"2026-12-11T12:{i:02d}:00+00:00",
            }
            for i in range(12)
        }
        votes["unknown"] = {"choice": "reject", "tags": ["funny"], "updated_at": "yesterday"}
        result = evaluate_preferences({"feedback_by_clip": votes, "feedback_count": 999})
        self.assertEqual(result["status"], "collecting_feedback")
        self.assertEqual(result["eligible_votes"], 12)
        self.assertIsNone(result["preference_pairwise_score"])

    def test_preference_evaluation_keeps_timestamp_group_together(self):
        votes = {
            f"clip-{i}": {
                "choice": "keep" if i % 2 == 0 else "reject",
                "tags": ["funny"],
                "updated_at": f"2026-12-11T12:{min(i, 7):02d}:00+00:00",
            }
            for i in range(12)
        }
        result = evaluate_preferences({"feedback_by_clip": votes})
        self.assertEqual(result["training_votes"], 7)
        self.assertEqual(result["holdout_kept"] + result["holdout_rejected"], 5)
        self.assertEqual(result["status"], "collecting_feedback")


if __name__ == "__main__":
    unittest.main()
