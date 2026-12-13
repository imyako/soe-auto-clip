from __future__ import annotations

import unittest
from unittest.mock import patch

import soe_ai_text
from soe_clip_factory import hardware_video_encoder
from soe_growth import apply_ai_copy, build_publish_package


class AiCopyTests(unittest.TestCase):
    def test_validate_strips_links_and_bad_hashtags(self) -> None:
        copy = soe_ai_text.validate_copy('noise {"title": "He escaped the cops https://x.y", '
                                         '"caption": "Wild chase ends in a lake.", "hashtags": ["GTA6", "#bad tag!", "#GTA6"]}')
        self.assertEqual(copy["title"], "He escaped the cops")
        self.assertEqual(copy["hashtags"], ["#GTA6"])

    def test_validate_rejects_empty(self) -> None:
        self.assertIsNone(soe_ai_text.validate_copy({"title": "", "caption": ""}))
        self.assertIsNone(soe_ai_text.validate_copy("not json"))

    def test_local_failure_falls_back_to_template(self) -> None:
        with patch.object(soe_ai_text, "_ask_local", side_effect=OSError("offline")):
            self.assertIsNone(soe_ai_text.write_clip_copy(transcript="hi", source_title="t", style_tags=[], settings={"write_copy": True}))

    def test_local_copy_overlays_package_and_keeps_attribution(self) -> None:
        base = build_publish_package(source_title="GTA moment", transcript="we jumped the bridge",
                                     source_url="https://www.youtube.com/watch?v=a", creator="Creator")
        with patch.object(soe_ai_text, "_ask_local", return_value='{"title": "Bridge jump goes wrong", "caption": "We jumped the bridge.", "hashtags": ["#GTA6"]}'):
            copy = soe_ai_text.write_clip_copy(transcript="we jumped the bridge", source_title="GTA moment", style_tags=[], settings={"write_copy": True})
        result = apply_ai_copy(base, copy)
        self.assertEqual(result["title"], "Bridge jump goes wrong")
        self.assertTrue(result["description"].startswith("We jumped the bridge."))
        self.assertIn("Creator", result["description"])
        self.assertEqual(result["metadata_source"], "ai_local_checked")

    def test_disabled_copy_skips_model(self) -> None:
        with patch.object(soe_ai_text, "_ask_local") as ask:
            self.assertIsNone(soe_ai_text.write_clip_copy(transcript="x", source_title="y", style_tags=[], settings={"write_copy": False}))
        ask.assert_not_called()


class EncoderTests(unittest.TestCase):
    def test_mac_uses_videotoolbox_and_others_nvenc(self) -> None:
        self.assertEqual(hardware_video_encoder("darwin")[1], "h264_videotoolbox")
        self.assertEqual(hardware_video_encoder("win32")[1], "h264_nvenc")




class VideoToolboxEncodeArgsTests(unittest.TestCase):
    def test_videotoolbox_uses_bitrate_not_nvenc_or_x264_flags(self) -> None:
        from fractions import Fraction
        from soe_clip_factory import social_encode_args
        args = social_encode_args(Fraction(30), "h264_videotoolbox")
        self.assertIn("h264_videotoolbox", args)
        self.assertIn("-b:v", args)
        self.assertNotIn("-cq", args)
        self.assertNotIn("-crf", args)


if __name__ == "__main__":
    unittest.main()
