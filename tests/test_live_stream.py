from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from soe_live_stream import (
    audio_level_db,
    build_live_clip_window,
    concat_quote,
    detect_signal_spikes,
    normalize_twitch_channel,
)


class LiveStreamHelperTests(unittest.TestCase):
    def test_normalizes_channel_name_and_twitch_url(self) -> None:
        self.assertEqual(
            normalize_twitch_channel("Some_Channel"),
            ("some_channel", "https://www.twitch.tv/some_channel"),
        )
        self.assertEqual(
            normalize_twitch_channel("https://www.twitch.tv/Some_Channel?lang=en"),
            ("some_channel", "https://www.twitch.tv/some_channel"),
        )

    def test_rejects_non_twitch_and_non_channel_urls(self) -> None:
        for value in (
            "https://youtube.com/@someone",
            "https://www.twitch.tv/videos/12345",
            "https://www.twitch.tv/directory/category/game",
            "https://evil.example/twitch.tv/channel",
            "https://www.twitch.tv/channel/clips",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_twitch_channel(value)

    def test_audio_level_handles_silence_and_full_scale_signal(self) -> None:
        self.assertEqual(audio_level_db(bytes(32000)), -100.0)
        pulse = bytearray()
        for _ in range(16000):
            pulse.extend((0xFF, 0x7F))
        self.assertGreater(audio_level_db(bytes(pulse)), -0.1)

    def test_detects_loudness_and_chat_spikes_against_local_baseline(self) -> None:
        levels = [-30.0] * 190 + [-15.0] * 5
        chat = [0] * 190 + [3] * 5
        reasons = detect_signal_spikes(levels, chat)
        self.assertTrue(any(reason.startswith("audio +") for reason in reasons))
        self.assertTrue(any(reason.startswith("chat +") for reason in reasons))

    def test_ignores_steady_audio_and_chat(self) -> None:
        self.assertEqual(detect_signal_spikes([-25.0] * 200, [0] * 200), [])

    def test_clip_window_keeps_pre_event_and_post_event_context(self) -> None:
        self.assertEqual(build_live_clip_window(100, 130), (70.0, 120.0))
        self.assertEqual(build_live_clip_window(10, 30), (0.0, 30.0))

    def test_clip_window_rejects_empty_ranges(self) -> None:
        with self.assertRaises(ValueError):
            build_live_clip_window(5, 5, before=0, after=0)

    def test_concat_demuxer_escapes_apostrophes(self) -> None:
        line = concat_quote(Path("a'b.ts"))
        self.assertTrue(line.startswith("'"))
        self.assertTrue(line.endswith("'"))
        self.assertIn("\\\\'", line)


if __name__ == "__main__":
    unittest.main()
