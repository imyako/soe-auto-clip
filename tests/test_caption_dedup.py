from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()
