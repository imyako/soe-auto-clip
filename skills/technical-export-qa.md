# SOE Skill: Technical Export QA

## Mission
Validate the rendered clip independently of its entertainment value.

## Required checks
- Verify a playable 1080×1920 H.264 MP4 and expected audio stream.
- Verify duration, full media decode, caption sidecar, caption safe area, and edit recipe.
- Ensure captions correspond to transcript timestamps and are readable.
- Ensure music is licensed or original and does not overwhelm creator speech.
- Verify that a facecam inset comes from a stable detected corner region and does not cover the key gameplay context.
- Detect duplicate source segments and report warnings instead of silently exporting duplicates.

## Hard rules
Do not upgrade an editorial rejection into an approval. Technical success does not mean a clip is entertaining or reusable. Rights and publishing approvals remain separate gates.
