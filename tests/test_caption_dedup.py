from __future__ import annotations

import unittest

from soe_clip_factory import caption_evidence_from_ocr


def detection(text: str, y: float = 420.0, confidence: float = 0.95):
    box = [[100.0, y - 12], [500.0, y - 12], [500.0, y + 12], [100.0, y + 12]]
    return [box, text, confidence]


class CaptionDeduplicationTests(unittest.TestCase):
    def test_repeated_lower_frame_text_is_detected(self) -> None:
        samples = [
            ([detection("WE ARE BRITISH!")], 540),
            ([detection("WE ARE BRITISH!")], 540),
            ([], 540),
            ([], 540),
        ]
        self.assertTrue(caption_evidence_from_ocr(samples, 540))

    def test_one_frame_is_not_enough_to_trigger_false_positive(self) -> None:
        samples = [
            ([detection("PLAYER NAME")], 540),
            ([], 540),
            ([], 540),
            ([], 540),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples, 540))

    def test_top_hud_text_is_not_treated_as_subtitles(self) -> None:
        samples = [
            ([detection("MISSION OBJECTIVE", y=80)], 540),
            ([detection("MISSION OBJECTIVE", y=80)], 540),
            ([], 540),
            ([], 540),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples, 540))

    def test_low_confidence_ocr_is_ignored(self) -> None:
        samples = [
            ([detection("WE ARE BRITISH!", confidence=0.2)], 540),
            ([detection("WE ARE BRITISH!", confidence=0.2)], 540),
        ]
        self.assertFalse(caption_evidence_from_ocr(samples, 540))


if __name__ == "__main__":
    unittest.main()
