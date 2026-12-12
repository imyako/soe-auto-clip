from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import soe_clip_factory as editor
import soe_facecam as facecam
from soe_core import configure_process_control


class FacecamVerdictTests(unittest.TestCase):
    def tearDown(self) -> None:
        configure_process_control()

    @staticmethod
    def visual_pass(candidates, **_kwargs):
        for candidate in candidates:
            candidate.visual_category = "creator_reaction"
            candidate.visual_confidence = 0.95
            candidate.visual_reason = "Creator visibly reacts in the corner."
            candidate.final_score = 82.0

    def test_broken_detector_stops_long_candidates_and_records_repair_needed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "source.mp4"
            video.write_bytes(b"source fixture")
            output = root / "clips"
            candidates = [
                editor.Candidate(
                    index=i, start=10.0 * i, end=40.0 + 10.0 * i,
                    heuristic_score=80.0, ai_score=None, final_score=80.0,
                    reason="reaction", transcript="No way! Oh my god, we did it!",
                    style_tags=["streamer_reaction"], audio_score=7.0,
                )
                for i in (1, 2)
            ]
            broken_cv2 = SimpleNamespace(__name__="cv2")
            with (
                patch.dict(sys.modules, {"cv2": broken_cv2}),
                patch.object(editor, "OUTPUT_ROOT", output),
                patch.object(editor, "ffprobe_duration", return_value=90.0),
                patch.object(editor, "extract_audio"),
                patch.object(editor, "transcribe", return_value=([], [], "en")),
                patch.object(editor, "read_audio_energy_profile", return_value={}),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "make_candidates", return_value=candidates),
                patch.object(editor, "ask_ollama_to_rank", side_effect=self.visual_pass),
                patch.object(editor, "apply_review_preferences"),
                patch.object(facecam, "new_facecam_classifier", wraps=facecam.new_facecam_classifier) as init,
                patch.object(editor, "export_clip") as render,
            ):
                self.assertFalse(editor.process_video(video))
            init.assert_called_once()
            render.assert_not_called()
            out = output / "source"
            self.assertFalse((out / "selected_clips.json").exists())
            failure = (out / "processing_error.txt").read_text(encoding="utf-8")
            self.assertIn("CascadeClassifier", failure)
            self.assertIn("Reinstall SOE", failure)
            self.assertNotIn("no candidate had a verified corner facecam", failure)

    def test_broken_detector_is_not_gameplay_rejection_in_short_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "source.mp4"
            video.write_bytes(b"source fixture")
            output = root / "clips"
            segments = [editor.SpeechSegment(1.0, 4.0, "No way! Oh my god, we did it!")]
            with (
                patch.dict(sys.modules, {"cv2": SimpleNamespace(__name__="cv2")}),
                patch.object(editor, "OUTPUT_ROOT", output),
                patch.object(editor, "ffprobe_duration", return_value=25.0),
                patch.object(editor, "extract_audio"),
                patch.object(editor, "transcribe", return_value=(segments, [], "en")),
                patch.object(editor, "read_audio_energy_profile", return_value={}),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "ask_ollama_to_rank", side_effect=self.visual_pass),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "export_clip") as render,
            ):
                self.assertFalse(editor.process_twitch_clip(video, "example_creator", "example-id"))
            render.assert_not_called()
            failure = (output / "Twitch_example_creator_example-id" / "processing_error.txt").read_text(encoding="utf-8")
            self.assertIn("CascadeClassifier", failure)
            self.assertIn("Reinstall SOE", failure)
            self.assertNotIn("gameplay-only", failure)

    def test_facecam_sampling_cancels_and_releases_decoder(self):
        cancelled = Event()
        configure_process_control(cancel_checker=cancelled.is_set)
        capture = Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = lambda prop: {1: 30, 2: 300, 3: 960, 4: 540}[prop]

        def read():
            cancelled.set()
            return False, None

        capture.read.side_effect = read
        fake_cv2 = SimpleNamespace(
            VideoCapture=lambda _path: capture, CAP_PROP_FPS=1, CAP_PROP_FRAME_COUNT=2,
            CAP_PROP_FRAME_WIDTH=3, CAP_PROP_FRAME_HEIGHT=4, CAP_PROP_POS_MSEC=5,
        )
        with (
            patch.dict(sys.modules, {"cv2": fake_cv2}),
            patch.object(facecam, "new_facecam_classifier", return_value=Mock()),
            self.assertRaisesRegex(InterruptedError, "Scan cancelled"),
        ):
            facecam.detect_facecam_region(Path("source.mp4"))
        capture.read.assert_called_once()
        capture.release.assert_called_once()
