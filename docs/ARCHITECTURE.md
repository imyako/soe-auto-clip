# Architecture & Data Flow

## Runtime components

| Component | Responsibility |
| --- | --- |
| `src/soe_twitch_auto_ingest.py` | Local HTTP dashboard backend, source discovery, downloads, processing orchestration, status and output APIs. |
| `src/soe_clip_factory.py` | Transcription, candidate generation, ranking, clip selection, rendering, output manifests. |
| `src/soe_finishing.py` | Automatic finishing: fits each window to its reaction moment, removes wordless silent gaps, pushes in once on the peak, emphasises reaction words in captions and normalises loudness to -14 LUFS. |
| `src/soe_setup.py` | First-launch one-click setup: after the user confirms in SOE, installs Ollama from its official site (signature-checked, no admin), the local vision model sized to the machine's memory and GPU, and the Whisper speech model. |
| `src/soe_youtube_api_search.py` | Finds YouTube sources through the official YouTube Data API when a YouTube account is connected for publishing, so discovery never trips YouTube's bot check. Without an account SOE falls back to yt-dlp with spaced requests, and scheduled scans skip YouTube for 24 hours after YouTube asks for a check. |
| `src/soe_autopilot.py` | Optional Autopilot: approves and sends finished clips from the creator's own footage or cleared channels; everything else waits for review. |
| `src/soe_ai_text.py` | Local Ollama titles, captions and hashtags, grounded in the transcript and checked before use; falls back to template metadata. |
| `src/soe_learning.py` | Local GTA creator-review profile and bounded preference adjustments. |
| `src/soe_youtube_analytics.py` | Verifies linked SOE outputs, stores per-video daily analytics windows, and calculates cohort-backed ranking adjustments. |
| `src/soe_paths.py` | Shared source/install path resolution for source runs and packaged Windows/macOS applications. |
| `rust/soe-core` + `src/soe_core.py` | Focused Rust acceleration for selected deterministic media operations: file indexing, FFprobe-backed inspection, PCM16 WAV energy profiling, transcript scoring, candidate-window assembly, and FFmpeg orchestration. The wider SOE application and its discovery, editing workflow, APIs, AI/OAuth integrations, analytics, and publishing remain Python-led; the bridge retains tested Python fallbacks. |
| `src/soe_app.py` | Cross-platform Windows/macOS desktop entry point; configures writable user-data locations and launches the local dashboard backend. |
| `src/soe_bootstrap.py` | Verifies release installer checksums and applies updates before launching SOE. |
| `src/soe_music_trends.py` | Shorts chart retrieval, caching, song metadata, clip-style recommendations. |
| `src/soe_youtube_uploader.py` | OAuth client validation and authorized YouTube upload queue/worker. |
| `assets/twitch_auto.html` | Single-page local dashboard for setup, controls, status, music and feedback. |
| `installer/SOE.iss` | Builds the single-file Windows installer. |

## Data boundaries

- Runtime user data is stored under `review_data/`, `downloads/`, `clips/`, `music/`, `upload_queue/`, and related local folders.
- YouTube OAuth credentials and tokens remain local. Public Twitch clip discovery/download does not store Twitch account tokens or require account-level clip permissions. Never add credentials to Git.
- SOE is a Python-led application. For selected deterministic, performance-sensitive media tasks—indexing, FFprobe-backed inspection, PCM16 WAV profiling, transcript-window scoring, and overlap-aware candidate preparation—the Python bridge prefers the native Rust helper and keeps compatible Python/FFprobe fallbacks for unsupported or failed cases.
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
6b. Before visual review, each fixed scan window is fitted to its moment: it opens on the line that sets up the strongest reaction and ends a breath after the reaction lands (8 to 35 seconds).
7. The editor selects non-overlapping candidates and renders vertical outputs with original instrumental music by default. Local music mode falls back to an original bed when no licensed local files are present.
8. Rust SOE Core (or the Python FFprobe fallback) validates each finished MP4 and writes render/audio diagnostics.
9. Finished clips are queued for automatic, authorized upload when the selected music workflow permits it; new uploads default to Private.
10. Successful uploads are automatically linked to their returned YouTube video IDs. For the optional official Shorts Audio Picker workflow, the user may link a manually published Short after SOE verifies that it belongs to the connected channel.
11. SOE collects finalized reporting windows and only lets a mature cohort influence later candidate rankings. Creator feedback updates the local preference profile.

## Python-led application with selective Rust acceleration

- Python remains the default for product features and orchestration: the desktop app, dashboard/backend, source discovery, downloads, AI integrations, editing control flow, OAuth, analytics, publishing, and user-data workflows.
- Rust is used selectively for measured, performance-sensitive deterministic media tasks where native code provides a clear speed or resource-use benefit.
- The Python bridge in `src/soe_core.py` prefers the native helper for the supported operations and retains tested Python/FFprobe compatibility paths when the helper is unavailable, input is unsupported, or native output is invalid.
- FFmpeg and FFprobe remain dedicated media tools. The Rust helper may orchestrate them for supported operations; Python retains the compatibility path and owns the broader editing workflow.
- Do not port unrelated features or integrations to Rust just to increase Rust usage. Any new Rust work should be justified by a measured bottleneck and should preserve the Python-led architecture.
- Every Rust addition needs Rust unit tests plus Python bridge/fallback tests. Existing Python implementations should not be removed unless the native path is proven equivalent.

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
