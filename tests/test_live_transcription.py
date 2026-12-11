from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from soe_live_stream import score_live_transcript


class LiveTranscriptionSignalTests(unittest.TestCase):
    def test_high_signal_reaction_phrases_can_trigger_a_candidate(self):
        result = score_live_transcript("No way! Oh my god, we did it!")
        self.assertGreaterEqual(result["score"], 4.8)
        self.assertIn("no way", result["signals"])
        self.assertIn("oh my god", result["signals"])

    def test_normal_commentary_does_not_trigger(self):
        result = score_live_transcript("We are driving down the street now.")
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["signals"], [])

    def test_signal_matching_is_case_and_spacing_insensitive(self):
        result = score_live_transcript("  LET'S   GO!!! ")
        self.assertIn("let's go", result["signals"])
        self.assertGreaterEqual(result["score"], 2.4)


if __name__ == "__main__":
    unittest.main()
