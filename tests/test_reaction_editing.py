from __future__ import annotations

import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from soe_clip_factory import (
    Candidate, ask_ollama_to_rank, build_candidate_visual_contact_sheet,
    build_vertical_video_filter, make_candidates, reaction_timeline_markers,
    process_twitch_clip, visual_candidate_is_acceptable,
)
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

    def test_only_strong_creator_reaction_candidates_are_preserved(self) -> None:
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

    def test_gameplay_windows_are_rejected_without_strong_reaction(self) -> None:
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

    def test_visual_judge_rejects_gameplay_only_even_when_the_action_is_strong(self) -> None:
        item = Candidate(
            index=1, start=0, end=30, heuristic_score=70, ai_score=None,
            final_score=70, reason="test", transcript="", style_tags=[],
            audio_score=8,
        )
        breakdown = {
            "hook": 13, "context": 10, "build": 10, "payoff": 16,
            "emotion": 8, "standalone": 9, "pacing": 6, "integrity": 7,
            "evidence": 5,
        }
        payload = {
            "response": __import__("json").dumps({"rankings": [{
                "id": 1, "keep": True, "visual_category": "action_highlight",
                "visual_confidence": 0.91,
                "visual_reason": "A clear police chase escalates into a crash.",
                "score": 84, "breakdown": breakdown,
                "reason": "Strong action with a clear payoff.",
            }]}),
        }
        with patch(
            "soe_clip_factory.build_candidate_visual_contact_sheet",
            return_value=("ZmFrZS1pbWFnZQ==", [1]),
        ), patch("soe_clip_factory._post_ollama_request", return_value=payload):
            ask_ollama_to_rank([item], video=Path("gameplay.mp4"))
        self.assertFalse(visual_candidate_is_acceptable(item))
        self.assertEqual(item.visual_category, "rejected")
        self.assertGreaterEqual(item.visual_confidence, 0.70)
        self.assertIn("police chase", item.visual_reason)

    def test_visual_judge_accepts_only_a_verified_creator_reaction_category(self) -> None:
        item = Candidate(
            index=3, start=0, end=30, heuristic_score=70, ai_score=None,
            final_score=70, reason="test", transcript="No way! Oh my god!",
            style_tags=["streamer_reaction"], audio_score=8,
        )
        payload = {
            "response": __import__("json").dumps({"rankings": [{
                "id": 3, "keep": True, "visual_category": "creator_reaction",
                "visual_confidence": 0.91,
                "visual_reason": "The streamer visibly reacts with surprise.",
                "score": 84, "breakdown": {
                    "hook": 13, "context": 10, "build": 10, "payoff": 16,
                    "emotion": 8, "standalone": 9, "pacing": 6, "integrity": 7,
                    "evidence": 5,
                }, "reason": "A visible creator reaction matches the speech.",
            }]}),
        }
        with patch(
            "soe_clip_factory.build_candidate_visual_contact_sheet",
            return_value=("ZmFrZS1pbWFnZQ==", [3]),
        ), patch("soe_clip_factory._post_ollama_request", return_value=payload):
            ask_ollama_to_rank([item], video=Path("reaction.mp4"))
        self.assertTrue(visual_candidate_is_acceptable(item))
        self.assertEqual(item.visual_category, "creator_reaction")

    def test_visual_judge_rejects_ordinary_jason_lucia_story_setup(self) -> None:
        item = Candidate(
            index=4, start=0, end=30, heuristic_score=80, ai_score=None,
            final_score=80, reason="test", transcript="Jason and Lucia are together.",
            style_tags=["story"], audio_score=0,
        )
        payload = {
            "response": __import__("json").dumps({"rankings": [{
                "id": 4, "keep": False, "visual_category": "ordinary_story_scene",
                "visual_confidence": 0.97,
                "visual_reason": "The frames show a couple walking with no action or payoff.",
                "score": 22, "breakdown": {
                    "hook": 2, "context": 3, "build": 1, "payoff": 1,
                    "emotion": 2, "standalone": 4, "pacing": 3, "integrity": 4,
                    "evidence": 2,
                }, "reason": "Routine story setup.",
            }]}),
        }
        with patch(
            "soe_clip_factory.build_candidate_visual_contact_sheet",
            return_value=("ZmFrZS1pbWFnZQ==", [4]),
        ), patch("soe_clip_factory._post_ollama_request", return_value=payload):
            ask_ollama_to_rank([item], video=Path("story.mp4"))
        self.assertFalse(visual_candidate_is_acceptable(item))
        self.assertEqual(item.visual_category, "rejected")

    def test_visual_review_failure_does_not_mark_a_candidate_acceptable(self) -> None:
        item = Candidate(
            index=2, start=0, end=30, heuristic_score=80, ai_score=None,
            final_score=80, reason="test", transcript="", style_tags=[],
            audio_score=1,
        )
        with patch(
            "soe_clip_factory.build_candidate_visual_contact_sheet",
            side_effect=RuntimeError("vision model unavailable"),
        ):
            ask_ollama_to_rank([item], video=Path("source.mp4"))
        self.assertFalse(visual_candidate_is_acceptable(item))
        self.assertEqual(item.visual_category, "unverified")

    def test_reaction_timeline_marks_exact_phrase_timestamps_relative_to_clip(self) -> None:
        words = [
            {"start": 9.0, "end": 9.2, "word": "outside"},
            {"start": 11.0, "end": 11.2, "word": "No"},
            {"start": 11.25, "end": 11.6, "word": "way!"},
            {"start": 21.0, "end": 21.2, "word": "later"},
        ]
        markers = reaction_timeline_markers(words, 10.0, 20.0)
        self.assertEqual(markers, [{
            "start": 1.0, "end": 1.6, "phrase": "no way",
        }])

    def test_reaction_timeline_ignores_gaps_between_phrase_words(self) -> None:
        words = [
            {"start": 11.0, "end": 11.2, "word": "Oh"},
            {"start": 12.2, "end": 12.4, "word": "my"},
            {"start": 12.5, "end": 12.8, "word": "god!"},
        ]
        self.assertEqual(reaction_timeline_markers(words, 10.0, 20.0), [])

    def test_visual_contact_sheet_samples_each_candidate_window(self) -> None:
        import base64
        import cv2
        import numpy as np

        class FakeCapture:
            def __init__(self, *_args):
                self.timestamps = []
            def isOpened(self):
                return True
            def get(self, prop):
                if prop == cv2.CAP_PROP_FPS:
                    return 30.0
                if prop == cv2.CAP_PROP_FRAME_COUNT:
                    return 900
                return 0
            def set(self, prop, value):
                if prop == cv2.CAP_PROP_POS_MSEC:
                    self.timestamps.append(value)
                return True
            def read(self):
                return True, np.full((180, 320, 3), 90, dtype=np.uint8)
            def release(self):
                return None

        capture = FakeCapture()
        item = Candidate(
            index=7, start=10, end=40, heuristic_score=70, ai_score=None,
            final_score=70, reason="test", transcript="", style_tags=[],
            audio_score=2,
        )
        with patch("cv2.VideoCapture", return_value=capture):
            encoded, ids = build_candidate_visual_contact_sheet(Path("source.mp4"), [item])
        self.assertEqual(ids, [7])
        self.assertEqual(len(capture.timestamps), 4)
        self.assertTrue(base64.b64decode(encoded).startswith(bytes((255, 216))))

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

    def test_twitch_short_clip_manifest_saves_exact_reaction_timeline_markers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "twitch_clip.mp4"
            video.write_bytes(b"test source")
            output_root = root / "clips"
            output_file = output_root / "Twitch_creator_clip-456" / "SOE_clip_01.mp4"

            def accept_visual_reaction(candidates, **_kwargs):
                candidate = candidates[0]
                candidate.visual_category = "creator_reaction"
                candidate.visual_confidence = 0.95
                candidate.visual_reason = "The creator visibly reacts in the corner camera."
                candidate.final_score = 82.0

            def write_export(*_args, **_kwargs):
                output_file.parent.mkdir(parents=True, exist_ok=True)
                output_file.write_bytes(b"finished test export")
                return output_file

            words = [
                {"start": 4.1, "end": 4.3, "word": "No"},
                {"start": 4.4, "end": 4.8, "word": "way!"},
                {"start": 8.0, "end": 8.2, "word": "later"},
            ]
            reaction_context = {
                "kind": "streamer_reaction",
                "strong_reaction": True,
                "score": 8.0,
                "transcript": "No way! Oh my god!",
                "signals": ["no way", "oh my god"],
            }
            facecam = {
                "x": 24, "y": 36, "width": 320, "height": 240,
                "face_hits": 12, "sample_count": 16, "confidence": 0.75,
                "is_facecam": True, "placement": "persistent_corner_webcam",
            }
            with (
                patch("soe_clip_factory.OUTPUT_ROOT", output_root),
                patch("soe_clip_factory.check_process_cancelled"),
                patch("soe_clip_factory.ffprobe_duration", return_value=25.0),
                patch("soe_clip_factory.extract_audio"),
                patch("soe_clip_factory.transcribe", return_value=(
                    [SimpleNamespace(text="No way! Oh my god!")], words, "en"
                )),
                patch("soe_clip_factory.read_audio_energy_profile", return_value={}),
                patch("soe_clip_factory.scene_boundaries", return_value=[]),
                patch("soe_clip_factory.score_transcript", return_value=(70.0, "reaction")),
                patch("soe_clip_factory.ask_ollama_to_rank", side_effect=accept_visual_reaction),
                patch("soe_clip_factory.apply_review_preferences"),
                patch("soe_clip_factory.export_clip", side_effect=write_export),
                patch("soe_facecam.detect_facecam_region", return_value=facecam),
            ):
                result = process_twitch_clip(
                    video,
                    "creator",
                    "clip-456",
                    source_title="GTA VI streamer reaction",
                    reaction_context=reaction_context,
                )

            self.assertTrue(result)
            manifest = json.loads(
                (output_root / "Twitch_creator_clip-456" / "selected_clips.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest[0]["reaction_timeline"], [{
                "start": 4.1, "end": 4.8, "phrase": "no way",
            }])

    def test_twitch_short_rejects_in_game_reaction_speech_with_a_silent_facecam(self) -> None:
        # Loud reaction words plus a real corner webcam are not enough: the
        # visual verdict must attribute the reaction to the creator.
        words = "No way! Oh my god, we did it!"
        self.assertTrue(score_live_transcript(words)["strong_reaction"])
        review = {"response": json.dumps({"rankings": [{
            "id": 1, "keep": False, "visual_category": "ordinary_story_scene",
            "visual_confidence": 0.97,
            "visual_reason": "Jason and Lucia react in-game; the corner creator stays quiet.",
            "score": 25,
        }]})}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "twitch_clip.mp4"
            video.write_bytes(b"test source")
            output_root = root / "clips"
            facecam = {
                "x": 24, "y": 36, "width": 320, "height": 240,
                "face_hits": 12, "sample_count": 16,
            }
            with (
                patch("soe_clip_factory.OUTPUT_ROOT", output_root),
                patch("soe_clip_factory.check_process_cancelled"),
                patch("soe_clip_factory.ffprobe_duration", return_value=25.0),
                patch("soe_clip_factory.extract_audio"),
                patch("soe_clip_factory.transcribe", return_value=(
                    [SimpleNamespace(text=words)], [], "en"
                )),
                patch("soe_clip_factory.read_audio_energy_profile", return_value={}),
                patch("soe_clip_factory.scene_boundaries", return_value=[]),
                patch("soe_clip_factory.build_candidate_visual_contact_sheet", return_value=("ZmFrZQ==", [1])),
                patch("soe_clip_factory._post_ollama_request", return_value=review) as visual_review,
                patch("soe_facecam.detect_facecam_region", return_value=facecam),
                patch("soe_clip_factory.export_clip") as export,
            ):
                result = process_twitch_clip(
                    video, "creator", "mixed-audio", source_title="GTA VI story scene",
                )

            visual_review.assert_called_once()
            self.assertFalse(result)
            export.assert_not_called()
            clip_dir = output_root / "Twitch_creator_mixed-audio"
            self.assertFalse((clip_dir / "selected_clips.json").exists())
            error = (clip_dir / "processing_error.txt").read_text(encoding="utf-8")
            self.assertIn("did not verify a creator reaction", error)
            self.assertIn("the corner creator stays quiet.", error)

    def test_twitch_clip_is_never_exported_without_a_verified_corner_facecam(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "twitch_clip.mp4"
            video.write_bytes(b"test source")
            export = Mock(return_value=root / "unexpected.mp4")

            def accept_visual_reaction(candidates, **_kwargs):
                candidate = candidates[0]
                candidate.visual_category = "creator_reaction"
                candidate.visual_confidence = 0.95
                candidate.visual_reason = "The creator visibly reacts in the corner camera."
                candidate.final_score = 82.0

            reaction_context = {
                "kind": "streamer_reaction",
                "strong_reaction": True,
                "score": 8.0,
                "transcript": "No way! Oh my god!",
                "signals": ["no way", "oh my god"],
            }
            with (
                patch("soe_clip_factory.OUTPUT_ROOT", root / "clips"),
                patch("soe_clip_factory.check_process_cancelled"),
                patch("soe_clip_factory.ffprobe_duration", return_value=25.0),
                patch("soe_clip_factory.extract_audio"),
                patch("soe_clip_factory.transcribe", return_value=(
                    [SimpleNamespace(text="No way! Oh my god!")], [], "en"
                )),
                patch("soe_clip_factory.read_audio_energy_profile", return_value={}),
                patch("soe_clip_factory.scene_boundaries", return_value=[]),
                patch("soe_clip_factory.score_transcript", return_value=(70.0, "reaction")),
                patch("soe_clip_factory.ask_ollama_to_rank", side_effect=accept_visual_reaction),
                patch("soe_clip_factory.apply_review_preferences"),
                patch("soe_clip_factory.export_clip", export),
                patch("soe_facecam.detect_facecam_region", return_value=None),
            ):
                result = process_twitch_clip(
                    video,
                    "creator",
                    "clip-123",
                    source_title="GTA VI streamer reaction",
                    reaction_context=reaction_context,
                )

            self.assertFalse(result)
            export.assert_not_called()
            error_file = next((root / "clips").glob("*/processing_error.txt"))
            self.assertIn("no persistent corner creator facecam", error_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
