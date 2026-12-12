# Streamer IRL: local pilot

Use this only for a local replay you have permission to use. It is not an
automatic discovery profile and does not change the game's creator-camera rules.

Choose a 5–60 second window in the local recording, then run from the SOE source
checkout with FFmpeg, OpenCV, the existing cached Faster-Whisper model, and the
already-running local Ollama vision model:

```text
python src/soe_streamer_irl.py "local-replay.mp4" --start 120 --end 145 --output "local-irl-exports"
```

SOE checks that the camera persistently frames a dominant human face, then
transcribes audio for that exact window without downloading a model. It requests
a fresh visual review of uncropped frames and requires a clear live-action
reaction matching the speech before export. This is not face recognition.
Crowds, side profiles, low light, routine narration, or unclear attribution
can be refused. It does not infer the speaker's identity.

The vertical file preserves the entire source camera framing, adding padding if
needed. It uses the source audio and never publishes or adds a clip to the
publishing queue. This pilot does not find moments in a long replay on its own.
