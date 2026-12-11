"""Packaged Windows entry point for SOE Auto-Clip.

SOE.exe stores writable settings/media under %LOCALAPPDATA%\\YaKo\\SOE while
keeping the installed executable and bundled command-line tools separate.
"""
from __future__ import annotations

import os
import shutil
import sys
import traceback
from pathlib import Path


def configure_packaged_runtime() -> Path:
    install_root = Path(sys.executable).resolve().parent
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    data_root = local_app_data / "YaKo" / "SOE"
    data_root.mkdir(parents=True, exist_ok=True)
    tools_root = install_root / "tools"

    os.environ["SOE_HOME"] = str(data_root)
    os.environ["SOE_TOOLS_DIR"] = str(tools_root)

    search_paths = [str(tools_root / "ffmpeg"), str(tools_root)]
    existing = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join(search_paths + [existing])

    bundled_root = Path(getattr(sys, "_MEIPASS", install_root))
    dashboard_source = bundled_root / "assets" / "twitch_auto.html"
    dashboard_target = data_root / "twitch_auto.html"
    if dashboard_source.is_file():
        try:
            shutil.copy2(dashboard_source, dashboard_target)
        except OSError:
            if not dashboard_target.is_file():
                raise

    for folder in ("review_data", "downloads", "music", "inbox", "upload_queue", "logs"):
        (data_root / folder).mkdir(parents=True, exist_ok=True)

    # Move older exports out of the private app-data folder into Videos\\clips.
    legacy_clips = data_root / "clips"
    videos_clips = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Videos" / "clips"
    if legacy_clips.is_dir():
        for old_file in legacy_clips.rglob("*"):
            if not old_file.is_file():
                continue
            destination = videos_clips / old_file.relative_to(legacy_clips)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                shutil.move(str(old_file), str(destination))

    log_file = data_root / "logs" / "soe.log"
    log = log_file.open("a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log
    return data_root


def main() -> int:
    try:
        if getattr(sys, "frozen", False):
            configure_packaged_runtime()
        from soe_twitch_auto_ingest import main as run_soe
        run_soe()
        return 0
    except Exception as exc:
        detail = f"SOE could not start: {type(exc).__name__}: {exc}"
        try:
            root = configure_packaged_runtime()
            with (root / "logs" / "soe.log").open("a", encoding="utf-8") as log:
                log.write("\\n" + traceback.format_exc() + "\\n")
        except Exception:
            pass
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, detail, "SOE Auto-Clip", 0x10)
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
