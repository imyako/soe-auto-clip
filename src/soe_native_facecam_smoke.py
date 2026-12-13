"""Verify the actual OpenCV binding and Haar model used by packaged SOE."""
from importlib import metadata
from pathlib import Path
import sys


OPENCV_WHEEL_VERSION = "4.13.0.92"
OPENCV_NATIVE_VERSION = "4.13.0"
OPENCV_PROVIDERS = (
    "opencv-python",
    "opencv-python-headless",
    "opencv-contrib-python",
    "opencv-contrib-python-headless",
)


def verify_single_cv2_provider() -> None:
    installed = {}
    for provider in OPENCV_PROVIDERS:
        try:
            installed[provider] = metadata.version(provider)
        except metadata.PackageNotFoundError:
            continue
    if installed != {"opencv-python": OPENCV_WHEEL_VERSION}:
        raise RuntimeError(
            f"Expected exactly opencv-python {OPENCV_WHEEL_VERSION}; found cv2 providers: {installed}."
        )


def verify_native_facecam_runtime(*, require_frozen: bool = False) -> str:
    import cv2
    import numpy as np

    # OpenCV's Python bootstrap retains the underlying native extension as
    # cv2._native. Confirm that binary, not just cv2/__init__.py, is bundled.
    native_module = getattr(cv2, "_native", cv2)
    origin = Path(getattr(native_module, "__file__", "") or ".").resolve()
    if not origin.is_file() or origin.suffix not in {".pyd", ".so", ".dylib"}:
        raise RuntimeError(f"OpenCV did not load a native extension: {origin}.")
    if getattr(cv2, "__version__", None) != OPENCV_NATIVE_VERSION:
        raise RuntimeError(f"Unexpected native OpenCV {getattr(cv2, '__version__', None)} at {origin}.")
    loader = getattr(cv2, "CascadeClassifier", None)
    if not callable(loader):
        raise RuntimeError(f"OpenCV {cv2.__version__} at {origin} has no CascadeClassifier.")
    data_path = getattr(getattr(cv2, "data", None), "haarcascades", None)
    if not data_path:
        raise RuntimeError(f"OpenCV {cv2.__version__} at {origin} has no bundled Haar data path.")
    cascade = (Path(data_path) / "haarcascade_frontalface_default.xml").resolve()
    if not cascade.is_file():
        raise RuntimeError(f"Haar facecam model is missing: {cascade}.")
    if require_frozen:
        frozen_root = getattr(sys, "_MEIPASS", None)
        if not getattr(sys, "frozen", False) or not frozen_root:
            raise RuntimeError("Native facecam smoke test was not run from a frozen SOE package.")
        bundle_roots = [Path(frozen_root).resolve()]
        executable = Path(sys.executable).resolve()
        if sys.platform == "darwin" and executable.parent.name == "MacOS":
            # PyInstaller relocates data into Resources and binaries into
            # Frameworks, with package-directory symlinks between them.
            bundle_roots.append(executable.parent.parent)
        for path in (origin, cascade):
            if not any(path.is_relative_to(root) for root in bundle_roots):
                raise RuntimeError(f"Facecam runtime file came from outside the SOE bundle: {path}.")
    classifier = loader(str(cascade))
    if classifier.empty():
        raise RuntimeError(f"OpenCV could not load the Haar facecam model: {cascade}.")
    classifier.detectMultiScale(np.zeros((64, 64), dtype=np.uint8))
    return f"Native facecam smoke passed: OpenCV {cv2.__version__}; {origin}; loaded {cascade}."


if __name__ == "__main__":
    verify_single_cv2_provider()
    print(verify_native_facecam_runtime())
