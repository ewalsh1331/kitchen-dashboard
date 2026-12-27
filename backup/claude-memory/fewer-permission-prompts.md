---
name: fewer-permission-prompts
description: "Eric dislikes repeated \"Bash wants to run\" prompts; run allowed commands singly and plainly"
metadata:
  node_type: memory
  type: feedback
  originSessionId: 50bedecf-80dc-59fd-a26d-6bf4765cd8de
  modified: 2026-11-10T21:34:14.825Z
---

Eric was bothered by many permission prompts (2026-11-10). Most came from chained or piped commands (`a && sleep && b`, grep/awk pipes), ad-hoc `grim`/`chromium`/python, and `git -c … commit`.

**Why:** he approves from his phone. Each needless prompt interrupts him and trains him to tap "allow" without reading.
**How to apply:** one allowed command per Bash call, matching `.claude/settings.json` exactly. Use `deploy/screenshot.sh` for screenshots and tool subcommands over ad-hoc scripts. Let the prompt happen only for real decisions: rclone/OneDrive, secrets, one-off Google writes, deletes, git commits (he declined auto-allowing commits). See the "Running commands" section of CLAUDE.md.
