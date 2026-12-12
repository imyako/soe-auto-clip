from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import soe_clip_factory as editor
import soe_twitch_auto_ingest as server

VIDEO_ID = "Sq13kInLo_9"
CANONICAL_URL = "https://www.youtube.com/watch?v=" + VIDEO_ID
DIRECT_PATH = "/api/youtube/edit-exact"
EXACT_METADATA = server.inspect_exact_youtube_source
REAL_DURATION = editor.ffprobe_duration


class ExactYouTubeEditTests(unittest.TestCase):
    def setUp(self):
        original = dict(server.STATE)
        self.addCleanup(self.restore_state, original)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.http = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), server.Handler))
        self.enterContext(patch.object(server, "PORT", self.http.server_port))
        for attr, filename in (
            ("STATUS_FILE", "status.json"), ("CANCEL_FILE", "cancel"), ("CLIPS_ROOT", "clips"),
            ("YT_DOWNLOAD_ROOT", "downloads"), ("UPLOAD_QUEUE_DIR", "uploads"),
        ):
            self.enterContext(patch.object(server, attr, self.root / filename))
        self.enterContext(patch.object(server, "inspect_visual_ai", return_value={"ready": True}))
        self.discover_yt = self.enterContext(patch.object(server, "discover_youtube_videos"))
        self.discover_twitch = self.enterContext(patch.object(server, "discover_twitch_clips"))
        self.source = self.root / (VIDEO_ID + ".mp4")
        self.source.write_bytes(b"test")
        self.metadata = self.enterContext(patch.object(server, "inspect_exact_youtube_source", return_value=None))
        self.fetch = self.enterContext(patch.object(server, "download_youtube_video", return_value=self.source))
        self.duration = self.enterContext(patch.object(editor, "ffprobe_duration", return_value=180.0))
        self.process = self.enterContext(patch.object(editor, "process_video"))
        self.short = self.enterContext(patch.object(editor, "process_twitch_clip"))
        self.addCleanup(self.wait_for_worker)

    def wait_for_worker(self):
        if server.SCAN_MUTEX.locked():
            server.CANCEL_FILE.touch()
            self.assertTrue(server.SCAN_FINISHED.wait(3))

    @staticmethod
    def restore_state(original):
        with server.LOCK:
            server.STATE.clear()
            server.STATE.update(original)

    def post(self, path, payload, origin=None):
        with patch.object(self.http, "timeout", .5):
            thread = threading.Thread(target=self.http.handle_request, daemon=True)
            thread.start()
            headers = {"Content-Type": "application/json"}
            if origin is not None:
                headers["Origin"] = origin
            request = Request(f"http://127.0.0.1:{self.http.server_port}{path}",
                              data=json.dumps(payload).encode(), headers=headers, method="POST")
            try:
                try:
                    response = urlopen(request, timeout=3)
                except HTTPError as failure:
                    response = failure
                with response:
                    return response.code, json.loads(response.read())
            finally:
                thread.join(timeout=3)

    def assert_no_discovery(self):
        self.discover_yt.assert_not_called()
        self.discover_twitch.assert_not_called()
        self.assertFalse(list((self.root / "uploads").glob("*.json")))

    def test_normalizes_exact_single_id_and_rejects_untrusted_websites_and_limits(self):
        for value in (
            CANONICAL_URL + "&list=whatever&index=5",
            "https://youtu.be/" + VIDEO_ID + "?si=tracking",
            "http://m.youtube.com/shorts/" + VIDEO_ID,
        ):
            self.assertEqual(server.parse_direct_youtube_link(value), (VIDEO_ID, CANONICAL_URL))
        for url in (
            "https://www.youtube.com.evil.invalid/watch?v=" + VIDEO_ID,
            "https://www.youtube.com@evil.invalid/watch?v=" + VIDEO_ID,
            "https://www.youtube.com:443/watch?v=" + VIDEO_ID,
            "https://www.youtube.com/playlist?list=first",
            CANONICAL_URL + "&v=abcdefghijk",
            "https://youtube.com/live/" + VIDEO_ID,
            "https://youtu.be/" + VIDEO_ID + "/extra",
            "\n" + CANONICAL_URL,
        ):
            with self.subTest(url=url):
                self.assertEqual(self.post(DIRECT_PATH, {"url": url})[0], 400)
        for limit in (False, "3", 6, 0):
            self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL, "limit": limit})[0], 400)
        self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL}, origin="https://evil.invalid")[0], 403)
        self.metadata.assert_not_called()
        self.fetch.assert_not_called()
        self.process.assert_not_called()
        self.assert_no_discovery()

    def test_exact_long_job_counts_real_manifest_entries_and_never_queues_even_on_later_scan(self):
        def create_two(_video, *, output_dir, source_metadata, clip_count, **options):
            self.assertEqual(clip_count, 4)
            records = []
            for index in range(2):
                output = output_dir / f"SOE_clip_{index+1:02d}.mp4"
                output.write_bytes(b"fixture rendered clip")
                records.append({"file": str(output), "source": source_metadata})
            (output_dir / "selected_clips.json").write_text(json.dumps(records), encoding="utf-8")
            return True

        self.process.side_effect = create_two
        previous = server.CLIPS_ROOT / VIDEO_ID / "SOE_clip_01.mp4"
        previous.parent.mkdir(parents=True)
        previous.write_bytes(b"already approved")
        status, body = self.post(DIRECT_PATH, {"url": "https://youtu.be/" + VIDEO_ID, "limit": 4})
        self.assertEqual((status, body["video_id"], body["limit"]), (202, VIDEO_ID, 4))
        self.assertTrue(server.SCAN_FINISHED.wait(3))
        self.fetch.assert_called_once_with({"external_id": VIDEO_ID, "url": CANONICAL_URL}, exact_public=True)
        self.assertEqual(self.process.call_args.args, (self.source,))
        self.assertEqual(self.process.call_args.kwargs["source_metadata"]["video_id"], VIDEO_ID)
        self.assertEqual(server.STATE["status"], "complete")
        self.assertEqual(server.STATE["processed"], 2)
        self.assertIn("Nothing was uploaded", server.STATE["message"])
        self.assertEqual(previous.read_bytes(), b"already approved")
        self.short.assert_not_called()
        with patch.object(server, "configured_shorts_music_mode", return_value="original"):
            self.assertEqual(server.enqueue_processed_outputs("YouTube", VIDEO_ID, CANONICAL_URL, "test"), 0)
        self.assert_no_discovery()

    def test_opt_in_irl_exact_link_caps_one_and_remains_local_only(self):
        import soe_streamer_irl as irl

        def create_one(video, output, *, source_metadata):
            self.assertEqual(video, self.source)
            exported = output / "SOE_clip_01.mp4"
            exported.write_bytes(b"fixture rendered clip")
            (output / "selected_clips.json").write_text(json.dumps([
                {"file": str(exported), "start": 12, "end": 44, "source": source_metadata},
            ]))
            return exported

        with patch.object(irl, "export_automatic_journey", side_effect=create_one) as apply:
            status, result = self.post(DIRECT_PATH, {"url": CANONICAL_URL, "profile": "streamer_irl", "limit": 4})
            self.assertEqual((status, result["limit"]), (202, 1))
            self.assertTrue(server.SCAN_FINISHED.wait(3))
        apply.assert_called_once()
        self.process.assert_not_called()
        self.short.assert_not_called()
        self.assertEqual(server.STATE["direct_source"]["profile"], "streamer_irl")
        self.assertEqual(server.STATE["processed"], 1)
        self.assert_no_discovery()

    def test_content_decline_is_not_download_or_runtime_failure(self):
        self.process.return_value = editor.ContentRejection.NO_VERIFIED_REACTION
        self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL})[0], 202)
        self.assertTrue(server.SCAN_FINISHED.wait(3))
        self.assertEqual(server.STATE["status"], "complete")
        self.assertIn("No verified creator-reaction clips", server.STATE["message"])
        self.assertEqual(server.STATE["processed"], 0)
        self.fetch.side_effect = RuntimeError("Public source unavailable")
        self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL})[0], 202)
        self.assertTrue(server.SCAN_FINISHED.wait(3))
        self.assertEqual(server.STATE["status"], "error")
        self.assertIn("retrieve that exact public YouTube video", server.STATE["message"])
        self.assertEqual(server.STATE["errors"], ["Public source unavailable"])
        self.process.assert_called_once()
        self.assert_no_discovery()

    def test_long_replay_and_live_are_rejected_before_download_or_edit(self):
        self.metadata.side_effect = EXACT_METADATA
        for live_status, duration, explanation in (
            ("was_live", 14640, "4h 04m"),
            ("is_live", None, "live now"),
            ("is_upcoming", None, "not started"),
            ("post_live", None, "preparing the replay"),
        ):
            with self.subTest(live_status=live_status), \
                patch.object(server, "yt_dlp_command", return_value=["yt-dlp"]), \
                patch.object(server, "youtube_runtime_args", return_value=["--js-runtimes", "deno:fake"]), \
                patch.object(server, "run_cancellable", return_value=subprocess.CompletedProcess(
                    [], 0, stdout=json.dumps({"id": VIDEO_ID, "live_status": live_status, "duration": duration}),
                    stderr="",
                )) as query:
                self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL})[0], 202)
                self.assertTrue(server.SCAN_FINISHED.wait(3))
                self.assertEqual(server.STATE["status"], "error")
                self.assertIn(explanation, server.STATE["errors"][0])
                self.assertEqual(server.STATE["downloaded"], 0)
                self.assertIn("--skip-download", query.call_args.args[0])
                self.assertEqual(query.call_args.args[0][-1], CANONICAL_URL)
        self.fetch.assert_not_called()
        self.process.assert_not_called()
        self.assert_no_discovery()

    def test_rejects_unbounded_or_incomplete_range_at_route(self):
        for fields in (
            {"start_seconds": 30}, {"start_seconds": 30, "end_seconds": 700},
            {"start_seconds": -5, "end_seconds": 30}, {"start_seconds": True, "end_seconds": 30},
            {"start_seconds": 8, "end_seconds": 10},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL, **fields})[0], 400)
        self.metadata.assert_not_called()
        self.fetch.assert_not_called()

    def test_real_local_section_through_route_never_falls_back_and_preserves_source_offset(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg or not shutil.which("ffprobe"):
            self.skipTest("FFmpeg/ffprobe unavailable")
        container = self.root / "fixture-with-two-colors.mp4"
        subprocess.run([
            ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=160x90:rate=12:duration=2",
            "-f", "lavfi", "-i", "color=blue:size=160x90:rate=12:duration=10",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", str(container),
        ], check=True, capture_output=True, timeout=20)
        self.metadata.side_effect = EXACT_METADATA
        self.duration.side_effect = REAL_DURATION
        commands = []
        extracted = []

        def fake_provider(command, *, timeout):
            commands.append(command)
            if "--skip-download" in command:
                return subprocess.CompletedProcess([], 0, stdout=json.dumps({
                    "id": VIDEO_ID, "live_status": "was_live", "duration": 12, "availability": "public",
                }), stderr="")
            self.assertEqual(command[command.index("--download-sections")+1], "*2-12")
            self.assertIn("--force-keyframes-at-cuts", command)
            self.assertIn("ffmpeg_o:-fs 300000000", command)
            output = Path(command[command.index("--output")+1].replace("%(ext)s", "mp4"))
            subprocess.run([
                ffmpeg, "-v", "error", "-y", "-ss", "2", "-i", str(container), "-t", "10",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(output),
            ], check=True, capture_output=True, timeout=20)
            extracted.append(output)
            return subprocess.CompletedProcess([], 0, stdout=str(output), stderr="")

        def accept_section(video, creator, clip_id, url, *, output_dir, **_):
            self.assertEqual((creator, clip_id, url), ("YouTube", VIDEO_ID, CANONICAL_URL))
            pixels = subprocess.run([
                ffmpeg, "-v", "error", "-i", str(video), "-frames:v", "1",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ], check=True, capture_output=True, timeout=15).stdout
            r, _g, b = pixels[:3]
            self.assertGreater(b, r + 100)  # begin in blue, not the original replay's red start
            clip = output_dir / "SOE_clip_01.mp4"
            clip.write_bytes(b"synthetic accepted export")
            (output_dir / "selected_clips.json").write_text(json.dumps([
                {"file": str(clip), "start": 1.25, "end": 8.75},
            ]))
            return True

        self.short.side_effect = accept_section
        with (
            patch.object(server, "yt_dlp_command", return_value=["yt-dlp"]),
            patch.object(server, "youtube_runtime_args", return_value=["--js-runtimes", "deno:fake"]),
            patch.object(server, "run_cancellable", side_effect=fake_provider),
        ):
            status, _ = self.post(DIRECT_PATH, {"url": CANONICAL_URL, "start_seconds": 2, "end_seconds": 21})
            self.assertEqual(status, 202)
            self.assertTrue(server.SCAN_FINISHED.wait(5))
        self.assertEqual(server.STATE["status"], "complete", server.STATE.get("errors"))
        self.assertEqual(server.STATE["processed"], 1)
        self.assertEqual(server.STATE["direct_source"]["section_end_seconds"], 12)
        paths = list(server.CLIPS_ROOT.rglob("selected_clips.json"))
        self.assertEqual(len(paths), 1)
        command1, command2 = commands
        self.assertEqual((command1[-1], command2[-1]), (CANONICAL_URL, CANONICAL_URL))
        self.assertTrue(extracted)
        self.assertFalse(extracted[0].exists())
        record, = json.loads(paths[0].read_text())
        self.assertEqual((record["start"], record["end"]), (1.25, 8.75))
        self.assertEqual((record["source_video_start_seconds"], record["source_video_end_seconds"]), (3.25, 10.75))
        self.fetch.assert_not_called()
        self.assert_no_discovery()

    def test_range_live_and_failure_never_call_full_download(self):
        for probe, expected in (
            (RuntimeError("This video is live now."), "live now"),
            ((600, 700), "SOE did not try the full video"),
        ):
            with self.subTest(probe=probe):
                self.metadata.side_effect = [probe]
                with (
                    patch.object(server, "yt_dlp_command", return_value=["yt-dlp"]),
                    patch.object(server, "youtube_runtime_args", return_value=["--js-runtimes", "deno:fake"]),
                    patch.object(server, "run_cancellable", return_value=subprocess.CompletedProcess(
                        [], 2, stdout="", stderr="section unavailable",
                    )),
                ):
                    self.assertEqual(self.post(DIRECT_PATH, {
                        "url": CANONICAL_URL, "start_seconds": 600, "end_seconds": 700,
                    })[0], 202)
                    self.assertTrue(server.SCAN_FINISHED.wait(3))
                self.assertEqual(server.STATE["status"], "error")
                self.assertIn(expected, server.STATE["errors"][0])
        self.fetch.assert_not_called()
        self.process.assert_not_called()
        self.short.assert_not_called()
        self.assert_no_discovery()

    def test_shared_cancel_releases_slot_and_does_not_process_other_sources(self):
        release = threading.Event()
        started = threading.Event()

        def stop_on_cancel(*_args, **_kwargs):
            started.set()
            while not server.cancel_requested() and not release.wait(.01):
                pass
            server.raise_if_cancelled()

        self.fetch.side_effect = stop_on_cancel
        try:
            self.assertEqual(self.post(DIRECT_PATH, {"url": CANONICAL_URL})[0], 202)
            self.assertTrue(started.wait(3))
            self.assertEqual(self.post("/api/scan", {})[0], 409)
            self.assertEqual(self.post("/api/cancel", {})[0], 202)
            self.assertTrue(server.SCAN_FINISHED.wait(3))
        finally:
            release.set()
        self.assertEqual(server.STATE["status"], "cancelled")
        self.assertIn("No other source", server.STATE["message"])
        self.assertFalse(server.SCAN_MUTEX.locked())
        self.process.assert_not_called()
        self.assert_no_discovery()


class ExactDownloaderTests(unittest.TestCase):
    def test_downloader_forces_public_canonical_id_and_rejects_another_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            actual = root / f"{VIDEO_ID}.mp4"
            other = root / "different11.mp4"
            other.write_bytes(b"X" * 100_001)
            item = {"external_id": VIDEO_ID, "url": "https://youtu.be/" + VIDEO_ID}
            with (
                patch.object(server, "YT_DOWNLOAD_ROOT", root),
                patch.object(server, "yt_dlp_command", return_value=["yt-dlp"]),
                patch.object(server, "youtube_runtime_args", return_value=["--js-runtimes", "deno:fake"]),
                patch.object(server, "run_cancellable") as run,
            ):
                run.return_value = subprocess.CompletedProcess([], 0, stdout=str(other), stderr="")
                with self.assertRaises(RuntimeError):
                    server.download_youtube_video(item, exact_public=True)
                flags = run.call_args.args[0]
                self.assertEqual(flags[-1], CANONICAL_URL)
                for flag in ("--ignore-config", "--no-playlist", "--match-filters"):
                    self.assertIn(flag, flags)
                for flag in ("--cookies", "--cookies-from-browser", "--age-limit"):
                    self.assertNotIn(flag, flags)
                def download(*_args, **_kwargs):
                    actual.write_bytes(b"Y" * 100_001)
                    return subprocess.CompletedProcess([], 0, stdout=str(actual), stderr="")
                run.side_effect = download
                self.assertEqual(server.download_youtube_video(item, exact_public=True), actual)
                calls = run.call_count
                self.assertEqual(server.download_youtube_video(item, exact_public=True), actual)
                self.assertEqual(run.call_count, calls)
