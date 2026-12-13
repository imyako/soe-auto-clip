"""Cross-platform packaged entry point for SOE Stream Optimization Engine."""
from __future__ import annotations

import json
import os
import shutil
import sys
import traceback
from pathlib import Path



def repair_legacy_clip_manifest_paths(legacy_root: Path, clips_root: Path) -> int:
    """Rewrite old absolute export paths after legacy clip folders are moved."""
    legacy_root = legacy_root.expanduser().resolve()
    clips_root = clips_root.expanduser().resolve()
    if not clips_root.is_dir():
        return 0

    repaired = 0
    for manifest in clips_root.rglob("selected_clips.json"):
        try:
            records = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(records, list):
            continue

        changed = False
        for record in records:
            if not isinstance(record, dict):
                continue
            value = record.get("file")
            if not isinstance(value, str) or not value.strip():
                continue
            old_path = Path(value).expanduser()
            if not old_path.is_absolute():
                continue
            try:
                relative = old_path.resolve(strict=False).relative_to(legacy_root)
            except (OSError, ValueError):
                continue
            relocated = clips_root / relative
            if relocated.is_file():
                record["file"] = str(relocated.resolve())
                changed = True
                repaired += 1

        if changed:
            try:
                manifest.write_text(
                    json.dumps(records, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            except OSError:
                continue
    return repaired


def configure_packaged_runtime() -> Path:
    install_root = Path(sys.executable).resolve().parent
    is_preview = (install_root / "SOE-preview.txt").is_file()
    data_name = "SOE Preview" if is_preview else "SOE"
    if sys.platform == "darwin":
        data_root = Path.home() / "Library" / "Application Support" / "YaKo" / data_name
    elif os.name == "nt":
        local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        data_root = local_app_data / "YaKo" / data_name
    else:
        data_root = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "YaKo" / data_name
    data_root.mkdir(parents=True, exist_ok=True)
    tools_root = install_root / "tools"

    os.environ["SOE_RUNTIME_CHANNEL"] = "preview" if is_preview else "stable"
    os.environ["SOE_HOME"] = str(data_root)
    os.environ["SOE_TOOLS_DIR"] = str(tools_root)
    if is_preview:
        # Keep test state and exports separate from the stable installation.
        os.environ["SOE_CLIPS_DIR"] = str(data_root / "clips")

    search_paths = [str(tools_root / "ffmpeg"), str(tools_root)]
    existing = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join(search_paths + [existing])

    bundled_root = Path(getattr(sys, "_MEIPASS", install_root))
    dashboard_candidates = [
        bundled_root / "assets" / "twitch_auto.html",
        install_root / "assets" / "twitch_auto.html",
        install_root.parent / "Resources" / "assets" / "twitch_auto.html",
    ]
    dashboard_source = next((candidate for candidate in dashboard_candidates if candidate.is_file()), dashboard_candidates[0])
    dashboard_target = data_root / "twitch_auto.html"
    dashboard_for_server = dashboard_source
    if dashboard_source.is_file():
        try:
            shutil.copy2(dashboard_source, dashboard_target)
        except OSError:
            if not dashboard_target.is_file():
                raise
            dashboard_for_server = dashboard_target
    elif dashboard_target.is_file():
        dashboard_for_server = dashboard_target
    os.environ["SOE_DASHBOARD_FILE"] = str(dashboard_for_server)

    for folder in ("review_data", "downloads", "music", "inbox", "upload_queue", "logs"):
        (data_root / folder).mkdir(parents=True, exist_ok=True)

    # Move older exports into the user's standard media library once.
    from soe_paths import CLIPS_ROOT
    legacy_clips = data_root / "clips"
    videos_clips = CLIPS_ROOT
    if not is_preview:
        if legacy_clips.is_dir():
            for old_file in legacy_clips.rglob("*"):
                if not old_file.is_file():
                    continue
                destination = videos_clips / old_file.relative_to(legacy_clips)
                destination.parent.mkdir(parents=True, exist_ok=True)
                if not destination.exists():
                    shutil.move(str(old_file), str(destination))

        repair_legacy_clip_manifest_paths(legacy_clips, videos_clips)

    log_file = data_root / "logs" / "soe.log"
    log = log_file.open("a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log
    return data_root


def append_startup_exception_log(log_file: Path, traceback_text: str) -> None:
    """Append a readable startup traceback to the user's SOE log."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("a", encoding="utf-8") as log:
        log.write("\n" + traceback_text.rstrip() + "\n")


def main() -> int:
    # Dispatch the owned speech worker before GUI setup, migrations and server bind.
    if sys.argv[1:2] == ["--soe-transcription-worker"]:
        from soe_transcription_worker import worker_main
        return worker_main(sys.argv[2:])
    try:
        if getattr(sys, "frozen", False):
            configure_packaged_runtime()
        try:
            from soe_setup import apply_saved_choice
            apply_saved_choice()
        except Exception:
            pass  # setup choices are optional; defaults still work
        from soe_twitch_auto_ingest import main as run_soe
        run_soe()
        return 0
    except Exception as exc:
        detail = f"SOE could not start: {type(exc).__name__}: {exc}"
        try:
            root = configure_packaged_runtime()
            append_startup_exception_log(root / "logs" / "soe.log", traceback.format_exc())
        except Exception:
            pass
        if os.name == "nt" and os.environ.get("SOE_HEADLESS_SMOKE_TEST") != "1":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(0, detail, "SOE Stream Optimization Engine", 0x10)
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
