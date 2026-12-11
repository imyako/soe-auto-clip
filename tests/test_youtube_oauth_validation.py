from __future__ import annotations

import json
import unittest

from soe_youtube_uploader import validate_oauth_client_json


class YouTubeOAuthValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.desktop_client = {
            "installed": {
                "client_id": "test-client.apps.googleusercontent.com",
                "client_secret": "test-secret",
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }

    def test_accepts_google_desktop_app_json(self) -> None:
        result = validate_oauth_client_json(json.dumps(self.desktop_client))
        self.assertEqual(result["installed"]["client_id"], self.desktop_client["installed"]["client_id"])

    def test_rejects_web_application_json(self) -> None:
        invalid = {"web": self.desktop_client["installed"]}
        with self.assertRaisesRegex(ValueError, "Desktop app"):
            validate_oauth_client_json(json.dumps(invalid))

    def test_rejects_invalid_json(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid JSON"):
            validate_oauth_client_json("{not-json}")


if __name__ == "__main__":
    unittest.main()
