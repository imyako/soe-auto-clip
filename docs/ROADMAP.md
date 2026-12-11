# Product & Engineering Roadmap

## Current foundation

- [x] Windows local desktop app and dashboard.
- [ ] Validate Apple Silicon macOS app bundles on physical Macs (Intel support retired).
- [x] GTA 6-focused public source discovery and bounded download queue.
- [x] Filter explicit GTA V-only YouTube titles and discover the Twitch GTA VI category only.
- [x] Local transcript/audio/scene candidate analysis.
- [x] Vertical clip rendering and output manifests.
- [x] In-app finished-clip gallery with streamed video previews.
- [x] YouTube OAuth client import and upload worker.
- [x] Shorts chart discovery and recommendation panel.
- [x] GTA-only local keep/reject preference learner.
- [x] Written GTA editorial skill with story, caption, audio, rights, and technical QA standards.
- [x] CI checks and verified Windows package workflow.
- [x] Native Windows SOE executable and single-file installer build pipeline.
- [x] Build and CI-smoke-test Apple Silicon macOS app bundles, including bundled runtimes and manual-only startup.
- [x] Bundle FFmpeg, FFprobe, and yt-dlp so users do not install them separately.
- [x] Separate installed binaries from user data; add checksum-verified automatic update bootstrap.
- [x] Default to generated original music and automatic authorized upload; retain official Shorts music as an optional manual exception.

## P0 — Reliability before more features
- [x] Optional Upload-Post adapter with OS-vault API-key storage, durable request identity, idempotent submission, and explicit async status reconciliation.
- [x] Live Twitch rolling speech transcription and reaction-phrase signals, isolated from the capture worker.
- [x] Candidate quality threshold based on the current score distribution; clip count is now a maximum, not a quota.

- [ ] Complete end-to-end Windows and macOS editing tests with representative permitted GTA 6 sources.
- [ ] Verify live YouTube source discovery on physical Windows/macOS machines; hosted CI receives YouTube anti-bot challenges.
- [x] Add a per-output technical QA record (ffprobe, duration, aspect ratio, audio, caption-safe bounds, duplicate check).
- [x] Persist candidate-level score breakdowns, stable output IDs, and edit recipes for every clip.
- [ ] Fix all processing failure classes surfaced by diagnostic logs.
- [x] Verify rendered output duration, dimensions, audio, captions, and full decode integrity for every new export.
- [x] Include the YouTube Analytics runtime module in the verified Windows package contents.
- [x] Add a repeatable smoke test for the local dashboard/API.

## P1 — Audience-informed GTA learning

- [x] Add YouTube Analytics and read-only YouTube OAuth scopes to the local consent flow.
- [x] Link SOE output IDs to videos uploaded by SOE, and allow users to link manually published Shorts after verifying channel ownership.
- [x] Import per-video daily Analytics rows for the first full reporting day and first seven full reporting days after the upload date.
- [x] Store metric snapshots at those consistent reporting windows; partial or absent fields remain missing.
- [x] Require at least five eligible videos and 30+ engaged views per video before audience feedback influences ranking.
- [x] Apply bounded, sample-size-shrunk tag adjustments and expose the contributing tags in candidate explanations.
- [x] Normalize comparisons by clip-length band, gameplay topic group, and coarse UTC upload-time band; peer groups require at least three examples, otherwise the learner falls back to the full cohort.
- [x] Versioned local learning snapshots, automatic backup after each Keep/Reject update, bounded retention, and safe rollback with a pre-restore recovery point.
- [ ] Controlled exploration and a repeatable held-out evaluation cycle.
- [ ] Evaluate on later clips that were not used to tune earlier ranking weights.

## P2 — Better editorial intelligence

- [x] Persist candidate score breakdowns and edit recipes for each new export.
- [ ] Add stronger multimodal event understanding and visual action descriptions.
- [ ] Improve facecam/gameplay crop selection and subtitle-safe layout.
- [ ] Generate alternate hooks and titles without misleading viewers.
- [ ] Add duplicate detection across clips and source channels.

## P3 — Expand beyond GTA 6

- [ ] Generalize the taxonomy to gaming categories.
- [ ] Add reactions and livestream formats.
- [ ] Keep per-category profiles so GTA preferences do not distort other content.
- [ ] Add controlled exploration and compare new formats against established baselines.

## Product guardrails

- No promise of virality or claims about secret recommendation algorithms.
- No fake engagement, spam, misleading hooks, or fabricated captions.
- No use of copyrighted chart music without permission.
- No automatic public publishing without explicit creator configuration.
- Missing analytics values are not treated as zero.
