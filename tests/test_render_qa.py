from __future__ import annotations

import json
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from soe_clip_factory import (  # noqa: E402
    Candidate,
    build_technical_qa_record,
    build_vertical_video_filter,
    source_segment_fingerprint,
    social_encode_args,
    social_frame_rate,
    VERTICAL_EDIT_LAYOUT,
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
        self.assertEqual(VERTICAL_EDIT_LAYOUT, "single_source_center_crop_full_frame")
        self.assertNotIn("blurred", VERTICAL_EDIT_LAYOUT)

    def test_vertical_editor_can_preserve_source_burned_captions(self) -> None:
        filters = build_vertical_video_filter("clip_01.ass", burn_captions=False)
        self.assertNotIn("subtitles=", filters)

    def test_streamer_layout_only_stacks_a_real_camera_region(self) -> None:
        camera = {"x": 720, "y": 10, "width": 220, "height": 160}
        stacked = build_vertical_video_filter("clip_01.ass", False, camera, creator_layout="streamer_stack")
        self.assertIn("[camraw]crop=220:160:720:10", stacked)
        self.assertIn("crop=1080:1184:(iw-ow)/2:ih-oh", stacked)
        self.assertIn("[cam][game]vstack", stacked)
        self.assertNotIn("subtitles=", stacked)
        self.assertNotIn("vstack", build_vertical_video_filter("clip_01.ass", creator_layout="streamer_stack"))
        self.assertNotIn("vstack", build_vertical_video_filter("clip_01.ass", facecam_region=camera))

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
            "-1,0,0,0,100,100,0,0,1,5,2,2,100,200,360,1\n",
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
            "format": {"duration": "45.000", "format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920, "codec_name": "h264",
                 "pix_fmt": "yuv420p", "field_order": "progressive", "sample_aspect_ratio": "1:1",
                 "r_frame_rate": "60000/1001", "avg_frame_rate": "60000/1001"},
                {"codec_type": "audio", "codec_name": "aac", "profile": "LC", "sample_rate": "48000",
                 "channels": 2, "bit_rate": "190000"},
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
        media = {**self.media, "format": {**self.media["format"], "duration": "30.0"}}
        with self.assertRaisesRegex(RuntimeError, "duration is outside tolerance"):
            self.build(media)

    def test_render_args_preserve_source_fps_and_set_closed_gop_and_stereo_on_both_encoders(self):
        fps = social_frame_rate("60000/1001")
        self.assertEqual(fps, Fraction(60000, 1001))
        self.assertEqual(social_frame_rate("24000/1001"), Fraction(24))
        self.assertEqual(social_frame_rate("120/1"), Fraction(60))
        self.assertEqual(social_frame_rate("0/0"), Fraction(30))
        for encoder in ("h264_nvenc", "libx264"):
            args = social_encode_args(fps, encoder)
            for flag, value in {"-c:v": encoder, "-g": "120", "-fps_mode": "cfr",
                                "-flags:v": "+cgop", "-pix_fmt": "yuv420p", "-profile:a": "aac_low",
                                "-ar": "48000", "-ac": "2", "-b:a": "192k", "-movflags": "+faststart+negative_cts_offsets",
                                "-use_editlist": "0", "-maxrate:v": "22M"}.items():
                self.assertEqual(args[args.index(flag) + 1], value)
        self.assertIn("-crf", social_encode_args(fps, "libx264"))
        self.assertNotIn("-cq", social_encode_args(fps, "libx264"))

    def test_rejects_original_mono_and_variable_average_rate(self):
        video, audio = self.media["streams"]
        with self.assertRaisesRegex(RuntimeError, "stereo 48 kHz"):
            self.build({**self.media, "streams": [video, {**audio, "sample_rate": "22050", "channels": 1}]})
        with self.assertRaisesRegex(RuntimeError, "frame-rate"):
            self.build({**self.media, "streams": [{**video, "avg_frame_rate": "45/1"}, audio]})

    def test_records_actual_audio_rate_warning_without_throwing_away_export(self):
        video, audio = self.media["streams"]
        qa = self.build({**self.media, "streams": [video, {**audio, "bit_rate": "86000"}]})
        self.assertEqual(qa["output"]["audio_bitrate_bps"], 86000)
        self.assertEqual(qa["output"]["audio_bitrate_target_kbps"], 192)
        self.assertIn("below 128", qa["platform_warnings"][0])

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
