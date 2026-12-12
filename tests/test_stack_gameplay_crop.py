from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as editor


class StackGameplayCropTests(unittest.TestCase):
    def test_left_right_top_and_bottom_keep_clear_geometry_at_odd_dimensions(self):
        source_width, source_height = 1921, 1081
        for exclusion in ([1220, 0, 1921, 600], [0, 0, 700, 600],
                          [260, 0, 1640, 280], [260, 790, 1640, 1081]):
            with self.subTest(exclusion=exclusion):
                crop = editor.clear_stack_gameplay_crop(
                    source_width, source_height, {"gameplay_exclusion_bounds": exclusion},
                )
                self.assertIsNotNone(crop)
                x, y, width, height = crop
                left, top, right, bottom = exclusion
                self.assertTrue(x + width <= left or x >= right or y + height <= top or y >= bottom)
                self.assertGreater(width, 500)
                self.assertLessEqual(x + width, source_width)
                self.assertLessEqual(y + height, source_height)
                self.assertAlmostEqual(width / height, 1080 / 1184, places=2)
                self.assertFalse(any(value % 2 for value in crop))

    def test_seam_clears_lower_panel_but_no_evidence_or_too_small_falls_back(self):
        normal = editor.clear_stack_gameplay_crop(1920, 1080, {"panel_bounds": [1700, 0, 1920, 660]})
        self.assertEqual(normal, (468, 0, 984, 1080))
        for region in ({}, {"panel_bounds": [10, 10, 1910, 1070]}, {"panel_bounds": ["1", 0, 2, 4]}):
            self.assertIsNone(editor.clear_stack_gameplay_crop(1920, 1080, region))
        # The side camera's lower intrusion lies to the left of its upper-crop
        # intersection. When both are given the earlier wider panel is avoided.
        region = {"panel_bounds": [1520, 0, 1920, 540],
                  "gameplay_exclusion_bounds": [1220, 0, 1920, 540]}
        x, _, width, _ = editor.clear_stack_gameplay_crop(1920, 1080, region)
        self.assertLessEqual(x + width, 1220)

    def test_real_export_keeps_one_creator_and_an_unobstructed_game_panel(self):
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None or shutil.which("ffprobe") is None:
            self.skipTest("FFmpeg / ffprobe not installed")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "mixed-layout.mp4"
            subprocess.run([
                ffmpeg, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=0x102080:size=960x540:duration=2:rate=24",
                "-vf",
                "drawbox=x=610:y=0:w=350:h=300:color=red:t=fill:enable='lt(t,1)',"
                "drawbox=x=760:y=0:w=196:h=220:color=red:t=fill",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
            ], capture_output=True, check=True, timeout=20)
            candidate = editor.Candidate(1, 0, 2, 75, 85, 80, "verified fixture", "Typed caption",
                                         ["streamer_reaction"], 0)
            stable_creator = {
                "x": 790, "y": 20, "width": 140, "height": 105,
                "panel_bounds": [760, 0, 956, 220],
                "gameplay_exclusion_bounds": [610, 0, 960, 300],
            }
            words = [{"start": .15, "end": .8, "word": "Fixture caption"}]
            baseline = root / "baseline"
            corrected = root / "corrected"
            baseline.mkdir()
            corrected.mkdir()
            with (
                patch.object(editor, "OUTPUT_ROOT", root),
                patch.object(editor, "configured_creator_layout", return_value="streamer_stack"),
                patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                patch.object(editor, "source_has_burned_in_captions", return_value=editor.SourceCaptionProbe.UNAVAILABLE),
            ):
                old = editor.export_clip(source, candidate, words, 1, baseline,
                                         facecam_region={key: stable_creator[key] for key in ("x", "y", "width", "height")})
                new = editor.export_clip(source, candidate, words, 1, corrected, facecam_region=stable_creator)
            report = json.loads(new.with_suffix(".render.json").read_text())
            self.assertTrue(report["technical_qa"]["checks"]["full_decode_integrity"])
            self.assertFalse(report["technical_qa"]["captions"]["burned_in_by_soe"])
            self.assertEqual(report["technical_qa"]["captions"]["source_caption_check"], "unavailable")
            self.assertTrue((corrected / "clip_01.srt").is_file())
            self.assertFalse((corrected / "clip_01.ass").exists())
            crop = report["edit_recipe"]["gameplay_crop"]
            self.assertLessEqual(crop["x"] + crop["width"], 610)

            def red_counts(video, at):
                frame = subprocess.run([
                    ffmpeg, "-nostdin", "-v", "error", "-ss", str(at), "-i", str(video),
                    "-frames:v", "1", "-vf", "scale=270:480", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ], check=True, capture_output=True, timeout=20).stdout
                split = 270 * 184 * 3
                return tuple(sum(r > 180 and g < 80 and b < 80 for r, g, b in zip(
                    part[::3], part[1::3], part[2::3],
                )) for part in (frame[:split], frame[split:]))

            old_top, old_lower = red_counts(old, .5)
            self.assertGreater(old_top, 40_000)
            self.assertGreater(old_lower, 5_000)  # old center crop duplicates the broad camera
            for at in (.5, 1.5):
                top, lower = red_counts(new, at)
                self.assertGreater(top, 40_000)
                self.assertEqual(lower, 0)  # no camera in the gameplay panel
