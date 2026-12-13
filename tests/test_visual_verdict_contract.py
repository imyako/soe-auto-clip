from __future__ import annotations

import json
from pathlib import Path
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

import soe_clip_factory as editor


def candidate(index=3):
    return editor.Candidate(
        index=index, start=0, end=30, heuristic_score=70, ai_score=None,
        final_score=70, reason="fixture", transcript="No way!",
        style_tags=["streamer_reaction"], audio_score=8,
    )


def verdict(index=3):
    return {
        "id": index, "keep": True, "visual_category": "creator_reaction", "visual_confidence": 0.91,
        "visual_reason": "Creator webcam shows surprise.", "score": 80, "reason": "Clear reaction",
        "breakdown": {key: limit * 0.8 for key, limit in editor.VISUAL_RUBRIC_LIMITS.items()},
    }


def envelope(*items):
    return {"response": json.dumps({"rankings": list(items)}), "done_reason": "stop"}


class VisualVerdictContractTests(unittest.TestCase):
    def rank(self, items):
        with patch.object(
            editor, "build_candidate_visual_contact_sheet",
            return_value=("ZmFrZQ==", [item.index for item in items]),
        ):
            editor.ask_ollama_to_rank(items, video=Path("fixture.mp4"))

    def test_blank_http_or_blank_output_is_distinguished_and_retry_can_recover(self):
        for failure in (
            editor.VisualVerdictError("Ollama returned a blank HTTP response (HTTP 200, content type application/json, 0 bytes)."),
            {"response": "", "done_reason": "length", "thinking": "this is not a verdict"},
        ):
            with self.subTest(failure_type=type(failure).__name__):
                item = candidate()
                with patch.object(editor, "_post_ollama_request", side_effect=[failure, envelope(verdict())]) as post:
                    self.rank([item])
                self.assertEqual(post.call_count, 2)
                self.assertEqual(post.call_args.kwargs, {"retry_timeout": editor.VISUAL_RETRY_TIMEOUT})
                self.assertTrue(editor.visual_candidate_is_acceptable(item))

    def test_invalid_second_response_fails_closed_without_payload_logging(self):
        item = candidate()
        with (
            patch.object(editor, "_post_ollama_request", side_effect=[
                {"response": "{}, bad PRIVATE_MARKER"}, {"response": "not JSON PRIVATE_MARKER"},
            ]) as post,
            patch("builtins.print") as log,
        ):
            self.rank([item])
        self.assertEqual(post.call_count, 2)
        self.assertFalse(editor.visual_candidate_is_acceptable(item))
        self.assertEqual(item.final_score, 0)
        self.assertIn("still unusable after one retry", item.visual_reason)
        self.assertNotIn("PRIVATE_MARKER", item.visual_reason)
        self.assertNotIn("PRIVATE_MARKER", str(log.call_args_list))

    def test_valid_complete_batch_once_with_qwen_specific_think_flag(self):
        for name, think in (("qwen3.5:9b", False), ("gemma3:4b", None)):
            items = [candidate(3), candidate(4)]
            with (
                patch.object(editor, "OLLAMA_MODEL", name),
                patch.object(editor, "_post_ollama_request", return_value=envelope(verdict(3), verdict(4))) as post,
            ):
                self.rank(items)
            body = json.loads(post.call_args.args[0])
            self.assertEqual(body.get("think"), think)
            self.assertEqual(body["format"]["required"], ["rankings"])
            self.assertIn("visual_reason", body["format"]["properties"]["rankings"]["items"]["required"])
            self.assertEqual(post.call_count, 1)
            self.assertTrue(all(editor.visual_candidate_is_acceptable(item) for item in items))

    def test_missing_candidate_retries_and_fails_closed_if_still_incomplete(self):
        items = [candidate(3), candidate(4)]
        with patch.object(editor, "_post_ollama_request", return_value=envelope(verdict(3))) as post:
            self.rank(items)
        self.assertEqual(post.call_count, 2)
        self.assertTrue(all(not editor.visual_candidate_is_acceptable(item) for item in items))
        self.assertIn("1/2 candidate verdicts", items[0].visual_reason)

    def test_transport_error_and_cancellation_do_not_retry(self):
        for failure in (urllib.error.URLError("Connection refused"), TimeoutError("Timeout"), InterruptedError()):
            with self.subTest(failure=type(failure).__name__):
                item = candidate()
                with patch.object(editor, "_post_ollama_request", side_effect=failure) as post:
                    if isinstance(failure, InterruptedError):
                        with self.assertRaises(InterruptedError):
                            self.rank([item])
                    else:
                        self.rank([item])
                self.assertEqual(post.call_count, 1)
                self.assertFalse(editor.visual_candidate_is_acceptable(item))

    def test_completed_http_response_diagnostics_are_sanitized(self):
        for raw, expected in (
            (b"  ", "blank HTTP response"),
            (b"RAW_PRIVATE_MARKER", "malformed JSON HTTP response"),
            (b"[]", "non-object JSON envelope"),
        ):
            with self.subTest(expected=expected):
                with self.assertRaises(editor.VisualVerdictError) as failure:
                    editor.decode_ollama_envelope(raw, status=200, content_type="private/PRIVATE_MARKER")
                summary = str(failure.exception)
                self.assertIn(expected, summary)
                self.assertIn(f"HTTP 200, content type other, {len(raw)} bytes", summary)
                self.assertNotIn("PRIVATE_MARKER", summary)

    def test_completed_non_success_http_does_not_read_or_report_error_body(self):
        connection = MagicMock()
        response = connection.getresponse.return_value
        response.status = 500
        response.getheader.return_value = "application/json"
        with patch.object(editor.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(urllib.error.URLError) as failure:
                editor._post_ollama_request(b"{}")
        self.assertIn("HTTP 500", str(failure.exception))
        response.read.assert_not_called()

    def test_retry_timeout_stops_waiting_without_a_response(self):
        connection = MagicMock()
        finished = MagicMock()
        finished.wait.return_value = False
        with (
            patch.object(editor.http.client, "HTTPConnection", return_value=connection),
            patch.object(editor.threading, "Event", return_value=finished),
            patch.object(editor.threading, "Thread"),
            patch.object(editor.time, "monotonic", side_effect=[100, 126]),
        ):
            with self.assertRaisesRegex(TimeoutError, "bounded Ollama visual-response retry timed out"):
                editor._post_ollama_request(b"{}", retry_timeout=25)
        connection.close.assert_called_once()

    def test_transport_errors_never_log_a_malformed_status_line(self):
        connection = MagicMock()
        connection.getresponse.side_effect = editor.http.client.BadStatusLine("PRIVATE_MARKER")
        with patch.object(editor.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(urllib.error.URLError) as failure:
                editor._post_ollama_request(b"{}")
        self.assertIn("BadStatusLine", str(failure.exception))
        self.assertNotIn("PRIVATE_MARKER", str(failure.exception))
