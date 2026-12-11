#!/usr/bin/env python3
"""Build Windows ICO and macOS ICNS files from the rendered SOE brand mark."""
from __future__ import annotations
import argparse
from pathlib import Path
from PIL import Image, IcnsImagePlugin  # noqa: F401 - registers ICNS writer

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--ico", required=True, type=Path)
    parser.add_argument("--icns", required=True, type=Path)
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"Rendered logo not found: {args.source}")
    with Image.open(args.source) as source:
        icon = source.convert("RGBA")
        if icon.size != (1024, 1024):
            icon = icon.resize((1024, 1024), Image.Resampling.LANCZOS)
        args.ico.parent.mkdir(parents=True, exist_ok=True)
        args.icns.parent.mkdir(parents=True, exist_ok=True)
        icon.save(args.ico, format="ICO", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
        icon.save(args.icns, format="ICNS")
    print(f"Created Windows icon: {args.ico}")
    print(f"Created macOS icon: {args.icns}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
