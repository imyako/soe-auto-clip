from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soe_core


class ScanCancellationTests(unittest.TestCase):
    def tearDown(self) -> None:
        soe_core.configure_process_control()

    def test_process_observer_reports_exact_process_start_and_finish(self) -> None:
        observed = []
        process = Mock()
        soe_core.configure_process_control(
            process_observer=lambda child, active: observed.append((child, active))
        )
        with patch("soe_core.subprocess.Popen", return_value=process), patch(
            "soe_core.time.monotonic", return_value=100.0
        ):
            process.communicate.side_effect = [
                soe_core.subprocess.TimeoutExpired(["x"], 0.1), ("", "")
            ]
            process.returncode = 0
            result = soe_core._run_observed_command(["fake-media-tool"], timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(observed, [(process, True), (process, False)])

    def test_cancelled_scan_does_not_affect_an_independent_live_editor(self) -> None:
        observed = []
        live_cancelled = []
        soe_core.configure_process_control(
            cancel_checker=lambda: True,
            process_observer=lambda child, active: observed.append((child, active)),
        )

        def live_editor():
            try:
                soe_core.check_process_cancelled()
                result = soe_core._run_tool_command(
                    [sys.executable, "-c", "print('independent live output')"], timeout=5,
                )
                live_cancelled.append(result.stdout.strip())
            except InterruptedError:
                live_cancelled.append("incorrectly cancelled")

        live = threading.Thread(target=live_editor)
        live.start()
        live.join(timeout=7)
        self.assertFalse(live.is_alive())
        self.assertEqual(live_cancelled, ["independent live output"])
        self.assertEqual(observed, [])
        with self.assertRaises(InterruptedError):
            soe_core.check_process_cancelled()

    def test_safe_boundary_raises_when_scan_is_cancelled(self) -> None:
        soe_core.configure_process_control(cancel_checker=lambda: True)
        with self.assertRaisesRegex(InterruptedError, "Scan cancelled by user"):
            soe_core.check_process_cancelled()

    def test_observed_tool_process_is_terminated_when_cancelled(self) -> None:
        process = Mock()
        process.poll.return_value = None
        process.returncode = -9
        process.communicate.return_value = ("", "")

        soe_core.configure_process_control(cancel_checker=lambda: True)
        with patch("soe_core.subprocess.Popen", return_value=process), patch(
            "soe_core._stop_command_tree"
        ) as stop_tree:
            with self.assertRaisesRegex(InterruptedError, "Scan cancelled by user"):
                soe_core._run_observed_command(["fake-media-tool"], timeout=5)

        stop_tree.assert_called_once_with(process)
        process.communicate.assert_called_once()

    def test_cancel_flag_set_while_communicate_returns_is_not_a_render_failure(self) -> None:
        process = Mock()
        process.returncode = -9
        process.communicate.return_value = ("", "")

        cancel_checks = iter([False, True])
        soe_core.configure_process_control(cancel_checker=lambda: next(cancel_checks))
        with patch("soe_core.subprocess.Popen", return_value=process), patch(
            "soe_core._stop_command_tree"
        ):
            with self.assertRaisesRegex(InterruptedError, "Scan cancelled by user"):
                soe_core._run_observed_command(["fake-media-tool"], timeout=5)

    def test_observed_tool_process_respects_timeout(self) -> None:
        process = Mock()
        process.poll.return_value = None
        process.returncode = -9
        process.communicate.return_value = ("", "")

        soe_core.configure_process_control(cancel_checker=lambda: False)
        with patch("soe_core.subprocess.Popen", return_value=process), patch(
            "soe_core.time.monotonic", side_effect=[100.0, 106.0]
        ), patch("soe_core._stop_command_tree") as stop_tree:
            with self.assertRaises(soe_core.subprocess.TimeoutExpired):
                soe_core._run_observed_command(["fake-media-tool"], timeout=5)

        stop_tree.assert_called_once_with(process)


if __name__ == "__main__":
    unittest.main()
