from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_clip_factory as editor


class EditingPerformanceTests(unittest.TestCase):
    def test_no_reaction_skips_expensive_short_source_analysis(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            source.touch()
            with (
                patch.object(editor, "OUTPUT_ROOT", root / "exports"),
                patch.object(editor, "ffprobe_duration", return_value=20.0),
                patch.object(editor, "extract_audio") as extract,
                patch.object(editor, "transcribe", return_value=(
                    [editor.SpeechSegment(0.0, 4.0, "We will drive to the next mission.")], [], "en",
                )),
                patch.object(editor, "read_audio_energy_profile") as energy,
                patch.object(editor, "scene_boundaries") as scenes,
                patch.object(editor, "ask_ollama_to_rank") as visual_review,
                patch.object(editor, "export_clip") as export,
            ):
                self.assertFalse(editor.process_twitch_clip(source, "creator", "short-1"))
            extract.assert_called_once()
            energy.assert_not_called()
            scenes.assert_not_called()
            visual_review.assert_not_called()
            export.assert_not_called()
            error = root / "exports" / "Twitch_creator_short-1" / "processing_error.txt"
            self.assertIn("no explicit streamer reaction", error.read_text())

    def test_shared_probe_exposes_video_dimensions_and_audio_presence(self):
        details = {"streams": [None, {"codec_type": "audio"}, {
            "codec_type": "video", "width": 1920, "height": 1080,
        }, {"codec_type": "video", "width": 640, "height": 480}]}
        with patch.object(editor, "probe_media", return_value=details) as probe:
            info = editor.read_render_source_info(Path("video.mp4"))
        probe.assert_called_once_with(Path("video.mp4"))
        self.assertEqual(info, editor.RenderSourceInfo(1920, 1080, True))
        with patch.object(editor, "probe_media", return_value={
            "streams": [{"codec_type": "video", "width": 0, "height": 1080}],
        }):
            self.assertIsNone(editor.read_render_source_info(Path("video.mp4")))

    def test_shared_probe_never_hides_cancellation(self):
        with patch.object(editor, "probe_media", side_effect=InterruptedError("cancelled")):
            with self.assertRaisesRegex(InterruptedError, "cancelled"):
                editor.read_render_source_info(Path("video.mp4"))

    def test_one_render_probe_for_multiple_verified_clips(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            source.touch()
            output = root / "exports"
            candidates = [
                editor.Candidate(i, start, start + 20.0, 80.0, 80.0, 80.0,
                                 "reaction", "No way!", ["streamer_reaction"], 4.0)
                for i, start in [(1, 1.0), (2, 52.0)]
            ]

            def accept_visual(rows, **_kwargs):
                for candidate in rows:
                    candidate.visual_category = "creator_reaction"
                    candidate.visual_confidence = 0.95
                    candidate.visual_reason = "The creator visibly reacts."

            def export(_video, _clip, _words, index, out_dir, **_kwargs):
                path = out_dir / f"SOE_clip_{index:02d}.mp4"
                path.touch()
                return path

            source_info = editor.RenderSourceInfo(1920, 1080, True)
            with (
                patch.object(editor, "OUTPUT_ROOT", output),
                patch.object(editor, "ffprobe_duration", return_value=90.0),
                patch.object(editor, "extract_audio"),
                patch.object(editor, "transcribe", return_value=([], [], "en")),
                patch.object(editor, "read_audio_energy_profile", return_value={}),
                patch.object(editor, "scene_boundaries", return_value=[]),
                patch.object(editor, "make_candidates", return_value=candidates),
                patch.object(editor, "ask_ollama_to_rank", side_effect=accept_visual) as reviewer,
                patch.object(editor, "apply_review_preferences"),
                patch("soe_facecam.detect_facecam_region", return_value={"x": 1}) as facecam,
                patch.object(editor, "read_render_source_info", return_value=source_info) as probe,
                patch.object(editor, "export_clip", side_effect=export) as render,
            ):
                self.assertTrue(editor.process_video(source, clip_count=2))
            reviewer.assert_called_once()
            self.assertEqual(facecam.call_count, 2)
            probe.assert_called_once_with(source)
            self.assertEqual(render.call_count, 2)
            self.assertTrue(all(call.kwargs["source_info"] is source_info for call in render.call_args_list))
            selected = json.loads((output / "source" / "selected_clips.json").read_text())
            self.assertEqual(len(selected), 2)
