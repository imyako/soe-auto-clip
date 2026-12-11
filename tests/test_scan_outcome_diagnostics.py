from __future__ import annotations

import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soe_clip_factory as editor
import soe_twitch_auto_ingest as server


class ScanOutcomeDiagnosticsTests(unittest.TestCase):
    def test_found_but_archived_is_explained_without_downloading(self) -> None:
        original_state = dict(server.STATE)
        try:
            with (
                tempfile.TemporaryDirectory() as temporary,
                patch.object(server, "inspect_visual_ai", return_value={"ready": True}),
                patch.object(server, "discover_youtube_videos", return_value=[{"external_id": "old"}]),
                patch.object(server, "download_youtube_video") as download,
                patch.object(server, "discover_twitch_clips", return_value=[]),
                patch.object(server, "update_reference_feed"),
                patch.object(server, "update_youtube_reference_feed"),
                patch.object(server, "load_youtube_archive", return_value={"old"}),
                patch.object(server, "load_twitch_clip_archive", return_value=set()),
                patch("soe_learning.record_scan_observations", return_value={
                    "candidates_observed": 1, "features_observed": 0, "scan_count": 1,
                }),
                patch("soe_learning.personalize_scan_candidates", side_effect=lambda items: items),
                patch.object(server, "save_json"),
            ):
                with patch.object(server, "CANCEL_FILE", Path(temporary) / "cancel.flag"):
                    server.scan_and_process()
            download.assert_not_called()
            self.assertEqual(server.STATE["status"], "complete")
            self.assertEqual(server.STATE["found"], 1)
            self.assertEqual(server.STATE["youtube_discovery_diagnostics"]["already_processed"], 1)
            self.assertEqual(server.STATE["youtube_discovery_diagnostics"]["queued_for_download"], 0)
            self.assertIn("already edited", " ".join(server.STATE["errors"]))
        finally:
            with server.LOCK:
                server.STATE.clear()
                server.STATE.update(original_state)

    def test_vision_service_outage_is_not_reported_as_no_reactions(self) -> None:
        candidate = editor.Candidate(
            index=1, start=0, end=45, heuristic_score=70, ai_score=None,
            final_score=70, reason="reaction", transcript="No way!", style_tags=["streamer_reaction"],
            audio_score=6,
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "yt-reaction.mp4"
            source.write_bytes(b"test source")
            output = root / "clips"
            with (
                patch.object(editor, "OUTPUT_ROOT", output),
                patch.object(editor, "ffprobe_duration", return_value=120.0),
                patch.object(editor, "extract_audio"),
                patch.object(editor, "transcribe", return_value=([], [], "en")),
                patch.object(editor, "read_audio_energy_profile", return_value={}),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "make_candidates", return_value=[candidate]),
                patch.object(editor, "build_candidate_visual_contact_sheet", return_value=("ZmFrZQ==", [1])),
                patch.object(editor, "_post_ollama_request", side_effect=urllib.error.URLError("Connection refused")),
                patch.object(editor, "export_clip") as export,
            ):
                self.assertFalse(editor.process_video(source))
            export.assert_not_called()
            failure = (output / "yt-reaction" / "processing_error.txt").read_text(encoding="utf-8")
        self.assertIn("visual review was unavailable", failure)
        self.assertIn("Connection refused", failure)
        self.assertNotIn("No verified creator reactions were found", failure)
