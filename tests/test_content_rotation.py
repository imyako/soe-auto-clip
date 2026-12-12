from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import soe_clip_factory as editor
import soe_content_rotation as rotation
import soe_facecam as facecam
import soe_twitch_auto_ingest as backend

FIRST_ID = "repeat_001A"
SECOND_ID = "fresh___02A"
THIRD_ID = "fresh___03A"
FOURTH_ID = "fresh___04A"


class SourceRotationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "retry.json"
        self.original_state = dict(backend.STATE)
        self.addCleanup(self.restore_state)
        self.attempts = []
        self.now = 1_800_000_000

    def restore_state(self):
        with backend.LOCK:
            backend.STATE.clear()
            backend.STATE.update(self.original_state)

    def run_scan(self, ids, decisions):
        self.attempts.clear()

        def download(item):
            self.attempts.append(item["external_id"])
            return self.root / (item["external_id"] + ".mp4")

        with (
            patch.object(rotation.time, "time", side_effect=lambda: self.now),
            patch.object(backend, "YT_CONTENT_COOLDOWN_FILE", self.file),
            patch.object(backend, "CANCEL_FILE", self.root / "cancel.flag"),
            patch.object(backend, "scan_visual_ai_preflight", return_value={"ready": True}),
            patch.object(backend, "discover_youtube_videos", return_value=[
                {"external_id": video_id, "title": "creator reaction", "duration": 600}
                for video_id in ids
            ]),
            patch.object(backend, "download_youtube_video", side_effect=download),
            patch.object(backend, "process_youtube_item", side_effect=decisions),
            patch.object(backend, "read_editor_failure", return_value="identical display text"),
            patch.object(backend, "discover_twitch_clips", return_value=[]),
            patch.object(backend, "update_reference_feed"),
            patch.object(backend, "update_youtube_reference_feed"),
            patch.object(backend, "load_youtube_archive", return_value=set()),
            patch.object(backend, "load_twitch_clip_archive", return_value=set()),
            patch.object(backend, "save_json"),
            patch("soe_learning.record_scan_observations", side_effect=RuntimeError("test avoids learning writes")),
        ):
            # Clicking Scan still involves automatic source selection.
            backend.scan_and_process(manual=True)

    def test_completed_no_facecam_rotates_to_next_eligible_source_until_expiry(self):
        ids = [FIRST_ID, SECOND_ID, THIRD_ID, FOURTH_ID]
        self.run_scan(ids, [facecam.ContentRejection.NO_VERIFIED_CORNER_FACECAM, False, False])
        self.assertEqual(self.attempts, [FIRST_ID, SECOND_ID, THIRD_ID])
        self.assertEqual(rotation.load_youtube_cooldowns(self.file, now=self.now), {
            FIRST_ID: self.now + rotation.COOLDOWN_SECONDS,
        })
        self.now += 60
        self.run_scan(ids, [False, False, False])
        self.assertEqual(self.attempts, [SECOND_ID, THIRD_ID, FOURTH_ID])
        self.assertEqual(backend.STATE["youtube_discovery_diagnostics"]["content_cooldown_deferred"], 1)

        self.now += rotation.COOLDOWN_SECONDS
        self.run_scan(ids, [False, False, False])
        self.assertEqual(self.attempts, [FIRST_ID, SECOND_ID, THIRD_ID])
        self.assertEqual(backend.STATE["youtube_discovery_diagnostics"]["content_cooldown_deferred"], 0)

    def test_runtime_and_cancel_retries_even_when_display_text_is_identical(self):
        for failure in (False, RuntimeError("CUDA failure"), RuntimeError("model failure"),
                        RuntimeError("decode failure"), InterruptedError("Scan cancelled")):
            with self.subTest(failure=failure):
                self.run_scan([FIRST_ID], [failure])
                self.assertEqual(self.attempts, [FIRST_ID])
                self.assertFalse(self.file.exists())
        self.run_scan([FIRST_ID], [False])
        self.assertEqual(self.attempts, [FIRST_ID])

    def test_direct_editor_entry_point_does_not_consult_discovery_cooldown(self):
        rotation.record_youtube_facecam_rejection(self.file, FIRST_ID, now=self.now)
        with (
            patch.object(backend, "YT_CONTENT_COOLDOWN_FILE", self.file),
            patch.object(backend, "load_youtube_cooldowns", side_effect=AssertionError("direct edit read cooldown")),
            patch.object(editor, "ffprobe_duration", return_value=40.0),
            patch.object(editor, "process_twitch_clip", return_value=True) as process,
        ):
            self.assertTrue(backend.process_youtube_item({"external_id": FIRST_ID}, self.root / "known.mp4"))
        process.assert_called_once()


class FacecamCompletionTests(unittest.TestCase):
    def test_partial_decode_is_not_a_conclusive_no_facecam_verdict(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = lambda prop: {1: 30, 2: 600, 3: 960, 4: 540}[prop]
        capture.read.side_effect = [(True, object())] * 8 + [(False, None)] * 8
        detector = Mock()
        detector.detectMultiScale.return_value = []
        fake_cv2 = SimpleNamespace(
            VideoCapture=lambda _path: capture, CAP_PROP_FPS=1, CAP_PROP_FRAME_COUNT=2,
            CAP_PROP_FRAME_WIDTH=3, CAP_PROP_FRAME_HEIGHT=4, CAP_PROP_POS_MSEC=5,
            cvtColor=lambda frame, _color: frame, COLOR_BGR2GRAY=0, CASCADE_SCALE_IMAGE=1,
        )
        with (
            patch.dict(sys.modules, {"cv2": fake_cv2}),
            patch.object(facecam, "new_facecam_classifier", return_value=detector),
            self.assertRaisesRegex(facecam.FacecamEvidenceIncompleteError, "8/16"),
        ):
            facecam.detect_facecam_region(Path("source.mp4"))
        capture.release.assert_called_once()

    def test_only_completed_facecam_absence_returns_typed_content_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            src = root / "source.mp4"
            src.write_bytes(b"fixture")
            accepted = editor.Candidate(
                index=1, start=0.0, end=45.0, heuristic_score=80, ai_score=None, final_score=80,
                reason="reaction", transcript="No way!", style_tags=["streamer_reaction"],
                audio_score=7, visual_category="creator_reaction", visual_confidence=0.95,
                visual_reason="visual verdict fixture",
            )
            with (
                patch.object(editor, "OUTPUT_ROOT", root / "clips"),
                patch.object(editor, "ffprobe_duration", return_value=90),
                patch.object(editor, "extract_audio"),
                patch.object(editor, "transcribe", return_value=([], [], "en")),
                patch.object(editor, "read_audio_energy_profile", return_value={}),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "make_candidates", return_value=[accepted]),
                patch.object(editor, "ask_ollama_to_rank"),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "export_clip") as export,
                patch.object(facecam, "detect_facecam_region", side_effect=[
                    None, facecam.FacecamEvidenceIncompleteError("decode failed"),
                ]),
            ):
                verdict = editor.process_video(src)
                self.assertIs(verdict, facecam.ContentRejection.NO_VERIFIED_CORNER_FACECAM)
                self.assertFalse(verdict)
                self.assertIs(editor.process_video(src), False)
            export.assert_not_called()
