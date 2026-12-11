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
2. Download the SOE source files from this repository into one folder.
3. Run `START_SOE.bat`. It checks for a stable update, creates `.venv`, installs or updates the Python dependencies, and starts the local dashboard. Dependency installation is skipped on later launches unless `requirements.txt` changes.

The first dependency setup requires an internet connection. FFmpeg is a separate Windows program and must be installed on the system; SOE warns when `ffmpeg` or `ffprobe` is missing.

The updater checks the latest stable GitHub Release. If no release exists yet, it safely starts the current local copy. Once a release is published, it verifies the SHA-256 asset, backs up replaced files, preserves local settings/media/credentials, and installs the release.

## Release process

Push a version tag such as `v0.1.0`. GitHub Actions validates Python sources, packages the Windows files into `SOE-windows.zip`, creates a SHA-256 checksum, and publishes a GitHub Release.

## User data and secrets

Never commit OAuth tokens, Google client-secret JSON, Twitch session data, `.env`, private media, music files, or generated output. The updater protects local data directories and credential files from replacement.

## YouTube and music

YouTube publishing uses the official YouTube Data API with user-authorized OAuth. To connect a channel, create a Google Cloud OAuth Desktop app, enable YouTube Data API v3, and place the downloaded client JSON beside `START_SOE.bat` as `youtube_client_secret.json`. After the next successful edit, the SOE worker opens Google sign-in, queues completed clips, and uploads them automatically. The default visibility is **Private**; change it in the dashboard to Unlisted or Public only when intended. Uploading publicly requires your channel authorization and rights to the footage/audio. The Shorts in-app music catalog cannot be selected through the upload API. For background music, place audio files you own or are licensed to use (`.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, or `.ogg`) in the local `music/` folder. SOE randomly chooses a track for each rendered clip, fades it in/out, and mixes it quietly beneath the source audio. The updater preserves this folder during app updates.

## Current status

The repository now has the app's core Python backend, editor, dashboard, uploader foundation, updater, automatic Python environment setup, Windows launcher, and CI/release workflows. The updater and automatic dependency bootstrap still need a published-release test and a local Windows installation test. A first tagged release is not published yet.
