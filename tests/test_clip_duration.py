from pathlib import Path
import unittest
from unittest.mock import patch

import soe_clip_factory as editor
from soe_clip_duration import WordTimeline, plan_duration


def phrase(time, sentence):
    return [
        {"start": round(time + index * .31, 3), "end": round(time + index * .31 + .23, 3), "word": word}
        for index, word in enumerate(sentence.split())
    ]


def evidence(start, payoff):
    return (
        phrase(start, "Watch what happens at this gate.")
        + phrase(start + 6, "Oh my god!")
        + phrase(payoff, "We actually did it.")
        + phrase(payoff + 2.4, "Here is another question.")
    )


def candidate(begin=100, end=145):
    existing = editor.Candidate(
        index=1, start=begin, end=end, heuristic_score=75, ai_score=82, final_score=80,
        reason="Original verified interval", transcript="Earlier larger context", style_tags=["streamer_reaction"],
        audio_score=0,
    )
    existing.visual_category = "creator_reaction"
    existing.visual_confidence = .92
    existing.visual_reason = "Visible creator and valid reaction"
    return existing


class GTAClipDurationTests(unittest.TestCase):
    def propose(self, words, *, start=100, end=145, hook=101, cuts=()):
        return plan_duration(start, end, WordTimeline(words), [(hook + 6, hook + 6.85)], cuts)

    def test_two_clips_have_evidenced_different_lengths(self):
        short = self.propose(evidence(101, 115)).plan
        long_words = (
            phrase(101, "Watch what happens at this gate.")
            + phrase(115, "Oh my god!")
            + phrase(134, "We actually did it.")
        )
        long = plan_duration(100, 145, WordTimeline(long_words), [(115, 115.85)], ()).plan
        self.assertAlmostEqual(short.end - short.start, 15.71, places=2)
        self.assertAlmostEqual(long.end - long.start, 34.71, places=2)
        self.assertIn("We actually did it.", short.transcript)
        self.assertNotIn("another question", short.transcript)
        self.assertGreaterEqual(short.start, 100)
        self.assertLessEqual(long.end, 145)

    def test_rejects_under_twelve_outcome_without_stretching_or_padding(self):
        self.assertIsNone(self.propose(evidence(101, 109)).plan)
        invalid = self.propose(evidence(101, 115), end=108)
        self.assertIsNone(invalid.plan)

    def test_rejects_unclear_payoff_and_reports_explicit_dangling_phrase(self):
        words = (
            phrase(101, "Watch what happens at this gate.")
            + phrase(107, "Oh my god!")
            + phrase(118.55, "We could win if we")
        )
        decision = self.propose(words, end=120.24)
        self.assertIsNone(decision.plan)
        self.assertTrue(decision.incomplete_ending)
        words += phrase(122, "We might make it.")
        self.assertIsNone(self.propose(words).plan)

    def test_boundary_cannot_cut_a_spoken_word_and_cut_must_follow_payoff(self):
        words = evidence(101, 115)
        # An adjacent overlapping word makes the proposed trim unsafe.
        words += [{"start": 116.16, "end": 116.70, "word": "additional"}]
        self.assertIsNone(self.propose(words, cuts=(116.32,)).plan)
        rapid = (phrase(101, "Watch what happens at this gate.") + phrase(107, "Oh my god!")
                 + phrase(115, "We actually did it.") + phrase(116.50, "Next idea."))
        self.assertIsNone(self.propose(rapid, cuts=(116.05,)).plan)
        self.assertIsNotNone(self.propose(rapid, cuts=(116.42,)).plan)

    def test_changed_window_requires_fresh_visual_and_facecam_or_preserves_original(self):
        original = candidate()
        words = evidence(101, 115)
        for allowed, available in [(False, True), (True, False), (True, True)]:
            with self.subTest(allowed=allowed, available=available):
                fresh_region = {"x": 4, "y": 12} if available else None
                old_region = {"x": 1, "y": 10}
                regions = {1: old_region}

                def fresh(items, *, video, bounded_timeout, require_resolved_payoff):
                    item, = items
                    self.assertEqual(bounded_timeout, 45)
                    self.assertTrue(require_resolved_payoff)
                    self.assertEqual(item.visual_category, "unverified")
                    self.assertIsNone(item.ai_score)
                    if allowed:
                        item.visual_category = "creator_reaction"
                        item.visual_confidence = .92
                        item.visual_reason = "New exact-window evidence"

                with (patch.object(editor, "ask_ollama_to_rank", side_effect=fresh) as review,
                      patch.object(editor, "apply_review_preferences"),
                      patch("soe_facecam.detect_facecam_region", return_value=fresh_region) as camera):
                    items = editor.refine_verified_gta_durations(Path("session.mp4"), [original], regions, words, [], {})
                review.assert_called_once()
                if allowed:
                    camera.assert_called_once()
                else:
                    camera.assert_not_called()
                if allowed and available:
                    self.assertAlmostEqual(items[0].end - items[0].start, 15.71, places=2)
                    self.assertEqual(camera.call_args.kwargs, {
                        "start_seconds": items[0].start, "end_seconds": items[0].end, "allow_side_layout": True,
                    })
                    self.assertIs(regions[1], fresh_region)
                else:
                    self.assertIs(items[0], original)
                    self.assertIs(regions[1], old_region)

    def test_local_model_must_explicitly_confirm_the_payoff_before_cut(self):
        import json
        row = {
            "id": 1, "keep": True, "visual_category": "creator_reaction",
            "visual_reason": "Visible reaction in the separate camera",
            "visual_confidence": .93, "reason": "clear", "score": 80,
            "breakdown": {key: cap - 1 for key, cap in editor.VISUAL_RUBRIC_LIMITS.items()},
            "understandable_hook": True, "visible_creator_reaction": True,
            "payoff_resolved_before_cut": False,
        }
        def answer(body, *, retry_timeout):
            payload = json.loads(body)
            self.assertIn("payoff_resolved_before_cut", payload["prompt"])
            fields = payload["format"]["properties"]["rankings"]["items"]["required"]
            self.assertTrue(set(editor.DURATION_REVIEW_FLAGS).issubset(fields))
            return {"response": json.dumps({"rankings": [row]})}
        with (patch.object(editor, "build_candidate_visual_contact_sheet", return_value=("xyz", [1])),
              patch.object(editor, "_post_ollama_request", side_effect=answer)):
            updated = candidate()
            editor.ask_ollama_to_rank([updated], video=Path("clip.mp4"), bounded_timeout=45,
                                      require_resolved_payoff=True)
            self.assertFalse(editor.visual_candidate_is_acceptable(updated))
            row["payoff_resolved_before_cut"] = True
            editor.ask_ollama_to_rank([updated], video=Path("clip.mp4"), bounded_timeout=45,
                                      require_resolved_payoff=True)
            self.assertTrue(editor.visual_candidate_is_acceptable(updated))

    def test_no_output_for_sub_minimum_or_explicit_unresolved_end(self):
        words = (phrase(101, "Watch what happens at this gate.") + phrase(107, "Oh my god!")
                 + phrase(118.55, "We could win if we"))
        with patch.object(editor, "ask_ollama_to_rank") as review:
            self.assertEqual(editor.refine_verified_gta_durations(
                Path("session.mp4"), [candidate(end=120.24)], {1: {}}, words, [], {}
            ), [])
            self.assertEqual(editor.refine_verified_gta_durations(
                Path("session.mp4"), [candidate(end=111.9)], {1: {}}, [], [], {}
            ), [])
            review.assert_not_called()


if __name__ == "__main__":
    unittest.main()
