from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as factory


class MusicSelectionTests(unittest.TestCase):
    def test_no_tracks_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(factory, "MUSIC_ROOT", Path(folder)):
                self.assertIsNone(factory.choose_music_track())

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
