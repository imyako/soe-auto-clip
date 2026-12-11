# Architecture & Data Flow

## Runtime components

| Component | Responsibility |
| --- | --- |
| `src/soe_twitch_auto_ingest.py` | Local HTTP dashboard backend, source discovery, downloads, processing orchestration, status and output APIs. |
| `src/soe_clip_factory.py` | Transcription, candidate generation, ranking, clip selection, rendering, output manifests. |
| `src/soe_learning.py` | Local GTA creator-review profile and bounded preference adjustments. |
| `src/soe_youtube_analytics.py` | Verifies linked SOE outputs, stores per-video daily analytics windows, and calculates cohort-backed ranking adjustments. |
| `src/soe_paths.py` | Shared source/install path resolution for source runs and the packaged Windows application. |
| `rust/soe-core` + `src/soe_core.py` | Native Rust file indexing, FFprobe-backed media inspection, PCM16 WAV energy profiling, batched deterministic candidate scoring, candidate-window assembly, and FFmpeg orchestration. Python is a tested fallback bridge and hosts integrations that are not yet native. |
| `src/soe_app.py` | Native Windows app entry point; configures writable user-data locations and launches the local dashboard backend. |
| `src/soe_bootstrap.py` | Verifies release installer checksums and applies updates before launching SOE. |
| `src/soe_music_trends.py` | Shorts chart retrieval, caching, song metadata, clip-style recommendations. |
| `src/soe_youtube_uploader.py` | OAuth client validation and authorized YouTube upload queue/worker. |
| `assets/twitch_auto.html` | Single-page local dashboard for setup, controls, status, music and feedback. |
| `installer/SOE.iss` | Builds the single-file Windows installer. |

## Data boundaries

- Runtime user data is stored under `review_data/`, `downloads/`, `clips/`, `music/`, `upload_queue/`, and related local folders.
- OAuth credentials and tokens remain local. Never add them to Git.
- Rust SOE Core is the primary engine for local media indexing, structured media inspection (by invoking FFprobe), PCM16 WAV RMS/peak profiling, deterministic transcript-window scoring, and overlap-aware candidate-window preparation. The Python bridge calls Rust first and falls back to equivalent dependency-free Python/FFprobe operations only when the native command is unavailable, rejects an unsupported WAV format, or fails.
- Faster-Whisper, local Ollama, OAuth, and platform APIs remain Python integration boundaries for now. FFmpeg/FFprobe remain the optimized media decode/encode tools invoked by SOE Core or its compatibility adapter; they are not reimplemented in Rust.
- FFmpeg remains responsible for audio/video decoding and clip rendering; Rust SOE Core launches FFmpeg and returns its exit status and diagnostics. Python executes FFmpeg directly only when the native core is unavailable or fails to launch.
- Learning profile is stored in `review_data/clipping_learning.json`; SOE-to-YouTube output links and reporting windows are stored in `review_data/youtube_uploads.json`.
- Creator reviews are keyed by stable output IDs so repeat clicks replace a vote rather than counting the same clip multiple times.
- The Analytics pipeline only links videos that SOE uploaded or whose channel ownership was verified through the connected YouTube account. Reporting windows are the first full reporting day and first seven full reporting days after upload day; incomplete windows and missing metrics remain pending/missing.
- Audience ranking requires at least five eligible clips with complete seven-day data and 30 or more engaged views per clip. Its style adjustments are bounded and confidence-weighted.
- Original instrumental music is embedded by default. If Local mode is selected but no licensed local track exists, SOE generates an original fallback instead of silently exporting without music. Official Shorts-library mode intentionally leaves the song choice to YouTube's picker.
- Every new export is probed for a video stream and expected audio stream. SOE stores a render QA/music report beside the clip and exposes that evidence in the Studio inspector.

## Runtime flow

1. The dashboard sends a scan request to the local backend.
2. The Python adapter invokes the bundled Rust core first for media indexing, metadata probing, PCM16 audio-energy windows, candidate-window assembly, and batched transcript scoring; compatible Python fallbacks are used only when the native core is unavailable or fails.
3. The backend discovers and ranks eligible public sources.
4. A bounded number of new sources are downloaded.
5. The editor analyzes audio, transcript, and scene information to create candidate moments.
6. Candidate ranking applies the base editorial rubric, creator preferences, and eligible GTA audience-performance adjustments.
7. The editor selects non-overlapping candidates and renders vertical outputs with original instrumental music by default. Local music mode falls back to an original bed when no licensed local files are present.
8. Rust SOE Core (or the Python FFprobe fallback) validates each finished MP4 and writes render/audio diagnostics.
9. Finished clips are queued for automatic, authorized upload when the selected music workflow permits it; new uploads default to Private.
10. Successful uploads are automatically linked to their returned YouTube video IDs. For the optional official Shorts Audio Picker workflow, the user may link a manually published Short after SOE verifies that it belongs to the connected channel.
11. SOE collects finalized reporting windows and only lets a mature cohort influence later candidate rankings. Creator feedback updates the local preference profile.

## Rust-first migration contract

- New deterministic media, timing, scoring, file, and rendering orchestration belongs in `rust/soe-core` by default.
- Python calls the Rust executable through `src/soe_core.py`; Python implementations are compatibility fallbacks, not the primary path.
- FFprobe is called by Rust for primary metadata inspection; Rust also computes one-second RMS/peak windows from PCM16 WAV data and builds overlapping clip windows in one pass, while NumPy/Python remain tested compatibility fallbacks; the Python bridge invokes FFprobe directly only if the Rust command cannot run or returns invalid data.
- FFmpeg remains the specialized codec implementation but Rust launches it for normal rendering. Direct Python subprocess execution is fallback-only.
- Python remains appropriate at integration boundaries for Faster-Whisper, Ollama, Google/Twitch OAuth, and external platform APIs until an equivalent native integration is justified.
- Every migration must have Rust unit tests plus Python bridge/fallback tests before the Python primary implementation is removed.

## Design principles

- Local-first: private files and user credentials stay on the user's machine.
- Explicit permissions: no browser-cookie scraping or bypass of private/DRM restrictions.
- Explainable ranking: store reasons and keep learned adjustments bounded.
- Safe publishing: new YouTube uploads default to Private; official Shorts music requires the platform's picker.
- Failure visibility: processing failures should surface actionable diagnostics.
- Reproducible releases: build a Windows executable and a single installer, bundle FFmpeg/FFprobe/yt-dlp, and verify the installer with SHA-256 before updates.
- User data and installed binaries are separated so upgrades do not overwrite clips, credentials, or learning history.


## Native candidate preparation

The Rust SOE Core prepares overlapping clip windows in one pass. It advances a cursor through time-ordered Whisper segments instead of filtering every segment for every window, counts scene changes from a sorted timestamp index, computes recording-wide audio baselines once, and applies transcript/audio scoring to each window. Python retains style-tag inference, AI ranking, selection, rendering, publishing integrations, and a compatible fallback whenever the native response is unavailable or invalid.
