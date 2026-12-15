"""In This Town mode: story checks, captions, Studio script, slate finding and rendering.

None of this touches SOE's GTA clipping code.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import unittest
import wave
from pathlib import Path

from soe_in_this_town import captions, project, recorder, render, story, studio, voice

BEATS = [
    {"line": "In this town, sleeping inside is deadly.", "shot": "aerial", "time": "night"},
    {"line": "Everyone drags their mattress onto the lawn at sunset.", "shot": "street", "time": "night"},
    {"line": "My mom says the houses get hungry after midnight.", "shot": "house", "time": "day"},
    {"line": "I never believed her.", "shot": "closeup", "time": "day"},
    {"line": "Then I fell asleep in my room by accident.", "shot": "bedroom", "time": "night"},
    {"line": "When I woke up, the door was gone.", "shot": "crowd", "time": "night"},
]
STORY = {"title": "In This Town, Sleeping Inside Is Deadly", "rule": "sleeping inside is deadly",
         "town_style": "suburb", "beats": BEATS}
HAS_FFMPEG = shutil.which("ffmpeg") is not None


def write_tone(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(voice.RATE)
        handle.writeframes(b"\x10\x00" * int(voice.RATE * seconds))


class StoryTests(unittest.TestCase):
    def test_accepts_a_good_story_and_cleans_it(self):
        raw = {**STORY, "beats": [{**b, "line": b["line"] + " https://example.com"} for b in BEATS]}
        result = story.validate_story(json.dumps(raw))
        self.assertEqual(result["town_style"], "suburb")
        self.assertEqual(len(result["beats"]), 6)
        self.assertNotIn("http", " ".join(b["line"] for b in result["beats"]))

    def test_fixes_unknown_shots_and_styles(self):
        raw = {**STORY, "town_style": "moon", "beats": [{**b, "shot": "drone", "time": "noon"} for b in BEATS]}
        result = story.validate_story(raw)
        self.assertEqual(result["town_style"], "suburb")
        self.assertTrue(all(b["shot"] in story.SHOTS and b["time"] == "day" for b in result["beats"]))

    def test_rejects_short_or_broken_answers(self):
        self.assertIsNone(story.validate_story({**STORY, "beats": BEATS[:2]}))
        self.assertIsNone(story.validate_story("not json"))
        self.assertIsNone(story.validate_story({**STORY, "rule": ""}))

    def test_retries_once_then_reports(self):
        answers = iter(["oops", json.dumps(STORY)])
        self.assertEqual(story.write_story("", lambda _: next(answers))["rule"], STORY["rule"])
        with self.assertRaises(RuntimeError):
            story.write_story("", lambda _: "oops")

    def test_edits_keep_each_line_with_its_shot(self):
        lines = "\n".join(b["line"] for b in BEATS).replace("I never believed her.", "I laughed at her.")
        edited = story.edit_story(STORY, lines, "New title")
        self.assertEqual(edited["title"], "New title")
        self.assertEqual(edited["beats"][3], {"line": "I laughed at her.", "shot": "closeup", "time": "day"})
        with self.assertRaises(ValueError):
            story.edit_story(STORY, "one line")


class CaptionTests(unittest.TestCase):
    def test_even_words_cover_each_line_in_order(self):
        words = captions.even_words(["one two three", "four five"], [2.0, 1.5], 0.3)
        self.assertEqual([w["word"] for w in words], ["one", "two", "three", "four", "five"])
        self.assertAlmostEqual(words[2]["end"], 1.7, places=5)
        self.assertAlmostEqual(words[3]["start"], 2.0, places=5)

    def test_one_word_per_caption_with_rule_words_in_yellow(self):
        words = captions.even_words([BEATS[0]["line"]], [3.0], 0.3)
        with tempfile.TemporaryDirectory() as tmp:
            text = captions.write_ass(words, STORY["rule"], Path(tmp) / "c.ass").read_text(encoding="utf-8")
        events = [line for line in text.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(len(events), 7)
        self.assertIn(captions.YELLOW + "&\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)}SLEEPING", text)
        self.assertIn(captions.WHITE + "&\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)}TOWN,", text)
        self.assertEqual(captions._ass_time(3725.5), "1:02:05.50")


class StudioScriptTests(unittest.TestCase):
    def test_script_carries_the_town_builder_plan_and_director(self):
        plan = studio.build_plan(STORY, [3.2, 4, 3.5, 2.1, 3.3, 2.8], 42)
        self.assertEqual([s["shot"] for s in plan["shots"]], [b["shot"] for b in BEATS])
        script = studio.build_script(plan)
        self.assertIn("TOWN_BUILDER_TEST = true", script)
        self.assertIn("function TB.build", script)
        self.assertIn('"seed": 42', script)
        self.assertIn("Color3.fromRGB(255, 0, 255)", script)
        self.assertNotIn("SLATE_R", script)

    def test_long_strings_cannot_be_closed_by_their_text(self):
        self.assertEqual(studio.long_string("a]=]b"), "[==[\na]=]b]==]")


class VoiceTests(unittest.TestCase):
    def test_joined_lines_report_each_length_with_its_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts = [Path(tmp) / "a.wav", Path(tmp) / "b.wav"]
            write_tone(parts[0], 1.0)
            write_tone(parts[1], 2.0)
            lengths = voice.join_lines(parts, Path(tmp) / "all.wav", 0.3)
            self.assertEqual([round(x, 2) for x in lengths], [1.3, 2.3])
            self.assertAlmostEqual(voice.wav_seconds(Path(tmp) / "all.wav"), 3.6, places=2)

    def test_kokoro_needs_its_downloaded_model(self):
        original = voice.KOKORO_DIR
        try:
            voice.KOKORO_DIR = Path(tempfile.mkdtemp())
            self.assertFalse(voice.kokoro_ready())
            self.assertFalse(voice.voice_status()["kokoro_ready"])
        finally:
            voice.KOKORO_DIR = original


class RenderTests(unittest.TestCase):
    def test_vertical_crop_is_centred_even_and_inside_the_view(self):
        cw, ch, x, y = render.vertical_crop({"x": 301, "y": 121, "w": 1279, "h": 719})
        self.assertEqual((cw % 2, ch % 2), (0, 0))
        self.assertLessEqual(cw / ch, 9 / 16 + 0.01)
        self.assertTrue(301 <= x and x + cw <= 301 + 1279 and 121 <= y and y + ch <= 121 + 719)

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg is not installed")
    def test_finds_the_slate_and_renders_a_vertical_short(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            recording = work / "recording.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=960x540:r=30:d=6",
                "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=6",
                "-f", "lavfi", "-i", "color=c=0xFF00FF:s=640x360:r=30:d=1",
                "-filter_complex", "[0][1]overlay=160:90[a];[a][2]overlay=160:90:enable='between(t,1,2)'",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(recording)], check=True)
            view = recorder.find_slate(recording)
            self.assertAlmostEqual(view["start"], 2.0, delta=0.1)
            self.assertAlmostEqual(view["x"], 164, delta=8)
            self.assertAlmostEqual(view["w"], 632, delta=12)
            write_tone(work / "narration.wav", 3.0)
            captions.write_ass(captions.even_words(["sleeping inside is deadly"], [3.0], 0.3),
                               "sleeping inside", work / "captions.ass")
            out = render.render(work, recording, work / "out.mp4", view, 3.0)
            probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height", "-of", "csv=p=0", str(out)],
                                   capture_output=True, text=True, check=True)
            self.assertEqual(probe.stdout.strip(), "1080,1920")

    @unittest.skipUnless(HAS_FFMPEG, "ffmpeg is not installed")
    def test_no_slate_gives_a_clear_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            recording = Path(tmp) / "r.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1",
                            "-pix_fmt", "yuv420p", str(recording)], check=True)
            with self.assertRaisesRegex(RuntimeError, "magenta slate"):
                recorder.find_slate(recording)


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.original = project.ROOT_DIR
        project.ROOT_DIR = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(project.ROOT_DIR, ignore_errors=True)
        project.ROOT_DIR = self.original
        project._job.update(state="idle", step="", message="", progress=0)

    def wait(self):
        for _ in range(200):
            if project.status()["job"]["state"] != "running":
                break
            time.sleep(0.05)
        return project.status()

    def test_story_step_makes_a_project_and_edits_save(self):
        self.assertTrue(project.start_story("sleeping", "beach", ask=lambda _: json.dumps(STORY)))
        status = self.wait()
        self.assertEqual(status["job"]["state"], "done")
        self.assertEqual(status["project"]["story"]["town_style"], "beach")
        code, body = project.handle_post("/api/in-this-town/story/save",
                                         {"lines": "\n".join(b["line"] for b in BEATS[:5])})
        self.assertEqual(code, 200)
        self.assertEqual(len(body["project"]["story"]["beats"]), 5)

    def test_steps_refuse_to_run_out_of_order(self):
        self.assertEqual(project.handle_post("/api/in-this-town/voice", {})[0], 400)
        self.assertEqual(project.handle_post("/api/in-this-town/record", {})[0], 400)
        self.assertEqual(project.handle_get("/api/in-this-town/script")[0], 409)
        self.assertEqual(project.handle_post("/api/in-this-town/voice-model", {})[0], 400)

    def test_media_ids_cannot_leave_the_projects_folder(self):
        for bad in ("itt-../../secret", "itt-", "clip_01", "itt-20261214-000000-a/../../x"):
            self.assertIsNone(project.find_video(bad))


if __name__ == "__main__":
    unittest.main()
