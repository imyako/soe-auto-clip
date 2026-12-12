from __future__ import annotations

import base64
import contextlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as editor
from soe_core import configure_process_control
from soe_facecam import FacecamUnavailableError, detect_facecam_region, new_facecam_classifier


def reaction_words(at):
    return [
        {"start": at, "end": at + .2, "word": "No"},
        {"start": at + .3, "end": at + .6, "word": "way!"},
        {"start": at + 1, "end": at + 1.2, "word": "Oh"},
        {"start": at + 1.3, "end": at + 1.5, "word": "my"},
        {"start": at + 1.6, "end": at + 1.9, "word": "god!"},
    ]


def parent_candidate():
    return editor.Candidate(
        index=1, start=0, end=32, heuristic_score=80, ai_score=90, final_score=85,
        reason="long parent previously approved", transcript="No way! Oh my god, we did it!",
        style_tags=["streamer_reaction"], audio_score=7, visual_category="creator_reaction",
        visual_confidence=.95, visual_reason="parent positive",
    )


def exact_transcript():
    return (
        [editor.SpeechSegment(5, 9, "No way! Oh my god, we did it!")],
        reaction_words(5), "en",
    )


def visual_envelope(category, *, keep=False, confidence=.93, reason="Separate camera moved from left to right at a cut"):
    return {"response": json.dumps({"rankings": [{
        "id": 1, "keep": keep, "visual_category": category, "visual_confidence": confidence,
        "visual_reason": reason, "score": 90, "reason": reason,
        "breakdown": {key: max(0, limit - 1) for key, limit in editor.VISUAL_RUBRIC_LIMITS.items()},
    }]})}


class ShotReactionReviewTests(unittest.TestCase):
    def tearDown(self):
        configure_process_control()

    def test_proposals_require_localized_reaction_and_real_cut(self):
        parent = parent_candidate()
        self.assertEqual(editor.propose_shot_reaction_windows(parent, reaction_words(15.7), [16]), [])
        self.assertEqual(editor.propose_shot_reaction_windows(parent, reaction_words(6), []), [])
        self.assertEqual(editor.propose_shot_reaction_windows(parent, reaction_words(6), [16]), [(0.25, 15.75)])

    def test_model_transport_failure_leaves_source_retryable(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch("soe_facecam.detect_facecam_region", return_value={"x": 10}),
            patch.object(editor, "_run_tool_command"),
            patch.object(editor, "transcribe", return_value=exact_transcript()),
            patch.object(editor, "ask_ollama_to_rank") as judge,
        ):
            judge.side_effect = lambda candidates, **kwargs: setattr(candidates[0], "visual_category", "unverified")
            with self.assertRaisesRegex(RuntimeError, "retry rather than deferring"):
                editor.try_shot_reaction_review(
                    Path("video.mp4"), parent_candidate(), reaction_words(6), [16], {}, Path(temporary),
                )
        self.assertEqual(judge.call_args.kwargs["bounded_timeout"], 45)

    def test_cancel_and_nonlocal_visual_provider_do_no_fallback_work(self):
        with patch.object(editor, "probe_local_shot_cuts") as probe:
            with patch.object(editor, "OLLAMA_URL", "http://example.invalid:11434/api/generate"):
                self.assertIsNone(editor.try_shot_reaction_review(
                    Path("video.mp4"), parent_candidate(), reaction_words(6), [], {}, Path("."),
                ))
            configure_process_control(cancel_checker=lambda: True)
            with patch.object(editor, "OLLAMA_URL", "http://127.0.0.1:11434/api/generate"):
                with self.assertRaises(InterruptedError):
                    editor.try_shot_reaction_review(
                        Path("video.mp4"), parent_candidate(), reaction_words(6), [16], {}, Path("."),
                    )
            probe.assert_not_called()

    def test_montage_hint_is_not_a_visual_accept_and_requires_explicit_valid_rejection(self):
        for verdict, enabled, category in (
            (visual_envelope(editor.VISUAL_MONTAGE_HINT), True, editor.VISUAL_MONTAGE_HINT),
            (visual_envelope(editor.VISUAL_MONTAGE_HINT), False, "rejected"),
            (visual_envelope(editor.VISUAL_MONTAGE_HINT, keep=True), True, "rejected"),
            (visual_envelope(editor.VISUAL_MONTAGE_HINT, confidence=.4), True, "rejected"),
            (visual_envelope(editor.VISUAL_MONTAGE_HINT, confidence=99), True, "rejected"),
            (visual_envelope(editor.VISUAL_MONTAGE_HINT, reason=""), True, "rejected"),
            (visual_envelope("cutscene"), True, "rejected"),
        ):
            with self.subTest(enabled=enabled, category=category, verdict=verdict):
                candidate = parent_candidate()
                with (
                    patch.object(editor, "build_candidate_visual_contact_sheet", return_value=("fixture", [1])),
                    patch.object(editor, "_post_ollama_request", return_value=verdict),
                ):
                    editor.ask_ollama_to_rank([candidate], video=Path("synthetic.mp4"), allow_montage_hint=enabled)
                self.assertEqual(candidate.visual_category, category)
                self.assertFalse(editor.visual_candidate_is_acceptable(candidate))

    def test_native_montage_recovers_exact_shot_and_does_not_skip_new_gates(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("FFmpeg is not installed.")
        try:
            import cv2
            import numpy as np
            new_facecam_classifier()
        except (ImportError, FacecamUnavailableError) as exc:
            self.skipTest(f"Supported native Haar detector unavailable: {exc}")

        fixture = Path(__file__).parent / "fixtures" / "facecam" / "nasa-collins-face.jpg.b64"
        image = cv2.imdecode(np.frombuffer(base64.b64decode(fixture.read_bytes()), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        image = cv2.resize(image, (100, 100), interpolation=cv2.INTER_CUBIC)

        def make_montage(path, creator):
            first = np.full((540, 960), 40, dtype=np.uint8)
            first[166:369, :154] = 176
            if creator:
                first[224:324, 24:124] = image
            second = np.full_like(first, 210)
            second[:, 550:] = 40
            if creator:
                second[224:324, 744:844] = image
            result = subprocess.run([
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "rawvideo", "-pix_fmt", "gray", "-s", "960x540", "-framerate", "2", "-i", "-",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=32", "-shortest",
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
            ], input=first.tobytes() * 32 + second.tobytes() * 32, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

        def accept(candidates, **_kwargs):
            for candidate in candidates:
                candidate.visual_category = "creator_reaction"
                candidate.visual_confidence = .95
                candidate.visual_reason = "scripted reviewer approved exact shot, real facecam independently verified"
                candidate.final_score = 85

        def game_dialogue(candidates, **_kwargs):
            candidates[0].visual_category = "rejected"
            candidates[0].visual_reason = "In-game speaker while nearby camera is silent"

        with tempfile.TemporaryDirectory(prefix="soe-shot-replay-") as tmp:
            root = Path(tmp)
            source = root / "source.mp4"
            gameplay = root / "gameplay.mp4"
            make_montage(source, True)
            make_montage(gameplay, False)
            cuts = editor.probe_local_shot_cuts(source, 0, 32)
            self.assertTrue(any(abs(cut - 16) < .5 for cut in cuts), cuts)
            self.assertIsNone(detect_facecam_region(source, allow_side_layout=True))

            with (
                patch.object(editor, "transcribe", return_value=exact_transcript()) as transcribe,
                patch.object(editor, "ask_ollama_to_rank", side_effect=accept) as judge,
            ):
                recovered = editor.try_shot_reaction_review(
                    source, parent_candidate(), reaction_words(6), [], {}, root,
                )
                self.assertIsNotNone(recovered)
                result, crop, fresh_words = recovered
                self.assertGreaterEqual(result.start, .25)
                self.assertLess(result.end, 16)
                self.assertGreaterEqual(result.end - result.start, 12)
                self.assertEqual(result.visual_category, "creator_reaction")
                self.assertLessEqual(crop["x"] + crop["width"], 154)
                self.assertAlmostEqual(fresh_words[0]["start"], result.start + 5)
                self.assertIs(judge.call_args.args[0][0], result)
                self.assertEqual(judge.call_args.kwargs["bounded_timeout"], 45)
                transcribe.assert_called_once()
                self.assertFalse(list(root.glob("shot_review_*.wav")))

                judge.reset_mock()
                transcribe.reset_mock()
                self.assertIsNone(editor.try_shot_reaction_review(
                    gameplay, parent_candidate(), reaction_words(6), cuts, {}, root,
                ))
                transcribe.assert_not_called()
                judge.assert_not_called()

                transcribe.return_value = ([], [], "en")
                self.assertIsNone(editor.try_shot_reaction_review(
                    source, parent_candidate(), reaction_words(6), cuts, {}, root,
                ))
                judge.assert_not_called()

                transcribe.return_value = exact_transcript()
                judge.side_effect = game_dialogue
                self.assertIsNone(editor.try_shot_reaction_review(
                    source, parent_candidate(), reaction_words(6), cuts, {}, root,
                ))
                judge.assert_called_once()

            # Run the actual long editor entry point and real render; only the
            # two model verdicts and unrelated OCR/music helpers are scripted.
            manifest = root / "exports" / "source" / "selected_clips.json"
            original_asr = (
                [editor.SpeechSegment(6, 9, "No way! Oh my god, we did it!")],
                reaction_words(6), "en",
            )
            with (
                patch.object(editor, "OUTPUT_ROOT", root / "exports"),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "make_candidates", return_value=[parent_candidate()]),
                patch.object(editor, "transcribe", side_effect=[original_asr, exact_transcript()]),
                patch.object(editor, "ask_ollama_to_rank", side_effect=accept) as judge,
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "source_has_burned_in_captions", return_value=False),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                patch.object(editor, "record_committed_exports"),
            ):
                self.assertTrue(editor.process_video(source))
            item, = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(judge.call_count, 2)
            self.assertEqual(item["start"], result.start)
            self.assertEqual(item["end"], result.end)
            self.assertTrue(item["facecam"]["detected"])
            self.assertTrue(item["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertTrue(Path(item["captions_file"]).is_file())
            self.assertGreater(Path(item["file"]).stat().st_size, 1000)

            # The production visual parser emits a typed non-accept montage
            # verdict before real FFmpeg finds a cut and the exact shorter
            # window independently passes ASR, native Haar, and visual review.
            new_root = root / "initially_rejected"
            with (
                patch.object(editor, "OUTPUT_ROOT", new_root),
                patch.object(editor, "scene_boundaries", return_value=[11.0]),
                patch.object(editor, "make_candidates", return_value=[parent_candidate()]),
                patch.object(editor, "transcribe", side_effect=[original_asr, exact_transcript()]) as transcribe,
                patch.object(editor, "_post_ollama_request", side_effect=[
                    visual_envelope(editor.VISUAL_MONTAGE_HINT),
                    visual_envelope("creator_reaction", keep=True, reason="Visible creator reacts in the stable left camera"),
                ]) as judge,
                patch.object(editor, "source_has_burned_in_captions", return_value=False),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "record_committed_exports"),
            ):
                self.assertTrue(editor.process_video(source))
            self.assertEqual(transcribe.call_count, 2)
            self.assertEqual(judge.call_count, 2)
            first, second = [json.loads(call.args[0])["prompt"] for call in judge.call_args_list]
            self.assertIn(editor.VISUAL_MONTAGE_HINT, first)
            self.assertNotIn(editor.VISUAL_MONTAGE_HINT, second)
            self.assertIn('"start_seconds": 0.25, "end_seconds": 15.75', second)
            self.assertEqual(judge.call_args.kwargs, {"retry_timeout": 45})
            item, = json.loads((new_root / "source" / "selected_clips.json").read_text())
            self.assertEqual((item["start"], item["end"]), (0.25, 15.75))
            self.assertTrue(item["facecam"]["detected"])
            self.assertTrue(item["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertTrue(Path(item["captions_file"]).is_file())

    def test_initial_gameplay_invalid_and_no_hard_cut_never_reach_shorter_review(self):
        import urllib.error

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "synthetic.mp4"
            source.touch()
            for name, response, err, needs_probe in (
                ("gameplay", visual_envelope("gameplay_only"), "No verified creator reactions", False),
                ("invalid", {"response": "{"}, "visual review was unavailable", False),
                ("unavailable", urllib.error.URLError("fixture unavailable"), "visual review was unavailable", False),
                ("no_hard_cut", visual_envelope(editor.VISUAL_MONTAGE_HINT), "no shorter shot", True),
            ):
                with self.subTest(name=name), contextlib.ExitStack() as stack:
                    judge = stack.enter_context(patch.object(editor, "_post_ollama_request",
                        **({"side_effect": response} if isinstance(response, Exception) else {"return_value": response})))
                    probe = stack.enter_context(patch.object(editor, "probe_local_shot_cuts", return_value=[]))
                    transcribe = stack.enter_context(patch.object(editor, "transcribe", return_value=exact_transcript()))
                    export = stack.enter_context(patch.object(editor, "export_clip"))
                    for fixture in (
                        patch.object(editor, "OUTPUT_ROOT", root / name),
                        patch.object(editor, "ffprobe_duration", return_value=60.0),
                        patch.object(editor, "extract_audio"),
                        patch.object(editor, "read_audio_energy_profile", return_value={}),
                        patch.object(editor, "scene_boundaries", return_value=[16]),
                        patch.object(editor, "make_candidates", return_value=[parent_candidate()]),
                        patch.object(editor, "build_candidate_visual_contact_sheet", return_value=("fixture", [1])),
                    ):
                        stack.enter_context(fixture)
                    self.assertFalse(editor.process_video(source))
                    self.assertEqual(probe.call_count, int(needs_probe))
                    self.assertEqual(judge.call_count, 2 if name == "invalid" else 1)
                    transcribe.assert_called_once()
                    export.assert_not_called()
                    problem = root / name / "synthetic" / "processing_error.txt"
                    self.assertIn(err, problem.read_text())
