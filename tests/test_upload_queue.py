from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import soe_twitch_auto_ingest as backend
import soe_youtube_uploader as uploader


class UploadQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clips = self.root / "clips"
        self.queue = self.root / "upload_queue"
        self.review = self.root / "review_data"
        self.review.mkdir()
        (self.review / "preferences.json").write_text('{"music_mode":"local"}', encoding="utf-8")
        self.clips.mkdir()
        self.root_patch = patch.object(backend, "ROOT", self.root)
        self.clips_patch = patch.object(backend, "CLIPS_ROOT", self.clips)
        self.review_patch = patch.object(backend, "REVIEW_DIR", self.review)
        self.queue_patch = patch.object(backend, "UPLOAD_QUEUE_DIR", self.queue)
        self.state_patch = patch.object(backend, "set_state")
        self.root_patch.start()
        self.clips_patch.start()
        self.review_patch.start()
        self.queue_patch.start()
        self.state_patch.start()

    def tearDown(self) -> None:
        self.state_patch.stop()
        self.queue_patch.stop()
        self.review_patch.stop()
        self.clips_patch.stop()
        self.root_patch.stop()
        self.temp.cleanup()

    def make_manifest(self, folder: str, record: dict) -> None:
        output = self.clips / folder / "finished.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"test video placeholder")
        record["file"] = str(output)
        (output.parent / "selected_clips.json").write_text(
            json.dumps([record]), encoding="utf-8"
        )

    def test_youtube_long_video_manifest_is_queued_once(self) -> None:
        self.make_manifest(
            "youtube_test",
            {
                "source": {
                    "platform": "YouTube",
                    "video_id": "yt-123",
                    "url": "https://www.youtube.com/watch?v=yt-123",
                    "title": "GTA highlight",
                }
            },
        )
        count = backend.enqueue_processed_outputs(
            "YouTube", "yt-123", "https://www.youtube.com/watch?v=yt-123",
            "GTA highlight", "Creator"
        )
        self.assertEqual(count, 1)
        job = next(self.queue.glob("*.json"))
        data = json.loads(job.read_text(encoding="utf-8"))
        self.assertTrue(Path(data["file"]).is_file())
        self.assertEqual(data["source_platform"], "YouTube")
        self.assertEqual(backend.enqueue_processed_outputs(
            "YouTube", "yt-123", "https://www.youtube.com/watch?v=yt-123",
            "GTA highlight", "Creator"
        ), 0)

    def test_delete_output_removes_export_and_generated_sidecars_only(self) -> None:
        source = self.root / "original.mp4"
        source.write_bytes(b"original source")
        self.make_manifest(
            "youtube_delete",
            {"clip_id": "clip-delete-123", "source": {"platform": "YouTube", "url": "https://example.com"}},
        )
        output = next(self.clips.rglob("finished.mp4"))
        caption = output.with_suffix(".srt")
        caption.write_text("caption sidecar", encoding="utf-8")
        result = backend.delete_output_clip("clip-delete-123")
        self.assertIsNotNone(result)
        self.assertFalse(output.exists())
        self.assertFalse(caption.exists())
        self.assertTrue(source.exists())
        records = json.loads((output.parent / "selected_clips.json").read_text(encoding="utf-8"))
        self.assertEqual(records, [])

    def test_delete_output_retries_a_transient_file_lock_before_cleaning_sidecars(self) -> None:
        self.make_manifest(
            "youtube_delete_retry",
            {"clip_id": "clip-retry-123", "source": {"platform": "YouTube"}},
        )
        output = next(self.clips.rglob("finished.mp4"))
        caption = output.with_suffix(".srt")
        caption.write_text("caption sidecar", encoding="utf-8")
        original_unlink = Path.unlink
        failed_attempts = 0

        def fail_once_for_video(path: Path, *args: object, **kwargs: object) -> None:
            nonlocal failed_attempts
            if path == output and failed_attempts == 0:
                failed_attempts += 1
                self.assertTrue(caption.exists(), "sidecars must remain until the MP4 is deleted")
                raise PermissionError(13, "file is temporarily in use", str(path))
            original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=fail_once_for_video), patch.object(backend.time, "sleep"):
            result = backend.delete_output_clip("clip-retry-123")

        self.assertEqual(failed_attempts, 1)
        self.assertIsNotNone(result)
        self.assertFalse(output.exists())
        self.assertFalse(caption.exists())

    def test_delete_output_keeps_sidecars_when_video_remains_locked(self) -> None:
        self.make_manifest(
            "youtube_delete_locked",
            {"clip_id": "clip-locked-123", "source": {"platform": "YouTube"}},
        )
        output = next(self.clips.rglob("finished.mp4"))
        caption = output.with_suffix(".srt")
        caption.write_text("caption sidecar", encoding="utf-8")
        original_unlink = Path.unlink

        def keep_video_locked(path: Path, *args: object, **kwargs: object) -> None:
            if path == output:
                raise PermissionError(13, "file is in use", str(path))
            original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", new=keep_video_locked), patch.object(backend.time, "sleep"):
            with self.assertRaises(PermissionError):
                backend.delete_output_clip("clip-locked-123")

        self.assertTrue(output.exists())
        self.assertTrue(caption.exists())
        records = json.loads((output.parent / "selected_clips.json").read_text(encoding="utf-8"))
        self.assertEqual(len(records), 1)

    def test_official_shorts_music_mode_holds_api_upload_jobs(self) -> None:
        self.make_manifest(
            "youtube_shorts_mode",
            {
                "source": {
                    "platform": "YouTube",
                    "video_id": "yt-shorts-789",
                    "url": "https://www.youtube.com/watch?v=yt-shorts-789",
                    "title": "GTA Shorts edit",
                }
            },
        )
        (self.review / "preferences.json").write_text(
            '{"music_mode":"shorts_library"}', encoding="utf-8"
        )
        count = backend.enqueue_processed_outputs(
            "YouTube", "yt-shorts-789",
            "https://www.youtube.com/watch?v=yt-shorts-789",
            "GTA Shorts edit", "Creator"
        )
        self.assertEqual(count, 0)
        self.assertEqual(list(self.queue.glob("*.json")), [])

    def test_twitch_short_manifest_is_queued(self) -> None:
        self.make_manifest(
            "Twitch_creator_clip",
            {
                "source_platform": "Twitch",
                "source_id": "clip-456",
                "source_url": "https://clips.twitch.tv/clip-456",
                "source_title": "Wild GTA moment",
                "creator": "Creator",
            },
        )
        count = backend.enqueue_processed_outputs(
            "Twitch", "clip-456", "https://clips.twitch.tv/clip-456",
            "Wild GTA moment", "Creator"
        )
        self.assertEqual(count, 1)
        self.assertEqual(len(list(self.queue.glob("*.json"))), 1)

    def test_direct_youtube_authorization_runs_without_queued_clips(self) -> None:
        class StopWorker(Exception):
            pass

        class FakeEvent:
            def __init__(self) -> None:
                self.pending = True

            def is_set(self) -> bool:
                return self.pending

            def clear(self) -> None:
                self.pending = False

            def wait(self, timeout: float | None = None) -> bool:
                raise StopWorker()

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            queue = root / "upload_queue"
            queue.mkdir()
            client_file = root / "youtube_client_secret.json"
            client_file.write_text("placeholder", encoding="utf-8")
            token_file = root / "youtube_token.json"
            event = FakeEvent()
            messages: list[str] = []
            with patch.object(uploader, "QUEUE_DIR", queue), \
                 patch.object(uploader, "CLIENT_FILE", client_file), \
                 patch.object(uploader, "TOKEN_FILE", token_file), \
                 patch.object(uploader, "load_upload_settings", return_value={"auto_upload": False, "privacy": "private", "music_mode": "local"}), \
                 patch.object(uploader, "youtube_service", return_value=object()):
                with self.assertRaises(StopWorker):
                    uploader.upload_queue_worker(messages.append, connect_event=event)
            self.assertIn(
                "YouTube channel authorization is complete.",
                messages
            )

    def test_saved_client_and_pending_jobs_do_not_open_google_until_connect_clicked(self) -> None:
        class StopWorker(Exception):
            pass

        class IdleEvent:
            def is_set(self) -> bool:
                return False
            def clear(self) -> None:
                return None
            def wait(self, timeout: float | None = None) -> bool:
                raise StopWorker()

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            queue = root / "upload_queue"
            queue.mkdir()
            (queue / "one.json").write_text(json.dumps({
                "clip_id": "clip-12345678", "file": str(root / "finished.mp4"), "title": "Test clip",
            }), encoding="utf-8")
            client_file = root / "youtube_client_secret.json"
            client_file.write_text("saved desktop client", encoding="utf-8")
            token_file = root / "youtube_token.json"
            messages: list[str] = []
            with (
                patch.object(uploader, "QUEUE_DIR", queue),
                patch.object(uploader, "CLIENT_FILE", client_file),
                patch.object(uploader, "TOKEN_FILE", token_file),
                patch.object(uploader, "load_upload_settings", return_value={"auto_upload": True, "privacy": "private", "music_mode": "original"}),
                patch.object(uploader, "youtube_service") as service,
            ):
                with self.assertRaises(StopWorker):
                    uploader.upload_queue_worker(messages.append, connect_event=IdleEvent())
            service.assert_not_called()
            self.assertTrue(any("connect saved google account" in message.casefold() for message in messages))

    def test_google_oauth_desktop_json_validation(self) -> None:
        valid = {
            "installed": {
                "client_id": "1234567890-example.apps.googleusercontent.com",
                "client_secret": "example-client-secret",
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }
        self.assertEqual(uploader.validate_oauth_client_json(json.dumps(valid)), valid)
        with self.assertRaises(ValueError):
            uploader.validate_oauth_client_json(json.dumps({"web": valid["installed"]}))
        with self.assertRaises(ValueError):
            uploader.validate_oauth_client_json(json.dumps({
                "installed": {**valid["installed"], "token_uri": "https://example.com/token"}
            }))

    def test_google_oauth_json_is_saved_only_after_validation(self) -> None:
        valid = {
            "installed": {
                "client_id": "1234567890-example.apps.googleusercontent.com",
                "client_secret": "example-client-secret",
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "youtube_client_secret.json"
            uploader.save_oauth_client_json(json.dumps(valid), target)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), valid)

    def test_youtube_destination_has_one_owner_and_never_duplicates_posts(self) -> None:
        connected_upload_post = {
            "enabled": True,
            "has_api_key": True,
            "profile": "creator-profile",
            "platforms": ["tiktok", "youtube", "instagram"],
        }
        self.assertEqual(
            uploader.resolve_youtube_destination(connected_upload_post),
            "upload_post",
        )

        # The native API remains the owner when Upload-Post is disabled,
        # disconnected, missing a profile, or not configured for YouTube.
        for settings in (
            {**connected_upload_post, "enabled": False},
            {**connected_upload_post, "has_api_key": False},
            {**connected_upload_post, "profile": ""},
            {**connected_upload_post, "platforms": ["tiktok", "instagram"]},
            None,
        ):
            with self.subTest(settings=settings):
                self.assertEqual(
                    uploader.resolve_youtube_destination(settings),
                    "youtube_api",
                )

    def test_youtube_destination_falls_back_to_native_when_secure_settings_are_unavailable(self) -> None:
        with patch("soe_upload_post.load_settings", side_effect=RuntimeError("Keychain unavailable")):
            self.assertEqual(uploader.youtube_destination_owner(), "youtube_api")

    def test_youtube_settings_default_to_off_and_private(self) -> None:
        settings_path = self.root / "youtube_settings.json"
        review_dir = self.root / "review_settings"
        review_dir.mkdir()
        with patch.object(uploader, "SETTINGS_FILE", settings_path), patch.object(uploader, "REVIEW_DIR", review_dir):
            settings = uploader.load_upload_settings()
        self.assertIs(settings["auto_upload"], False)
        self.assertEqual(settings["privacy"], "private")
        self.assertEqual(settings["music_mode"], "original")


if __name__ == "__main__":
    unittest.main()
