#!/usr/bin/env python3
"""auto: keeps OZO's Claude Code session going from one plan part to the next.

Usage:
  automator.py on|off|status [--project DIR]   switch for this clone only (nothing committed)
  automator.py hook EVENT                      called by hooks/hooks.json (JSON on stdin)

Switch, first match wins:
  1. <project>/.git/automator.json  {"mode": "on"|"off"}   written by /auto on|off; never committed
  2. environment AUTOMATOR_MODE=on|off                        set once in the cloud environment
  3. off
Other settings (environment):
  AUTOMATOR_HANDOFF    handoff note, relative to the project (default docs/build/log/handover.md,
                       or HANDOFF.md when that does not exist)
  AUTOMATOR_MAX_PARTS  automatic continues in a row without a message from the owner (default 6)
  AUTOMATOR_CONTINUE   "part" (default): continue only after a part summary; "any": after any stop
                       that carries no wait sign
"""
import hashlib
import json
import os
import re
import subprocess
import sys

OZO_HANDOVER = "docs/build/log/handover.md"
WAIT_MARK = "[auto:wait]"
DONE_MARK = "[auto:done]"
MAX_HANDOFF_CHARS = 9000
RESUME_WORDS = {"استمر", "إستمر", "أستمر"}
DEBUG_LOG = os.environ.get("AUTOMATOR_LOG", "/tmp/automator.log")

# OZO's part summary (end-session skill): 5 lines starting Built / Next / Questions / Minutes / Maestro.
PART_SIGNS = [re.compile(r"\bBuilt\s*:", re.I), re.compile(r"\bNext\s*:", re.I)]
# OZO's session summary, or any plain sign that Claude stopped on purpose.
STOP_SIGNS = [
    re.compile(r"Why you stopped", re.I),
    re.compile(r"I need from you\s*:(?!\s*\**\s*nothing)", re.I),
    re.compile(r"Completion percentage", re.I),
    re.compile(r"\bfull stop\b", re.I),
]
NEXT_NONE = re.compile(r"\bNext\s*:\**\s*(none|nothing|—|-|stop)\b", re.I)


def log(msg):
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def git(project, *args):
    try:
        r = subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def find_project(explicit=None, payload=None):
    candidates = []
    if explicit and "${" not in explicit:
        candidates.append(explicit)
    if os.environ.get("CLAUDE_PROJECT_DIR"):
        candidates.append(os.environ["CLAUDE_PROJECT_DIR"])
    if payload and payload.get("cwd"):
        candidates.append(payload["cwd"])
    candidates.append(os.getcwd())
    for c in candidates:
        if c and os.path.isdir(c):
            return git(c, "rev-parse", "--show-toplevel") or os.path.abspath(c)
    return os.getcwd()


def flag_path(project):
    gitdir = git(project, "rev-parse", "--absolute-git-dir")
    return os.path.join(gitdir, "automator.json") if gitdir else None


def get_mode(project):
    p = flag_path(project)
    if p:
        try:
            with open(p, encoding="utf-8") as f:
                m = str(json.load(f).get("mode", "")).lower()
            if m in ("on", "off"):
                return m, "this clone"
        except (OSError, ValueError, AttributeError):
            pass
    env = (os.environ.get("AUTOMATOR_MODE") or "").strip().lower()
    if env in ("on", "off"):
        return env, "environment"
    return "off", "default"


def handoff_rel(project):
    path = (os.environ.get("AUTOMATOR_HANDOFF") or "").strip()
    if not path:
        path = OZO_HANDOVER if os.path.exists(os.path.join(project, OZO_HANDOVER)) else "HANDOFF.md"
    if os.path.isabs(path) or ".." in path.split("/"):
        return OZO_HANDOVER
    return path


def read_handoff(project):
    try:
        with open(os.path.join(project, handoff_rel(project)), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    if len(text) > MAX_HANDOFF_CHARS:
        text = text[:MAX_HANDOFF_CHARS] + "\n[... the note is longer; read the full file ...]"
    return text


def max_parts():
    try:
        return max(0, int(os.environ.get("AUTOMATOR_MAX_PARTS", "6")))
    except ValueError:
        return 6


def state_file(payload):
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id", "")))[:80] or "nosession"
    return f"/tmp/automator-state-{sid}.json"


def load_state(payload):
    try:
        with open(state_file(payload), encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(payload, state):
    try:
        with open(state_file(payload), "w", encoding="utf-8") as f:
            json.dump(state, f)
    except OSError:
        pass


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


# ---------- the stop decision ----------

def last_line(text):
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    return lines[-1] if lines else ""


def decide_stop(payload, project, state):
    """Return (block: bool, why: str)."""
    msg = payload.get("last_assistant_message") or ""
    if WAIT_MARK in msg or DONE_MARK in msg:
        return False, "wait or done sign in the message"
    tasks = [t for t in (payload.get("background_tasks") or []) if isinstance(t, dict)
             and str(t.get("status", "running")).lower() in ("running", "pending", "in_progress")]
    if tasks:
        return False, "background work still running"
    if any(p.search(msg) for p in STOP_SIGNS):
        return False, "session summary or stop sign"
    end = last_line(msg)
    if end.endswith("?") or end.endswith("؟"):
        return False, "ends with a question"
    is_part = all(p.search(msg) for p in PART_SIGNS)
    if is_part and NEXT_NONE.search(msg):
        return False, "part summary says nothing is next"
    if os.environ.get("AUTOMATOR_CONTINUE", "part").lower() != "any" and not is_part:
        return False, "not a part summary"
    count = int(state.get("count", 0))
    if count >= max_parts():
        return False, f"cap of {max_parts()} automatic continues reached"
    head = git(project, "rev-parse", "HEAD")
    digest = hashlib.sha256(msg.encode("utf-8")).hexdigest()[:16]
    if count > 0 and head == state.get("head") and digest == state.get("digest"):
        return False, "no progress since the last continue (same commit, same message)"
    if count > 0 and head and head == state.get("head") and is_part:
        return False, "no new commit since the last continue"
    state.update({"count": count + 1, "head": head, "digest": digest})
    return True, f"continue {count + 1} of {max_parts()}"


def continue_reason(project):
    rel = handoff_rel(project)
    return (
        "The auto plugin is on in this project, and this turn ended after a part summary. "
        f"The next part is the one named in {rel} and the current plan, and it starts now, "
        "as CLAUDE.md 0ب.1 asks (one part after another, without waiting). "
        "If the next part needs the owner first (money, permissions, personal data, rights or deadlines, "
        "legal texts, a conflict between documents, or a blocking A/B question), or the parts of this "
        "session are finished, the right step is the end-session skill's stopping steps and session "
        f"summary, ending with the line {WAIT_MARK}."
    )


def session_note(project):
    rel = handoff_rel(project)
    return (
        "The auto plugin is on in this project. When a turn ends with a part summary (Built / Next), "
        f"the plugin starts the next part from {rel} and the plan. A turn that ends with the line "
        f"{WAIT_MARK}, with a question, or with the session summary of the end-session skill is left "
        f"to wait for the owner. After {max_parts()} automatic continues in a row the plugin stops "
        "continuing until the owner writes."
    )


# ---------- hooks ----------

def hook(event):
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        payload = {}
    project = find_project(payload=payload)
    mode, _ = get_mode(project)
    if mode != "on":
        return 0
    log(f"hook {event} project={os.path.basename(project)} source={payload.get('source', '')}")

    if event == "sessionstart":
        emit({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                     "additionalContext": session_note(project)}})
        return 0

    if event == "prompt":
        save_state(payload, {})  # the owner wrote: the cap starts again
        prompt = (payload.get("prompt") or "").strip()
        word = re.sub(r"[\s\.\!،,؟?]+", "", prompt)
        if word in RESUME_WORDS:
            rel = handoff_rel(project)
            note = read_handoff(project)
            body = note if note is not None else f"({rel} is missing in this project.)"
            emit({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
                  f"The owner typed استمر, which in this project means: re-read {rel} and the plan, "
                  f"and continue from the last point. {rel} currently says:\n-----\n{body}\n-----"}})
        return 0

    if event == "stop":
        state = load_state(payload)
        block, why = decide_stop(payload, project, state)
        log(f"stop: {'continue' if block else 'wait'} ({why})")
        if block:
            save_state(payload, state)
            emit({"decision": "block", "reason": continue_reason(project)})
        return 0

    return 0


# ---------- commands ----------

def cmd_switch(project, mode):
    p = flag_path(project)
    if not p:
        print("ERROR: this folder is not a git repository.")
        return 1
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"mode": mode}, f)
    print(f"auto is {mode.upper()} in this clone of {os.path.basename(project)}.")
    print("- saved in .git/automator.json: never committed, lost when the session's clone is gone")
    print("- for every new session, set AUTOMATOR_MODE=on in the cloud environment")
    return 0


def cmd_status(project):
    mode, src = get_mode(project)
    rel = handoff_rel(project)
    print(f"Project: {os.path.basename(project)}")
    print(f"- auto: {mode} (from {src})")
    print(f"- handoff note: {rel} ({'present' if os.path.exists(os.path.join(project, rel)) else 'missing'})")
    print(f"- automatic continues in a row: up to {max_parts()}")
    print(f"- continue after: {os.environ.get('AUTOMATOR_CONTINUE', 'part')}")
    return 0


def main(argv):
    args = list(argv[1:])
    project_arg = None
    if "--project" in args:
        i = args.index("--project")
        project_arg = args[i + 1] if i + 1 < len(args) else None
        del args[i:i + 2]
    if not args:
        print(__doc__)
        return 1
    if args[0] == "hook":
        try:
            return hook(args[1] if len(args) > 1 else "")
        except Exception as e:  # noqa: BLE001 - a hook must never break the session
            log(f"hook error: {e!r}")
            return 0
    project = find_project(explicit=project_arg)
    if args[0] in ("on", "off"):
        return cmd_switch(project, args[0])
    if args[0] == "status":
        return cmd_status(project)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
