"""One-click first-launch setup: everything SOE needs, installed after one confirmation.

FFmpeg, yt-dlp and Deno ship inside the app. What is left is downloaded here,
only after the user presses "Set up everything" in SOE, and only from the
official sources:

* Ollama, the local AI engine, from ollama.com (Windows installer or macOS app),
  checked for a valid Ollama code signature before it is run or copied.
* The local vision model, sized to this computer's memory and graphics card,
  pulled through Ollama itself.
* The Whisper speech model, from its official Hugging Face repository through
  faster-whisper, so the first scan does not stall on a download.

Nothing is posted, and nothing runs with administrator rights.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

VISION_LARGE = "qwen3.5:9b"
VISION_SMALL = "qwen3.5:4b"
SPEECH_CPU = "small"
SPEECH_GPU = "large-v3-turbo"

OLLAMA_DOWNLOADS = {
    "win32": "https://ollama.com/download/OllamaSetup.exe",
    "darwin": "https://ollama.com/download/Ollama.dmg",
}
# ollama.com hands the download to Ollama's own GitHub release assets.
ALLOWED_DOWNLOAD_HOSTS = {
    "ollama.com", "www.ollama.com", "github.com",
    "objects.githubusercontent.com", "release-assets.githubusercontent.com",
}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

STATE_LOCK = threading.Lock()
STATE: dict[str, Any] = {"status": "idle", "step": "", "progress": 0, "message": "", "error": None}


# --------------------------------------------------------------------------- machine and models

def _run(cmd: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=NO_WINDOW, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def total_memory_gb() -> float:
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return status.ullTotalPhys / 1024 ** 3
        if sys.platform == "darwin":
            result = _run(["sysctl", "-n", "hw.memsize"])
            return int(result.stdout.strip()) / 1024 ** 3 if result and result.returncode == 0 else 0.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return 0.0


def nvidia_memory_gb() -> float:
    if sys.platform == "darwin":
        return 0.0
    result = _run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"])
    if not result or result.returncode != 0:
        return 0.0
    values = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", result.stdout)]
    return max(values) / 1024 if values else 0.0


def machine_profile() -> dict[str, Any]:
    return {
        "platform": sys.platform,
        "apple_silicon": sys.platform == "darwin" and platform.machine() == "arm64",
        "memory_gb": round(total_memory_gb(), 1),
        "nvidia_gb": round(nvidia_memory_gb(), 1),
    }


def choose_models(profile: dict[str, Any]) -> dict[str, str]:
    """Pick the best local models this machine runs comfortably."""
    memory, vram = float(profile.get("memory_gb") or 0), float(profile.get("nvidia_gb") or 0)
    # A "16 GB" machine reports a little under 16, so leave some slack.
    big_enough = vram >= 7.5 or memory >= 15
    vision = VISION_LARGE if big_enough else VISION_SMALL
    speech = SPEECH_GPU if vram >= 5.5 else SPEECH_CPU
    if vram >= 7.5:
        why = f"your {vram:.0f} GB graphics card runs the larger vision model"
    elif big_enough:
        why = f"your {memory:.0f} GB of memory runs the larger vision model"
    else:
        why = f"the smaller vision model keeps SOE responsive with {memory:.0f} GB of memory"
    return {"vision": vision, "speech": speech, "why": why}


# --------------------------------------------------------------------------- saved choice

def _choice_file() -> Path:
    from soe_paths import ROOT
    return ROOT / "setup.json"


def load_choice() -> dict[str, Any]:
    try:
        data = json.loads(_choice_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_choice(models: dict[str, str]) -> None:
    path = _choice_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"vision": models["vision"], "speech": models["speech"]}, indent=2),
                    encoding="utf-8")


def apply_saved_choice(environ: dict[str, str] | None = None) -> None:
    """Before SOE's modules load, use the models chosen at setup unless the env overrides them."""
    environ = os.environ if environ is None else environ
    choice = load_choice()
    if choice.get("vision") in {VISION_LARGE, VISION_SMALL}:
        environ.setdefault("SOE_OLLAMA_MODEL", choice["vision"])
    if choice.get("speech") in {SPEECH_CPU, SPEECH_GPU}:
        environ.setdefault("SOE_WHISPER_MODEL", SPEECH_CPU)
        environ.setdefault("SOE_WHISPER_GPU_MODEL", choice["speech"])


def activate_vision_model(name: str, ingest: Any = None) -> None:
    """Switch the running app to the chosen model without a restart."""
    os.environ["SOE_OLLAMA_MODEL"] = name
    if ingest is not None:
        ingest.DEFAULT_VISUAL_AI_MODEL = name
    for module_name, attribute in (("soe_twitch_auto_ingest", "DEFAULT_VISUAL_AI_MODEL"),
                                   ("soe_clip_factory", "OLLAMA_MODEL")):
        module = sys.modules.get(module_name)
        if module is not None:
            setattr(module, attribute, name)


# --------------------------------------------------------------------------- downloads

def safe_download_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in ALLOWED_DOWNLOAD_HOSTS


def download(url: str, dest: Path, progress: Callable[[int], None]) -> Path:
    if not safe_download_url(url):
        raise RuntimeError("SOE only downloads Ollama from its official site.")
    request = urllib.request.Request(url, headers={"User-Agent": "SOE-Setup"})
    with urllib.request.urlopen(request, timeout=60) as response:
        if not safe_download_url(response.geturl()):
            raise RuntimeError("The Ollama download was redirected somewhere unexpected, so SOE stopped.")
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        with dest.open("wb") as handle:
            while chunk := response.read(1024 * 256):
                handle.write(chunk)
                done += len(chunk)
                if total:
                    progress(min(99, done * 100 // total))
    return dest


def verify_windows_signature(path: Path) -> None:
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $args[0]; "
              "Write-Output ($s.Status.ToString() + '|' + $s.SignerCertificate.Subject)")
    result = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script, str(path)], timeout=60)
    output = (result.stdout if result else "").strip()
    status, _, subject = output.partition("|")
    if status != "Valid" or "ollama" not in subject.lower():
        raise RuntimeError("The Ollama installer did not carry a valid Ollama signature, so SOE did not run it.")


def verify_mac_signature(app: Path) -> None:
    check = _run(["codesign", "--verify", "--deep", "--strict", str(app)], timeout=120)
    detail = _run(["codesign", "-dv", "--verbose=2", str(app)], timeout=60)
    authority = (detail.stderr if detail else "")
    if (not check or check.returncode != 0
            or "Developer ID Application:" not in authority or "ollama" not in authority.lower()):
        raise RuntimeError("The Ollama app did not carry a valid Ollama signature, so SOE did not install it.")


def install_ollama(progress: Callable[[int], None]) -> None:
    url = OLLAMA_DOWNLOADS.get(sys.platform)
    if not url:
        raise RuntimeError("Automatic Ollama install is available on Windows and macOS.")
    with tempfile.TemporaryDirectory(prefix="soe-ollama-") as folder:
        target = Path(folder) / Path(urllib.parse.urlsplit(url).path).name
        download(url, target, progress)
        if sys.platform == "win32":
            verify_windows_signature(target)
            # Per-user install; no administrator prompt.
            result = _run([str(target), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=900)
            if not result or result.returncode != 0:
                raise RuntimeError("The Ollama installer did not finish. Run SOE's setup again.")
            return
        mount = Path(folder) / "mount"
        mount.mkdir()
        attach = _run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(target)],
                      timeout=300)
        if not attach or attach.returncode != 0:
            raise RuntimeError("SOE could not open the Ollama download.")
        try:
            app = mount / "Ollama.app"
            verify_mac_signature(app)
            destination = Path.home() / "Applications" / "Ollama.app"
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                shutil.rmtree(destination)
            copy = _run(["ditto", str(app), str(destination)], timeout=600)
            if not copy or copy.returncode != 0:
                raise RuntimeError("SOE could not copy Ollama into your Applications folder.")
        finally:
            _run(["hdiutil", "detach", str(mount), "-quiet"], timeout=120)


def speech_model_ready(name: str) -> bool:
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True
    except Exception:
        return False


def fetch_speech_model(name: str) -> None:
    from faster_whisper.utils import download_model
    download_model(name)


# --------------------------------------------------------------------------- status and run

def installed_vision_model(ingest: Any) -> str | None:
    """A SOE vision model already pulled into a running Ollama, best first."""
    try:
        names = {str(item.get("name") or item.get("model") or "").strip().casefold()
                 for item in ingest.ollama_api_tags(timeout=1.5).get("models") or [] if isinstance(item, dict)}
    except Exception:
        return None
    current = str(ingest.DEFAULT_VISUAL_AI_MODEL)
    for name in (current, VISION_LARGE, VISION_SMALL):
        if name.casefold() in names:
            return name
    return None



def _set(**updates: Any) -> None:
    with STATE_LOCK:
        STATE.update(updates)


def snapshot() -> dict[str, Any]:
    with STATE_LOCK:
        return dict(STATE)


def plan(ingest: Any) -> dict[str, Any]:
    """What is ready and what one click would set up. Downloads nothing."""
    profile = machine_profile()
    models = choose_models(profile)
    visual = ingest.inspect_visual_ai(timeout=1.5)
    existing = installed_vision_model(ingest) if visual.get("server_ready") else None
    if existing:
        models["vision"] = existing  # reuse a model that is already downloaded
    ollama_installed = bool(visual.get("server_ready") or ingest.ollama_binary_path())
    speech = [SPEECH_CPU] + ([models["speech"]] if models["speech"] != SPEECH_CPU else [])
    steps = [
        {"id": "ollama", "label": "Local AI engine (Ollama)", "ready": ollama_installed},
        {"id": "vision", "label": f"Vision model {models['vision']}", "ready": bool(existing)},
        {"id": "speech", "label": "Speech model (" + ", ".join(speech) + ")",
         "ready": all(speech_model_ready(name) for name in speech)},
    ]
    if not ollama_installed and sys.platform not in OLLAMA_DOWNLOADS:
        steps[0]["note"] = "Install Ollama yourself on this system."
    return {
        "needed": not all(step["ready"] for step in steps),
        "steps": steps, "machine": profile, "models": models,
        "dismissed": bool(load_choice().get("dismissed")), "run": snapshot(),
    }


def dismiss() -> None:
    choice = load_choice()
    choice["dismissed"] = True
    path = _choice_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(choice, indent=2), encoding="utf-8")


def run_setup(ingest: Any) -> None:
    try:
        models = choose_models(machine_profile())

        if not (ingest.inspect_visual_ai(timeout=1.5).get("server_ready") or ingest.ollama_binary_path()):
            _set(step="ollama", progress=0, message="Downloading Ollama from ollama.com…")
            install_ollama(lambda pct: _set(progress=pct, message=f"Downloading Ollama… {pct}%"))
            for _ in range(30):
                if ingest.ollama_binary_path():
                    break
                time.sleep(1)
            if not ingest.ollama_binary_path():
                raise RuntimeError("Ollama installed but SOE could not find it yet. Restart SOE and run setup again.")

        # Start the installed Ollama (downloads nothing), then reuse any model it already has.
        _set(step="vision", progress=0, message="Checking the models Ollama already has…")
        if not ingest.inspect_visual_ai(timeout=1.5).get("server_ready"):
            ingest.run_visual_ai_setup(allow_download=False)
        existing = installed_vision_model(ingest)
        if existing:
            models["vision"] = existing
        save_choice(models)
        activate_vision_model(models["vision"], ingest)
        _set(step="vision", progress=0, message=f"Getting the {models['vision']} vision model ready…")
        ingest.set_visual_ai_setup_state(model=models["vision"])
        ingest.run_visual_ai_setup(allow_download=True)
        visual = ingest.visual_ai_setup_snapshot()
        if visual.get("status") != "ready":
            raise RuntimeError(visual.get("error") or visual.get("message") or "The vision model did not finish.")

        speech = [SPEECH_CPU] + ([models["speech"]] if models["speech"] != SPEECH_CPU else [])
        for index, name in enumerate(speech, 1):
            if not speech_model_ready(name):
                _set(step="speech", progress=0,
                     message=f"Downloading the {name} speech model ({index}/{len(speech)})…")
                fetch_speech_model(name)
        _set(status="ready", step="", progress=100, error=None,
             message="SOE is set up. Press Scan to post and it does the rest.")
    except Exception as exc:
        _set(status="error", error=str(exc)[:500], message="Setup stopped before it finished.")


def start(ingest: Any) -> bool:
    with STATE_LOCK:
        if STATE.get("status") == "running":
            return False
        STATE.update(status="running", step="", progress=0, message="Starting setup…", error=None)
    threading.Thread(target=run_setup, args=(ingest,), name="soe-first-launch-setup", daemon=True).start()
    return True
