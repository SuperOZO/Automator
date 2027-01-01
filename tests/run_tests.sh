#!/usr/bin/env bash
# Runs the hook script against sample inputs in throwaway git repos.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/scripts/automator.py"
P="$(mktemp -d)"; Q="$(mktemp -d)"; trap 'rm -rf "$P" "$Q"' EXIT
git -C "$P" init -q; git -C "$Q" init -q
export CLAUDE_PROJECT_DIR="$P" AUTOMATOR_LOG="$P/.log"
unset AUTOMATOR_NTFY_TOPIC AUTOMATOR_MODE AUTOMATOR_HANDOFF
fail=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
ss() { echo "{\"source\":\"$1\",\"session_id\":\"s1\"}" | python3 "$S" hook sessionstart; }

out=$(ss compact)
check "off by default: sessionstart silent" '[ -z "$out" ]'

# --- full mode ---
printf '# My project\r\nline two' > "$P/CLAUDE.md"; cp "$P/CLAUDE.md" "$P/.orig"
python3 "$S" on >/dev/null
check "on: mode full" 'grep -q "\"mode\": \"full\"" "$P/.claude/automator.json"'
check "on: CLAUDE.md block added" 'grep -q "automator:start" "$P/CLAUDE.md"'
check "on: block has owner-question rule" 'grep -q "question is waiting for the owner" "$P/CLAUDE.md"'
check "on: HANDOFF.md created, next step first" '[ "$(grep -m1 "^## " "$P/HANDOFF.md")" = "## Next step" ]'
python3 "$S" on >/dev/null
check "on: template has tried-and-failed section" 'grep -q "## Tried and did not work" "$P/HANDOFF.md"'
check "on twice: block once" '[ "$(grep -c "automator:start" "$P/CLAUDE.md")" = 1 ]'
check "on: nothing committed" '[ -z "$(git -C "$P" log --oneline 2>/dev/null)" ]'

printf '# HANDOFF\n## Next step\n- build login screen\n' > "$P/HANDOFF.md"
echo '{"trigger":"auto","session_id":"s1"}' | python3 "$S" hook precompact > "$P/.pc"
check "precompact full: prints instructions" 'grep -q "open questions" "$P/.pc"'
check "precompact: records trigger" '[ "$(cat /tmp/automator-compact-s1)" = auto ]'
out=$(ss compact)
check "sessionstart full: valid JSON" 'echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d[\"hookSpecificOutput\"][\"hookEventName\"]==\"SessionStart\""'
check "sessionstart full: has handoff + wait rule" 'echo "$out" | grep -q "build login screen" && echo "$out" | grep -q "ask it and wait"'
check "sessionstart: auto compaction -> resume alert tried" 'grep -q "Compacted and resumed" "$P/.log"'
: > "$P/.log"
echo '{"trigger":"manual","session_id":"s1"}' | python3 "$S" hook precompact >/dev/null; ss compact >/dev/null
check "manual /compact: no resume alert" '! grep -q "Compacted and resumed" "$P/.log"'

out=$(echo '{"prompt":"  استمر  "}' | python3 "$S" hook prompt)
check "prompt استمر: injects handoff" 'echo "$out" | grep -q "build login screen"'
out=$(echo '{"prompt":"استمر في بناء الشاشة"}' | python3 "$S" hook prompt)
check "prompt other text: silent" '[ -z "$out" ]'

: > "$P/.log"
echo '{"stop_hook_active":false,"background_tasks":[{"id":"t1","status":"running"}]}' | python3 "$S" hook stop
check "stop with background task: no alert" 'grep -q "background work still running" "$P/.log" && ! grep -q "Waiting for you" "$P/.log"'
echo '{"stop_hook_active":false,"background_tasks":[]}' | python3 "$S" hook stop
check "stop idle: alert tried" 'grep -q "Waiting for you" "$P/.log"'
out=$(echo '{"error":"rate_limit"}' | python3 "$S" hook stopfailure)
check "stopfailure: no stdout" '[ -z "$out" ]'
out=$(echo 'not json' | python3 "$S" hook stop; echo "rc=$?")
check "bad input: exits 0" 'echo "$out" | grep -q "rc=0"'
python3 "$S" on my_topic-123 >/dev/null
check "on with topic" 'grep -q my_topic-123 "$P/.claude/automator.json"'
out=$(python3 "$S" on "bad topic!" ; echo "rc=$?")
check "bad topic rejected" 'echo "$out" | grep -q "rc=1"'

python3 "$S" off >/dev/null
check "off: mode off" 'grep -q "\"mode\": \"off\"" "$P/.claude/automator.json"'
check "off: CLAUDE.md back byte for byte" 'cmp -s "$P/CLAUDE.md" "$P/.orig"'
out=$(echo '{"prompt":"استمر"}' | python3 "$S" hook prompt)
check "off: prompt hook silent" '[ -z "$out" ]'

# --- alerts mode via environment only (no files in the project, like OZO) ---
export CLAUDE_PROJECT_DIR="$Q" AUTOMATOR_MODE=alerts AUTOMATOR_HANDOFF=docs/build/log/handover.md
mkdir -p "$Q/docs/build/log"; printf 'Next: part 5\n' > "$Q/docs/build/log/handover.md"
echo '{"trigger":"auto","session_id":"s2"}' | python3 "$S" hook precompact > "$P/.pcq"
check "alerts: precompact prints nothing" '[ ! -s "$P/.pcq" ]'
out=$(echo '{"source":"compact","session_id":"s2"}' | python3 "$S" hook sessionstart)
check "alerts: sessionstart injects nothing" '[ -z "$out" ]'
out=$(echo '{"prompt":"استمر"}' | python3 "$S" hook prompt)
check "alerts: استمر reads the custom handoff path" 'echo "$out" | grep -q "part 5" && echo "$out" | grep -q "docs/build/log/handover.md"'
check "alerts via env: no file written in project" '[ -z "$(git -C "$Q" status --short | grep -v "^?? docs/" )" ] && [ ! -e "$Q/.claude" ] && [ ! -e "$Q/CLAUDE.md" ]'
AUTOMATOR_HANDOFF=../../etc/passwd python3 "$S" status > "$P/.st"
check "handoff path cannot leave the project" 'grep -q "handoff file: HANDOFF.md" "$P/.st"'

exit $fail
