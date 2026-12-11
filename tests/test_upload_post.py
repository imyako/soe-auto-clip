from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soe_upload_post as adapter


class UploadPostIdentityTests(unittest.TestCase):
    def test_request_identity_is_stable_for_same_clip_and_targets(self):
        first = adapter.build_submission_identity("clip_12345678", ["youtube", "tiktok"])
        second = adapter.build_submission_identity("clip_12345678", ["tiktok", "youtube"])
        self.assertEqual(first, second)
        self.assertEqual(first["external_id"], "clip_12345678")
        self.assertTrue(first["request_id"].startswith("soe_"))

    def test_schedule_or_target_change_creates_new_identity(self):
        immediate = adapter.build_submission_identity("clip_12345678", ["youtube"])
        scheduled = adapter.build_submission_identity("clip_12345678", ["youtube"], "2030-01-01T12:00:00Z")
        other_platform = adapter.build_submission_identity("clip_12345678", ["tiktok"])
        self.assertNotEqual(immediate["idempotency_key"], scheduled["idempotency_key"])
        self.assertNotEqual(immediate["idempotency_key"], other_platform["idempotency_key"])

    def test_platforms_are_validated_and_deduplicated(self):
        self.assertEqual(adapter.normalize_platforms(["YouTube", "youtube", "tiktok"]), ["youtube", "tiktok"])
        with self.assertRaises(ValueError):
            adapter.normalize_platforms(["reddit"])
        with self.assertRaises(ValueError):
            adapter.normalize_platforms([])

    def test_keyring_is_used_and_key_is_not_written_to_settings(self):
        memory = {}
        fake = types.SimpleNamespace(
            set_password=lambda service, account, value: memory.__setitem__((service, account), value),
            get_password=lambda service, account: memory.get((service, account)),
            delete_password=lambda service, account: memory.pop((service, account), None),
        )
        with tempfile.TemporaryDirectory() as folder:
            settings_path = Path(folder) / "upload_post_settings.json"
            with patch.object(adapter, "SETTINGS_FILE", settings_path), patch.dict(sys.modules, {"keyring": fake}):
                adapter.set_api_key("secret-test-key")
                adapter.save_settings({"enabled": True, "profile": "mycreator", "platforms": ["youtube", "tiktok"]})
                self.assertEqual(adapter.get_api_key(), "secret-test-key")
                content = settings_path.read_text(encoding="utf-8")
                self.assertNotIn("secret-test-key", content)
                self.assertIn('"profile": "mycreator"', content)

    def test_multipart_uses_the_stable_duplicate_guard_and_streams_file(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"fake-video")
            captured = {}

            class FakeResponse:
                status = 202
                def read(self, size=-1):
                    return b'{"success":true,"request_id":"r1","job_id":"j1"}'

            class FakeConnection:
                def __init__(self, *args, **kwargs):
                    captured["host"] = args[0]
                    self.headers = {}
                    self.body = bytearray()
                def putrequest(self, method, path):
                    captured["method"] = method
                    captured["path"] = path
                def putheader(self, name, value):
                    self.headers[name] = value
                def endheaders(self):
                    pass
                def send(self, data):
                    self.body.extend(data)
                def getresponse(self):
                    captured["headers"] = self.headers
                    captured["body"] = bytes(self.body)
                    return FakeResponse()
                def close(self):
                    pass

            identity = adapter.build_submission_identity("clip_12345678", ["youtube"])
            with patch.object(adapter.http.client, "HTTPSConnection", FakeConnection):
                result = adapter._multipart_upload(
                    api_key="key",
                    video_path=video,
                    fields=[("user", "mycreator"), ("platform[]", "youtube"), ("video_name", "test")],
                    idempotency_key=identity["idempotency_key"],
                )
            self.assertEqual(result["request_id"], "r1")
            self.assertEqual(captured["headers"]["Idempotency-Key"], identity["idempotency_key"])
            self.assertIn(b'name="platform[]"', captured["body"])
            self.assertIn(b"fake-video", captured["body"])


if __name__ == "__main__":
    unittest.main()
