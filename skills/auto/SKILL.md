---
name: auto
description: Turn Automator on (full or alerts only) or off in this project, show its status, or send a test phone alert. Use only when the user types /auto.
argument-hint: "on [ntfy-topic] | alerts [ntfy-topic] | off | status | test"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" *)
---

The user typed `/auto $ARGUMENTS`.

Pick the action from the first word: `on`, `alerts`, `off`, `status` or `test`. If there is no word, or it is none of these, use `status`. For `on` and `alerts`, a second word is the ntfy topic; pass it only if it uses just letters, digits, `-` and `_`.

Run:

python3 "${CLAUDE_PLUGIN_ROOT}/scripts/automator.py" ACTION [TOPIC] --project "${CLAUDE_PROJECT_DIR}"

Do not commit or push anything because of this command. Reply with the command's output in a few lines, and say that the changed files are not committed.
