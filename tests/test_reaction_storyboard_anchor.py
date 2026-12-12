from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import soe_clip_factory as editor


def pending(start=240.0, end=285.0, index=1):
    return editor.Candidate(index, start, end, 80, None, 80, "fixture", "Timed speech",
                            ["streamer_reaction"], 0)


def reaction_words(at=274.0):
    return [
        {"start": at, "end": at + .22, "word": "No"},
        {"start": at + .29, "end": at + .63, "word": "way!"},
    ]


class ReactionStoryboardAnchorTests(unittest.TestCase):
    def test_previously_missed_reaction_is_sampled_with_unchanged_parent_length(self):
        # This is synthetic speech timing inside a known geometric sampling gap,
        # not an assertion about what was spoken in any actual source.
        reaction_from, reaction_to = 272.28, 279.49
        for candidate in (pending(), pending(255, 300)):
            original = editor.storyboard_sample_times(candidate, [])
            self.assertTrue(all(not reaction_from <= value <= reaction_to for value in original))
            chosen = editor.storyboard_sample_times(candidate, reaction_words())
            setup, reaction, payoff, close = chosen
            self.assertTrue(candidate.start < setup < reaction < payoff < close < candidate.end)
            self.assertTrue(274.0 <= reaction <= 274.63)
            self.assertTrue(274.63 < payoff < reaction_to)
            self.assertEqual((setup, close), (original[0], original[-1]))
            self.assertEqual(candidate.end - candidate.start, 45)
        self.assertEqual(editor.SHOT_REVIEW_MIN_SECONDS, 12.0)

    def test_missing_weak_boundary_or_out_of_range_words_keep_original_grid(self):
        candidate = pending()
        baseline = editor.storyboard_sample_times(candidate, [])
        for words in (
            reaction_words(239.8), reaction_words(240.4), reaction_words(282.4),
            reaction_words(292.0), [{"start": 250, "end": 251, "word": "ordinary"}],
            [*reaction_words(274.0)[:1], {**reaction_words(274.0)[1], "start": 278, "end": 279}],
        ):
            self.assertEqual(editor.storyboard_sample_times(candidate, words), baseline)
        shorter = replace(candidate, end=251)
        self.assertEqual(editor.storyboard_sample_times(shorter, reaction_words(245)),
                         editor.storyboard_sample_times(shorter, []))

    def test_native_storyboard_uses_only_four_actual_seeks_per_candidate(self):
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            self.skipTest(f"OpenCV/NumPy unavailable: {exc}")
        times = []

        class Capture:
            def isOpened(self):
                return True

            def get(self, prop):
                return {cv2.CAP_PROP_FPS: 24, cv2.CAP_PROP_FRAME_COUNT: 24 * 400}[prop]

            def set(self, prop, target):
                self_outer.assertEqual(prop, cv2.CAP_PROP_POS_MSEC)
                times.append(target / 1000)
                return True

            def read(self):
                return True, np.zeros((90, 160, 3), dtype=np.uint8)

            def release(self):
                pass

        self_outer = self
        proposals = [replace(pending(index=i + 1), heuristic_score=100 - i) for i in range(13)]
        expected = editor.storyboard_sample_times(proposals[0], reaction_words())
        with patch.object(cv2, "VideoCapture", return_value=Capture()):
            encoded, reviewed = editor.build_candidate_visual_contact_sheet(
                Path("fixture.mp4"), proposals, timed_words=reaction_words(),
            )
        self.assertTrue(encoded)
        self.assertEqual(reviewed, list(range(1, 13)))
        self.assertEqual(len(times), 12 * 4)
        for actual, desired in zip(times, expected * 12):
            self.assertAlmostEqual(actual, desired)
