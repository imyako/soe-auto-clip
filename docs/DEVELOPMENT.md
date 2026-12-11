# Development Guide

## Requirements

- Windows 10/11 for the supported installer workflow.
- Python 3.11 or newer.
- FFmpeg and FFprobe available on PATH.
- Internet access for package setup, source discovery, and update checks.
- Optional NVIDIA CUDA runtime libraries for accelerated Faster-Whisper transcription.

## Setup

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Or use the app bootstrapper:

```powershell
py -3 soe_setup.py
```

## Run

```powershell
.\START_SOE.bat
```

## Tests

```powershell
py -3 -m unittest discover -s tests -v
```

The CI workflow also compiles all Python sources and runs a Node syntax check against the dashboard's inline JavaScript.

## Change management

- Keep the root runtime filenames stable until the launcher, updater, and release staging paths are updated together.
- Add or update tests for behavior changes.
- Keep user data, credentials, downloaded media, and generated outputs out of commits.
- Keep API routes and dashboard request/response contracts synchronized.
- Ensure new runtime modules are included in both CI's Windows package check and the release staging workflow.
- Do not claim an end-to-end feature works based on compilation alone; verify the actual Windows workflow.

## Pull request checklist

- [ ] Tests added or updated.
- [ ] Python compilation passes.
- [ ] Dashboard JavaScript syntax passes if UI changed.
- [ ] Windows package contains every required runtime file.
- [ ] Local data and credentials are not included.
- [ ] README/docs updated for user-visible behavior.
