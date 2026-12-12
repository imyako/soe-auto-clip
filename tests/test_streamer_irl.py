from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import soe_clip_factory as editor
import soe_streamer_irl as irl


class StreamerIRLTests(unittest.TestCase):
    def test_dominant_centered_face_excludes_corner_overlay_and_crowd(self):
        self.assertIsNotNone(irl.dominant_face([(75, 65, 80, 100)], 240, 420))
        self.assertIsNone(irl.dominant_face([(6, 7, 34, 32)], 480, 270))
        self.assertIsNone(irl.dominant_face([(55, 65, 65, 70), (125, 66, 65, 70)], 240, 420))

    def test_whisper_cache_can_require_local_model_files(self):
        factory = unittest.mock.Mock()
        editor._whisper_for_worker(factory, "cpu", "int8", local_files_only=True)
        self.assertIs(factory.call_args.kwargs["local_files_only"], True)
        editor._whisper_for_worker(factory, "cpu", "int8")
        self.assertNotIn("local_files_only", factory.call_args.kwargs)

    def test_gameplay_filter_and_profile_defaults_are_unchanged(self):
        game = editor.build_vertical_video_filter("captions.ass", False)
        source_only = editor.build_vertical_video_filter("captions.ass", False, input_profile=irl.PROFILE)
        self.assertIn("crop=1080:1920", game)
        self.assertNotIn("pad=", game)
        self.assertIn("pad=1080:1920", source_only)
        self.assertNotIn("crop=", source_only)
        self.assertNotIn("overlay=", source_only)

    def test_irl_does_not_send_video_to_external_or_cloud_model(self):
        with patch.object(editor, "OLLAMA_URL", "http://untrusted.invalid/api/generate"):
            self.assertFalse(irl.local_vision_configured())
        with patch.object(editor, "OLLAMA_MODEL", "qwen3:cloud"):
            self.assertFalse(irl.local_vision_configured())

    @staticmethod
    def fake_speech(_audio, *, local_files_only):
        assert local_files_only
        tokens = "Wow look at what just happened right there".split()
        return [editor.SpeechSegment(0.3, 2.4, " ".join(tokens))], [
            {"word": word, "start": 0.3 + index * 0.25, "end": 0.5 + index * 0.25}
            for index, word in enumerate(tokens)
        ], "en"

    @staticmethod
    def ranked(prompt_sink, *, accepted):
        def send(data, *, retry_timeout):
            assert retry_timeout == 65
            payload = json.loads(data)
            prompt_sink.append(payload["prompt"])
            assert len(payload["images"]) == 1 and payload["images"][0]
            ranking = {
                "id": 1, "keep": accepted, "score": 90 if accepted else 0,
                "visual_category": "creator_reaction" if accepted else "unrelated_or_unclear",
                "visual_confidence": 0.93, "visual_reason": "Visible reaction" if accepted else "Unclear source camera",
                "breakdown": {key: value - 1 for key, value in editor.VISUAL_RUBRIC_LIMITS.items()},
                "reason": "Test verdict",
            }
            return {"response": json.dumps({"rankings":[ranking]})}
        return send

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not installed")
    def test_real_portrait_render_rejects_small_or_unclear_subject_then_accepts_verified_window(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("OpenCV not installed")
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "synthetic-portrait.mp4"
            exports = base / "exports"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=240x420:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=510:sample_rate=22050",
                "-t", "7.5", "-c:v", "libx264", "-c:a", "aac", str(source),
            ], check=True)
            seen = []
            # Test controlled detector outputs (not identity or actual AI quality).
            classifier = unittest.mock.Mock()
            classifier.detectMultiScale.return_value = [(2, 2, 34, 36)]
            with (patch.object(irl, "new_facecam_classifier", return_value=classifier),
                  patch.object(editor, "_transcribe_local", side_effect=self.fake_speech),
                  patch.object(editor, "source_has_burned_in_captions", return_value=None),
                  patch.object(editor, "OUTPUT_ROOT", exports),
                  patch.object(editor, "OLLAMA_URL", "http://127.0.0.1:11434/api/generate"),
                  patch.object(editor, "OLLAMA_MODEL", "qwen3.5:9b"),
                  patch.object(editor, "_post_ollama_request", side_effect=self.ranked(seen, accepted=False)) as model):
                with self.assertRaisesRegex(irl.IRLReviewDeclined, "dominant human"):
                    irl.export_selected_window(source, 1.0, 6.0, exports)
                model.assert_not_called()
                classifier.detectMultiScale.return_value = [(75, 65, 80, 100)]
                with self.assertRaisesRegex(irl.IRLReviewDeclined, "Fresh visual review"):
                    irl.export_selected_window(source, 1.0, 6.0, exports)
                model.assert_called_once()
                self.assertFalse(exports.exists())
                self.assertIn("uncropped storyboard", seen[0])
                self.assertIn("never name the person", seen[0])
                self.assertIn('"start_seconds": 1.0, "end_seconds": 6.0', seen[0])
                model.side_effect = self.ranked(seen, accepted=True)
                final = irl.export_selected_window(source, 1.0, 6.0, exports)
            report = json.loads(final.with_suffix(".render.json").read_text())
            recipe = report["edit_recipe"]
            self.assertEqual(recipe["layout"], "irl_full_source_contain")
            self.assertEqual(recipe["facecam"]["layout"], "source_camera_only")
            self.assertEqual(recipe["audio"]["mode"], "source_only")
            self.assertEqual(recipe["source_start_seconds"], 1.0)
            self.assertEqual(recipe["source_end_seconds"], 6.0)
            self.assertTrue(recipe["reaction_context"]["fresh_exact_window_review"])
            self.assertEqual((report["technical_qa"]["output"]["width"],
                              report["technical_qa"]["output"]["height"]), (1080, 1920))
            self.assertIn("00:00:00,300", final.with_name("clip_01.srt").read_text())
            capture = cv2.VideoCapture(str(final))
            ok, frame = capture.read()
            capture.release()
            self.assertTrue(ok)
            self.assertLess(float(frame[:8].mean()), 8)  # full framing padded at top
            self.assertGreater(float(frame[64:100].mean()), 15)  # not cropped to fill


if __name__ == "__main__":
    unittest.main()
