from __future__ import annotations

import threading
import unittest
from unittest.mock import MagicMock, patch

import soe_clip_factory as editor
import soe_core as core
import soe_twitch_auto_ingest as server


class ScanProgressTests(unittest.TestCase):
    def tearDown(self):
        core.configure_process_control()

    def test_progress_is_owned_by_the_scan_thread(self):
        stages = []
        core.configure_process_control(progress_reporter=stages.append)
        live = threading.Thread(target=core.report_process_progress, args=("Independent Live edit",))
        live.start()
        live.join(timeout=2)
        core.report_process_progress("Scan transcription")
        core.configure_process_control()
        core.report_process_progress("Completed scan")
        self.assertEqual(stages, ["Scan transcription"])

    def test_progress_does_not_overwrite_cancel_or_finished(self):
        for status, cancel in (("cancelling", True), ("processing", True), ("complete", False)):
            with self.subTest(status=status, cancel=cancel):
                state = dict(status=status, cancel_requested=cancel, message="Preserve this", updated_at="before")
                with patch.object(server, "STATE", state):
                    server.update_scan_processing_progress("YouTube 1/3", "Late render")
                self.assertEqual(state["message"], "Preserve this")
                self.assertEqual(state["updated_at"], "before")

    def test_processing_shows_stage_and_source_in_existing_message(self):
        state = dict(status="processing", cancel_requested=False, message="before", updated_at="before")
        with patch.object(server, "STATE", state):
            server.update_scan_processing_progress("YouTube 1/3", "Transcribing speech locally")
        self.assertEqual(state["message"], "Transcribing speech locally · YouTube 1/3")
        self.assertNotEqual(state["updated_at"], "before")

    def test_ollama_wait_reports_measured_elapsed_seconds_not_fake_percentage(self):
        stages = []
        core.configure_process_control(progress_reporter=stages.append)
        finished = MagicMock()
        finished.wait.side_effect = [False, False, False, True]
        connection = MagicMock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"response":"fixture"}'

        def synchronous_thread(*, target, **_):
            return MagicMock(start=target)

        with (
            patch.object(editor.threading, "Event", return_value=finished),
            patch.object(editor.threading, "Thread", side_effect=synchronous_thread),
            patch.object(editor.http.client, "HTTPConnection", return_value=connection),
            patch.object(editor.time, "monotonic", side_effect=[100, 102, 105, 107]),
        ):
            self.assertEqual(editor._post_ollama_request(b"{}"), {"response": "fixture"})
        self.assertEqual(stages, [f"Waiting for local {editor.OLLAMA_MODEL} visual review (5s elapsed)"])
