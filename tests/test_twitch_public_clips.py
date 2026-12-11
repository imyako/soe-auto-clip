from __future__ import annotations

import io
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soe_twitch_auto_ingest as backend


def clip_node(
    clip_id: str,
    *,
    created_at: str | None = None,
    language: str = "en",
    duration: float = 20.0,
) -> dict:
    return {
        "id": clip_id,
        "slug": f"PublicSlug-{clip_id}",
        "title": f"Public GTA moment {clip_id}",
        "durationSeconds": duration,
        "language": language,
        "createdAt": created_at or datetime.now(timezone.utc).isoformat(),
        "viewCount": 4200,
        "thumbnailURL": f"https://static-cdn.jtvnw.net/{clip_id}.jpg",
        "broadcaster": {
            "id": "broadcaster-1",
            "login": "publiccreator",
            "displayName": "Public Creator",
        },
        "creator": {"login": "clipper", "displayName": "Clipper"},
    }


def game_page(nodes: list[dict], *, cursor_prefix: str = "cursor") -> dict:
    return {
        "clips": {
            "edges": [
                {"cursor": f"{cursor_prefix}-{index}", "node": node}
                for index, node in enumerate(nodes, 1)
            ]
        }
    }


class PublicTwitchClipSourceTests(unittest.TestCase):
    def test_public_graphql_request_does_not_send_user_auth_or_account_scopes(self) -> None:
        response_payload = [{"data": {"game": game_page([])}}]
        fake_response = io.BytesIO(json.dumps(response_payload).encode("utf-8"))

        with patch.object(backend, "raise_if_cancelled"), patch.object(
            backend.urllib.request, "urlopen", return_value=fake_response
        ) as open_url:
            game = backend.twitch_public_graphql({
                "categorySlug": backend.TWITCH_GTA_CATEGORY_SLUG,
                "limit": backend.TWITCH_CLIP_PAGE_SIZE,
                "criteria": {"filter": "LAST_WEEK"},
            })

        request = open_url.call_args.args[0]
        self.assertEqual(game.get("clips", {}).get("edges"), [])
        self.assertIn("Client-id", request.headers)
        self.assertNotIn("Authorization", request.headers)
        self.assertNotIn("Cookie", request.headers)

        operation = json.loads(request.data)[0]
        self.assertEqual(operation["operationName"], "ClipsCards__Game")
        self.assertEqual(
            operation["extensions"]["persistedQuery"]["sha256Hash"],
            backend.TWITCH_GQL_CLIPS_HASH,
        )

    def test_discovery_paginates_public_recent_clips_and_filters_stale_or_non_english_items(self) -> None:
        recent = datetime.now(timezone.utc) - timedelta(days=1)
        old = datetime.now(timezone.utc) - timedelta(days=20)
        missing_date = clip_node("missing-date-1")
        missing_date["createdAt"] = ""
        first_page_nodes = [
            clip_node("recent-1", created_at=recent.isoformat()),
            clip_node("old-1", created_at=old.isoformat()),
            clip_node("foreign-1", language="es"),
            clip_node("short-1", duration=4.0),
            clip_node("long-1", duration=72.0),
            missing_date,
        ] + [
            clip_node(f"filtered-{index}", language="es")
            for index in range(14)
        ]
        second_page_nodes = [
            clip_node("recent-2", created_at=recent.isoformat()),
        ]
        pages = [
            game_page(first_page_nodes, cursor_prefix="first"),
            game_page(second_page_nodes, cursor_prefix="second"),
        ]

        with patch.object(backend, "raise_if_cancelled"), patch.object(
            backend, "twitch_public_graphql", side_effect=pages
        ) as query:
            clips = backend.discover_twitch_clips()

        self.assertEqual([clip["id"] for clip in clips], ["recent-1", "recent-2"])
        self.assertEqual(query.call_count, 2)
        self.assertEqual(query.call_args_list[1].args[0]["cursor"], "first-20")
        self.assertTrue(all(clip["platform"] == "Twitch" for clip in clips))
        self.assertTrue(all(clip["kind"] == "twitch_auto_discovered" for clip in clips))
        self.assertEqual(clips[0]["broadcaster_name"], "Public Creator")
        self.assertIn("/clip/PublicSlug-recent-1", clips[0]["url"])

    def test_public_clip_archive_persists_successfully_edited_ids(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            archive_path = Path(folder) / "twitch_archive.json"
            with patch.object(backend, "TWITCH_CLIP_ARCHIVE_FILE", archive_path):
                self.assertEqual(backend.load_twitch_clip_archive(), set())
                backend.save_twitch_clip_archive({"clip-a", "clip-b"})
                self.assertEqual(
                    backend.load_twitch_clip_archive(),
                    {"clip-a", "clip-b"},
                )

    def test_public_clip_download_uses_yt_dlp_clip_url_without_editor_endpoint(self) -> None:
        clip = {
            "url": "https://www.twitch.tv/publiccreator/clip/PublicSlug-123",
        }

        def fake_run(command: list[str], timeout: int):
            output = Path(command[command.index("--output") + 1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"x" * 90_000)
            return subprocess.CompletedProcess(command, 0, "", "")

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "public_twitch_clip.mp4"
            with patch.object(backend, "yt_dlp_command", return_value=["yt-dlp"]), patch.object(
                backend, "run_cancellable", side_effect=fake_run
            ) as run:
                backend.download_twitch_public_clip(clip, target)

            command = run.call_args.args[0]
            self.assertIn("https://www.twitch.tv/publiccreator/clip/PublicSlug-123", command)
            self.assertIn("--remux-video", command)
            self.assertNotIn("editor_id", command)
            self.assertNotIn("clips/downloads", command)
            self.assertEqual(run.call_args.kwargs["timeout"], 120)
            self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
