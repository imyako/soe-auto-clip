from __future__ import annotations

import base64
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from soe_facecam import detect_facecam_region, new_facecam_classifier, FacecamUnavailableError
from soe_content_rotation import load_youtube_cooldowns

FIXTURE = Path(__file__).parent / "fixtures" / "facecam" / "nasa-collins-face.jpg.b64"


class FacecamSideLayoutTests(unittest.TestCase):
    def test_legacy_corner_only_cooldown_does_not_hide_newly_eligible_sources(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "cooldown.json"
            path.write_text(
                '{"schema":"creator-facecam-verdict-v1","retry_after":{"abcdefghijk":2000}}',
                encoding="utf-8",
            )
            self.assertEqual(load_youtube_cooldowns(path, now=1000), {})

    def test_stable_side_camera_has_a_bounded_crop_but_edge_faces_alone_do_not(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("FFmpeg is not installed.")
        try:
            import cv2
            import numpy as np
            new_facecam_classifier()
        except (ImportError, FacecamUnavailableError) as exc:
            self.skipTest(f"Supported native OpenCV Haar detector unavailable: {exc}")
        image = cv2.imdecode(
            np.frombuffer(base64.b64decode(FIXTURE.read_bytes()), dtype=np.uint8), cv2.IMREAD_GRAYSCALE
        )
        self.assertIsNotNone(image)
        image = cv2.resize(image, (100, 100), interpolation=cv2.INTER_CUBIC)

        def panel_frame(side):
            frame = np.full((540, 960), 41, dtype=np.uint8)
            if side == "left":
                frame[166:369, :154] = 176
                frame[224:324, 24:124] = image
            else:
                frame[:, 550:] = 176
                frame[224:324, 744:844] = image
            return frame

        def feathered_face(x):
            frame = np.full((540, 960), 95, dtype=np.uint8)
            fade = np.minimum(np.arange(100), np.arange(99, -1, -1)).clip(0, 15) / 15
            alpha = fade[:, None] * fade[None, :]
            frame[224:324, x:x + 100] = np.rint(alpha * image + (1 - alpha) * 95).astype(np.uint8)
            return frame

        def video(name, frames):
            target = root / (name + ".mp4")
            cmd = [
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                "-pix_fmt", "gray", "-s", "960x540", "-framerate", "3", "-i", "-", "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(target),
            ]
            out = subprocess.run(cmd, input=b"".join(frame.tobytes() * 9 for frame in frames),
                                 capture_output=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr.decode(errors="replace"))
            return target

        with tempfile.TemporaryDirectory(prefix="soe-side-layout-") as temp:
            root = Path(temp)
            left, right = panel_frame("left"), panel_frame("right")
            montage = video("layout-change", [left, right])
            # A layout may change elsewhere in the montage. Each clip gets
            # its own crop; the combined unstable window is not promoted.
            first = detect_facecam_region(montage, start_seconds=0, end_seconds=3,
                                          sample_count=8, allow_side_layout=True)
            second = detect_facecam_region(montage, start_seconds=3, end_seconds=6,
                                           sample_count=8, allow_side_layout=True)
            for result in (first, second):
                self.assertIsNotNone(result)
                self.assertEqual(result["placement"], "persistent_side_panel")
                l, t, r, b = result["panel_bounds"]
                el, et, er, eb = result["gameplay_exclusion_bounds"]
                self.assertTrue(el <= l < r <= er and et <= t < b <= eb)
                self.assertGreaterEqual(result["x"], l)
                self.assertGreaterEqual(result["y"], t)
                self.assertLessEqual(result["x"] + result["width"], r)
                self.assertLessEqual(result["y"] + result["height"], b)
            self.assertLessEqual(first["x"] + first["width"], 154)
            self.assertGreaterEqual(first["y"], 166)
            self.assertLessEqual(first["y"] + first["height"], 369)
            self.assertGreaterEqual(second["x"], 550)
            self.assertIsNone(detect_facecam_region(montage, sample_count=8, allow_side_layout=True))
            self.assertIsNone(detect_facecam_region(montage, end_seconds=3, sample_count=8))
            no_camera = left.copy()
            no_camera[224:324, 24:124] = 176
            for name, frame in (
                ("side-without-camera", no_camera),
                ("center-game-face", feathered_face(430)),
                ("edge-game-face-without-seam", feathered_face(36)),
            ):
                self.assertIsNone(detect_facecam_region(
                    video(name, [frame]), sample_count=8, allow_side_layout=True,
                ), name)
