from __future__ import annotations

import unittest

from soe_review_leads import MAX_LEADS, MAX_NOTE_BYTES, parse_review_leads


class ReviewLeadsTests(unittest.TestCase):
    def test_exact_source_bounds_and_timestamp_only(self):
        notes = (
            "Untrusted source text has a hidden 01:16 timestamp.\n"
            "https://example.invalid/?t=45\n"
            "01:02  Private viewer text; do not echo.\n"
            "1:02\n"
            "00:00 start\n"
            "01:30 exact EOF\n"
            "01:40 out of bounds\n"
            "1:60 invalid seconds\n"
            "0:3 no\n"
            "00:63:10 invalid hours format\n"
            "0:00:07  plain seek point\n"
            "00:20:08 invalid at this duration\n"
            "00:10.59 invalid format\n"
            "٠٠:٠٢ invalid digits\n"
        ).encode("utf-8-sig")
        leads = parse_review_leads(notes, 90)
        self.assertEqual(leads.timestamps_seconds, (0, 7, 62))
        self.assertFalse(leads.truncated)
        self.assertNotIn("Private", repr(leads))
        self.assertIn(90, parse_review_leads(notes, 90.01).timestamps_seconds)

    def test_sorted_unique_bounded(self):
        notes = "\n".join(f"0:{i:02d} text" for i in range(59, -1, -1)).encode()
        leads = parse_review_leads(notes, 100)
        self.assertEqual(leads.timestamps_seconds, tuple(range(MAX_LEADS)))
        self.assertTrue(leads.truncated)
        self.assertFalse(parse_review_leads(b"0:01\n"*300, 100).truncated)

    def test_invalid_notes_and_duration(self):
        for duration in (0, -1, float("inf"), float("nan")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                parse_review_leads(b"0:03", duration)
        for notes in (b"\xff", b"x" * (MAX_NOTE_BYTES + 1)):
            with self.assertRaises(ValueError) as error:
                parse_review_leads(notes, 10)
            self.assertNotIn(repr(notes[:8]), str(error.exception))
        self.assertEqual(parse_review_leads(b"No leads.", 90).timestamps_seconds, ())
