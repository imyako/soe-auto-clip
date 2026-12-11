# Architecture & Data Flow

## Runtime components

| Component | Responsibility |
| --- | --- |
| `soe_twitch_auto_ingest.py` | Local HTTP dashboard backend, source discovery, downloads, processing orchestration, status and output APIs. |
| `soe_clip_factory.py` | Transcription, candidate generation, ranking, clip selection, rendering, output manifests. |
| `soe_learning.py` | Local GTA creator-review profile and bounded preference adjustments. |
| `soe_youtube_analytics.py` | Verifies linked SOE outputs, stores per-video daily analytics windows, and calculates cohort-backed ranking adjustments. |
| `soe_paths.py` | Shared source/install path resolution for source runs and the packaged Windows application. |
| `soe_app.py` | Native Windows app entry point; configures writable user-data locations and launches the local dashboard backend. |
| `soe_bootstrap.py` | Verifies release installer checksums and applies updates before launching SOE. |
| `soe_music_trends.py` | Shorts chart retrieval, caching, song metadata, clip-style recommendations. |
| `soe_youtube_uploader.py` | OAuth client validation and authorized YouTube upload queue/worker. |
| `twitch_auto.html` | Single-page local dashboard for setup, controls, status, music and feedback. |
| `soe_setup.py` | Isolated Python environment and dependency setup. |
| `soe_updater.py` | SHA-256-verified release download, staging, backup and update installation. |

## Data boundaries

- Runtime user data is stored under `review_data/`, `downloads/`, `clips/`, `music/`, `upload_queue/`, and related local folders.
- OAuth credentials and tokens remain local. Never add them to Git.
- Learning profile is stored in `review_data/clipping_learning.json`; SOE-to-YouTube output links and reporting windows are stored in `review_data/youtube_uploads.json`.
- Creator reviews are keyed by stable output IDs so repeat clicks replace a vote rather than counting the same clip multiple times.
- The Analytics pipeline only links videos that SOE uploaded or whose channel ownership was verified through the connected YouTube account. Reporting windows are the first full reporting day and first seven full reporting days after upload day; incomplete windows and missing metrics remain pending/missing.
- Audience ranking requires at least five eligible clips with complete seven-day data and 30 or more engaged views per clip. Its style adjustments are bounded and confidence-weighted.
- The default Shorts music workflow does not embed chart music into the export. The creator selects available licensed audio in YouTube's official Shorts Audio Picker.

## Runtime flow

1. The dashboard sends a scan request to the local backend.
2. The backend discovers and ranks eligible public sources.
3. A bounded number of new sources are downloaded.
4. The editor analyzes audio, transcript, and scene information to create candidate moments.
5. Candidate ranking applies the base editorial rubric, creator preferences, and eligible GTA audience-performance adjustments.
6. The editor selects non-overlapping candidates and renders vertical outputs with original instrumental music by default.
7. Finished clips are queued for automatic, authorized upload when the selected music workflow permits it; new uploads default to Private.
8. Successful uploads are automatically linked to their returned YouTube video IDs. For the optional official Shorts Audio Picker workflow, the user may link a manually published Short after SOE verifies that it belongs to the connected channel.
9. SOE collects finalized reporting windows and only lets a mature cohort influence later candidate rankings. Creator feedback updates the local preference profile.

## Design principles

- Local-first: private files and user credentials stay on the user's machine.
- Explicit permissions: no browser-cookie scraping or bypass of private/DRM restrictions.
- Explainable ranking: store reasons and keep learned adjustments bounded.
- Safe publishing: new YouTube uploads default to Private; official Shorts music requires the platform's picker.
- Failure visibility: processing failures should surface actionable diagnostics.
- Reproducible releases: build a Windows executable and a single installer, bundle FFmpeg/FFprobe/yt-dlp, and verify the installer with SHA-256 before updates.
- User data and installed binaries are separated so upgrades do not overwrite clips, credentials, or learning history.
