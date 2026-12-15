"""In This Town projects: one folder per video, and the steps that fill it.

Steps: write the story (local Ollama), voice it (Kokoro or the computer's voice)
with Whisper captions and the Studio script, record the Studio playtest, render.
One step runs at a time, in the background; the dashboard polls status().
"""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from soe_paths import CLIPS_ROOT

from . import captions, recorder, render, story as story_mod, studio, voice

ROOT_DIR = CLIPS_ROOT / "In This Town"
ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[a-z0-9-]{1,40}$")
LEAD_SECONDS = 45.0  # time to switch to Studio and press Play after pressing Record
SETTLE_SECONDS = 1.5  # the director's wait before the slate timer starts
GAP = 0.3

_lock = threading.Lock()
_job: dict[str, Any] = {"state": "idle", "step": "", "message": "", "progress": 0}
_recording: recorder.Recording | None = None


def _set_job(**updates: Any) -> None:
    with _lock:
        _job.update(updates)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "story"


def _projects() -> list[Path]:
    if not ROOT_DIR.is_dir():
        return []
    return sorted((p for p in ROOT_DIR.iterdir() if p.is_dir() and ID_RE.match(p.name)), reverse=True)


def project_dir(project_id: str | None = None) -> Path | None:
    if project_id:
        if not ID_RE.match(project_id):
            return None
        path = ROOT_DIR / project_id
        return path if path.is_dir() else None
    found = _projects()
    return found[0] if found else None


def _load(path: Path) -> dict[str, Any]:
    try:
        return json.loads((path / "project.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save(path: Path, data: dict[str, Any]) -> None:
    tmp = path / "project.json.tmp"
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path / "project.json")


def output_file(path: Path) -> Path:
    return path / f"In_This_Town_{path.name.split('-', 2)[-1]}.mp4"


def find_video(media_id: str) -> dict[str, Any] | None:
    """Look up a finished video by its media id ("itt-<project id>") for the dashboard player."""
    if not media_id.startswith("itt-"):
        return None
    path = project_dir(media_id[4:])
    video = output_file(path) if path else None
    return {"file_path": str(video)} if video and video.is_file() else None


def status() -> dict[str, Any]:
    path = project_dir()
    project = None
    if path:
        data = _load(path)
        video = output_file(path)
        project = {
            "id": path.name, "stage": data.get("stage", "story"), "story": data.get("story"),
            "voice": data.get("voice"), "engine": data.get("engine"), "seconds": data.get("seconds"),
            "video_url": f"/media/itt-{path.name}" if video.is_file() else None,
        }
    with _lock:
        job = dict(_job)
    return {"job": job, "project": project, "voice": voice.voice_status(),
            "styles": list(story_mod.STYLES), "can_record": os.name == "nt" or sys.platform == "darwin"}


def _run(step: str, work: Callable[[], None]) -> bool:
    with _lock:
        if _job["state"] == "running":
            return False
        _job.update(state="running", step=step, message="Starting…", progress=0)

    def runner() -> None:
        try:
            work()
            _set_job(state="done", progress=100)
        except Exception as exc:  # shown to the creator, never swallowed
            _set_job(state="error", message=str(exc)[:500])

    threading.Thread(target=runner, name=f"soe-in-this-town-{step}", daemon=True).start()
    return True


# --------------------------------------------------------------------------- steps

def start_story(idea: str = "", style: str = "", ask: Callable[[str], str] | None = None) -> bool:
    def work() -> None:
        from soe_ai_text import _ask_local
        _set_job(message="Writing the story with your local AI…")
        result = story_mod.write_story(idea, ask or _ask_local)
        if style in story_mod.STYLES:
            result["town_style"] = style
        path = ROOT_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{_slug(result['rule'])}"
        path.mkdir(parents=True, exist_ok=True)
        _save(path, {"stage": "story", "story": result, "seed": random.randint(1, 999999), "idea": idea})
        _set_job(message="Story ready. Edit any line, then make the voice.")
    return _run("story", work)


def save_story(lines: str, title: str | None = None, style: str | None = None) -> dict[str, Any]:
    path = project_dir()
    if not path:
        raise ValueError("Write a story first.")
    data = _load(path)
    data["story"] = story_mod.edit_story(data["story"], lines, title, style)
    data["stage"] = "story"  # the voice and Studio script no longer match
    _save(path, data)
    return data["story"]


def start_voice(voice_name: str = voice.DEFAULT_VOICE) -> bool:
    path = project_dir()
    if not path:
        raise ValueError("Write a story first.")

    def work() -> None:
        data = _load(path)
        beats = data["story"]["beats"]
        parts, engine = [], ""
        (path / "lines").mkdir(exist_ok=True)
        for index, beat in enumerate(beats):
            _set_job(message=f"Voicing line {index + 1} of {len(beats)}…", progress=int(70 * index / len(beats)))
            part = path / "lines" / f"line_{index + 1:02d}.wav"
            engine = voice.synthesize(beat["line"], part, voice_name)
            parts.append(part)
        lengths = voice.join_lines(parts, path / "narration.wav", GAP)
        _set_job(message="Timing the captions with Whisper…", progress=75)
        lines = [b["line"] for b in beats]
        words = captions.whisper_words(path / "narration.wav", " ".join(lines))
        timing = "whisper"
        if not words:
            words, timing = captions.even_words(lines, lengths, GAP), "even"
        captions.write_ass(words, data["story"]["rule"], path / "captions.ass")
        _set_job(message="Writing the Studio script…", progress=92)
        plan = studio.build_plan(data["story"], lengths, data["seed"])
        (path / "studio_script.lua").write_text(studio.build_script(plan), encoding="utf-8")
        data.update(stage="voiced", voice=voice_name, engine=engine, lengths=lengths,
                    seconds=round(sum(lengths), 2), captions=timing)
        _save(path, data)
        _set_job(message="Voice and Studio script ready. Copy the script into Studio.")
    return _run("voice", work)


def studio_script() -> str:
    path = project_dir()
    script = path / "studio_script.lua" if path else None
    if not script or not script.is_file() or _load(path).get("stage") == "story":
        raise ValueError("Make the voice first; the Studio script is timed to it.")
    return script.read_text(encoding="utf-8")


def _render(path: Path, data: dict[str, Any]) -> None:
    _set_job(message="Finding the first frame…", progress=80)
    view = recorder.find_slate(path / "recording.mp4")
    _set_job(message="Rendering the Short…", progress=88)
    render.render(path, path / "recording.mp4", output_file(path), view, float(data["seconds"]))
    data.update(stage="done", view=view)
    _save(path, data)
    _set_job(message="Your In This Town video is ready.")


def start_record() -> bool:
    path = project_dir()
    data = _load(path) if path else {}
    if data.get("stage") not in {"voiced", "recorded", "done"}:
        raise ValueError("Make the voice and run the Studio script first.")

    def work() -> None:
        global _recording
        seconds = LEAD_SECONDS + SETTLE_SECONDS + studio.SLATE_SECONDS + float(data["seconds"]) + 3
        _recording = recorder.Recording(path / "recording.mp4", seconds)
        _recording.start()
        began = time.time()
        while _recording.process and _recording.process.poll() is None:
            elapsed = time.time() - began
            left = int(LEAD_SECONDS - elapsed)
            _set_job(progress=int(75 * min(1.0, elapsed / seconds)),
                     message=(f"Recording. Switch to Studio and press Play within {left} s." if left > 0
                              else "Recording the shots…"))
            time.sleep(0.5)
        code = _recording.wait()
        _recording = None
        if code != 0 and not (path / "recording.mp4").is_file():
            raise RuntimeError("The screen recording failed. See recording.log in the project folder.")
        data["stage"] = "recorded"
        _save(path, data)
        _render(path, data)
    return _run("record", work)


def stop_record() -> None:
    if _recording:
        _recording.stop()


def start_render() -> bool:
    path = project_dir()
    if not path or not (path / "recording.mp4").is_file():
        raise ValueError("Record the Studio playtest first.")
    return _run("render", lambda: _render(path, _load(path)))


def start_voice_download() -> bool:
    def work() -> None:
        _set_job(message="Downloading the Kokoro voice…")
        voice.download_kokoro(lambda pct: _set_job(progress=pct, message=f"Downloading the Kokoro voice… {pct}%"))
        _set_job(message="Kokoro voice ready.")
    return _run("voice-model", work)


def open_folder() -> Path:
    path = project_dir() or ROOT_DIR
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
    return path


# --------------------------------------------------------------------------- HTTP

def handle_get(path: str) -> tuple[int, Any]:
    if path == "/api/in-this-town":
        return 200, status()
    if path == "/api/in-this-town/script":
        try:
            return 200, {"script": studio_script()}
        except ValueError as exc:
            return 409, {"error": str(exc)}
    return 404, {"error": "Not found."}


def handle_post(path: str, body: dict[str, Any]) -> tuple[int, Any]:
    actions: dict[str, Callable[[], Any]] = {
        "/api/in-this-town/story": lambda: start_story(str(body.get("idea") or ""), str(body.get("style") or "")),
        "/api/in-this-town/voice": lambda: start_voice(str(body.get("voice") or voice.DEFAULT_VOICE)),
        "/api/in-this-town/record": start_record,
        "/api/in-this-town/render": start_render,
        "/api/in-this-town/voice-model": start_voice_download,
    }
    try:
        if path in actions:
            if path == "/api/in-this-town/voice-model" and body.get("confirm") is not True:
                return 400, {"error": "The voice downloads only after you press Download."}
            started = actions[path]()
            return (202, status()) if started else (409, {"error": "Another In This Town step is still running."})
        if path == "/api/in-this-town/story/save":
            save_story(str(body.get("lines") or ""), body.get("title"), body.get("style"))
            return 200, status()
        if path == "/api/in-this-town/record/stop":
            stop_record()
            return 200, status()
        if path == "/api/in-this-town/open":
            return 200, {"ok": True, "path": str(open_folder())}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    except OSError as exc:
        return 500, {"error": str(exc)}
    return 404, {"error": "Not found."}
