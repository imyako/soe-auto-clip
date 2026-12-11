"""Shared runtime locations for source and packaged SOE builds."""
from __future__ import annotations

import os
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent
if SOURCE_ROOT.name == "src":
    SOURCE_ROOT = SOURCE_ROOT.parent
ROOT = Path(os.environ.get("SOE_HOME", str(SOURCE_ROOT))).expanduser().resolve()
TOOLS_ROOT = Path(os.environ.get("SOE_TOOLS_DIR", str(ROOT / "tools"))).expanduser().resolve()
