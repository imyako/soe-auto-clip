from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from soe_clip_factory import build_vertical_video_filter, make_candidates
from soe_facecam import is_corner_facecam_detection
from soe_live_stream import LiveTwitchSession, SAMPLE_RATE, score_live_transcript


class ReactionEditingTests(unittest.TestCase):
    def test_reaction_language_scores_above_normal_gameplay_narration(self) -> None:
        reaction = score_live_transcript("No way! Oh my god, we did it!")
        gameplay = score_live_transcript("We are driving down the street now.")
        self.assertGreaterEqual(reaction["score"], 6.0)
        self.assertEqual(reaction["category"], "streamer_reaction")
        self.assertIs(reaction["strong_reaction"], True)
        self.assertEqual(gameplay["score"], 0.0)
        self.assertEqual(gameplay["category"], "commentary")
        self.assertIs(gameplay["strong_reaction"], False)

    def test_gameplay_objective_or_story_dialogue_is_not_a_streamer_reaction(self) -> None:
        story = score_live_transcript("Jason and Lucia are walking through the neighborhood.")
        gameplay = score_live_transcript("He crashed the car, we need to get out.")
        weak = score_live_transcript("Got him, that was close.")
        self.assertIs(story["strong_reaction"], False)
        self.assertIs(gameplay["strong_reaction"], False)
        self.assertIs(weak["strong_reaction"], False)

    def test_audio_spike_without_reaction_speech_does_not_create_a_live_clip(self) -> None:
        session = LiveTwitchSession(
            "testchannel",
            "https://www.twitch.tv/testchannel",
            lambda *_args: None,
        )
        session._samples = 100 * SAMPLE_RATE
        session._levels = deque(
            [(second, -30.0 if second < 95 else -10.0) for second in range(100)],
            maxlen=session.buffer_seconds + 240,
        )

        session._detect_triggers()

        self.assertEqual(session._pending_windows, [])
        self.assertEqual(session._trigger_count, 0)

    def test_speech_confirmed_reaction_creates_a_clip_at_the_reaction_timestamp(self) -> None:
        session = LiveTwitchSession(
            "testchannel",
            "https://www.twitch.tv/testchannel",
            lambda *_args: None,
        )
        session._samples = 100 * SAMPLE_RATE
        session._levels = deque(
            [(second, -30.0) for second in range(100)],
            maxlen=session.buffer_seconds + 240,
        )
        session._transcript_events.append({
            "start": 96.0,
            "end": 98.0,
            "text": "No way! Oh my god!",
            "score": 6.0,
            "signals": ["no way", "oh my god"],
            "strong_reaction": True,
        })

        session._detect_triggers()

        self.assertEqual(len(session._pending_windows), 1)
        window = session._pending_windows[0]
        self.assertAlmostEqual(window["event_second"], 98.0)
        self.assertEqual(window["reaction_context"]["kind"], "streamer_reaction")
        self.assertIn("streamer reaction", window["reason"])

    def test_reaction_candidates_replace_generic_gameplay_candidates_when_present(self) -> None:
        segments = [
            SimpleNamespace(start=12.0, end=15.0, text="No way! Oh my god!"),
            SimpleNamespace(start=45.0, end=50.0, text="We are driving down the street now."),
        ]
        def score_rows(inputs):
            return [
                {"id": index, "score": 20.0, "reason": "test candidate"}
                for index, _item in enumerate(inputs, 1)
            ]

        with patch("soe_clip_factory.build_candidate_windows", return_value=None), patch(
            "soe_clip_factory.score_candidates", side_effect=score_rows
        ), patch("soe_clip_factory.score_audio_window", return_value=0.0):
            candidates = make_candidates(
                segments,
                duration=60.0,
                clip_seconds=30,
                scene_times=[],
                audio_profile={},
            )

        self.assertTrue(candidates)
        self.assertTrue(all("streamer_reaction" in item.style_tags for item in candidates))
        self.assertTrue(all("streamer reaction" in item.reason for item in candidates))

    def test_gameplay_windows_are_not_used_when_no_strong_reaction_exists(self) -> None:
        segments = [
            SimpleNamespace(start=12.0, end=15.0, text="Jason and Lucia are walking together."),
            SimpleNamespace(start=45.0, end=50.0, text="We are driving down the street now."),
        ]
        def score_rows(inputs):
            return [
                {"id": index, "score": 80.0, "reason": "high-scoring generic gameplay"}
                for index, _item in enumerate(inputs, 1)
            ]

        with patch("soe_clip_factory.build_candidate_windows", return_value=None), patch(
            "soe_clip_factory.score_candidates", side_effect=score_rows
        ), patch("soe_clip_factory.score_audio_window", return_value=18.0):
            candidates = make_candidates(
                segments, duration=60.0, clip_seconds=30, scene_times=[20.0, 40.0],
                audio_profile={"rms": [1.0] * 60, "p90": 1.0},
            )

        self.assertEqual(candidates, [])

    def test_facecam_detector_accepts_corner_webcam_but_rejects_gameplay_faces(self) -> None:
        self.assertTrue(is_corner_facecam_detection(30, 30, 90, 90, 1280, 720))
        self.assertFalse(is_corner_facecam_detection(560, 250, 110, 110, 1280, 720))
        self.assertFalse(is_corner_facecam_detection(500, 30, 400, 350, 1280, 720))
        self.assertFalse(is_corner_facecam_detection(20, 300, 100, 100, 1280, 720))

    def test_vertical_filter_adds_webcam_reaction_inset_when_face_is_found(self) -> None:
        filter_graph = build_vertical_video_filter(
            "clip_01.ass",
            facecam_region={"x": 24, "y": 36, "width": 320, "height": 240},
        )
        self.assertIn("[0:v]split=2[base][camraw]", filter_graph)
        self.assertIn("crop=320:240:24:36", filter_graph)
        self.assertIn("overlay=x=main_w-overlay_w-32:y=120", filter_graph)
        self.assertIn("subtitles=clip_01.ass", filter_graph)

    def test_vertical_filter_falls_back_cleanly_without_a_facecam(self) -> None:
        filter_graph = build_vertical_video_filter("clip_01.ass")
        self.assertIn("crop=1080:1920", filter_graph)
        self.assertNotIn("overlay=", filter_graph)
        self.assertIn("subtitles=clip_01.ass", filter_graph)


if __name__ == "__main__":
    unittest.main()
