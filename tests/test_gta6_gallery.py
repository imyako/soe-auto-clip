from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend


class GTA6FocusTests(unittest.TestCase):
    def test_gta_v_only_titles_are_rejected(self) -> None:
        self.assertFalse(backend.is_gta6_candidate_title("GTA 5 RP funniest moments"))
        self.assertFalse(backend.is_gta6_candidate_title("Grand Theft Auto V police chase"))

    def test_gta_vi_titles_are_kept(self) -> None:
        self.assertTrue(backend.is_gta6_candidate_title("GTA 6 streamer reaction"))
        self.assertTrue(backend.is_gta6_candidate_title("Grand Theft Auto VI gameplay"))
        self.assertTrue(backend.is_gta6_candidate_title("GTA 6 vs GTA 5 comparison"))

    def test_generic_title_from_gta6_specific_search_is_not_rejected(self) -> None:
        self.assertTrue(backend.is_gta6_candidate_title("The most unexpected ending"))


class ClipGalleryTests(unittest.TestCase):
    def test_finds_media_file_for_in_app_preview(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clips = root / "clips"
            batch = clips / "GTA6_creator"
            batch.mkdir(parents=True)
            video = batch / "finished.mp4"
            video.write_bytes(b"video-data")
            (batch / "selected_clips.json").write_text(
                json.dumps([{"clip_id": "preview-123", "file": str(video)}]),
                encoding="utf-8",
            )
            with patch.object(backend, "CLIPS_ROOT", clips):
                result = backend.find_output_clip("preview-123")
            self.assertIsNotNone(result)
            self.assertEqual(Path(result["file_path"]), video.resolve())

    def test_gallery_will_not_serve_files_outside_clips_folder(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clips = root / "clips"
            batch = clips / "GTA6_creator"
            batch.mkdir(parents=True)
            outside = root / "private.mp4"
            outside.write_bytes(b"private-data")
            (batch / "selected_clips.json").write_text(
                json.dumps([{"clip_id": "outside-123", "file": str(outside)}]),
                encoding="utf-8",
            )
            with patch.object(backend, "CLIPS_ROOT", clips):
                result = backend.find_output_clip("outside-123")
            self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
