# Streamer IRL: local pilot

Use this only for a local replay you have permission to use. It is not an
automatic discovery profile and does not change the game's creator-camera rules.

Choose a 5–60 second window in the local recording, then run from the SOE source
checkout with FFmpeg, OpenCV, the optional existing cached Faster-Whisper model for captions, and the
already-running local Ollama vision model:

```text
python src/soe_streamer_irl.py "local-replay.mp4" --start 120 --end 145 --output "local-irl-exports"
```

SOE reviews six uncropped frames from the exact window. It requires one visible
real-world setup, action, and payoff in chronological order. The camera can
point away from the creator throughout. Faces, speech, and a selfie angle are
not required. Speech is optional context and can produce captions when the
existing local transcription model is available. Static scenes, gameplay,
unrelated footage, and visually unclear events are not exported. SOE does not
identify anyone in the recording.

The vertical file preserves the entire source camera framing, adding padding if
needed. It uses the source audio and never publishes or adds a clip to the
publishing queue. This pilot does not find moments in a long replay on its own.
