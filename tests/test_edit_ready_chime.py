from __future__ import annotations

import io
import json
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import soe_edit_chime as chime
import soe_twitch_auto_ingest as backend


class EditReadyChimeTests(unittest.TestCase):
    def test_wav_is_short_quiet_uncompressed_and_fades_out(self):
        with wave.open(io.BytesIO(chime.chime_wav()), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 24_000))
            self.assertEqual(wav.getnframes(), 7680)
            frames = [x[0] for x in struct.iter_unpack("<h", wav.readframes(wav.getnframes()))]
        self.assertEqual((frames[0], frames[-1]), (0, 0))
        self.assertTrue(1000 < max(map(abs, frames)) < 6500)

    def test_first_valid_commit_notifies_immediately_and_overwrite_reject_failed_cancel_do_not(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(chime, "notify_edit_ready") as notify:
            root = Path(folder)
            manifest = root / "selected_clips.json"
            output = root / "SOE_clip_01.mp4"

            def source(result=True, *, media="passed", ident="soe_new", file=output):
                before = chime.existing_edits(manifest)
                file.write_bytes(b"fixture validated upstream")
                row = {"clip_id": ident, "file": file.name, "technical_qa": {
                    "status": "passed", "output": {"full_decode_integrity": media, "size_bytes": file.stat().st_size}}}
                manifest.write_text(json.dumps([row]), encoding="utf-8")
                chime.record_committed_exports(manifest, before)
                if isinstance(result, BaseException):
                    raise result
                return result

            backend.run_edit_with_chime(lambda: False)
            backend.run_edit_with_chime(lambda: True)  # No manifest commit.
            with self.assertRaises(InterruptedError):
                backend.run_edit_with_chime(lambda: (_ for _ in ()).throw(InterruptedError("cancel")))
            notify.assert_not_called()
            backend.run_edit_with_chime(source)
            notify.assert_called_once()  # No need to wait for scan completion.
            backend.run_edit_with_chime(source, ident="overwrite")
            orphan = root / "SOE_clip_02.mp4"
            orphan.write_bytes(b"old orphan")
            backend.run_edit_with_chime(source, ident="orphan-added", file=orphan)
            backend.run_edit_with_chime(source, ident="unverified", file=root / "SOE_clip_03.mp4", media="failed")
            backend.run_edit_with_chime(source, False, ident="false", file=root / "SOE_clip_04.mp4")
            notify.assert_called_once()

    def test_muting_pending_chime_and_coalescing_prevent_extra_native_calls(self):
        with tempfile.TemporaryDirectory() as folder:
            prefs = Path(folder) / "prefs.json"
            event = threading.Event()
            scheduled = []
            class FakeTimer:
                def __init__(self, delay, target):
                    self.target = target
                def start(self):
                    scheduled.append(self.target)
            with patch.object(chime.sys, "platform", "win32"), patch.object(chime.threading, "Timer", FakeTimer), patch.object(
                chime, "_play_native"
            ) as play:
                chime.notify_edit_ready(prefs, event)
                chime.notify_edit_ready(prefs, event)
                self.assertEqual(len(scheduled), 1)
                chime.save_enabled(prefs, False)
                scheduled.pop()()
                play.assert_not_called()
                chime.save_enabled(prefs, True)
                self.assertTrue(chime.enabled(prefs))
                chime.notify_edit_ready(prefs, event)
                scheduled.pop()()
                play.assert_called_once()
                self.assertTrue(play.call_args.args[0].startswith(b"RIFF"))
                chime.notify_edit_ready(prefs, event)
                event.set()
                scheduled.pop()()
                play.assert_called_once()

    def test_native_calls_receive_only_generated_local_wav(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        data = chime.chime_wav()
        win = SimpleNamespace(PlaySound=Mock(), SND_MEMORY=4, SND_NODEFAULT=2)
        with patch.object(chime.sys, "platform", "win32"), patch.dict(chime.sys.modules, {"winsound": win}):
            chime._play_native(data)
        win.PlaySound.assert_called_once_with(data, 6)

        def afplay(args, **kwargs):
            self.assertEqual(args[0], "/usr/bin/afplay")
            self.assertEqual(Path(args[1]).read_bytes(), data)
        with patch.object(chime.sys, "platform", "darwin"), patch.object(chime.Path, "is_file", return_value=True), patch.object(
            chime.subprocess, "run", side_effect=afplay
        ) as run:
            chime._play_native(data)
            run.assert_called_once()
            self.assertFalse(Path(run.call_args.args[0][1]).exists())

    def test_local_preference_defaults_on_and_write_rejects_foreign_origin(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), backend.Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{port}"
        def call(value=None, *, origin=address, intent="save"):
            opts = {} if value is None else {"data": json.dumps({"edit_ready_chime": value}).encode(),
                    "headers": {"Content-Type":"application/json", "Origin":origin, "X-SOE-Notification-Intent":intent}}
            try:
                with urllib.request.urlopen(urllib.request.Request(address + "/api/settings/notifications", **opts)) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as response:
                return response.status, json.load(response)

        with tempfile.TemporaryDirectory() as folder, patch.object(backend, "PORT", port), patch.object(
            backend, "NOTIFICATION_SETTINGS", Path(folder) / "notifications.json"
        ):
            self.assertEqual(call(), (200, {"edit_ready_chime": True}))
            self.assertEqual(call(False, origin="https://example.com")[0], 403)
            self.assertEqual(call(False, intent="")[0], 403)
            self.assertEqual(call("false")[0], 400)
            self.assertEqual(call(False), (200, {"edit_ready_chime": False}))
            self.assertEqual(call(), (200, {"edit_ready_chime": False}))
