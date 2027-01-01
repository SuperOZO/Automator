---
description: Turn Automator off in this project (hooks do nothing here)
allowed-tools: Bash(python3 *)
---

Run this command:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" off --project "${CLAUDE_PROJECT_DIR}"

Then commit the changed files (.claude/automator.json, CLAUDE.md) on the current branch and push. Reply with the command's output in a few lines and nothing else.
