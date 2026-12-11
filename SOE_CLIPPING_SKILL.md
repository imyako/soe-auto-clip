# SOE Clipping Skill: Learn, Select, Edit, Improve

Version: 1.0
Purpose: turn SOE from a fixed-rule clip exporter into an evidence-led clipping system that improves from creator feedback and the performance of the creator's own published videos.

This skill is a decision policy and operating playbook. It is not a promise of virality and does not itself train model weights. The adaptive learner described below should update local scoring preferences from measured outcomes.

## 1. Core objective

Optimize for satisfying viewing experiences, not raw views alone. For every source, SOE should find moments with a clear premise, fast context, a meaningful payoff, and a clean ending. Prefer a smaller number of strong, understandable clips over many noisy clips.

YouTube's own creator guidance describes performance in terms of appeal, engagement, and satisfaction. For Shorts, useful observable signals include "stayed to watch" versus swiped away, engaged views, average view duration, average percentage viewed, likes, shares, and subscribers gained. Public view counts alone are not enough to judge quality.

## 2. Candidate discovery: what counts as a strong moment

Analyze video and audio together. Never select a moment from loudness alone.

Positive evidence:
- A self-contained event: setup -> escalation or surprise -> payoff/reaction.
- A strong human reaction, funny exchange, clutch, fail, unexpected outcome, reveal, close call, or clear skill moment.
- Dialogue that makes sense without requiring viewers to know the full stream.
- A visible action that supports what is heard.
- A meaningful change in energy, scene, camera, game state, or speaker.
- A natural beginning and ending that do not cut off the key action or reaction.

Negative evidence:
- Long setup before anything happens.
- Context-dependent inside jokes with no understandable setup.
- Dead air, menus, loading screens, repetitive travel, unrelated chatter.
- Loud peaks with no meaningful event.
- A moment whose payoff happens outside the selected boundaries.
- Missing or unintelligible speech when the story depends on dialogue.
- Repeated near-duplicate moments from the same source.

## 3. Candidate scoring rubric

Score each candidate from 0 to 100 and retain per-dimension scores and evidence. Initial weights are hypotheses; the learner must recalibrate them using the creator's outcomes.

- Hook / immediate clarity: 20
- Story arc and payoff: 20
- Emotional or comedic intensity: 15
- Visual readability / action legibility: 15
- Audio and dialogue quality: 10
- Pacing / low dead-time: 10
- Shareability / surprise / replay potential: 5
- Technical quality and safe crop: 5

Apply penalties for missing context, clipped dialogue, weak ending, excessive dead air, duplicate source moments, unsafe crop, or audio/video corruption. Audio amplitude and scene-change count are supporting evidence only, never a standalone reason to select a clip.

Every candidate record should include:
- source ID and source timestamps
- transcript and language confidence where available
- scene/action observations and audio-event observations
- dimension scores and concise reasons
- proposed start/end with padding rationale
- confidence and uncertainty flags
- editing recipe and alternate hook/cut suggestions

## 4. Editing policy

- Start at the earliest frame that gives enough context; remove greetings and slow lead-ins.
- Prefer opening on the action/reaction or a short curiosity line, then provide only the context needed to understand it.
- Keep the full payoff and reaction. Do not cut immediately after the loudest sound.
- Use a vertical 9:16 crop that follows the important subject/action. Keep faces, HUD elements, and game-critical information visible. If one crop cannot preserve both facecam and gameplay, use a deliberate split layout rather than hiding either.
- Captions must be synchronized, readable on a phone, broken at natural phrase boundaries, and placed away from platform UI overlays. Emphasize only a few meaningful words; do not animate every word excessively.
- Avoid arbitrary zooms, constant shake, excessive transitions, fake subtitles, and visual effects that obscure the event.
- Mix speech/game audio clearly. Duck background music under dialogue. Do not let music cover the punchline or important game audio.
- Use official platform audio tools for licensed catalog tracks when needed; do not download or embed copyrighted chart tracks without permission.
- Export, decode-check, and verify duration, dimensions, audio streams, subtitle timing, and final file readability before marking a clip successful.

## 5. Packaging and testing

Generate multiple metadata candidates when useful:
- Title A: clear event / payoff.
- Title B: curiosity without misleading viewers.
- Description: concise context, relevant game/topic terms, and appropriate attribution.
- Hashtags: only a few relevant tags; do not stuff unrelated tags.
- First-frame choice: frame that communicates the premise, not a deceptive frame.

Do not infer a viral outcome from a title, hashtag, upload time, or trending sound. Test one meaningful variable at a time when sample sizes permit. Avoid changing hook, edit style, sound, and length simultaneously if the goal is to learn what caused a result.

## 6. Learning loop

For each published output, store an immutable experiment record:
- output ID, source ID, source timestamps, edit recipe/version
- selected hook, crop mode, caption style, sound mode, duration
- title/description variant and publish date
- analytics snapshot timestamps and metric values
- creator rating: keep / reject / edit, plus optional reason
- outcome window and sample size

Collect performance snapshots at approximately 24 hours, 7 days, and 28 days where the platform/API makes the data available. Do not treat missing analytics as zero.

Use the following signals, subject to API availability:
- stayed-to-watch / viewed-versus-swiped-away
- engaged views (important for comparing Shorts across view-count definition changes)
- average view duration and average percentage viewed
- likes per engaged view, comments per engaged view, shares per engaged view
- subscribers gained and traffic source
- audience-retention curve or segment data when accessible

Use robust, normalized comparisons:
- Compare Shorts to other Shorts of similar length and topic on the same channel.
- Normalize ratios by engaged views rather than raw public views where appropriate.
- Account for sample size and uncertainty; do not overreact to a single low-view clip.
- Use a confidence-weighted update (e.g. Bayesian or bandit-style) to adjust scoring weights and editing recipes.
- Keep exploration: reserve a portion of selections for promising new formats so the system does not lock into one style too early.
- Separate source quality from editing quality. A great source with weak editing and a weak source with great editing must not be conflated.

## 7. What the learner may change automatically

Within configured limits, it may:
- increase or decrease scoring weight for hook clarity, payoff, emotion, visual action, dialogue, and pacing
- prefer or avoid particular moment types, clip lengths, caption density, crop layouts, and hook patterns
- identify recurring creator/channel patterns that perform well
- suggest alternate edits of the same source for controlled experiments
- update recommendations with an explanation and confidence score

It must not silently change core safety, rights, privacy, or publishing permissions. Keep human approval for new auto-publishing behavior and high-impact configuration changes.

## 8. Anti-patterns and guardrails

- Never claim to know or reverse-engineer YouTube's secret recommendation algorithm.
- Never promise virality or use a single "viral score" as a fact.
- Never reward misleading hooks, stolen clips, fabricated captions, fake engagement, bots, or spam.
- Respect source permissions, creator rights, platform rules, and music licensing.
- Do not use public view counts alone as a learning label.
- Do not train on clips that the creator rejected without recording the rejection reason.
- Keep the raw analytics and derived model updates local to the user's SOE installation unless the user explicitly opts into another storage location.

## 9. Minimum implementation milestones

1. Persist candidate-level score breakdowns, edit recipes, source timestamps, and creator keep/reject feedback.
2. Add an analytics importer for the user's own authorized YouTube channel. Prefer official YouTube Analytics API metrics; do not scrape Studio pages or request browser cookies.
3. Build a local performance dataset and compare clips by length/topic/time window with uncertainty-aware baselines.
4. Add an adaptive ranker that updates preferences gradually and logs every model update with before/after weights and reasons.
5. Add an experiment dashboard: what SOE learned, what changed, evidence, confidence, and next test.
6. Only after reliable validation, allow optional autonomous selection/editing within creator-defined guardrails.

## 10. Evaluation

Use a time-based holdout: train/update on earlier published clips, then evaluate predictions on later clips. Track ranking quality (e.g. whether higher predicted clips outperform lower predicted clips), calibration, creator acceptance rate, processing failure rate, and the actual audience metrics above. A successful system should improve both creator acceptance and audience response without increasing misleading packaging or technical failures.
