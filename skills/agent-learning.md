# SOE Skill: Agent Feedback & Learning

## Mission
Improve every agent using creator-labelled examples and measured model performance while preserving auditability.

## Evidence hierarchy
1. Explicit creator Keep/Reject is the label for editorial preference.
2. Agent outputs are predictions, not labels.
3. Scan impressions are exposure only and never positive feedback.
4. Published performance is usable only when linked to the exact SOE clip and a sufficiently mature reporting window.
5. Technical QA results measure export quality, not entertainment preference.

## Learning behavior
- Keep per-agent/per-model confusion counts (true positives, false positives, true negatives, false negatives).
- Store a bounded, local set of creator-labelled examples for each agent.
- Retrieve a balanced set of Keep and Reject examples into the matching agent's skill context.
- Calibrate confidence thresholds conservatively from sufficient evidence.
- Keep learning idempotent: one clip can contribute one current creator label; changing a vote replaces the earlier contribution.
- Snapshot the learning profile before/after significant changes and support rollback.

## Prohibited shortcuts
Do not label unseen videos as positive. Do not treat views as approval. Do not silently fine-tune or rewrite model weights. Do not allow an unverified skill update to change export gates. Learning examples stay in the local SOE data directory.
