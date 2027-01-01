---
description: Show whether Automator is on in this project
allowed-tools: Bash(python3 *)
---

Run this command and reply with its output only:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" status --project "${CLAUDE_PROJECT_DIR}"
