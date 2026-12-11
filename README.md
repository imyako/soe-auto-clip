# SOE Auto-Clip

SOE is a Windows-first gaming clip discovery, editing, and publishing application.

## Repository contents

- `soe_twitch_auto_ingest.py`: local discovery and dashboard backend.
- `soe_clip_factory.py`: local clip analysis and rendering.
- `twitch_auto.html`: browser dashboard.
- `soe_youtube_uploader.py`: official YouTube Data API uploader worker.
- `soe_updater.py`: GitHub Releases updater.
- `soe_setup.py`: creates the isolated `.venv` environment and installs dependencies only when requirements change.
- `START_SOE.bat`: Windows launcher that checks for updates, prepares dependencies, and starts the backend.
- `requirements.txt`: Python dependencies.

## First-time Windows setup

1. Install Python 3.11+ and FFmpeg (including `ffprobe`) and ensure they are on PATH.
2. Download and run the one-file [`INSTALL_SOE.bat`](https://raw.githubusercontent.com/imyako/soe-auto-clip/main/INSTALL_SOE.bat). It downloads the latest Windows package, verifies its SHA-256 checksum, installs under your user profile without administrator rights, creates a Start Menu shortcut, and starts SOE.
3. On first launch, SOE creates its isolated `.venv` and installs the Python dependencies. This requires an internet connection; dependency installation is skipped on later launches unless `requirements.txt` changes.

FFmpeg is a separate Windows program and must be installed on the system; SOE warns when `ffmpeg` or `ffprobe` is missing.

The updater checks the latest stable GitHub Release. If no release exists yet, it safely starts the current local copy. Once a release is published, it verifies the SHA-256 asset, backs up replaced files, preserves local settings/media/credentials, and installs the release.

## Release process

Every successful push to `main` first passes the `SOE CI` checks, then triggers a Windows build and publishes a rolling stable GitHub Release named `soe-build-<run number>`. The updater fetches the latest stable release on every `START_SOE.bat` launch, verifies `SOE-windows.zip.sha256`, backs up replaced files, and installs the new package. A failed CI run does not publish an update. Manual version tags such as `v0.1.0` remain supported.

**First install (one file):** download [`INSTALL_SOE.bat`](https://raw.githubusercontent.com/imyako/soe-auto-clip/main/INSTALL_SOE.bat) and run it. It downloads the latest Windows package, verifies its SHA-256 checksum, installs to `%LOCALAPPDATA%\\Programs\\SOE`, creates a Start Menu shortcut, and launches SOE. It copies runtime files without deleting existing settings, OAuth credentials, music, downloads, edits, queues, or the Python environment. After that first install, `START_SOE.bat` checks and applies future verified releases automatically.

## User data and secrets

Never commit OAuth tokens, Google client-secret JSON, Twitch session data, `.env`, private media, music files, or generated output. The updater protects local data directories and credential files from replacement.

## YouTube and music

YouTube publishing uses the official YouTube Data API with user-authorized OAuth. To connect a channel, create a Google Cloud OAuth Desktop app, enable YouTube Data API v3, and place the downloaded client JSON beside `START_SOE.bat` as `youtube_client_secret.json`. Open the dashboard and press **Connect YouTube** to authorize the channel before the first clip is ready. SOE then queues each completed edit and uploads it automatically. The default visibility is **Private**; change it in the dashboard to Unlisted or Public only when intended. Uploading publicly requires your channel authorization and rights to the footage/audio. The Shorts in-app music catalog cannot be selected through the upload API. For background music, place audio files you own or are licensed to use (`.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, or `.ogg`) in the local `music/` folder. SOE randomly chooses a track for each rendered clip, fades it in/out, and mixes it quietly beneath the source audio. The updater preserves this folder during app updates.


## NVIDIA transcription acceleration

SOE tries Faster-Whisper on NVIDIA CUDA first and falls back to CPU int8 if CUDA is unavailable. The current Faster-Whisper/CTranslate2 GPU path requires CUDA 12 cuBLAS and cuDNN 9 runtime libraries; these libraries are not silently installed by SOE. See the [Faster-Whisper GPU setup notes](https://github.com/SYSTRAN/faster-whisper#gpu) for Windows-specific setup. Without those libraries, transcription still runs on CPU.

## Current status

The repository now has the app's core Python backend, editor, dashboard, uploader foundation, updater, automatic Python environment setup, Windows launcher, and CI/release workflows. The updater and automatic dependency bootstrap still need an end-to-end local Windows install/update test. CI now builds and verifies the Windows ZIP and publishes a rolling stable release after successful main-branch validation.
