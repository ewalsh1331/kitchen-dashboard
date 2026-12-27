---
name: fitness-scripts-onedrive-conflict
description: Fitness Data sheet date convention (wake-up date) and the Nov 2026 Oura/Garmin script merge; Garmin repair still to run on the PC
metadata:
  node_type: memory
  type: project
  originSessionId: 50bedecf-80dc-59fd-a26d-6bf4765cd8de
  modified: 2026-11-07T00:46:32.153Z
---

Resolved 2026-11-05. Eric chose **wake-up date** for sleep and HRV in both the Oura and Garmin tabs (row D = the night woken from on D, matching the apps).

- In August, PC-only script versions had shifted sleep (Oura, Aug 13) and sleep + HRV (Garmin, Aug 28) to the bed date. Claude didn't know this on Nov 4 and "fixed" the Oura tab to wake-up date, which left the two tabs a day apart. On Nov 5 the Garmin tab's 8 sleep/HRV columns were moved one day later (new[D] = old[D-1]). This was verified against Oura (sleep gap 77 to 14 min) and against Eric's Garmin app chart.
- Merged scripts uploaded to `OneDrive\Documents\Fitness Data Connect\files` (wake-up date, 14-day re-check, --repair, Oura --replace and end-date guard, configurable backfill pauses). All old versions are in `files/old versions/`, including `shift_hrv_correction (DO NOT RUN)`.
- OneDrive on the PC is running again (it had been off since about Aug 10). Eric was told to turn on start-at-sign-in; this hasn't been confirmed.

**Why:** a bed-date vs wake-date mix-up silently skews HRV and sleep trends by a day.
**How to apply:** never re-introduce a date shift in one script without the other and the sheet history. The Garmin repair was run on the PC on 2026-11-05 and verified against Eric's Garmin app. Related: [[voice-assistant-parked]].
