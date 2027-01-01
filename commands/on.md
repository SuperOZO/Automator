---
description: Turn Automator on in this project (optional ntfy topic)
argument-hint: "[ntfy-topic]"
allowed-tools: Bash(python3 *)
---

Run this command:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" on $ARGUMENTS --project "${CLAUDE_PROJECT_DIR}"

Then commit the changed files (.claude/automator.json, CLAUDE.md, HANDOFF.md) on the current branch and push, so the setting survives new sessions. Reply with the command's output in a few lines and nothing else.
