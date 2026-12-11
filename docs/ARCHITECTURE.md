# Architecture & Data Flow

## Runtime components

| Component | Responsibility |
| --- | --- |
| `soe_twitch_auto_ingest.py` | Local HTTP dashboard backend, source discovery, downloads, processing orchestration, status and output APIs. |
| `soe_clip_factory.py` | Transcription, candidate generation, ranking, clip selection, rendering, output manifests. |
| `soe_learning.py` | Local GTA preference profile, feedback history, bounded score adjustments, analytics evidence storage. |
| `soe_music_trends.py` | Shorts chart retrieval, caching, song metadata, clip-style recommendations. |
| `soe_youtube_uploader.py` | OAuth client validation and authorized YouTube upload queue/worker. |
| `twitch_auto.html` | Single-page local dashboard for setup, controls, status, music and feedback. |
| `soe_setup.py` | Isolated Python environment and dependency setup. |
| `soe_updater.py` | SHA-256-verified release download, staging, backup and update installation. |

## Data boundaries

- Runtime user data is stored under `review_data/`, `downloads/`, `clips/`, `music/`, `upload_queue/`, and related local folders.
- OAuth credentials and tokens remain local. Never add them to Git.
- Learning profile is stored in `review_data/clipping_learning.json`.
- The current learner uses explicit creator keep/reject feedback. Analytics snapshots can be recorded as evidence, but are not automatically treated as a training label until output-to-analytics matching is implemented and validated.
- The default Shorts music workflow does not embed chart music into the export. The creator selects available licensed audio in YouTube's official Shorts Audio Picker.

## Runtime flow

1. The dashboard sends a scan request to the local backend.
2. The backend discovers and ranks eligible public sources.
3. A bounded number of new sources are downloaded.
4. The editor analyzes audio, transcript, and scene information to create candidate moments.
5. Candidate ranking applies the base editorial rubric, creator preferences, and the GTA learning profile.
6. The editor selects non-overlapping candidates and renders vertical outputs.
7. Output manifests are read by the dashboard; creator feedback updates the local learning profile.

## Design principles

- Local-first: private files and user credentials stay on the user's machine.
- Explicit permissions: no browser-cookie scraping or bypass of private/DRM restrictions.
- Explainable ranking: store reasons and keep learned adjustments bounded.
- Safe publishing: new YouTube uploads default to Private; official Shorts music requires the platform's picker.
- Failure visibility: processing failures should surface actionable diagnostics.
- Reproducible releases: package only known runtime files and verify archive integrity.
