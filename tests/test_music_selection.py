from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as factory


class MusicSelectionTests(unittest.TestCase):
    def test_original_instrumental_is_the_default_music_mode(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            prefs = Path(folder) / "preferences.json"
            with patch.object(factory, "PREFERENCES_FILE", prefs):
                self.assertEqual(factory.configured_music_mode(), "original")

    def test_music_mode_rejects_unknown_values(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            prefs = Path(folder) / "preferences.json"
            prefs.write_text('{"music_mode": "download_popular_songs"}', encoding="utf-8")
            with patch.object(factory, "PREFERENCES_FILE", prefs):
                self.assertEqual(factory.configured_music_mode(), "shorts_library")

    def test_no_tracks_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(factory, "MUSIC_ROOT", Path(folder)):
                self.assertIsNone(factory.choose_music_track())

    def test_volume_zero_disables_music_selection(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "track.wav").write_bytes(b"audio placeholder")
            prefs = root / "preferences.json"
            prefs.write_text('{"music_volume": 0}', encoding="utf-8")
            with patch.object(factory, "MUSIC_ROOT", root), patch.object(factory, "PREFERENCES_FILE", prefs):
                self.assertEqual(factory.configured_music_volume(), 0.0)
                self.assertIsNone(factory.choose_music_track())

    def test_music_volume_is_clamped_to_safe_range(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            prefs = Path(folder) / "preferences.json"
            prefs.write_text('{"music_volume": 0.9}', encoding="utf-8")
            with patch.object(factory, "PREFERENCES_FILE", prefs):
                self.assertEqual(factory.configured_music_volume(), 0.5)

    def test_selects_supported_audio_and_ignores_other_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            track = root / "licensed-track.mp3"
            track.write_bytes(b"audio placeholder")
            (root / "notes.txt").write_text("not an audio file", encoding="utf-8")
            with patch.object(factory, "MUSIC_ROOT", root):
                self.assertEqual(factory.choose_music_track(), track)


if __name__ == "__main__":
    unittest.main()
