from __future__ import annotations

import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import soe_upload_post as upload


class PreviewCredentialTests(unittest.TestCase):
    def test_preview_never_reads_replaces_or_deletes_stable_upload_post_key(self) -> None:
        stable = ("YaKo SOE Upload-Post", "api-key")
        preview = ("YaKo SOE Preview Upload-Post", "api-key")
        items = {stable: "fake-stable"}
        vault = SimpleNamespace(
            get_password=lambda service, key: items.get((service, key)),
            set_password=lambda service, key, value: items.__setitem__((service, key), value),
            delete_password=lambda service, key: items.pop((service, key), None),
        )
        with patch.object(upload, "_keyring", return_value=vault):
            with patch.dict(os.environ, {"SOE_RUNTIME_CHANNEL": "preview"}):
                self.assertEqual(upload.get_api_key(), "")
                upload.set_api_key("fake-preview")
                self.assertEqual(upload.get_api_key(), "fake-preview")
                self.assertEqual(items, {stable: "fake-stable", preview: "fake-preview"})
                upload.delete_api_key()
                self.assertEqual(items, {stable: "fake-stable"})
            with patch.dict(os.environ, clear=True):
                self.assertEqual(upload.get_api_key(), "fake-stable")
