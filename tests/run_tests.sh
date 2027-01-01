#!/usr/bin/env bash
# Runs the hook script against sample inputs in a throwaway git repo.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/scripts/automator.py"
P="$(mktemp -d)"; trap 'rm -rf "$P"' EXIT
git -C "$P" init -q
export CLAUDE_PROJECT_DIR="$P" AUTOMATOR_LOG="$P/.log"
unset AUTOMATOR_NTFY_TOPIC
fail=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }

out=$(echo '{"source":"compact"}' | python3 "$S" hook sessionstart)
check "off: sessionstart silent" '[ -z "$out" ]'

printf '# My project\n' > "$P/CLAUDE.md"
python3 "$S" on >/dev/null
check "on: config enabled" 'grep -q "\"enabled\": true" "$P/.claude/automator.json"'
check "on: CLAUDE.md block added" 'grep -q "automator:start" "$P/CLAUDE.md"'
check "on: HANDOFF.md created" '[ -f "$P/HANDOFF.md" ]'
python3 "$S" on >/dev/null
check "on twice: block once" '[ "$(grep -c "automator:start" "$P/CLAUDE.md")" = 1 ]'

printf '# HANDOFF\n## Next step\n- build login screen\n' > "$P/HANDOFF.md"
out=$(echo '{"source":"compact","cwd":"'"$P"'"}' | python3 "$S" hook sessionstart)
check "sessionstart: valid JSON" 'echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d[\"hookSpecificOutput\"][\"hookEventName\"]==\"SessionStart\""'
check "sessionstart: has handoff text" 'echo "$out" | grep -q "build login screen"'

out=$(echo '{"trigger":"auto"}' | python3 "$S" hook precompact)
check "precompact: prints instructions" 'echo "$out" | grep -q "HANDOFF.md"'

out=$(echo '{"prompt":"  استمر  "}' | python3 "$S" hook prompt)
check "prompt استمر: injects handoff" 'echo "$out" | grep -q "build login screen"'
out=$(echo '{"prompt":"استمر في بناء الشاشة"}' | python3 "$S" hook prompt)
check "prompt other text: silent" '[ -z "$out" ]'

out=$(echo '{"stop_hook_active":false,"last_assistant_message":"done"}' | python3 "$S" hook stop)
check "stop: no stdout" '[ -z "$out" ]'
out=$(echo '{"error":"rate_limit"}' | python3 "$S" hook stopfailure)
check "stopfailure: no stdout" '[ -z "$out" ]'
out=$(echo 'not json' | python3 "$S" hook stop; echo "rc=$?")
check "bad input: exits 0" 'echo "$out" | grep -q "rc=0"'

python3 "$S" on my_topic-123 >/dev/null
check "on with topic" 'grep -q my_topic-123 "$P/.claude/automator.json"'
out=$(python3 "$S" on "bad topic!" ; echo "rc=$?")
check "bad topic rejected" 'echo "$out" | grep -q "rc=1"'

python3 "$S" off >/dev/null
check "off: disabled" 'grep -q "\"enabled\": false" "$P/.claude/automator.json"'
check "off: block removed" '! grep -q "automator" "$P/CLAUDE.md"'
check "off: other CLAUDE.md text kept" 'grep -q "# My project" "$P/CLAUDE.md"'
out=$(echo '{"prompt":"استمر"}' | python3 "$S" hook prompt)
check "off: prompt hook silent" '[ -z "$out" ]'

exit $fail
