from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from soe_clip_factory import Candidate, candidate_quality_threshold, select_non_overlapping


def candidate(index: int, score: float, start: float = 0, end: float = 30) -> Candidate:
    return Candidate(
        index=index,
        start=start,
        end=end,
        heuristic_score=score,
        ai_score=score,
        final_score=score,
        reason="test",
        transcript="test transcript",
        style_tags=[],
        audio_score=0,
    )


class CandidateQualityThresholdTests(unittest.TestCase):
    def test_weak_candidates_do_not_fill_a_requested_quota(self):
        items = [
            candidate(1, 30, 0, 30),
            candidate(2, 31, 40, 70),
            candidate(3, 35, 80, 110),
            candidate(4, 82, 120, 150),
            candidate(5, 90, 160, 190),
        ]
        selected = select_non_overlapping(items, 3)
        self.assertEqual([item.index for item in selected], [5, 4])

    def test_low_quality_set_can_return_no_clips(self):
        items = [candidate(1, 12, 0, 30), candidate(2, 20, 40, 70), candidate(3, 30, 80, 110)]
        self.assertEqual(select_non_overlapping(items, 3), [])
        self.assertGreaterEqual(candidate_quality_threshold(items), 45)

    def test_clip_count_is_an_upper_bound_and_overlaps_are_removed(self):
        items = [
            candidate(1, 95, 0, 45),
            candidate(2, 95, 20, 65),
            candidate(3, 95, 70, 115),
            candidate(4, 95, 130, 175),
        ]
        selected = select_non_overlapping(items, 3)
        self.assertEqual([item.index for item in selected], [1, 3, 4])

    def test_moderate_gameplay_candidates_are_not_all_filtered_out(self):
        items = [candidate(1, 38, 0, 30), candidate(2, 42, 40, 70)]
        selected = select_non_overlapping(items, 3)
        self.assertEqual([item.index for item in selected], [2, 1])

    def test_empty_candidates_have_no_acceptable_threshold(self):
        self.assertEqual(candidate_quality_threshold([]), 101.0)
        self.assertEqual(select_non_overlapping([], 3), [])


if __name__ == "__main__":
    unittest.main()
