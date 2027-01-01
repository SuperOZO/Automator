---
name: auto
description: Switch the auto plugin on or off in this clone, or show its status. Use only when the user types /auto.
argument-hint: "on | off | status"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" *)
---

The user typed `/auto $ARGUMENTS`.

Pick the action from the first word: `on`, `off` or `status`. If there is no word, or it is none of these, use `status`.

Run:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" ACTION --project "${CLAUDE_PROJECT_DIR}"

This changes only a file inside .git, so there is nothing to commit. Reply with the command's output in a few lines and nothing else.
