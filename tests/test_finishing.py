import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import soe_finishing as finishing  # noqa: E402


def words_from(script):
    """[(start, text), ...] -> word dicts spaced 0.3s apart inside each line."""
    out = []
    for start, text in script:
        t = start
        for token in text.split():
            out.append({"start": round(t, 2), "end": round(t + 0.25, 2), "word": token})
            t += 0.3
    return out


# A 45s scan window starting at 100s. Setup at ~110s, reaction at ~117s.
SCRIPT = [
    (101.0, "okay so we are just driving around."),
    (104.0, "nothing much going on here."),
    (110.0, "wait is that a pigeon on the car?"),
    (113.0, "I am going to hit it."),
    (117.0, "no way what just happened."),
    (119.5, "bro the whole car flipped."),
    (124.0, "anyway let us keep going."),
    (130.0, "time to find the next mission."),
    (138.0, "this road is long."),
]
WORDS = words_from(SCRIPT)


def relative_markers(start, end):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from soe_clip_factory import reaction_timeline_markers
    return reaction_timeline_markers(WORDS, start, end)


class FitMomentTests(unittest.TestCase):
    def test_fits_fixed_window_to_setup_reaction_and_breath(self):
        markers = relative_markers(100.0, 145.0)
        fit = finishing.fit_moment(100.0, 145.0, WORDS, markers, 600.0)
        self.assertTrue(fit.changed)
        # Opens on the setup line ("wait is that a pigeon"), not the dull drive.
        self.assertAlmostEqual(fit.start, 109.85, places=2)
        # Ends after the follow-up reaction line, not 25 seconds later.
        self.assertGreater(fit.end, 121.0)
        self.assertLess(fit.end, 122.5)
        self.assertIn("fitted to the moment", fit.note)

    def test_leaves_window_alone_without_a_reaction(self):
        fit = finishing.fit_moment(100.0, 145.0, WORDS, [], 600.0)
        self.assertFalse(fit.changed)
        self.assertEqual((fit.start, fit.end), (100.0, 145.0))

    def test_never_exceeds_the_maximum_length(self):
        markers = relative_markers(100.0, 145.0)
        fit = finishing.fit_moment(100.0, 145.0, WORDS, markers, 600.0)
        self.assertLessEqual(fit.end - fit.start, finishing.MAX_MOMENT_SECONDS + 1.0)
        self.assertGreaterEqual(fit.end - fit.start, finishing.MIN_MOMENT_SECONDS)

    def test_loudest_reaction_is_the_peak(self):
        markers = [{"start": 2.0, "end": 2.5, "phrase": "no way"}, {"start": 9.0, "end": 9.5, "phrase": "lets go"}]
        rms = [1.0] * 20
        rms[9] = 50.0
        self.assertEqual(finishing.peak_marker(markers, 0.0, {"rms": rms})["phrase"], "lets go")
        self.assertEqual(finishing.peak_marker(markers, 0.0, None)["phrase"], "no way")


class DeadAirTests(unittest.TestCase):
    def test_cuts_only_gaps_that_are_wordless_and_silent(self):
        words = words_from([(0.5, "hello there friend"), (5.0, "back again now"), (9.0, "loud part here")])
        # Silent from 1.4s to 4.9s; the 6s-8.9s gap is loud gameplay (no silence).
        pieces = finishing.keep_segments(0.0, 14.0, words, [(1.4, 4.9)])
        self.assertEqual(len(pieces), 2)
        self.assertAlmostEqual(pieces[0][1], 1.65, places=2)
        self.assertAlmostEqual(pieces[1][0], 4.65, places=2)
        self.assertAlmostEqual(finishing.output_length(pieces), 11.0, places=2)

    def test_protected_reaction_is_never_cut(self):
        words = words_from([(0.5, "hello there friend"), (5.0, "back again now")])
        pieces = finishing.keep_segments(0.0, 8.0, words, [(1.4, 4.9)], protect=[(3.0, 4.0)])
        self.assertTrue(any(left <= 3.0 and right >= 4.0 for left, right in pieces), pieces)

    def test_pause_touching_a_reaction_is_shortened_not_kept(self):
        words = words_from([(0.5, "a b"), (6.0, "no way")])
        pieces = finishing.keep_segments(0.0, 12.0, words, [(1.2, 6.0)], protect=[(5.5, 8.0)])
        self.assertEqual(len(pieces), 2)
        self.assertLessEqual(pieces[1][0], 5.5)
        self.assertGreater(12.0 - finishing.output_length(pieces), 2.5)

    def test_cut_budget_caps_removed_time(self):
        words = words_from([(0.5, "a b"), (9.5, "c d")])
        pieces = finishing.keep_segments(0.0, 11.0, words, [(1.2, 9.4)])
        removed = 11.0 - finishing.output_length(pieces)
        # The pause is longer than the budget, so it is trimmed to the budget, not skipped.
        self.assertAlmostEqual(removed, 11.0 * finishing.MAX_CUT_SHARE, places=3)
        self.assertEqual(pieces[0][0], 0.0)

    def test_remap_drops_cut_words_and_shifts_later_ones(self):
        pieces = [(0.0, 2.0), (4.0, 6.0)]
        self.assertEqual(finishing.remap_time(1.0, pieces), 1.0)
        self.assertIsNone(finishing.remap_time(3.0, pieces))
        self.assertEqual(finishing.remap_time(5.0, pieces), 3.0)
        mapped = finishing.remap_words(
            [{"start": 10.5, "end": 10.8, "word": "a"}, {"start": 14.5, "end": 14.8, "word": "b"}], 10.0, pieces
        )
        self.assertEqual([(w["start"], w["word"]) for w in mapped], [(10.5, "a"), (12.5, "b")])

    def test_parses_ffmpeg_silencedetect_log(self):
        log = "[silencedetect @ 0x1] silence_start: 1.5\n[silencedetect @ 0x1] silence_end: 3.25 | silence_duration: 1.75\n"
        self.assertEqual(finishing.parse_silences(log), [(1.5, 3.25)])

    def test_cut_filter_joins_pieces(self):
        graph = finishing.cut_filter([(0.0, 1.0), (2.0, 3.0)], with_audio=True)
        self.assertIn("concat=n=2:v=1:a=1[cv][ca]", graph)
        self.assertEqual(finishing.cut_filter([(0.0, 3.0)], with_audio=False), "[0:v]null[cv]")


class PunchAndCaptionTests(unittest.TestCase):
    def test_punch_filter_is_off_without_a_peak(self):
        self.assertEqual(finishing.punch_scale_filter(None), "null")

    def test_punch_filter_scales_per_frame_and_recrops(self):
        graph = finishing.punch_scale_filter(4.0)
        self.assertIn("eval=frame", graph)
        self.assertTrue(graph.endswith("crop=1080:1920"))
        self.assertNotIn(",t", graph.split("eval")[0].replace("\\,", ""))

    def test_write_ass_emphasises_reaction_words(self):
        from soe_clip_factory import Candidate, write_ass
        clip = Candidate(1, 10.0, 14.0, 50, None, 50, "", "", [], 0)
        words = [{"start": 10.2, "end": 10.5, "word": "no"}, {"start": 10.6, "end": 10.9, "word": "way"},
                 {"start": 11.0, "end": 11.3, "word": "bro"}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "c.ass"
            write_ass(words, clip, path, emphasis=[(0.2, 0.9)])
            text = path.read_text(encoding="utf-8-sig")
        self.assertIn(finishing.EMPHASIS_COLOUR, text)
        self.assertGreaterEqual(text.count("\\fscx112"), 2)
        self.assertNotIn("bro{\\r}", text)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
class RenderTests(unittest.TestCase):
    """Render a real clip through export_clip with automatic finishing."""

    def test_export_removes_dead_air_and_keeps_captions_in_sync(self):
        for music_mode in ("shorts_library", "original"):
            with self.subTest(music_mode=music_mode):
                self._render(music_mode)

    def _render(self, music_mode):
        import soe_clip_factory as factory
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            # 20s of video; audio is a tone except a silent stretch from 6s to 11s.
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=20",
                "-f", "lavfi", "-i", "sine=f=220:d=20",
                "-filter_complex", "[1:a]volume='if(between(t,6,11),0,0.5)':eval=frame[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-shortest", str(source),
            ], check=True)
            words = words_from([(1.0, "okay watch this one."), (3.0, "here it comes now."),
                                (12.0, "no way what just happened."), (15.0, "that was insane bro.")])
            clip = factory.Candidate(1, 0.0, 18.0, 60, None, 60, "test", "", ["streamer_reaction"], 5)
            with mock.patch.object(factory, "source_has_burned_in_captions", return_value=False), \
                 mock.patch.object(factory, "configured_music_mode", return_value=music_mode), \
                 mock.patch.object(factory, "hardware_video_encoder",
                                   return_value=("-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"),
                                   create=True), \
                 mock.patch.object(factory, "verify_full_media_decode", return_value=None):
                output = factory.export_clip(source, clip, words, 1, root)
            import json
            recipe = json.loads(output.with_suffix(".render.json").read_text())["edit_recipe"]
            finish = recipe["finishing"]
            self.assertGreater(finish["dead_air_removed_seconds"], 3.0)
            self.assertIsNotNone(finish["punch_in_at_seconds"])
            duration = float(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(output)],
                capture_output=True, text=True, check=True).stdout)
            self.assertAlmostEqual(duration, 18.0 - finish["dead_air_removed_seconds"], delta=0.3)
            srt = (root / "clip_01.srt").read_text(encoding="utf-8")
            # "no" was spoken at 12.0s in the source; after the cut it plays earlier.
            self.assertIn("no way", srt.lower())
            self.assertNotIn("00:00:12", srt)


if __name__ == "__main__":
    unittest.main()
