---
name: vacation-off-program-logging
description: "Dec 2026 ski vacation workouts are logged as Round \"Off-program\", Day \"Vacation (DB)\"; program resumes at Round 2 Pull #2"
metadata:
  node_type: memory
  type: project
  originSessionId: f16091f9-362c-57f8-99a5-02d35a5b72de
  modified: 2026-12-22T00:06:50.059Z
---

Eric is on a ski vacation from about 2026-12-21, with dumbbells only. He is doing maintenance lifting plus runs to reach 10k steps (Oura steps).

- Log vacation lifts with `tools/workout.py log --round "Off-program" --day "Vacation (DB)"`. round_label keeps non-numeric text as-is. These sessions don't count toward a round.
- Runs and skiing come in through Garmin activities, so don't add them to the workout log.
- Legs #1 of Round 2 was skipped on purpose. When he's back, the program resumes at **Round 2, Pull #2**.

**Why:** Eric asked that vacation sessions be logged but kept out of the round count.
**How to apply:** For the rest of the trip, log reported sessions this way (show the rows → "yes" → push). Once he's back, go back to normal program days.
