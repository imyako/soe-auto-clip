from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from youtube_discovery_smoke import evaluate_discovery_result  # noqa: E402


class YouTubeDiscoverySmokeTests(unittest.TestCase):
    def test_usable_search_entries_pass(self) -> None:
        status, message = evaluate_discovery_result(
            0,
            '{"entries":[{"id":"abc123"},{"id":"xyz789"}]}',
            "",
        )
        self.assertEqual(status, "passed")
        self.assertIn("2 usable", message)

    def test_github_hosted_runner_anti_bot_block_is_network_limited(self) -> None:
        status, message = evaluate_discovery_result(
            1,
            "",
            "ERROR: Sign in to confirm you're not a bot.",
        )
        self.assertEqual(status, "network_limited")
        self.assertIn("target computer", message)

    def test_windows_replacement_character_in_antibot_message_is_network_limited(self) -> None:
        status, message = evaluate_discovery_result(
            1,
            "",
            "ERROR: Sign in to confirm you\ufffdre not a bot.",
        )
        self.assertEqual(status, "network_limited")
        self.assertIn("target computer", message)

    def test_literal_escaped_replacement_sequence_is_network_limited(self) -> None:
        status, _ = evaluate_discovery_result(
            1,
            "",
            r"ERROR: Sign in to confirm you\ufffdre not a bot.",
        )
        self.assertEqual(status, "network_limited")

    def test_rate_limit_is_network_limited(self) -> None:
        status, _ = evaluate_discovery_result(1, "", "HTTP Error 429: Too Many Requests")
        self.assertEqual(status, "network_limited")

    def test_other_runtime_failure_is_not_hidden(self) -> None:
        status, message = evaluate_discovery_result(
            1,
            "",
            "ERROR: No supported JavaScript runtime could be found.",
        )
        self.assertEqual(status, "failed")
        self.assertIn("JavaScript runtime", message)

    def test_empty_search_result_without_blocker_fails(self) -> None:
        status, message = evaluate_discovery_result(0, '{"entries":[]}', "")
        self.assertEqual(status, "failed")
        self.assertIn("no usable", message)

    def test_invalid_json_fails(self) -> None:
        status, message = evaluate_discovery_result(0, "not-json", "")
        self.assertEqual(status, "failed")
        self.assertIn("invalid JSON", message)


if __name__ == "__main__":
    unittest.main()
