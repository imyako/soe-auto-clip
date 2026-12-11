from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from soe_clip_factory import (  # noqa: E402
    Candidate,
    build_technical_qa_record,
    build_vertical_video_filter,
    source_segment_fingerprint,
)


class RenderTechnicalQATests(unittest.TestCase):
    def test_new_vertical_editor_fills_frame_without_blurred_inset_layers(self) -> None:
        filters = build_vertical_video_filter("clip_01.ass", burn_captions=True)
        self.assertIn("scale=1080:1920:force_original_aspect_ratio=increase", filters)
        self.assertIn("crop=1080:1920", filters)
        self.assertIn("subtitles=clip_01.ass", filters)
        self.assertNotIn("gblur", filters)
        self.assertNotIn("split=2", filters)
        self.assertNotIn("overlay=", filters)
        recipe_layout = "single_source_center_crop_full_frame"
        self.assertNotIn("blurred", recipe_layout)
        self.assertEqual(recipe_layout, "single_source_center_crop_full_frame")

    def test_vertical_editor_can_preserve_source_burned_captions(self) -> None:
        filters = build_vertical_video_filter("clip_01.ass", burn_captions=False)
        self.assertNotIn("subtitles=", filters)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.output_root = self.root / "outputs"
        self.output_root.mkdir()
        self.source = self.root / "source.mp4"
        self.source.write_bytes(b"source fixture")
        self.output = self.output_root / "current" / "SOE_clip_01.mp4"
        self.output.parent.mkdir()
        self.output.write_bytes(b"rendered clip fixture")
        self.ass = self.output.parent / "clip_01.ass"
        self.ass.write_text(
            "[V4+ Styles]\n"
            "Style: Default,Arial,62,&H00FFFFFF,&H0000D7FF,&H00101010,&H90000000,"
            "-1,0,0,0,100,100,0,0,1,5,2,2,65,65,300,1\n",
            encoding="utf-8",
        )
        self.srt = self.output.parent / "clip_01.srt"
        self.srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nTest caption\n", encoding="utf-8")
        self.clip = Candidate(
            index=1,
            start=10.0,
            end=55.0,
            heuristic_score=70.0,
            ai_score=75.0,
            final_score=74.0,
            reason="clear setup and payoff",
            transcript="wait for it",
            style_tags=["reaction"],
            audio_score=5.0,
        )
        self.media = {
            "format": {"duration": "45.000"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920, "codec_name": "h264"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def build(self, media: dict | None = None) -> dict:
        with patch("soe_clip_factory.OUTPUT_ROOT", self.output_root), patch("soe_clip_factory.run_checked"):
            return build_technical_qa_record(
                output_path=self.output,
                source_video=self.source,
                clip=self.clip,
                media_details=media or self.media,
                expected_audio=True,
                captions_expected=True,
                source_captions_detected=False,
                ass_path=self.ass,
                srt_path=self.srt,
            )

    def test_records_video_audio_caption_and_duplicate_checks(self) -> None:
        qa = self.build()
        self.assertEqual(qa["status"], "passed")
        self.assertEqual(qa["output"]["width"], 1080)
        self.assertEqual(qa["output"]["height"], 1920)
        self.assertTrue(qa["output"]["audio_stream_present"])
        self.assertTrue(qa["captions"]["safe_area_verified"])
        self.assertTrue(all(qa["checks"].values()))
        self.assertFalse(qa["duplicate_check"]["duplicate_detected"])

    def test_full_decode_integrity_runs_on_the_rendered_file(self) -> None:
        with patch("soe_clip_factory.OUTPUT_ROOT", self.output_root), patch("soe_clip_factory.run_checked") as run:
            qa = build_technical_qa_record(
                output_path=self.output,
                source_video=self.source,
                clip=self.clip,
                media_details=self.media,
                expected_audio=True,
                captions_expected=True,
                source_captions_detected=False,
                ass_path=self.ass,
                srt_path=self.srt,
            )
        self.assertTrue(qa["checks"]["full_decode_integrity"])
        self.assertEqual(qa["output"]["full_decode_integrity"], "passed")
        args = run.call_args.args[0]
        self.assertIn("-xerror", args)
        self.assertEqual(args[-2:], ["null", "-"])

    def test_decode_error_fails_the_export_qa_record(self) -> None:
        failure = __import__("subprocess").CalledProcessError(
            1, ["ffmpeg"], stderr="invalid packet"
        )
        with patch("soe_clip_factory.OUTPUT_ROOT", self.output_root), patch(
            "soe_clip_factory.run_checked", side_effect=failure
        ):
            with self.assertRaisesRegex(RuntimeError, "full audio/video decode integrity"):
                build_technical_qa_record(
                    output_path=self.output,
                    source_video=self.source,
                    clip=self.clip,
                    media_details=self.media,
                    expected_audio=True,
                    captions_expected=True,
                    source_captions_detected=False,
                    ass_path=self.ass,
                    srt_path=self.srt,
                )

    def test_rejects_non_vertical_output(self) -> None:
        media = {
            **self.media,
            "streams": [
                {"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
        }
        with self.assertRaisesRegex(RuntimeError, "1080x1920"):
            self.build(media)

    def test_rejects_output_with_wrong_duration(self) -> None:
        media = {**self.media, "format": {"duration": "30.0"}}
        with self.assertRaisesRegex(RuntimeError, "duration is outside tolerance"):
            self.build(media)

    def test_detects_repeat_of_same_source_segment(self) -> None:
        identity = source_segment_fingerprint(self.source, self.clip)
        prior = self.output_root / "older" / "SOE_clip_01.render.json"
        prior.parent.mkdir()
        prior.write_text(
            json.dumps({"technical_qa": {"duplicate_check": {"source_segment_id": identity}}}),
            encoding="utf-8",
        )
        qa = self.build()
        self.assertEqual(qa["status"], "passed_with_duplicate_warning")
        self.assertTrue(qa["duplicate_check"]["duplicate_detected"])
        self.assertTrue(qa["duplicate_check"]["existing_matches"])


if __name__ == "__main__":
    unittest.main()
