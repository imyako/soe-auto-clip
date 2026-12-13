from __future__ import annotations

import sys
import threading
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from soe_clip_factory import scene_boundaries
from soe_core import capture_process_cancel_checker, configure_process_control


class SceneCancellationTests(unittest.TestCase):
    def tearDown(self) -> None:
        configure_process_control()

    def test_scene_monitor_carries_only_its_own_scan_checker(self) -> None:
        cancel = threading.Event()
        stopped = threading.Event()
        unrelated_saw_cancel = []
        configure_process_control(cancel_checker=cancel.is_set)

        class FakeSceneManager:
            def add_detector(self, _detector):
                pass

            def detect_scenes(self, **_kwargs):
                cancel.set()
                unrelated = threading.Thread(
                    target=lambda: unrelated_saw_cancel.append(capture_process_cancel_checker()())
                )
                unrelated.start()
                unrelated.join(timeout=1)
                if not stopped.wait(timeout=1):
                    raise AssertionError("Optional frame detector kept running after Scan Cancel.")

            def stop(self):
                stopped.set()

        scenedetect = SimpleNamespace(
            AdaptiveDetector=object,
            SceneManager=FakeSceneManager,
            open_video=lambda _path: nullcontext(object()),
        )
        with patch.dict(sys.modules, {"scenedetect": scenedetect}):
            with self.assertRaisesRegex(InterruptedError, "Scan cancelled"):
                scene_boundaries(Path("synthetic.mp4"))
        self.assertTrue(stopped.is_set())
        self.assertEqual(unrelated_saw_cancel, [False])
