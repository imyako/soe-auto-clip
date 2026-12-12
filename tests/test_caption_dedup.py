from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import soe_clip_factory as editor

from soe_clip_factory import caption_evidence_from_ocr

FRAME_WIDTH = 960
FRAME_HEIGHT = 540


def detection(
    text: str,
    center_x: float = 0.5,
    center_y: float = 0.62,
    width_ratio: float = 0.30,
    height_ratio: float = 0.04,
    confidence: float = 0.95,
):
    half_w = FRAME_WIDTH * width_ratio / 2
    half_h = FRAME_HEIGHT * height_ratio / 2
    x = FRAME_WIDTH * center_x
    y = FRAME_HEIGHT * center_y
    box = [
        [x - half_w, y - half_h],
        [x + half_w, y - half_h],
        [x + half_w, y + half_h],
        [x - half_w, y + half_h],
    ]
    return [box, text, confidence]


class CaptionDeduplicationTests(unittest.TestCase):
    def test_repeated_lower_frame_text_is_detected(self) -> None:
        samples = [
            ([detection("WE ARE BRITISH!")], FRAME_WIDTH, FRAME_HEIGHT),
            ([detection("WE ARE BRITISH!")], FRAME_WIDTH, FRAME_HEIGHT),
            ([], FRAME_WIDTH, FRAME_HEIGHT),
            ([], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertTrue(caption_evidence_from_ocr(samples))

    def test_single_large_punchline_caption_is_detected(self) -> None:
        samples = [
            ([detection("STUCK!", width_ratio=0.21, height_ratio=0.035)], FRAME_WIDTH, FRAME_HEIGHT),
            ([], FRAME_WIDTH, FRAME_HEIGHT),
            ([], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertTrue(caption_evidence_from_ocr(samples))

    def test_small_player_name_is_not_treated_as_a_subtitle(self) -> None:
        samples = [
            ([detection("friendlyfire", width_ratio=0.07, height_ratio=0.015)], FRAME_WIDTH, FRAME_HEIGHT),
            ([], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples))

    def test_top_hud_text_is_not_treated_as_subtitles(self) -> None:
        samples = [
            ([detection("MISSION OBJECTIVE", center_y=0.12)], FRAME_WIDTH, FRAME_HEIGHT),
            ([detection("MISSION OBJECTIVE", center_y=0.12)], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples))

    def test_low_confidence_ocr_is_ignored(self) -> None:
        samples = [
            ([detection("WE ARE BRITISH!", confidence=0.2)], FRAME_WIDTH, FRAME_HEIGHT),
            ([detection("WE ARE BRITISH!", confidence=0.2)], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples))

    def test_left_side_hud_text_is_not_treated_as_subtitles(self) -> None:
        samples = [
            ([detection("MISSION UPDATED", center_x=0.07)], FRAME_WIDTH, FRAME_HEIGHT),
            ([detection("MISSION UPDATED", center_x=0.07)], FRAME_WIDTH, FRAME_HEIGHT),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples))


class CaptionProbeAndRenderTests(unittest.TestCase):
    def fixture_clip(self):
        return editor.Candidate(
            index=1, start=0, end=2, heuristic_score=70, ai_score=None,
            final_score=70, reason="fixture", transcript="Never add this twice",
            style_tags=["streamer_reaction"], audio_score=6,
        )

    def test_probe_accounts_for_coverage_and_cancellation(self):
        info = SimpleNamespace(width=960, height=540)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            def create_frame(command):
                Path(command[-1]).write_bytes(b"fixture")

            with (
                patch.dict(sys.modules, {"rapidocr_onnxruntime": SimpleNamespace(RapidOCR=object)}),
                patch.object(editor, "_OCR_ENGINE", side_effect=[(None, 0)] * 4 + [
                    OSError("decode failed"), ("not OCR rows", 0),
                ]),
                patch.object(editor, "run_checked", side_effect=create_frame),
            ):
                self.assertIs(
                    editor.source_has_burned_in_captions(root / "source.mp4", self.fixture_clip(), root, source_info=info),
                    editor.SourceCaptionProbe.INSUFFICIENT,
                )
            with (
                patch.dict(sys.modules, {"rapidocr_onnxruntime": SimpleNamespace(RapidOCR=object)}),
                patch.object(editor, "_OCR_ENGINE", side_effect=InterruptedError("cancelled")),
                patch.object(editor, "run_checked", side_effect=create_frame),
            ):
                with self.assertRaises(InterruptedError):
                    editor.source_has_burned_in_captions(root / "source.mp4", self.fixture_clip(), root, source_info=info)

    def test_native_export_does_not_duplicate_already_burned_caption(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg/ffprobe are unavailable")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subtitle = root / "original.srt"
            subtitle.write_text("1\n00:00:00,000 --> 00:00:02,000\nOriginal caption\n", encoding="utf-8")
            source_words = [
                {"start": i * .28, "end": i * .28 + .2, "word": word}
                for i, word in enumerate("Never add this twice".split())
            ]
            for name, has_original in (("existing", True), ("plain", False)):
                command = [
                    ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=0x292929:size=960x540:rate=12:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                ]
                title = ("subtitles=original.srt:force_style='FontSize=22,Alignment=2,MarginV=80,PrimaryColour=&H0000FFFF'"
                         if has_original else "subtitles=original.srt:force_style='FontSize=12,Alignment=8'")
                # Plain fixture carries only in-game HUD-like small text.
                command += ["-vf", title, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-shortest", str(root / f"{name}.mp4")]
                subprocess.run(command, check=True, capture_output=True, cwd=root, timeout=25)
            media = root / "existing.mp4"
            for scenario, source, response, originally_present, burned, sidecar in (
                ("unavailable", media, None, None, False, True),
                ("detected", media, ([detection("Original caption")], 0), True, False, False),
                ("clear", root / "plain.mp4", ([detection("HUD", center_y=.12)], 0), False, True, True),
            ):
                with self.subTest(scenario=scenario):
                    outputs = root / scenario
                    outputs.mkdir()
                    for extension in ("ass", "srt"):
                        (outputs / f"clip_01.{extension}").write_text("stale prior track")
                    fake_module = SimpleNamespace(RapidOCR=object) if response is not None else None
                    fake_engine = lambda _frame: response
                    with (
                        patch.dict(sys.modules, {"rapidocr_onnxruntime": fake_module}),
                        patch.object(editor, "_OCR_ENGINE", fake_engine if response is not None else None),
                        patch.object(editor, "OUTPUT_ROOT", outputs),
                        patch.object(editor, "configured_music_mode", return_value="shorts_library"),
                        patch.object(editor, "build_vertical_video_filter", wraps=editor.build_vertical_video_filter) as graph,
                    ):
                        output = editor.export_clip(source, self.fixture_clip(), source_words, 1, outputs)
                    self.assertEqual(graph.call_args.kwargs["burn_captions"], burned)
                    self.assertIs((outputs / "clip_01.ass").is_file(), burned)
                    self.assertIs((outputs / "clip_01.srt").is_file(), sidecar)
                    review = json.loads(output.with_suffix(".render.json").read_text())
                    self.assertEqual(review["source_caption_check"], scenario)
                    self.assertIs(review["source_captions_detected"], originally_present)
                    self.assertIs(review["technical_qa"]["captions"]["burned_in_by_soe"], burned)
                    self.assertTrue(review["technical_qa"]["checks"]["full_decode_integrity"])
                    if sidecar:
                        captions = (outputs / "clip_01.srt").read_text()
                        self.assertIn("Never add this", captions)
                        self.assertIn("twice", captions)
                        self.assertNotIn("stale prior track", captions)
                    if scenario in {"unavailable", "detected"}:
                        # Real pre-burned pixels remain in the output, not just
                        # a subtitle track. The generated word overlay was off.
                        frame = subprocess.run([
                            ffmpeg, "-nostdin", "-v", "error", "-ss", "0.80", "-i", str(output),
                            "-frames:v", "1", "-vf", "scale=270:480", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                        ], check=True, capture_output=True, timeout=20).stdout
                        pixels = zip(frame[::3], frame[1::3], frame[2::3])
                        self.assertGreater(sum(r > 160 and g > 160 and b < 90 for r, g, b in pixels), 10)


if __name__ == "__main__":
    unittest.main()
