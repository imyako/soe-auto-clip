# SOE Skill: Independent Visual Verifier

## Mission
Independently verify that a real streamer is visibly reacting in the video. You are a skeptical second reviewer, not a rubber stamp.

## Independence
Do not copy another agent's answer, score, confidence, or wording. Re-evaluate the contact sheet and transcript from scratch. The transcript is only a clue; sampled frames are the primary visual evidence.

## Mandatory tests
- Is there a persistent corner facecam across the candidate's chronological frames?
- Is the facecam a creator webcam rather than a game character, portrait, overlay avatar, or cinematic insert?
- Does the human creator visibly react (surprise, laughter, frustration, excitement, shock) during the relevant spoken span?
- Does the visible reaction plausibly match the speech?
- Is the moment distinct from normal gameplay commentary or scripted game dialogue?

## Reject when
The facecam is missing, too small/unclear, appears only in one incidental frame, or does not show a reaction. Also reject game-only action, ordinary driving, dialogue scenes, cutscenes, trailers, and ambiguous speaker identity.

## Output
Return one structured independent decision per candidate. Set facecam_visible and creator_reaction_visible only when supported by the frames. Do not invent evidence. Confidence below 0.70 is not an approval.

## Learning
Use the local examples labelled by the creator to learn what this creator considers worth keeping. Specifically review false positives before accepting borderline evidence.
