# Product & Engineering Roadmap

## Current foundation

- [x] Windows-first local app and dashboard.
- [x] Public GTA source discovery and bounded download queue.
- [x] Local transcript/audio/scene candidate analysis.
- [x] Vertical clip rendering and output manifests.
- [x] YouTube OAuth client import and upload worker.
- [x] Shorts chart discovery and recommendation panel.
- [x] GTA-only local keep/reject preference learner.
- [x] Written GTA editorial skill with story, caption, audio, rights, and technical QA standards.
- [x] CI checks and verified Windows package workflow.

## P0 — Reliability before more features

- [ ] Complete end-to-end Windows editing test with representative permitted GTA sources.
- [ ] Add a per-output technical QA record (ffprobe, duration, aspect ratio, audio, caption-safe bounds, duplicate check).
- [ ] Persist candidate-level score breakdowns, stable output IDs, and edit recipes for every clip.
- [ ] Fix all processing failure classes surfaced by diagnostic logs.
- [ ] Verify rendered output duration, dimensions, audio, captions, and decode integrity.
- [ ] Ensure every runtime module and documentation asset is included in the release package.
- [ ] Add a repeatable smoke test for the local dashboard/API.

## P1 — Audience-informed GTA learning

- [ ] Connect the user's authorized YouTube Analytics API scope.
- [ ] Match uploaded output IDs to analytics records.
- [ ] Import eligible analytics on repeatable 24-hour / 7-day observation windows.
- [ ] Store metric snapshots at consistent observation windows.
- [ ] Normalize comparisons by clip length/topic and sample size.
- [ ] Add confidence-aware learning updates and a visible explanation log.
- [ ] Add a safe continuous-learning cycle after each scan/review/analytics import, with bounded updates, exploration, versioning, and rollback.
- [ ] Evaluate on later clips that were not used to tune earlier ranking weights.

## P2 — Better editorial intelligence

- [ ] Persist candidate score breakdowns and edit recipes.
- [ ] Add stronger multimodal event understanding and visual action descriptions.
- [ ] Improve facecam/gameplay crop selection and subtitle-safe layout.
- [ ] Generate alternate hooks and titles without misleading viewers.
- [ ] Add duplicate detection across clips and source channels.

## P3 — Expand beyond GTA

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
