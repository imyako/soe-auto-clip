from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as editor
from soe_facecam import detect_facecam_region

FIXTURE = Path(__file__).parent / "fixtures" / "facecam" / "nasa-collins-face.jpg.b64"
FIXTURE_SHA256 = "1b6558f3dcd6542e1667c0ec26ea9238f01cc5a1c27835b8ac9014666eb1a43d"


class FacecamMediaFixtureTests(unittest.TestCase):
    """Exercise the real local editor/media stack without models or network."""

    def test_only_verified_corner_facecam_produces_a_valid_captioned_video(self):
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("FFmpeg/FFprobe are not installed.")
        try:
            import cv2
            cascade = cv2.CascadeClassifier(
                str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
            )
            if cascade.empty():
                self.skipTest("OpenCV's native Haar detector data is unavailable.")
        except (ImportError, AttributeError, OSError) as exc:
            self.skipTest(f"Supported native OpenCV Haar detector is unavailable: {exc}")

        with tempfile.TemporaryDirectory(prefix="soe-facecam-ci-") as temporary:
            root = Path(temporary)
            image = root / "portrait.jpg"
            jpeg = base64.b64decode(b"".join(FIXTURE.read_bytes().split()), validate=True)
            self.assertEqual(hashlib.sha256(jpeg).hexdigest(), FIXTURE_SHA256)
            image.write_bytes(jpeg)
            positive = root / "corner.mp4"
            negative = root / "center.mp4"
            self.make_video(ffmpeg, image, positive, 24, 24)
            self.make_video(ffmpeg, image, negative, 430, 220)

            region = detect_facecam_region(positive)
            self.assertIsNotNone(region, "Haar did not verify the real corner crop.")
            self.assertGreaterEqual(region["face_hits"], 8)
            left, top, right, bottom = region["gameplay_exclusion_bounds"]
            self.assertEqual((left, top), (0, 0))
            self.assertGreaterEqual(right, region["x"] + region["width"])
            self.assertGreaterEqual(bottom, region["y"] + region["height"])
            self.assertIsNone(detect_facecam_region(negative), "A centered face is not a verified facecam.")

            transcript = (
                [editor.SpeechSegment(1.0, 3.1, "No way! Oh my god, we did it!")],
                [
                    {"start": 1.0, "end": 1.2, "word": "No"},
                    {"start": 1.3, "end": 1.6, "word": "way!"},
                    {"start": 2.0, "end": 2.2, "word": "Oh"},
                    {"start": 2.3, "end": 2.5, "word": "my"},
                    {"start": 2.6, "end": 2.9, "word": "god!"},
                ],
                "en",
            )
            output_root = root / "exports"
            log = io.StringIO()
            with (
                redirect_stdout(log),
                patch.object(editor, "OUTPUT_ROOT", output_root),
                patch.object(editor, "transcribe", return_value=transcript),
                patch.object(editor, "ask_ollama_to_rank", side_effect=self.synthetic_verdict),
                patch.object(editor, "apply_review_preferences"),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "source_has_burned_in_captions", return_value=False),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
            ):
                self.assertTrue(editor.process_twitch_clip(positive, "fixture", "corner"), log.getvalue())
                self.assertFalse(editor.process_twitch_clip(negative, "fixture", "center"), log.getvalue())

            outcome = output_root / "Twitch_fixture_corner"
            item, = json.loads((outcome / "selected_clips.json").read_bytes())
            self.assertTrue(item["facecam"]["detected"])
            self.assertEqual(item["facecam"]["layout"], "creator_reaction_with_verified_facecam")
            self.assertTrue(item["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertTrue(item["technical_qa"]["captions"]["burned_in_by_soe"])
            self.assertIn("No way!", Path(item["captions_file"]).read_text(encoding="utf-8"))
            exported = Path(item["file"])
            self.assertGreater(exported.stat().st_size, 1000)
            probe = self.run_binary([
                ffprobe, "-v", "error", "-show_entries",
                "stream=codec_name,codec_type,width,height:format=duration",
                "-of", "json", str(exported),
            ])
            media = json.loads(probe.stdout)
            self.assertAlmostEqual(float(media["format"]["duration"]), 6.0, delta=0.15)
            self.assertIn({"codec_name": "h264", "codec_type": "video", "width": 1080, "height": 1920}, media["streams"])
            self.assertIn({"codec_name": "aac", "codec_type": "audio"}, media["streams"])

            rejected = output_root / "Twitch_fixture_center"
            self.assertFalse(list(rejected.glob("*.mp4")))
            self.assertFalse((rejected / "selected_clips.json").exists())
            self.assertIn("no persistent corner", (rejected / "processing_error.txt").read_text(encoding="utf-8"))

    @staticmethod
    def run_binary(command):
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if result.returncode:
            raise AssertionError(f"{Path(command[0]).name} fixture command failed: {result.stderr[-1500:]}")
        return result

    @classmethod
    def make_video(cls, ffmpeg, image, target, x, y):
        cls.run_binary([
            ffmpeg, "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x16304a:s=960x540:r=24:d=6",
            "-loop", "1", "-i", str(image),
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-filter_complex_threads", "1", "-filter_complex",
            f"[1:v]scale=100:100[cam];[0:v][cam]overlay={x}:{y}[out]",
            "-map", "[out]", "-map", "2:a", "-t", "6",
            "-c:v", "libx264", "-preset", "fast", "-c:a", "aac",
            "-pix_fmt", "yuv420p", str(target),
        ])

    @staticmethod
    def synthetic_verdict(candidates, **_kwargs):
        for candidate in candidates:
            candidate.visual_category = "creator_reaction"
            candidate.visual_confidence = 0.95
            candidate.visual_reason = "Scripted positive verdict; real facecam check still mandatory."
            candidate.final_score = 82.0
