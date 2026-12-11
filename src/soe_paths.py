"""Shared runtime locations for source and packaged SOE builds."""
from __future__ import annotations

import os
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent
if SOURCE_ROOT.name == "src":
    SOURCE_ROOT = SOURCE_ROOT.parent
ROOT = Path(os.environ.get("SOE_HOME", str(SOURCE_ROOT))).expanduser().resolve()
TOOLS_ROOT = Path(os.environ.get("SOE_TOOLS_DIR", str(ROOT / "tools"))).expanduser().resolve()
# Finished exports live in the user's standard Videos library, independently
# of the app installation and SOE's private working-data directory.
VIDEOS_ROOT = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Videos"
CLIPS_ROOT = Path(os.environ.get("SOE_CLIPS_DIR", str(VIDEOS_ROOT / "clips"))).expanduser().resolve()
CLIPS_ROOT.mkdir(parents=True, exist_ok=True)
