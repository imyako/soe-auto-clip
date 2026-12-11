from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import soe_twitch_auto_ingest as server
import soe_upload_post as upload_post
import soe_youtube_uploader as uploader


class StopWorker(Exception):
    pass


class OneConnectEvent:
    def __init__(self, requested=False):
        self.requested = requested

    def is_set(self):
        return self.requested

    def clear(self):
        self.requested = False

    def wait(self, _timeout):
        raise StopWorker


class PublishingOptInTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        self.review = root / "review_data"
        self.review.mkdir()
        self.settings = self.review / "youtube_settings.json"
        self.queue = root / "queue"
        self.queue.mkdir()
        self.token = root / "youtube_token.json"
        self.token.write_text("saved token fixture")
        self.enterContext(patch.object(server, "REVIEW_DIR", self.review))
        self.enterContext(patch.object(server, "YOUTUBE_TOKEN_FILE", self.token))
        self.enterContext(patch.object(server, "UPLOAD_QUEUE_DIR", self.queue))
        self.enterContext(patch.object(server, "YOUTUBE_CONNECT_REQUEST", threading.Event()))
        self.enterContext(patch.object(server, "set_state"))
        self.enterContext(patch.object(uploader, "REVIEW_DIR", self.review))
        self.enterContext(patch.object(uploader, "SETTINGS_FILE", self.settings))
        self.enterContext(patch.object(uploader, "TOKEN_FILE", self.token))
        self.enterContext(patch.object(uploader, "QUEUE_DIR", self.queue))
        self.enterContext(patch.object(uploader, "youtube_destination_owner", return_value="youtube_api"))
        self.connect = self.enterContext(patch.object(uploader, "youtube_service"))
        self.upload = self.enterContext(patch.object(uploader, "upload_one"))

    def request(self, path, data=None):
        dashboard = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=dashboard.handle_request, daemon=True)
        thread.start()
        req = Request(f"http://127.0.0.1:{dashboard.server_port}{path}")
        if data is not None:
            req = Request(req.full_url, method="POST", data=json.dumps(data).encode(),
                          headers={"Content-Type": "application/json"})
        try:
            try:
                with urlopen(req, timeout=3) as response:
                    return response.status, json.loads(response.read())
            except HTTPError as response:
                return response.code, json.loads(response.read())
        finally:
            thread.join(timeout=3)
            dashboard.server_close()

    def make_approved_job(self):
        job = self.queue / "sample.json"
        job.write_text(json.dumps({
            "clip_id": "fixture10", "rights_review_required": True, "rights_confirmed": True,
            "editorial_review_required": True, "approved_for_publish": True,
        }))
        return job

    def test_fresh_worker_with_saved_token_and_existing_approved_job_does_not_upload(self):
        job = self.make_approved_job()
        with self.assertRaises(StopWorker):
            uploader.upload_queue_worker(connect_event=OneConnectEvent())
        self.connect.assert_not_called()
        self.upload.assert_not_called()
        self.assertTrue(job.is_file())
        self.assertFalse(self.settings.exists())

    def test_connect_existing_account_does_not_upload_with_ambiguous_legacy_true(self):
        job = self.make_approved_job()
        old = '{"auto_upload":true,"privacy":"unlisted","keep_setting":1}'
        self.settings.write_text(old)
        self.assertEqual(self.request("/api/youtube/connect", {})[0], 202)
        with self.assertRaises(StopWorker):
            uploader.upload_queue_worker(connect_event=OneConnectEvent(server.YOUTUBE_CONNECT_REQUEST.is_set()))
        self.connect.assert_called_once_with(interactive=True)
        self.upload.assert_not_called()
        self.assertTrue(job.is_file())
        self.assertEqual(self.settings.read_text(), old)

    def test_read_defaults_and_malformed_legacy_values_off_including_preview(self):
        for channel in ("stable", "preview"):
            with patch.dict(os.environ, {"SOE_RUNTIME_CHANNEL": channel}):
                for saved in ("", "[]", "{}", '{"auto_upload":"false"}', '{"auto_upload":"true"}',
                              '{"auto_upload":1}', '{"auto_upload":null}', '{"auto_upload":false}'):
                    with self.subTest(channel=channel, saved=saved):
                        self.settings.write_text(saved)
                        self.assertIs(uploader.load_upload_settings()["auto_upload"], False)
                        status, payload = self.request("/api/youtube/settings")
                        self.assertEqual(status, 200)
                        self.assertIs(payload["auto_upload"], False)

    def test_settings_api_requires_real_boolean_opt_in_and_preserves_other_preferences(self):
        status, payload = self.request("/api/youtube/settings", {"privacy": "unlisted"})
        self.assertEqual(status, 200)
        self.assertIs(payload["auto_upload"], False)
        self.settings.write_text(json.dumps({"auto_upload": True, "privacy": "unlisted", "custom": "preserved"}))
        self.assertIs(uploader.load_upload_settings()["auto_upload_reconfirmation_required"], True)
        self.assertIs(self.request("/api/youtube/settings")[1]["auto_upload"], False)
        self.assertEqual(self.request("/api/youtube/settings", {"privacy": "public"})[1]["auto_upload"], False)
        self.assertIs(json.loads(self.settings.read_text())["auto_upload"], True)
        self.assertNotIn(uploader.AUTO_UPLOAD_CONSENT_KEY, json.loads(self.settings.read_text()))
        for value in ("false", "true", 1, None):
            self.assertEqual(self.request("/api/youtube/settings", {"auto_upload": value})[0], 400)
            self.assertIs(uploader.load_upload_settings()["auto_upload"], False)
        for confirmation in (None, "true", 1, False):
            self.assertEqual(self.request("/api/youtube/settings", {"auto_upload": True, "confirm_auto_upload": confirmation})[0], 409)
        self.assertEqual(self.request("/api/youtube/settings", {"auto_upload": True, "confirm_auto_upload": True})[0], 200)
        self.assertIs(uploader.load_upload_settings()["auto_upload"], True)
        self.assertEqual(json.loads(self.settings.read_text())["custom"], "preserved")
        self.assertEqual(self.request("/api/youtube/settings", {"privacy": "public"})[1]["auto_upload"], True)
        self.assertEqual(self.request("/api/youtube/settings", {"auto_upload": False})[0], 200)
        self.assertIs(uploader.load_upload_settings()["auto_upload"], False)
        self.assertNotIn(uploader.AUTO_UPLOAD_CONSENT_KEY, json.loads(self.settings.read_text()))
        self.assertEqual(self.request("/api/youtube/settings", {"auto_upload": True})[0], 409)

    def test_explicit_opt_in_still_dispatches_approved_job(self):
        self.make_approved_job()
        self.settings.write_text(json.dumps({
            "auto_upload": True, "privacy": "unlisted",
            uploader.AUTO_UPLOAD_CONSENT_KEY: uploader.AUTO_UPLOAD_CONSENT_VERSION,
        }))
        def stop_after_first_upload(_item, _url):
            # This makes the fake worker reach its ordinary idle wait without
            # sleeping or contacting any real publisher.
            self.settings.write_text('{"auto_upload":false}')
        with patch.object(uploader, "_record_upload_mapping", side_effect=stop_after_first_upload):
            with self.assertRaises(StopWorker):
                uploader.upload_queue_worker(connect_event=OneConnectEvent())
        self.connect.assert_called_once_with(interactive=False)
        self.upload.assert_called_once()
        self.assertEqual(self.upload.call_args.args[-1], "unlisted")
        self.assertTrue((self.queue / "sample.uploaded.json").is_file())

    def test_manual_upload_post_send_remains_explicit_and_available_when_native_auto_off(self):
        job = self.make_approved_job()
        with (
            patch.object(upload_post, "load_settings", return_value={"enabled": True, "profile": "fixture"}),
            patch.object(upload_post, "get_api_key", return_value="fake-key"),
            patch.object(upload_post, "start_queue_item", return_value=True) as send,
        ):
            send.assert_not_called()
            status, result = self.request("/api/upload-post/publish", {"clip_id": "fixture10"})
            self.assertEqual(status, 202)
            self.assertTrue(result["ok"])
            send.assert_called_once_with(job, scheduled_date="")
        self.assertIs(uploader.load_upload_settings()["auto_upload"], False)
        self.connect.assert_not_called()
        self.upload.assert_not_called()

    def test_terminal_queue_sidecars_are_never_automatic_upload_jobs(self):
        self.settings.write_text(json.dumps({
            "auto_upload": True, uploader.AUTO_UPLOAD_CONSENT_KEY: uploader.AUTO_UPLOAD_CONSENT_VERSION,
        }))
        done = self.queue / "prior.uploaded.json"
        failed = self.queue / "prior.failed.json"
        for terminal in (done, failed):
            terminal.write_text("{}")
        with self.assertRaises(StopWorker):
            uploader.upload_queue_worker(connect_event=OneConnectEvent())
        self.connect.assert_not_called()
        self.upload.assert_not_called()
        self.assertTrue(done.is_file() and failed.is_file())

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard consent checks")
    def test_consent_dialog_only_on_intentional_enable_and_stale_message_filtered(self):
        source = (Path(__file__).resolve().parents[1] / "assets" / "twitch_auto.html").read_text()
        checkbox = re.search(r'<input id="autoUpload"[^>]+>', source)
        self.assertIsNotNone(checkbox)
        self.assertNotRegex(checkbox[0], r"\schecked(?:\s|=|>)")
        section = source[source.index("let savedAutoUpload"):source.index("function updateMusicVolumeLabel")]
        script = (
            "const code=" + json.dumps(section) + ";\n"
            + r"""const assert=require("node:assert/strict");
            const elements=new Map();
            const el=id=>{
              if(!elements.has(id))elements.set(id,{checked:false,disabled:false,textContent:"",value:""});
              return elements.get(id);
            };
            const calls=[];
            let dialogs=0,confirmValue=false;
            const confirmSOE=async()=>{dialogs++;return confirmValue;};
            const fetch=async(_url,options)=>{
              calls.push(JSON.parse(options.body));
              return {ok:true,json:async()=>({auto_upload:calls.at(-1).auto_upload,privacy:"private"})};
            };
            eval(code+`
            (async()=>{
              applyUploadSettings({auto_upload:false,auto_upload_reconfirmation_required:true,privacy:"private"});
              assert.match(el("autoUploadSettingStatus").textContent,/off.*older setting/);
              assert.equal(el("autoUpload").checked,false);
              assert.equal(youtubeWorkerMessage("Auto-upload enabled; old status"),"Automatic uploads are off.");
              el("autoUpload").checked=true;
              await saveUploadSettings();
              assert.equal(calls.length,0);assert.equal(dialogs,0);
              assert.equal(el("autoUpload").checked,false);
              el("autoUpload").checked=true;noteAutoUploadChoice(true);
              await saveUploadSettings();
              assert.equal(calls.length,0);assert.equal(dialogs,1);
              assert.equal(el("autoUpload").checked,false);
              confirmValue=true;
              el("autoUpload").checked=true;noteAutoUploadChoice(true);
              await saveUploadSettings();
              assert.equal(dialogs,2);assert.equal(calls.length,1);
              assert.deepEqual(calls[0],{auto_upload:true,privacy:"private",confirm_auto_upload:true});
              el("autoUpload").checked=false;noteAutoUploadChoice(false);
              await saveUploadSettings();
              assert.equal(dialogs,2);assert.equal(calls.length,2);
              assert.deepEqual(calls[1],{auto_upload:false,privacy:"private"});
            })().catch(error=>{console.error(error);process.exitCode=1;});
            `);
            """
        )
        run = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
