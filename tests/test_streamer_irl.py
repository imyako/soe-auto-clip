from __future__ import annotations

import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import soe_clip_factory as editor
import soe_streamer_irl as irl


def verdict(category="irl_moment", *, continuous=True, frames=(1, 3, 6), keep=True):
    return {
        "response": json.dumps({"rankings": [{
            "id": 1, "keep": keep, "score": 90, "visual_category": category,
            "visual_confidence": 0.93,
            "visual_reason": "Ball starts on the ramp, rolls, and reaches the container.",
            "breakdown": {key: value - 1 for key, value in editor.VISUAL_RUBRIC_LIMITS.items()},
            "reason": "Test verdict",
            "irl_evidence": {
                "continuous": continuous,
                "setup": {"frame": frames[0], "description": "Ball rests at the top of the ramp."},
                "action": {"frame": frames[1], "description": "Ball rolls toward the open container."},
                "payoff": {"frame": frames[2], "description": "Ball reaches the container and stops."},
            },
        }]})
    }


class StreamerIRLTests(unittest.TestCase):
    def test_visual_beats_must_be_distinct_ordered_and_continuous(self):
        self.assertEqual(len(editor.decode_visual_rankings(verdict(), {1}, irl=True)), 1)
        for failed in (verdict(continuous=False), verdict(frames=(3, 2, 6)), verdict(frames=(1, 3, 7)),
                       verdict(frames=(1, 3, 3))):
            with self.assertRaisesRegex(editor.VisualVerdictError, "ordered, distinct"):
                editor.decode_visual_rankings(failed, {1}, irl=True)
        same = verdict()
        duplicate = json.loads(same["response"])
        evidence = duplicate["rankings"][0]["irl_evidence"]
        evidence["action"]["description"] = evidence["setup"]["description"]
        with self.assertRaises(editor.VisualVerdictError):
            editor.decode_visual_rankings({"response": json.dumps(duplicate)}, {1}, irl=True)
        self.assertEqual(editor.VISUAL_ACCEPT_CATEGORIES, {"creator_reaction"})

    def test_whisper_cache_can_require_local_model_files(self):
        factory = unittest.mock.Mock()
        editor._whisper_for_worker(factory, "cpu", "int8", local_files_only=True)
        self.assertIs(factory.call_args.kwargs["local_files_only"], True)
        editor._whisper_for_worker(factory, "cpu", "int8")
        self.assertNotIn("local_files_only", factory.call_args.kwargs)
        with patch.object(editor, "_transcribe_local", side_effect=AssertionError("unexpected model call")):
            self.assertEqual(irl.optional_speech_context(Path("silent.mp4"), 1, 6, has_audio=False), ("", []))
        with (patch.object(editor, "run_checked"), patch.object(editor, "_transcribe_local", side_effect=OSError)):
            self.assertEqual(irl.optional_speech_context(Path("ambient.mp4"), 1, 6, has_audio=True), ("", []))

    def test_automatic_proposals_choose_bounded_distinct_chronological_activity(self):
        motion = [(float(t), .22 if 25 < t < 62 or 108 < t < 143 else 0.) for t in range(2, 176, 3)]
        proposed = irl.nominate_journeys(180., motion, {"rms": [1] * 180})
        self.assertEqual(len(proposed), 2)
        self.assertTrue(all(20 <= end - start <= 45 for start, end, _ in proposed))
        earlier, later = sorted(proposed)
        self.assertLess(earlier[1], later[0])
        self.assertLess(earlier[0], 46)
        self.assertLess(later[0], 127)
        self.assertEqual(irl.nominate_journeys(180., [(60., .8)], {"rms": [100] * 180}), [])
        self.assertEqual(irl.nominate_journeys(7., motion, {}), [])

    def test_automatic_budget_and_unavailable_do_not_export(self):
        with tempfile.TemporaryDirectory() as temp:
            temporary = Path(temp)
            video = temporary / "source.mp4"
            video.touch()
            probes = [(10., .25), (20., .28), (30., .24), (80., .26), (90., .24), (100., .24)]
            for invalid_kind in ("gameplay_only", "unverified"):
                def reject(candidates, **kwargs):
                    self.assertEqual(len(candidates), 1)
                    self.assertEqual(kwargs, {"video": video, "bounded_timeout": 65., "input_profile": irl.PROFILE})
                    candidates[0].visual_category = invalid_kind
                    candidates[0].visual_confidence = .95
                    candidates[0].visual_reason = "scripted non-accept"
                with (
                    patch.object(editor, "ffprobe_duration", return_value=120.),
                    patch.object(editor, "read_render_source_info", return_value=None),
                    patch.object(irl, "measure_motion", return_value=probes),
                    patch.object(irl, "local_vision_configured", return_value=True),
                    patch.object(editor, "ask_ollama_to_rank", side_effect=reject) as reviewer,
                    patch.object(irl, "optional_speech_context") as captions,
                    patch.object(editor, "export_clip") as export,
                ):
                    error = irl.IRLReviewDeclined if invalid_kind == "gameplay_only" else RuntimeError
                    with self.assertRaises(error):
                        irl.export_automatic_journey(video, temporary / "results")
                    self.assertEqual(reviewer.call_count, 2)
                    captions.assert_not_called()
                    export.assert_not_called()
                self.assertFalse((temporary / "results" / "selected_clips.json").exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not installed")
    def test_automatic_journey_native_render_uses_nomination_and_six_frame_gate(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("OpenCV not installed")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root / "moving-ball.mp4"
            with subprocess.Popen([
                "ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                "-s", "160x90", "-r", "12", "-i", "pipe:0", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(video),
            ], stdin=subprocess.PIPE) as process:
                for index in range(240):
                    t = index / 12
                    frame = np.full((90, 160, 3), 42, dtype=np.uint8)
                    cv2.line(frame, (18, 13), (132, 67), (125, 145, 175), 5)
                    x = int(min(129, 14 + t * 6.5))
                    cv2.rectangle(frame, (115, 57), (155, 84), (65, 155, 220), 3)
                    cv2.circle(frame, (x, int(11 + .45 * x)), 10, (100, 225, 255), -1)
                    process.stdin.write(frame.tobytes())
                process.stdin.close()
                self.assertEqual(process.wait(), 0)
            output = root / "exports"
            with (
                patch.object(editor, "OUTPUT_ROOT", root),
                patch.object(editor, "OLLAMA_URL", "http://127.0.0.1:11434/api/generate"),
                patch.object(editor, "OLLAMA_MODEL", "qwen3.5:9b"),
                patch.object(editor, "_post_ollama_request", return_value=verdict()) as model,
            ):
                result = irl.export_automatic_journey(video, output)
            model.assert_called_once()
            request = json.loads(model.call_args.args[0])
            self.assertIn("six numbered, chronological, uncropped", request["prompt"])
            self.assertEqual(request["format"], editor.IRL_VERDICT_SCHEMA)
            self.assertEqual(model.call_args.kwargs["retry_timeout"], 65.)
            record, = json.loads((output / "selected_clips.json").read_text())
            self.assertEqual(Path(record["file"]), result)
            self.assertTrue(12 <= record["end"] - record["start"] <= 45)
            self.assertTrue(record["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertEqual(record["edit_recipe"]["layout"], "irl_full_source_contain")
            self.assertTrue(record["edit_recipe"]["reaction_context"]["automatic_nomination"])

    def test_gameplay_filter_and_profile_defaults_are_unchanged(self):
        game = editor.build_vertical_video_filter("captions.ass", False)
        source_only = editor.build_vertical_video_filter("captions.ass", False, input_profile=irl.PROFILE)
        self.assertIn("crop=1080:1920", game)
        self.assertNotIn("pad=", game)
        self.assertIn("pad=1080:1920", source_only)
        self.assertNotIn("crop=", source_only)
        self.assertNotIn("overlay=", source_only)
        sample = editor.Candidate(1, 0, 6, 0, None, 0, "", "fixture", ["streamer_reaction"], 0)
        sample.visual_category = editor.IRL_ACCEPT_CATEGORY
        sample.visual_confidence = 0.99
        sample.visual_reason = "Some IRL event"
        self.assertFalse(editor.visual_candidate_is_acceptable(sample))

    def test_irl_does_not_send_video_to_external_or_cloud_model(self):
        with patch.object(editor, "OLLAMA_URL", "http://untrusted.invalid/api/generate"):
            self.assertFalse(irl.local_vision_configured())
        with patch.object(editor, "OLLAMA_MODEL", "qwen3:cloud"):
            self.assertFalse(irl.local_vision_configured())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not installed")
    def test_off_camera_action_renders_but_static_gameplay_and_bad_evidence_do_not(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("OpenCV not installed")
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            exports = base / "exports"

            def scene(name, *, motion):
                source = base / (name + ".mp4")
                with subprocess.Popen([
                    "ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                    "-s", "240x420", "-r", "24", "-i", "pipe:0", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(source),
                ], stdin=subprocess.PIPE) as proc:
                    for index in range(24 * 7):
                        frame = np.full((420, 240, 3), 35, dtype=np.uint8)
                        cv2.line(frame, (38, 100), (190, 255), (125, 145, 175), 9)
                        cv2.rectangle(frame, (165, 245), (221, 300), (70, 140, 215), 4)
                        how_far = min(1, max(0, ((index / 24) - 2.0) / 3.0)) if motion else 0
                        cv2.circle(frame, (int(40 + how_far * 149), int(89 + how_far * 167)),
                                   12, (100, 225, 255), -1)
                        proc.stdin.write(frame.tobytes())
                    proc.stdin.close()
                    self.assertEqual(proc.wait(), 0)
                return source

            action = scene("off-camera-ball-ramp", motion=True)
            static = scene("static-ball", motion=False)
            received = []
            reply = verdict("gameplay_only", keep=False)

            def send(data, *, retry_timeout):
                self.assertEqual(retry_timeout, 65)
                payload = json.loads(data)
                received.append(payload)
                return reply

            with (patch.object(editor, "_transcribe_local", side_effect=AssertionError("Silent source called ASR")),
                  patch.object(editor, "OUTPUT_ROOT", exports),
                  patch.object(editor, "OLLAMA_URL", "http://127.0.0.1:11434/api/generate"),
                  patch.object(editor, "OLLAMA_MODEL", "qwen3.5:9b"),
                  patch.object(editor, "_post_ollama_request", side_effect=send) as model):
                with self.assertRaisesRegex(irl.IRLReviewDeclined, "Fresh visual review"):
                    irl.export_selected_window(static, 1.0, 6.0, exports)
                model.assert_not_called()
                with self.assertRaisesRegex(irl.IRLReviewDeclined, "Fresh visual review"):
                    irl.export_selected_window(action, 1.0, 6.0, exports)
                self.assertFalse(exports.exists())
                reply = verdict(frames=(2, 3, 2))  # false accept without chronological evidence
                with self.assertRaises(irl.IRLReviewDeclined):
                    irl.export_selected_window(action, 1.0, 6.0, exports)
                self.assertFalse(exports.exists())
                reply = verdict()
                final = irl.export_selected_window(action, 1.0, 6.0, exports)
            prompt = received[-1]["prompt"]
            self.assertIn("camera may face away", prompt)
            self.assertIn("Do not name or identify", prompt)
            self.assertIn('"start_seconds": 1.0, "end_seconds": 6.0', prompt)
            self.assertIn('"transcript": ""', prompt)
            self.assertEqual(received[-1]["format"], editor.IRL_VERDICT_SCHEMA)
            jpg = np.frombuffer(base64.b64decode(received[-1]["images"][0]), dtype=np.uint8)
            self.assertGreater(cv2.imdecode(jpg, cv2.IMREAD_COLOR).shape[1], 960)  # six samples
            report = json.loads(final.with_suffix(".render.json").read_text())
            recipe = report["edit_recipe"]
            self.assertEqual(recipe["layout"], "irl_full_source_contain")
            self.assertEqual(recipe["facecam"]["layout"], "source_camera_only")
            self.assertEqual(recipe["audio"]["mode"], "source_only")
            self.assertEqual(recipe["source_start_seconds"], 1.0)
            self.assertEqual(recipe["source_end_seconds"], 6.0)
            self.assertTrue(recipe["reaction_context"]["visible_setup_action_payoff"])
            self.assertFalse(recipe["reaction_context"]["speech_captions_available"])
            self.assertFalse(report["technical_qa"]["output"]["audio_stream_present"])
            self.assertEqual((report["technical_qa"]["output"]["width"],
                              report["technical_qa"]["output"]["height"]), (1080, 1920))
            capture = cv2.VideoCapture(str(final))
            ok, frame = capture.read()
            capture.release()
            self.assertTrue(ok)
            self.assertLess(float(frame[:8].mean()), 8)
            self.assertGreater(float(frame[64:100].mean()), 15)


if __name__ == "__main__":
    unittest.main()
