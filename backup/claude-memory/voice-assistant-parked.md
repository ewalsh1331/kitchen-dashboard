---
name: voice-assistant-parked
description: "Kitchen voice assistant: prototype works with a USB headset (tested 2026-11-14); not running, needs a speakerphone and a wake word vs button choice"
metadata:
  node_type: memory
  type: project
  originSessionId: 50bedecf-80dc-59fd-a26d-6bf4765cd8de
  modified: 2026-12-27T02:01:33.308Z
---

Eric parked the voice assistant on 2026-11-05, picked it back up on 2026-11-06, and on 2026-12-26 asked to look into it again.

Answers so far:
- **Use:** both quick questions ("what's tomorrow", "what's my workout") and logging/list adds.
- **Audio:** the kitchen monitor (HP E24 G4) has **no speakers** and the Pi has no mic. A USB speakerphone (mic + speaker + echo cancellation) is needed for hands-free use.
- **Wake word vs button:** not answered yet.

State:
- Prototype in `voice/` (own venv; models git-ignored). `voice/assistant.py` supports devices/say/test/run/listen; wake word is the built-in "Hey Jarvis"; "listen" (trigger file) is the button fallback.
- 2026-11-06: recordings worked end to end, including asking before calendar changes.
- 2026-11-14: worked live with Eric's USB headset (2-Discover D712U, set in `voice/voice.env`): wake word 0.95, speech-to-text 5 s, answer 7 s.
- 2026-12-26: headset not plugged in, no systemd service exists. Eric is away until 2027-01-06, so nothing can be tested in the kitchen before then.

Note: faster-whisper's PyAV decoding breaks, so WAVs are read with `load_wav_16k`.

**Why:** Eric wants hands-free kitchen access to his schedule, workouts and list.
**How to apply:** don't buy anything or turn it on permanently before Eric picks hardware and wake word vs button.
