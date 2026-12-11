from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend
from soe_app import repair_legacy_clip_manifest_paths


class GTA6FocusTests(unittest.TestCase):
    def test_gta_v_only_titles_are_rejected(self) -> None:
        self.assertFalse(backend.is_gta6_candidate_title("GTA 5 RP funniest moments"))
        self.assertFalse(backend.is_gta6_candidate_title("Grand Theft Auto V police chase"))

    def test_gta_vi_titles_are_kept(self) -> None:
        self.assertTrue(backend.is_gta6_candidate_title("GTA 6 streamer reaction"))
        self.assertTrue(backend.is_gta6_candidate_title("Grand Theft Auto VI gameplay"))
        self.assertTrue(backend.is_gta6_candidate_title("GTA 6 vs GTA 5 comparison"))

    def test_ambiguous_titles_are_rejected(self) -> None:
        self.assertFalse(backend.is_gta6_candidate_title("The most unexpected ending"))


class ReferenceFeedCleanupTests(unittest.TestCase):
    def test_cached_gta_v_entries_are_removed_on_startup_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            reference_file = Path(folder) / "reference_videos.json"
            reference_file.write_text(
                json.dumps([
                    {"id": "youtube:old-v", "platform": "YouTube", "title": "GTA 5 RP"},
                    {"id": "youtube:new-vi", "platform": "YouTube", "title": "GTA 6 gameplay"},
                    {"id": "twitch:old-v", "platform": "Twitch", "description": "Grand Theft Auto V clip"},
                ]),
                encoding="utf-8",
            )
            with patch.object(backend, "REFERENCE_FILE", reference_file):
                backend.update_youtube_reference_feed([])
            remaining = json.loads(reference_file.read_text(encoding="utf-8"))
            self.assertEqual([item["id"] for item in remaining], ["youtube:new-vi"])


class LegacyClipMigrationTests(unittest.TestCase):
    def test_old_absolute_manifest_paths_are_rewritten_after_move(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            legacy = root / "appdata" / "clips"
            clips = root / "Videos" / "clips"
            old_batch = legacy / "GTA6_creator"
            new_batch = clips / "GTA6_creator"
            old_batch.mkdir(parents=True)
            new_batch.mkdir(parents=True)
            old_video = old_batch / "finished.mp4"
            new_video = new_batch / "finished.mp4"
            new_video.write_bytes(b"video-data")
            (new_batch / "selected_clips.json").write_text(
                json.dumps([{"clip_id": "migrated-123", "file": str(old_video)}]),
                encoding="utf-8",
            )
            repaired = repair_legacy_clip_manifest_paths(legacy, clips)
            manifest = json.loads((new_batch / "selected_clips.json").read_text(encoding="utf-8"))
            self.assertEqual(repaired, 1)
            self.assertEqual(Path(manifest[0]["file"]), new_video.resolve())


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
