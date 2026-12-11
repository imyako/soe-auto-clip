"""Versioned SOE editorial skill library, bundled with the desktop app."""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Iterable

SKILL_NAMES = (
    "discovery", "clip-selection", "short-form-editor", "captions",
    "audio-finishing", "metadata-packager", "audience-growth",
    "trend-analyzer", "rights-and-publishing", "performance-learning",
    "research-and-publishing", "speech-reaction-analyst",
    "primary-reaction-editor", "independent-visual-verifier",
    "disagreement-adjudicator", "technical-export-qa", "agent-learning",
)


def skill_root() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    candidates = (base / "skills", Path(__file__).resolve().parent.parent / "skills")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def load_skill(name: str) -> str:
    if name not in SKILL_NAMES:
        raise ValueError(f"Unknown SOE skill: {name}")
    path = skill_root() / f"{name}.md"
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FileNotFoundError(f"SOE skill '{name}' is not bundled: {path}") from exc


def skill_context(names: Iterable[str], max_chars: int = 7000) -> str:
    remaining = max(0, int(max_chars))
    sections: list[str] = []
    for name in names:
        if remaining <= 0:
            break
        section = load_skill(name).strip()
        if len(section) > remaining:
            section = section[:remaining].rsplit("\n", 1)[0]
        if section:
            sections.append(section)
            remaining -= len(section)
    return "\n\n".join(sections)


def list_skills() -> list[dict[str, str]]:
    return [
        {"name": name, "title": load_skill(name).splitlines()[0].removeprefix("# ").strip(),
         "path": f"skills/{name}.md"}
        for name in SKILL_NAMES
    ]
