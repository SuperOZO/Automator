#!/usr/bin/env bash
# Runs the hooks against sample inputs in a throwaway copy of OZO's layout.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/scripts/automator.py"
P="$(mktemp -d)"; trap 'rm -rf "$P"' EXIT
git -C "$P" init -q; git -C "$P" config user.email t@t; git -C "$P" config user.name t
mkdir -p "$P/docs/build/log"; printf '# Handover note\n**First in the new session:** part 5\n' > "$P/docs/build/log/handover.md"
git -C "$P" add -A; git -C "$P" commit -qm start
export CLAUDE_PROJECT_DIR="$P" AUTOMATOR_LOG="$P/.log"
unset AUTOMATOR_MODE AUTOMATOR_HANDOFF AUTOMATOR_MAX_PARTS AUTOMATOR_CONTINUE
SID="t$$"; rm -f /tmp/automator-state-$SID.json
fail=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
PART='1. **Built:** part 5 (merged #41)\n2. **Next:** part 6\n3. **Questions / readings:** none\n4. **Minutes and context:** 120 of 700\n5. **Maestro reminder:** Not yet'
stop() { printf '{"session_id":"%s","stop_hook_active":%s,"last_assistant_message":"%s","background_tasks":%s}' "$SID" "${2:-false}" "$1" "${3:-[]}" | python3 "$S" hook stop; }
commit() { echo "$1" >> "$P/f"; git -C "$P" add -A; git -C "$P" commit -qm "$1"; }
blocks() { echo "$1" | python3 -c 'import json,sys; d=json.loads(sys.stdin.read() or "{}"); sys.exit(0 if d.get("decision")=="block" else 1)'; }

out=$(stop "$PART")
check "off by default: no block" '[ -z "$out" ]'

export AUTOMATOR_MODE=on
out=$(echo '{"source":"compact"}' | python3 "$S" hook sessionstart)
check "sessionstart: note names OZO handover" 'echo "$out" | grep -q "docs/build/log/handover.md"'

commit part5; out=$(stop "$PART")
check "part summary: continues" 'blocks "$out"'
check "reason points to handover + wait sign" 'echo "$out" | grep -q "handover.md" && echo "$out" | grep -q "\[auto:wait\]"'
out=$(stop "$PART" true)
check "no new commit since last continue: waits" '[ -z "$out" ]'
commit part6; out=$(stop "$PART" true)
check "new commit after continue: continues again (stop_hook_active true)" 'blocks "$out"'

out=$(stop "Part 7 needs money rule. [auto:wait]")
check "wait sign: waits" '[ -z "$out" ]'
out=$(stop "$PART\nShould I use A or B?")
check "ends with a question: waits" '[ -z "$out" ]'
out=$(stop "- **Why you stopped:** parts done\n- **I need from you:** answer س354")
check "session summary: waits" '[ -z "$out" ]'
out=$(stop '1. **Built:** part 8\n2. **Next:** none')
check "next is none: waits" '[ -z "$out" ]'
out=$(stop "I ran the tests and fixed a typo.")
check "not a part summary: waits" '[ -z "$out" ]'
commit x; out=$(stop "$PART" false '[{"id":"b1","status":"running"}]')
check "background task running: waits" '[ -z "$out" ]'

echo '{"session_id":"'$SID'","prompt":"hello"}' | python3 "$S" hook prompt >/dev/null
export AUTOMATOR_MAX_PARTS=2
commit a; o1=$(stop "$PART"); commit b; o2=$(stop "$PART"); commit c; o3=$(stop "$PART")
check "cap of 2: third waits" 'blocks "$o1" && blocks "$o2" && [ -z "$o3" ]'
echo '{"session_id":"'$SID'","prompt":"go on"}' | python3 "$S" hook prompt >/dev/null
commit d; out=$(stop "$PART")
check "owner message resets the cap" 'blocks "$out"'
unset AUTOMATOR_MAX_PARTS

out=$(echo '{"session_id":"'$SID'","prompt":" استمر "}' | python3 "$S" hook prompt)
check "استمر: injects OZO handover" 'echo "$out" | grep -q "part 5"'
out=$(echo '{"session_id":"'$SID'","prompt":"استمر في الشغل"}' | python3 "$S" hook prompt)
check "other text: silent" '[ -z "$out" ]'
out=$(echo 'not json' | python3 "$S" hook stop; echo "rc=$?")
check "bad input: exits 0" 'echo "$out" | grep -q "rc=0"'

python3 "$S" off >/dev/null
commit e; out=$(stop "$PART")
check "/auto off in clone beats env on" '[ -z "$out" ]'
check "nothing to commit after on/off" '[ -z "$(git -C "$P" status --short | grep -v "^?? \.log$")" ]'
python3 "$S" on >/dev/null
out=$(python3 "$S" status)
check "status shows on from this clone" 'echo "$out" | grep -q "auto: on (from this clone)"'
AUTOMATOR_HANDOFF=../../etc/passwd python3 "$S" status > "$P/.st"
check "handoff path cannot leave the project" 'grep -q "handoff note: docs/build/log/handover.md" "$P/.st"'
grep -q -E "ntfy|notify" "$S"; check "no notification code left" '[ $? -ne 0 ]'

rm -f /tmp/automator-state-$SID.json
exit $fail
