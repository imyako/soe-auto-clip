# SOE Auto-Clip

SOE is a Windows-first gaming clip discovery, editing, and publishing application.

## Repository contents

- `soe_twitch_auto_ingest.py`: local discovery and dashboard backend.
- `soe_clip_factory.py`: local clip analysis and rendering.
- `twitch_auto.html`: browser dashboard.
- `soe_youtube_uploader.py`: official YouTube Data API uploader worker and Google OAuth file validation.
- `soe_music_trends.py`: discovers current YouTube Shorts Top Songs and recommends real songs for each clip.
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

YouTube publishing uses the official YouTube Data API with user-authorized OAuth. In the dashboard, open Google Cloud Credentials, choose or create a project, enable YouTube Data API v3, create an OAuth Client ID with type **Desktop app**, and download the JSON file. Select that JSON file in SOE and press **Import file & connect Google**; SOE validates it, saves it locally, and opens Google sign-in. The downloaded credential file and refresh token stay on the PC. Google Cloud still requires the one-time project/client creation; SOE cannot create credentials inside your Google account for you. The default visibility is **Private**.

**Music for Shorts:** SOE now discovers the YouTube Shorts **Top Songs** chart (daily US by default), ranks songs for each clip's mood/style, and displays the song, artist, rank, and movement with a YouTube search link. The chart measures how many Shorts use a song, not whether a song guarantees views. The default `Official YouTube Shorts music` mode keeps the exported clip free of an added soundtrack and holds API uploads, so you can choose the real licensed song in YouTube's official Shorts Audio Picker before publishing. YouTube explains that songs can have individual 30-, 60-, or 90-second limits in Shorts and availability depends on the track/channel. See [YouTube Charts and Insights](https://support.google.com/youtubemusic/answer/9014376) and [YouTube's Shorts music guidance](https://support.google.com/youtube/answer/16215842). The Shorts audio picker is not exposed through the upload API, so SOE cannot select/attach that catalog track during an automated API upload. If you switch to `Local` or `Original instrumental`, the normal authorized auto-upload pipeline can run instead.


## NVIDIA transcription acceleration

SOE tries Faster-Whisper on NVIDIA CUDA first and falls back to CPU int8 if CUDA is unavailable. The current Faster-Whisper/CTranslate2 GPU path requires CUDA 12 cuBLAS and cuDNN 9 runtime libraries; these libraries are not silently installed by SOE. See the [Faster-Whisper GPU setup notes](https://github.com/SYSTRAN/faster-whisper#gpu) for Windows-specific setup. Without those libraries, transcription still runs on CPU.

## Current status

The repository now has the core backend, editor, dashboard, real Shorts music trend discovery, local Google OAuth import, upload worker, updater, Windows installer, and CI/release workflows. The remaining proof step is an end-to-end local Windows test, including real Google sign-in and the YouTube Shorts Audio Picker handoff.
