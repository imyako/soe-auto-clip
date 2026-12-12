from __future__ import annotations

import base64
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as editor
import soe_twitch_auto_ingest as dashboard
from soe_core import ShortReviewOutcome as Outcome, configure_process_control, short_recheck_available, take_short_recheck
from soe_facecam import FacecamUnavailableError, detect_facecam_region, new_facecam_classifier
from soe_live_stream import score_live_transcript
from soe_short_recheck import camera_speech_storyboard, meaningful_speech_span, meaningful_speech_spans

PHRASE = "I thought that truck was going to land right on us"


def speech_words(offset=0.0):
    return [
        {"start": offset + 1 + i * .31, "end": offset + 1.24 + i * .31, "word": token}
        for i, token in enumerate(PHRASE.split())
    ]


def raw_verdict(frames, *, creator=True, quote="I thought that truck"):
    ranking = {
        "id": 1, "keep": True, "visual_category": "creator_reaction",
        "visual_confidence": .94, "visual_reason": "The visible creator is reacting to the truck.",
        "reason": "Creator visibly speaks and reacts", "score": 95,
        "breakdown": {key: max(0, limit - 1) for key, limit in editor.VISUAL_RUBRIC_LIMITS.items()},
        "creator_is_speaker": creator, "reaction_not_game_dialogue": creator,
        "speaker_evidence_frames": sorted(frames), "quoted_speech": quote,
    }
    return {"response": json.dumps({"rankings": [ranking]})}


class ShortSpeechRecheckTests(unittest.TestCase):
    def tearDown(self):
        configure_process_control()

    def test_only_meaningful_timed_diverse_speech_qualifies(self):
        self.assertFalse(score_live_transcript(PHRASE)["strong_reaction"])
        self.assertIsNotNone(meaningful_speech_span(speech_words(), 6))
        self.assertIsNone(meaningful_speech_span([], 6))
        self.assertIsNone(meaningful_speech_span([{**w, "word": "uh"} for w in speech_words()], 6))

    def test_budget_is_hard_capped_isolated_and_local_only(self):
        configure_process_control(short_recheck_budget=20)
        unrelated = []
        thread = threading.Thread(target=lambda: unrelated.append(take_short_recheck()))
        thread.start()
        thread.join(timeout=2)
        self.assertEqual(unrelated, [False])
        with (
            patch.object(editor, "OLLAMA_URL", "http://example.invalid:11434/api/generate"),
            patch("soe_facecam.detect_facecam_region") as camera,
        ):
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 6, speech_words()))
            camera.assert_not_called()
        self.assertTrue(take_short_recheck())
        self.assertTrue(take_short_recheck())
        self.assertFalse(take_short_recheck())
        configure_process_control(short_recheck_budget=1, cancel_checker=lambda: True)
        with self.assertRaises(InterruptedError):
            editor.short_creator_speech_recheck(Path("never.mp4"), 6, speech_words())
        self.assertTrue(short_recheck_available())

    def test_generic_or_invented_model_evidence_is_not_enough(self):
        configure_process_control(short_recheck_budget=2)
        with (
            patch("soe_facecam.detect_facecam_region", return_value={"face_bounds": [1, 2, 60, 61]}),
            patch("soe_short_recheck.camera_speech_storyboard", return_value=("xyz", [1, 2, 3, 4, 5, 6], {2, 3})),
            patch.object(editor, "_post_ollama_request", side_effect=[
                raw_verdict({5, 6}), raw_verdict({2, 3}, quote="That did not happen"),
            ]) as reviewer,
        ):
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 6, speech_words()))
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 6, speech_words()))
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 6, speech_words()))
        self.assertEqual(reviewer.call_count, 2)
        self.assertTrue(all(call.kwargs == {"retry_timeout": 40} for call in reviewer.call_args_list))

    def test_privacy_safe_reason_codes_keep_the_original_decision(self):
        observed = []
        configure_process_control(short_recheck_budget=2, short_review_observer=observed.append)
        video = Path("never.mp4")
        with (
            patch("soe_facecam.detect_facecam_region") as camera,
            patch("soe_short_recheck.camera_speech_storyboard") as motion,
            patch.object(editor, "_post_ollama_request") as reviewer,
        ):
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, []))
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, speech_words()[:3]))
            camera.assert_not_called()
            camera.return_value = None
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, speech_words()))
            motion.assert_not_called()
            camera.return_value = {"face_bounds": [1, 2, 60, 61]}
            motion.return_value = None
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, speech_words()))
            reviewer.assert_not_called()
            camera.side_effect = OSError("private fixture camera detail")
            with self.assertRaises(OSError):
                editor.short_creator_speech_recheck(video, 6, speech_words())
            camera.side_effect = None
            motion.return_value = ("private fixture JPEG", [1, 2, 3, 4, 5, 6], {2, 3})
            reviewer.side_effect = [raw_verdict({2, 3}, creator=False), OSError("private model detail")]
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, speech_words()))
            with self.assertRaises(OSError):
                editor.short_creator_speech_recheck(video, 6, speech_words())
            self.assertIsNone(editor.short_creator_speech_recheck(video, 6, speech_words()))
        self.assertEqual(observed, [
            Outcome.NO_TIMED_WORDS, Outcome.NO_MEANINGFUL_TIMED_SPAN,
            Outcome.NO_VERIFIED_CAMERA, Outcome.NO_CORROBORATING_MOUTH_MOTION,
            Outcome.CAMERA_UNAVAILABLE, Outcome.MODEL_DECLINED, Outcome.MODEL_UNAVAILABLE,
            Outcome.BUDGET_EXHAUSTED,
        ])

    def test_cached_twitch_scan_counts_only_fixed_codes_and_does_not_download(self):
        original_state = dict(dashboard.STATE)
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                (root / "Twitch_channel_first.mp4").write_bytes(b"0" * 80_000)
                (root / "Twitch_channel_second.mp4").write_bytes(b"0" * 80_000)
                output = io.StringIO()
                with contextlib.ExitStack() as stack:
                    reviewer = stack.enter_context(patch.object(editor, "_post_ollama_request"))
                    download = stack.enter_context(patch.object(dashboard, "download_twitch_public_clip"))
                    contexts = (
                        contextlib.redirect_stdout(output),
                        patch.object(editor, "OUTPUT_ROOT", root / "edits"),
                        patch.object(editor, "ffprobe_duration", return_value=10),
                        patch.object(editor, "extract_audio"),
                        patch.object(editor, "transcribe", side_effect=[
                            ([], [], "en"),
                            ([editor.SpeechSegment(1, 4, PHRASE)], speech_words(), "en"),
                        ]),
                        patch("soe_facecam.detect_facecam_region", return_value=None),
                        patch.object(dashboard, "INBOX", root),
                        patch.object(dashboard, "CANCEL_FILE", root / "cancel.flag"),
                        patch.object(dashboard, "inspect_visual_ai", return_value={"ready": True}),
                        patch.object(dashboard, "discover_youtube_videos", return_value=[]),
                        patch.object(dashboard, "discover_twitch_clips", return_value=[
                            {"id": "first"}, {"id": "second"},
                        ]),
                        patch.object(dashboard, "update_reference_feed"),
                        patch.object(dashboard, "update_youtube_reference_feed"),
                        patch.object(dashboard, "load_youtube_archive", return_value=set()),
                        patch.object(dashboard, "load_twitch_clip_archive", return_value=set()),
                        patch.object(dashboard, "load_youtube_cooldowns", return_value={}),
                        patch("soe_learning.record_scan_observations", return_value={
                            "candidates_observed": 1, "features_observed": 0, "scan_count": 1,
                        }),
                        patch("soe_learning.personalize_scan_candidates", side_effect=lambda items: items),
                        patch.object(dashboard, "save_json"),
                    )
                    for context in contexts:
                        stack.enter_context(context)
                    dashboard.scan_and_process()
                download.assert_not_called()
                reviewer.assert_not_called()
                self.assertEqual(dashboard.STATE["status"], "complete")
                self.assertEqual(dashboard.STATE["short_review_diagnostics"], {
                    "no_timed_words": 1, "no_verified_camera": 1,
                })
                self.assertEqual(dashboard.STATE["processed"], 0)
                line, = [line for line in output.getvalue().splitlines() if "Short creator review outcomes" in line]
                self.assertNotIn(PHRASE, line)
                self.assertEqual(json.loads(line.split(": ", 1)[1]), dashboard.STATE["short_review_diagnostics"])
        finally:
            with dashboard.LOCK:
                dashboard.STATE.clear()
                dashboard.STATE.update(original_state)

    def test_probes_at_most_three_independent_beats_and_one_model_per_source(self):
        words = sum((speech_words(offset) for offset in range(0, 30, 5)), [])
        spans = list(meaningful_speech_spans(words, 35))
        self.assertEqual([span[0] for span in spans], [1, 6, 11])
        self.assertTrue(all(left[1] < right[0] for left, right in zip(spans, spans[1:])))
        configure_process_control(short_recheck_budget=2)
        with (
            patch("soe_facecam.detect_facecam_region", return_value={"face_bounds": [1, 2, 60, 61]}) as camera,
            patch("soe_short_recheck.camera_speech_storyboard") as motion,
            patch.object(editor, "_post_ollama_request", return_value=raw_verdict({2, 3}, creator=False)) as reviewer,
        ):
            motion.return_value = None
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 35, words))
            self.assertEqual(motion.call_count, 3)
            self.assertEqual(camera.call_count, 1)
            reviewer.assert_not_called()
            motion.side_effect = [None, ("fake", [6, 7, 8, 9, 10, 11], {2, 3})]
            self.assertIsNone(editor.short_creator_speech_recheck(Path("never.mp4"), 35, words))
            reviewer.assert_called_once()  # strict decline never triggers another VLM call
            self.assertEqual(motion.call_count, 5)

    def test_native_motion_and_real_export_for_natural_speech_but_not_gameplay_or_static_camera(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg/ffprobe are not installed.")
        try:
            import cv2
            import numpy as np
            new_facecam_classifier()
        except (ImportError, FacecamUnavailableError) as exc:
            self.skipTest(f"Supported native Haar detector unavailable: {exc}")
        fixture = Path(__file__).parent / "fixtures" / "facecam" / "nasa-collins-face.jpg.b64"
        image = cv2.imdecode(np.frombuffer(base64.b64decode(fixture.read_bytes()), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        image = cv2.resize(image, (100, 100), interpolation=cv2.INTER_CUBIC)
        # An animated grayscale area in a synthetic video checks geometry only.
        opened = image.copy()
        cv2.ellipse(opened, (51, 63), (8, 4), 0, 0, 360, 35, -1)
        closed = image.copy()

        def create_clip(path, camera_type, *, duration=6, animate_at=0):
            first, last, _text = meaningful_speech_span(speech_words(animate_at), duration)
            first_sample = first + (last - first) * .08
            sample_step = (last - first) * .16
            frames = []
            for index in range(12 * duration):
                frame = np.full((540, 960), 42, dtype=np.uint8)
                if camera_type != "none":
                    frame[:154, :154] = 176
                    frame[24:124, 24:124] = (
                        opened if camera_type == "animated"
                        and index / 12 >= animate_at
                        and round((index / 12 - first_sample) / sample_step) % 2 else closed
                    )
                frames.append(frame.tobytes())
            result = subprocess.run([
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "rawvideo", "-pix_fmt", "gray", "-s", "960x540", "-framerate", "12", "-i", "-",
                "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", "-shortest",
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
            ], input=b"".join(frames), capture_output=True, timeout=25)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

        with tempfile.TemporaryDirectory(prefix="soe-phrase-recheck-") as temporary:
            root = Path(temporary)
            animated, quiet, gameplay = (root / name for name in ("camera.mp4", "quiet.mp4", "game.mp4"))
            create_clip(animated, "animated")
            create_clip(quiet, "static")
            create_clip(gameplay, "none")
            span = meaningful_speech_span(speech_words(), 6)
            visible = detect_facecam_region(animated, allow_side_layout=True)
            self.assertIsNotNone(visible)
            proof = camera_speech_storyboard(animated, span, visible)
            self.assertIsNotNone(proof)
            _image, _times, active = proof
            self.assertGreaterEqual(len(active), 2)
            self.assertIsNone(camera_speech_storyboard(
                quiet, span, detect_facecam_region(quiet, allow_side_layout=True),
            ))

            configure_process_control(short_recheck_budget=2)
            with patch.object(editor, "_post_ollama_request", return_value=raw_verdict(active, creator=False)) as reviewer:
                self.assertIsNone(editor.short_creator_speech_recheck(gameplay, 6, speech_words()))
                self.assertIsNone(editor.short_creator_speech_recheck(quiet, 6, speech_words()))
                self.assertIsNone(editor.short_creator_speech_recheck(animated, 6, []))
                reviewer.assert_not_called()
                self.assertIsNone(editor.short_creator_speech_recheck(animated, 6, speech_words()))
                reviewer.assert_called_once()

            asr = [editor.SpeechSegment(1, 5, PHRASE)], speech_words(), "en"
            exports = root / "exports"
            with (
                patch.object(editor, "OUTPUT_ROOT", exports),
                patch.object(editor, "transcribe", return_value=asr),
                patch.object(editor, "_post_ollama_request", return_value=raw_verdict(active)) as reviewer,
                patch.object(editor, "ask_ollama_to_rank", side_effect=AssertionError("unexpected second review")),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "source_has_burned_in_captions", return_value=False),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                patch.object(editor, "record_committed_exports"),
            ):
                self.assertTrue(editor.process_twitch_clip(animated, "fixture", "speech"))
                reviewer.assert_called_once()
            manifest = exports / "Twitch_fixture_speech_natural_speech_review" / "selected_clips.json"
            self.assertFalse((exports / "Twitch_fixture_speech" / "SOE_clip_01.mp4").exists())
            item, = json.loads(manifest.read_text())
            self.assertTrue(item["short_speech_recheck"])
            self.assertTrue(item["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertTrue(Path(item["file"]).is_file())
            self.assertTrue(Path(item["captions_file"]).is_file())
            with (
                patch.object(dashboard, "CLIPS_ROOT", exports),
                patch.object(dashboard, "UPLOAD_QUEUE_DIR", root / "jobs"),
                patch.object(dashboard, "configured_shorts_music_mode", return_value="original"),
            ):
                self.assertEqual(dashboard.enqueue_processed_outputs("Twitch", "speech", "", "fixture"), 0)
            self.assertFalse(list((root / "jobs").glob("*.json")))

            # Same real OpenCV/FFmpeg, but the first ASR beat has a static
            # camera and only the second timed beat has local mouth motion.
            delayed = root / "delayed.mp4"
            create_clip(delayed, "animated", duration=12, animate_at=5)
            delayed_words = speech_words() + speech_words(5)
            earlier, later = meaningful_speech_spans(delayed_words, 12)
            region = detect_facecam_region(delayed, allow_side_layout=True)
            self.assertIsNotNone(region)
            self.assertIsNone(camera_speech_storyboard(delayed, earlier, region))
            late_storyboard = camera_speech_storyboard(delayed, later, region)
            self.assertIsNotNone(late_storyboard)
            configure_process_control(short_recheck_budget=2)
            delayed_asr = [editor.SpeechSegment(1, 10, PHRASE + " " + PHRASE)], delayed_words, "en"
            with (
                patch.object(editor, "OUTPUT_ROOT", exports),
                patch.object(editor, "transcribe", return_value=delayed_asr),
                patch.object(editor, "_post_ollama_request", return_value=raw_verdict(late_storyboard[2])) as reviewer,
                patch.object(editor, "ask_ollama_to_rank", side_effect=AssertionError("unexpected second review")),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "source_has_burned_in_captions", return_value=False),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                patch.object(editor, "record_committed_exports"),
            ):
                self.assertTrue(editor.process_twitch_clip(delayed, "fixture", "late"))
                reviewer.assert_called_once()
            request = json.loads(reviewer.call_args.args[0])
            self.assertIn("Speech 6.00", request["prompt"])
            new_manifest = exports / "Twitch_fixture_late_natural_speech_review" / "selected_clips.json"
            late_item, = json.loads(new_manifest.read_text())
            self.assertTrue(late_item["short_speech_recheck"])
            self.assertTrue(late_item["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertTrue(Path(late_item["captions_file"]).is_file())
