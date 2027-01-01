---
name: auto
description: Turn Automator on or off in this project, show its status, or send a test phone alert. Use only when the user types /auto.
argument-hint: "on [ntfy-topic] | off | status | test"
disable-model-invocation: true
allowed-tools: Bash(python3 *)
---

The user typed `/auto $ARGUMENTS`.

Pick the action from the first word: `on`, `off`, `status` or `test`. If there is no word, or it is none of these, use `status`. For `on`, a second word is the ntfy topic; pass it only if it uses just letters, digits, `-` and `_`.

Run:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" ACTION [TOPIC] --project "${CLAUDE_PROJECT_DIR}"

After `on` or `off`, commit the changed files (.claude/automator.json, CLAUDE.md, HANDOFF.md) on the current branch and push, so the setting survives new sessions.

Reply with the command's output in a few lines and nothing else.
