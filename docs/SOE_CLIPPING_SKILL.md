# SOE Editorial Skill — GTA First

This is the operating playbook for every SOE scouting, selection, editing, review, and learning cycle. It is a skill specification, not a claim that every capability is already automated.

## Mission

Find understandable, entertaining, rights-respecting moments; turn them into clean short-form edits; learn from creator decisions and properly attributed channel outcomes. Optimize for viewer satisfaction and creator trust, not a made-up viral score.

## 1. Scout with context

- This SOE reaction workflow is specifically for streamer/creator reaction edits, not generic GTA VI story-scene recaps. Prioritize creators reacting to GTA gameplay, GTA RP, funny moments, fails, unexpected events, close calls, chases, stunts, clutch plays, arguments, and surprising outcomes.
- Require an explicit creator reaction in the transcript and a persistent corner facecam before exporting a reaction-format clip. An in-game character face is not a facecam.
- Reject ordinary story/cutscene dialogue, character-focused scenes (including Jason and Lucia story footage), generic gameplay narration, update trailers, and audio peaks without a confirmed creator reaction. A GTA VI title match is only a game-relevance gate, never evidence of a good reaction moment.
- Do not fill a requested reaction quota with gameplay-only clips. If there is no qualifying reaction/facecam evidence, skip the source and explain why.
- For the current reaction-first SOE profile, a source title/description is only a discovery hint; it is not proof of a usable clip.
- Require explicit creator reaction speech and a persistent corner facecam in the actual candidate window before export. Reject story cutscenes, character dialogue, generic gameplay narration, and audio spikes without a verified creator reaction.
- Do not fall back to gameplay-only clips when the reaction or facecam check fails. Report why the candidate was skipped rather than filling a clip quota.
- Speaker diarization is not yet available; a mixed stream audio track can still contain game dialogue. Facecam presence and reaction-language checks are corroboration, not perfect speaker identity.
- Prefer sources with enough surrounding context to understand what happened.
- Record source title, channel, source URL/ID, discovery time, source duration, publication time when available, and download/processing provenance.
- Respect source permissions and platform rules. Publicly viewable does not automatically mean reusable. Do not bypass private, age-gated, DRM-protected, sign-in-only, or access-controlled content.
- Detect duplicate/reposted source material and avoid producing near-identical clips.
- Avoid repeatedly selecting only the largest channel; explore smaller sources when evidence supports them.

## 2. Select moments, not random windows

A strong candidate should be judged on distinct dimensions:

1. **Hook clarity:** Does something interesting happen or become clear immediately?
2. **Context:** Can a new viewer understand who/what/why without a long setup?
3. **Build:** Does tension, curiosity, action, or humor develop?
4. **Payoff:** Is there a real reveal, punchline, reaction, fail, win, or satisfying outcome?
5. **Emotion:** Is the moment funny, surprising, tense, impressive, relatable, or dramatic?
6. **Visual/audio evidence:** Is the event actually visible or audible, not merely claimed in dialogue? For reaction format, can SOE verify a corner creator facecam and explicit reaction speech?
7. **Standalone value:** Does the clip make sense without watching the full stream?
8. **Pacing:** Are dead air, repeated setup, and unnecessary aftermath minimized?
9. **Integrity:** Does the edit preserve the meaning and sequence of what happened?

Do not reward a hook phrase alone. "Wait for it" is not a hook if nothing pays it off. Do not cut so tightly that context or the payoff disappears.

### Runtime scoring calibration

When the local language model reviews a transcript, use a 100-point evidence-based rubric: hook clarity (16), context (12), build/tension (12), payoff (18), emotional value (10), standalone clarity (10), pacing (8), integrity/no misleading edit (8), and evidence strength (6). Persist the per-dimension breakdown with the candidate. The model must disclose the limits of its inputs: transcript, rule-based score, style tags, and numeric audio-energy features only. It must not claim to see video or hear specific sounds unless a future vision/audio model actually receives those inputs. Missing or invalid model output falls back to the deterministic score, not an invented AI score.

## 3. Build an edit with a story arc

Default structure (adapt to the moment; do not force every clip into a formula):

- **Open:** Start at the earliest point that creates immediate curiosity while preserving enough context.
- **Orient:** Give the viewer only the minimum context needed.
- **Escalate:** Keep the action, reaction, or joke moving.
- **Payoff:** Preserve the full event and authentic reaction.
- **Exit:** End shortly after the payoff; avoid long dead tails.

Prefer a complete moment over an arbitrary duration target. Choose length based on the story. Test alternate openings when the source supports more than one honest hook.

## 4. Captions and on-screen text

- Transcribe what is actually said. Never invent dialogue, reactions, or sound effects.
- Preserve speaker intent and meaning. Use punctuation and line breaks for readability.
- Keep captions within platform-safe margins and away from important HUD/gameplay action.
- Use concise chunks synchronized to speech; avoid large blocks of text.
- Emphasize only a few meaningful words. Avoid flashing every word or excessive emoji.
- If confidence is low, flag for review rather than fabricate.
- Titles and hooks must describe the actual clip. No false claims, bait-and-switch, or fake stakes.

## 5. Vertical composition and visual quality

- Keep the important gameplay event visible in a 9:16 frame.
- Prefer subject-aware crop tracking over fixed center crops when the action moves.
- Avoid cropping out HUD evidence, faces, vehicles, targets, or the payoff.
- Use a persistent corner creator facecam plus gameplay for reaction exports; reject central in-game character faces as webcam evidence. Avoid tiny unreadable panels.
- Check text safe zones, contrast, resolution, aspect ratio, frame rate, and audio continuity.
- Do not add transitions/effects that obscure gameplay or make the clip harder to follow.

## 6. Sound and music

- Dialogue and game audio are primary evidence; preserve intelligibility.
- Duck background music under speech and important game sounds.
- Avoid clipping, sudden loudness jumps, silence caused by a broken mix, or music masking the payoff.
- In official Shorts-library mode, leave the export ready for the YouTube Shorts Audio Picker. Do not download chart tracks or embed unlicensed music.
- Recommend a chart song as a suggestion only. A trend rank is not proof the song will improve this clip.

## 7. Technical quality gate — required before marking an edit complete

A rendered file must pass these checks or be marked failed/needs review:

- File exists, is non-empty, and can be opened by ffprobe.
- Video stream exists; duration is positive and within the configured/platform target.
- Dimensions and aspect ratio are correct for the selected export profile.
- Frame rate is valid and stable enough for the source/output profile.
- Audio stream exists when the source has audio; if intentionally silent, mark that explicitly.
- Audio is not clipped or unintentionally silent.
- Captions are present when requested, legible, and not outside safe margins.
- Output is not a duplicate of an existing export.
- The final seconds do not cut off the payoff or leave a long dead tail.
- Store validation results, warnings, and failure reasons in the output record.

A technical pass does not mean the clip is entertaining. Keep technical quality and editorial quality as separate scores.

## 8. Creator review is training evidence

For each candidate/output, retain:
- stable clip/output ID;
- source identity and timestamps;
- transcript and style tags;
- base score and per-dimension score breakdown;
- AI rationale (if available);
- edit recipe: in/out, crop, caption style, music mode, effects;
- technical QA result;
- creator decision: keep, reject, or revise;
- optional rejection/revision reason;
- timestamp and learner version.

A keep/reject choice updates the local preference learner. Ask for a reason only when useful; do not block fast review. Repeated feedback has more weight than a single choice. Keep adjustments bounded and explainable.

## 9. Learn from actual channel outcomes

Only use analytics from the creator's own authorized channel and correctly matched SOE output IDs. Use official APIs/exports; never scrape Studio pages or ask for browser cookies.

Where available, collect:
- engaged views and views;
- stayed-to-watch / viewed-versus-swiped-away;
- average view duration and average percentage viewed;
- likes, comments, shares;
- subscribers gained;
- audience retention or traffic-source evidence when available.

Rules:
- Compare clips at consistent observation windows (for example, 24 hours and 7 days).
- Compare like with like: similar topic, duration, channel, and publication window.
- Normalize engagement rates by the relevant view denominator.
- Keep missing metrics as missing, never convert them to zero.
- Account for sample size and uncertainty. Do not overreact to one outlier.
- Separate source/channel reach from editing choices.
- Do not use raw views as the only definition of success.
- Do not use audience analytics as a label until output matching and metric semantics are validated.

## 10. Continuous learning loop

At the end of every scan/edit/review cycle:

1. Save new candidate and edit evidence.
2. Run the technical QA gate.
3. Collect creator feedback when the user reviews outputs.
4. Import eligible analytics when available.
5. Compare outcomes against relevant historical baselines.
6. Update only supported preference/recipe parameters.
7. Log old value, new value, evidence count, confidence, and reason.
8. Keep a small exploration budget for new hooks, lengths, and styles.
9. Preserve a rollback path and profile version.
10. Show the creator what SOE learned and what it will test next.

"Always learning" means SOE continuously accumulates evidence and applies safe, bounded improvements. It does not mean silently changing permissions, publishing publicly, or rewriting its own code.

## 11. What SOE may adapt automatically

Within configured limits and a versioned profile:
- candidate-ranking weights for hook, context, payoff, emotion, visual/audio evidence, and pacing;
- preferred clip lengths and moment types;
- caption density and placement presets;
- crop and layout presets;
- music mood recommendations;
- source-query priorities and duplicate suppression.

It must not automatically change rights/privacy safeguards, OAuth scopes, account connections, upload visibility, public publishing permissions, or user data retention.

## 12. What counts as success

Track a balanced scorecard:
- creator acceptance rate;
- proportion of clips passing technical QA;
- processing success/failure rate;
- duplicate/repost rate;
- average time from discovery to review;
- audience retention and engagement on matched published clips;
- confidence and sample size for every claimed improvement.

Never promise virality. Use controlled comparisons and later holdout clips to test whether a change actually helped. If evidence is weak, say "not enough data yet."


## Runtime Skill Library

This editorial rubric is supported by individual runtime skills in `skills/`: Discovery Scout, Story and Moment Editor, Short-form Video Editor, Caption Designer, Audio Finishing, Metadata Packager, Audience Growth Analyst, Trend Analyzer, Rights and Publishing QA, Performance Learning, and Platform Research and Publishing Strategist. See [SOE Publishing Research](SOE_PUBLISHING_RESEARCH.md) for the research baseline and source references.
