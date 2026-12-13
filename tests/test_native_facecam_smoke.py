from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np

import soe_native_facecam_smoke as smoke


class NativeFacecamSmokeTests(unittest.TestCase):
    def test_requirements_pin_the_only_cv2_wheel(self):
        requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
        wheel_lines = [line for line in requirements.splitlines() if line.startswith("opencv-")]
        self.assertEqual(wheel_lines, [f"opencv-python=={smoke.OPENCV_WHEEL_VERSION}"])

    def test_build_preflight_rejects_overlapping_cv2_providers(self):
        def metadata_version(name):
            installed = {"opencv-python": smoke.OPENCV_WHEEL_VERSION, "opencv-python-headless": "5.1.0.95"}
            if name not in installed:
                raise smoke.metadata.PackageNotFoundError(name)
            return installed[name]

        with patch.object(smoke.metadata, "version", side_effect=metadata_version):
            with self.assertRaisesRegex(RuntimeError, "headless"):
                smoke.verify_single_cv2_provider()

    def test_frozen_probe_instantiates_and_exercises_the_bundled_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native = root / "cv2" / "cv2.pyd"
            native.parent.mkdir()
            native.touch()
            cascade = native.parent / "haarcascade_frontalface_default.xml"
            cascade.touch()
            loader = Mock()
            loader.return_value.empty.return_value = False
            cv2 = types.SimpleNamespace(
                _native=types.SimpleNamespace(__file__=str(native)),
                __version__=smoke.OPENCV_NATIVE_VERSION,
                CascadeClassifier=loader, data=types.SimpleNamespace(haarcascades=str(native.parent)),
            )
            with (
                patch.dict(sys.modules, {"cv2": cv2}),
                patch.object(sys, "_MEIPASS", str(root), create=True),
                patch.object(sys, "frozen", True, create=True),
            ):
                self.assertIn("Native facecam smoke passed", smoke.verify_native_facecam_runtime(require_frozen=True))
                loader.assert_called_once_with(str(cascade))
                np.testing.assert_array_equal(
                    loader.return_value.detectMultiScale.call_args.args[0], np.zeros((64, 64), dtype=np.uint8)
                )
                with patch.object(sys, "_MEIPASS", str(root / "wrong_bundle")):
                    with self.assertRaisesRegex(RuntimeError, "outside the SOE bundle"):
                        smoke.verify_native_facecam_runtime(require_frozen=True)
                loader.return_value.empty.return_value = True
                with self.assertRaisesRegex(RuntimeError, "could not load"):
                    smoke.verify_native_facecam_runtime(require_frozen=True)
