from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from soe_captions import caption_cues, caption_groups, write_srt
from soe_clip_factory import Candidate, ass_time, write_ass


class ReactionCaptionStyleTests(unittest.TestCase):
    def test_shared_cues_clamp_overlaps_and_apply_width_budget(self):
        words = [
            {"start": 10.1, "end": 10.5, "word": "WWWWWWWWWW"},
            {"start": 10.4, "end": 10.7, "word": "MMMMMMMMMM"},
            {"start": 10.65, "end": 12.3, "word": "Enough!"},
        ]
        self.assertEqual(len(caption_groups(words, 10, 11)), 3)
        cues = caption_cues(words, 10, 11)
        self.assertEqual(len(cues), 3)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(cues, cues[1:])))
        self.assertEqual(cues[-1][1], 1.0)

    def test_highlight_moves_without_moving_the_phrase(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            clip = Candidate(1, 10, 12, 80, None, 80, "", "", [], 0.0)
            words = [
                {"start": 10.10, "end": 10.40, "word": "NO"},
                {"start": 10.50, "end": 10.80, "word": "WAY!"},
            ]
            ass = directory / "clip.ass"
            srt = directory / "clip.srt"
            write_ass(words, clip, ass)
            write_srt(words, clip.start, clip.end, srt)
            ass_text = ass.read_text(encoding="utf-8-sig")
            dialogues = [line for line in ass_text.splitlines() if line.startswith("Dialogue:")]
            self.assertIn(",2,100,200,360,1", ass_text)
            self.assertEqual(len(dialogues), 2)
            self.assertIn(r"{\c&H00D7FF&}NO{\c} WAY!", dialogues[0])
            self.assertIn(r"NO {\c&H00D7FF&}WAY!{\c}", dialogues[1])
            self.assertEqual(dialogues[0].split(",")[2], dialogues[1].split(",")[1])
            self.assertIn("00:00:00,100 --> 00:00:00,800\nNO WAY!", srt.read_text(encoding="utf-8"))
            self.assertEqual(ass_time(59.999), "0:01:00.00")

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is needed for pixel-level caption validation")
    def test_ffmpeg_burns_connected_caption_within_visible_band(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            clip = Candidate(1, 0, 1, 80, None, 80, "", "", [], 0.0)
            words = [
                {"start": 0.03, "end": 0.28, "word": "NO"},
                {"start": 0.37, "end": 0.86, "word": "WAY!"},
            ]
            write_ass(words, clip, directory / "caption.ass")
            cmd = ["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1",
                   "-f", "lavfi", "-i", "color=black:size=1080x1920:rate=10:duration=1",
                   "-vf", "subtitles=caption.ass,scale=270:480,select=eq(n\\,2)+eq(n\\,6)",
                   "-fps_mode", "passthrough", "-frames:v", "2", "-an", "-c:v", "rawvideo", "-threads", "1",
                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
            result = subprocess.run(cmd, cwd=directory, capture_output=True, timeout=20)
            if result.returncode and re.search(rb"No such filter: .*subtitles", result.stderr):
                self.skipTest("FFmpeg was built without libass")
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            frame_len = 270 * 480 * 3
            self.assertEqual(len(result.stdout), frame_len * 2)
            highlights = []
            for frame in (result.stdout[:frame_len], result.stdout[frame_len:]):
                bright = []
                amber = []
                for offset in range(0, len(frame), 3):
                    red, green, blue = frame[offset:offset+3]
                    x, y = (offset // 3) % 270, (offset // 3) // 270
                    if max(red, green, blue) >= 140:
                        bright.append((x, y))
                    if red >= 170 and green >= 115 and blue < 110:
                        amber.append(x)
                self.assertTrue(bright)
                self.assertTrue(amber)
                self.assertTrue(all(25 <= x < 220 and 340 < y < 400 for x, y in bright))
                highlights.append(sum(amber) / len(amber))
            self.assertGreater(highlights[1], highlights[0] + 4)
