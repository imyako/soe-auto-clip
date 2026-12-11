# SOE Auto-Clip

SOE is a Windows-first gaming clip discovery, editing, and publishing application.

## Repository contents

- `soe_twitch_auto_ingest.py`: local discovery and dashboard backend.
- `soe_clip_factory.py`: local clip analysis and rendering.
- `twitch_auto.html`: browser dashboard.
- `soe_youtube_uploader.py`: official YouTube Data API uploader worker.
- `soe_updater.py`: GitHub Releases updater.
- `START_SOE.bat`: Windows launcher that checks for updates before starting the backend.
- `requirements.txt`: Python dependencies.

## First-time Windows setup

1. Install Python 3.11+ and FFmpeg and ensure both are on PATH.
2. Download the SOE source files from this repository into one folder.
3. Run `py -3 -m pip install -r requirements.txt`.
4. Run `START_SOE.bat`.

The updater checks the latest stable GitHub Release. If no release exists yet, it safely starts the current local copy. Once a release is published, it verifies the SHA-256 asset, backs up replaced files, preserves local settings/media/credentials, and installs the release.

## Release process

Push a version tag such as `v0.1.0`. GitHub Actions validates Python sources, packages the Windows files into `SOE-windows.zip`, creates a SHA-256 checksum, and publishes a GitHub Release.

## User data and secrets

Never commit OAuth tokens, Google client-secret JSON, Twitch session data, `.env`, private media, music files, or generated output. The updater protects local data directories and credential files from replacement.

## YouTube and music

YouTube publishing uses the official YouTube Data API with user-authorized OAuth. Public publishing still requires the user's channel authorization and compliance with YouTube API rules and rights to source footage/music. The Shorts in-app music catalog cannot be selected via the public upload API; tracks that SOE is licensed to use can be mixed into rendered videos.

## Current status

The repository now has the app's core Python backend, editor, dashboard, uploader foundation, updater, Windows launcher, and CI/release workflows. The updater is a foundation: it has not yet been tested end-to-end against a published Windows release on the user's PC. A first tagged release and local installation test are still required.
