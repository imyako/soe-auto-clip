from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from soe_agents import assessment, index_rankings, independent_review, role_feedback_summary, select_review_model
from soe_learning import load_profile, record_feedback


class AgentReviewTests(unittest.TestCase):
    def test_blind_review_only_sees_raw_evidence_and_can_veto(self):
        calls = []
        def call(body):
            calls.append(json.loads(body))
            return {"response": json.dumps({"rankings": [{"id": 7, "keep": False,
                    "visual_category": "ordinary_story_scene", "visual_confidence": .99,
                    "visual_reason": "No creator shown"}]})}
        result = independent_review(primary="qwen3.5:9b", reviewer="gemma3:4b",
            candidates=[{"id": 7, "start_seconds": 0, "end_seconds": 20,
                         "transcript": "No way", "initial_score": 99,
                         "visual_reason": "SECRET_PRIMARY_VERDICT"}],
            image_data="abc", call=call, skill="skill")
        self.assertFalse(result[7]["approved"])
        self.assertEqual(calls[0]["model"], "gemma3:4b")
        self.assertNotIn("SECRET_PRIMARY_VERDICT", calls[0]["prompt"])
        self.assertNotIn("initial_score", calls[0]["prompt"])

    def test_invalid_confidence_and_missing_evidence_fail_closed(self):
        for confidence in [float("nan"), float("inf"), True, "0.99", 1.1]:
            self.assertFalse(assessment({"keep": True, "visual_category": "creator_reaction",
                "visual_confidence": confidence, "visual_reason": "facecam"}, "m", "role")["approved"])
        self.assertFalse(assessment({}, "m", "role")["approved"])

    def test_duplicate_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            index_rankings({"response": '{"rankings":[{"id":1},{"id":1}]}'})

    def test_configured_reviewer_does_not_download_anything(self):
        with patch.dict("os.environ", {"SOE_REVIEW_MODEL": "gemma3:4b"}):
            self.assertEqual(select_review_model("qwen3.5:9b", "http://localhost:11434/api/generate"), "gemma3:4b")

    def test_missing_second_verdict_rejected(self):
        result = independent_review(primary="a", reviewer="b", candidates=[{"id": 1}],
            image_data="a", skill="skill", call=lambda _: {"response": '{"rankings":[]}'})
        self.assertFalse(result[1]["approved"])

    def test_creator_vote_replaces_prior_votes_and_tracks_actual_model_agreement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profile.json"
            reviews = [
                {"role": "primary_editor", "model": "a", "approved": True},
                {"role": "independent_reviewer", "model": "b", "approved": False},
            ]
            record_feedback(["reaction"], "keep", path=path, clip_id="clip1", agent_reviews=reviews)
            record_feedback(["reaction"], "keep", path=path, clip_id="clip1", agent_reviews=reviews)
            record_feedback(["reaction"], "reject", path=path, clip_id="clip1", agent_reviews=reviews)
            stats = {row["role"]: row for row in role_feedback_summary(load_profile(path))}
            self.assertEqual(stats["primary_editor"]["agree"], 0)
            self.assertEqual(stats["primary_editor"]["disagree"], 1)
            self.assertEqual(stats["independent_reviewer"]["agree"], 1)
            self.assertEqual(stats["independent_reviewer"]["disagree"], 0)
            self.assertTrue(all(row["reviewed"] == 1 for row in stats.values()))
            self.assertEqual(load_profile(path)["feedback_count"], 1)

    def test_feedback_without_explicit_model_verdict_is_not_counted_as_agreement(self):
        profile = {
            "feedback_by_clip": {
                "legacy": {
                    "choice": "keep",
                    "review_models": [{"role": "primary_editor", "model": "legacy"}],
                }
            }
        }
        self.assertEqual(role_feedback_summary(profile), [])


if __name__ == "__main__":
    unittest.main()
