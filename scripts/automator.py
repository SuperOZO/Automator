#!/usr/bin/env python3
"""Automator: keeps long Claude Code builds going across context compaction.

Usage:
  automator.py on [TOPIC] [--project DIR]   turn on in a project (optional ntfy topic)
  automator.py off [--project DIR]          turn off in a project
  automator.py status [--project DIR]       show the project's state
  automator.py test [--project DIR]         send a test phone notification
  automator.py hook EVENT                   called by hooks/hooks.json (reads JSON on stdin)

Per-project state lives in <project>/.claude/automator.json:
  {"enabled": true, "ntfy_topic": "...", "ntfy_server": "https://ntfy.sh"}
Environment variables override the file: AUTOMATOR_NTFY_TOPIC, AUTOMATOR_NTFY_SERVER,
AUTOMATOR_NTFY_DETAILS=1 (adds a short snippet of Claude's last message to alerts).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

CONFIG_REL = os.path.join(".claude", "automator.json")
HANDOFF_NAME = "HANDOFF.md"
CLAUDE_MD = "CLAUDE.md"
BLOCK_START = "<!-- automator:start -->"
BLOCK_END = "<!-- automator:end -->"
BLOCK = f"""{BLOCK_START}
## Automator
- At the start of a session, read HANDOFF.md and continue from its last point.
- After every finished step, update HANDOFF.md: what was done, where you stopped, the next step.
- When the user types "استمر", re-read HANDOFF.md and continue from the last point.
{BLOCK_END}
"""
HANDOFF_TEMPLATE = """# HANDOFF

Claude updates this file after every finished step. Keep it short.

## Goal
-

## Done so far
-

## Stopped at
-

## Next step
-

## Notes and decisions
-
"""
MAX_HANDOFF_CHARS = 9000
RESUME_WORDS = {"استمر", "إستمر", "أستمر"}
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEBUG_LOG = os.environ.get("AUTOMATOR_LOG", "/tmp/automator.log")


# ---------- helpers ----------

def log(msg):
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def find_project(explicit=None, payload=None):
    candidates = []
    if explicit and "${" not in explicit:
        candidates.append(explicit)
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_dir:
        candidates.append(env_dir)
    if payload and payload.get("cwd"):
        candidates.append(payload["cwd"])
    candidates.append(os.getcwd())
    for c in candidates:
        if c and os.path.isdir(c):
            try:
                top = subprocess.run(["git", "-C", c, "rev-parse", "--show-toplevel"],
                                     capture_output=True, text=True, timeout=5)
                if top.returncode == 0 and top.stdout.strip():
                    return top.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
            return os.path.abspath(c)
    return os.getcwd()


def load_config(project):
    path = os.path.join(project, CONFIG_REL)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(project, cfg):
    path = os.path.join(project, CONFIG_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")


def ntfy_settings(cfg):
    topic = os.environ.get("AUTOMATOR_NTFY_TOPIC") or cfg.get("ntfy_topic") or ""
    server = os.environ.get("AUTOMATOR_NTFY_SERVER") or cfg.get("ntfy_server") or "https://ntfy.sh"
    return topic.strip(), server.rstrip("/")


def read_handoff(project):
    path = os.path.join(project, HANDOFF_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    if len(text) > MAX_HANDOFF_CHARS:
        text = text[:MAX_HANDOFF_CHARS] + "\n[... HANDOFF.md is longer; read the full file ...]"
    return text


def notify(project, cfg, title, message, tags="", priority="default"):
    """Send a push notification through ntfy. Returns (ok, detail)."""
    topic, server = ntfy_settings(cfg)
    if not topic:
        return False, "no ntfy topic set"
    if not TOPIC_RE.match(topic):
        return False, "ntfy topic has invalid characters"
    url = f"{server}/{topic}"
    headers = {"Title": title, "Priority": priority}
    if tags:
        headers["Tags"] = tags
    body = message.encode("utf-8")
    curl = shutil.which("curl")
    if curl:
        cmd = [curl, "-sS", "-m", "8", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST"]
        for k, v in headers.items():
            cmd += ["-H", f"{k}: {v}"]
        cmd += ["--data-binary", "@-", url]
        try:
            r = subprocess.run(cmd, input=body, capture_output=True, timeout=10)
            code = r.stdout.decode(errors="replace").strip()
            ok = code.startswith("2")
            detail = f"HTTP {code}" + (f" {r.stderr.decode(errors='replace').strip()}" if r.stderr else "")
            log(f"notify {title!r} -> {detail}")
            return ok, detail
        except (OSError, subprocess.SubprocessError) as e:
            log(f"notify curl failed: {e}")
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            log(f"notify {title!r} -> HTTP {resp.status}")
            return 200 <= resp.status < 300, f"HTTP {resp.status}"
    except Exception as e:  # noqa: BLE001 - never break a hook over a notification
        log(f"notify urllib failed: {e}")
        return False, str(e)


def project_name(project):
    return os.path.basename(project.rstrip("/")) or "project"


def snippet(text, n=160):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def emit(event, context):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}},
                     ensure_ascii=False))


# ---------- on / off / status ----------

def add_block(project):
    path = os.path.join(project, CLAUDE_MD)
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    if BLOCK_START in text:
        return False
    sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + sep + BLOCK)
    return True


def remove_block(project):
    path = os.path.join(project, CLAUDE_MD)
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(r"\n*" + re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END) + r"\n?", re.S)
    new, count = pattern.subn("\n", text)
    if not count:
        return False
    new = new.strip("\n")
    with open(path, "w", encoding="utf-8") as f:
        f.write(new + "\n" if new else "")
    return True


def cmd_on(project, topic=None):
    cfg = load_config(project)
    if topic:
        if not TOPIC_RE.match(topic):
            print("ERROR: topic may only use letters, digits, - and _ (max 64).")
            return 1
        cfg["ntfy_topic"] = topic
    cfg["enabled"] = True
    save_config(project, cfg)
    added = add_block(project)
    handoff = os.path.join(project, HANDOFF_NAME)
    created = False
    if not os.path.exists(handoff):
        with open(handoff, "w", encoding="utf-8") as f:
            f.write(HANDOFF_TEMPLATE)
        created = True
    t, _ = ntfy_settings(cfg)
    print(f"Automator is ON in {project_name(project)}.")
    print(f"- {CONFIG_REL}: enabled")
    print(f"- {CLAUDE_MD}: automator lines {'added' if added else 'already there'}")
    print(f"- {HANDOFF_NAME}: {'created from template' if created else 'kept as is'}")
    print(f"- phone alerts: {'topic set' if t else 'no ntfy topic yet'}")
    return 0


def cmd_off(project):
    cfg = load_config(project)
    cfg["enabled"] = False
    save_config(project, cfg)
    removed = remove_block(project)
    print(f"Automator is OFF in {project_name(project)}.")
    print(f"- {CONFIG_REL}: disabled (hooks do nothing here now)")
    print(f"- {CLAUDE_MD}: automator lines {'removed' if removed else 'were not there'}")
    print(f"- {HANDOFF_NAME}: kept")
    return 0


def cmd_status(project):
    cfg = load_config(project)
    t, server = ntfy_settings(cfg)
    claude_md = os.path.join(project, CLAUDE_MD)
    has_block = os.path.exists(claude_md) and BLOCK_START in open(claude_md, encoding="utf-8").read()
    print(f"Project: {project_name(project)}")
    print(f"- enabled: {bool(cfg.get('enabled'))}")
    print(f"- CLAUDE.md lines: {'present' if has_block else 'missing'}")
    print(f"- HANDOFF.md: {'present' if os.path.exists(os.path.join(project, HANDOFF_NAME)) else 'missing'}")
    src = "env" if os.environ.get("AUTOMATOR_NTFY_TOPIC") else ("file" if cfg.get("ntfy_topic") else "none")
    print(f"- ntfy topic: {'set (' + src + ')' if t else 'not set'}, server {server}")
    return 0


def cmd_test(project):
    cfg = load_config(project)
    ok, detail = notify(project, cfg, f"Automator test - {project_name(project)}",
                        "If you can read this, phone alerts work.", tags="bell")
    print(("OK: " if ok else "FAILED: ") + detail)
    if not ok and "403" in detail:
        print("Hint: the cloud environment may block ntfy.sh. Add ntfy.sh to its Allowed domains.")
    return 0 if ok else 1


# ---------- hooks ----------

def hook(event):
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        payload = {}
    project = find_project(payload=payload)
    cfg = load_config(project)
    if not cfg.get("enabled"):
        return 0
    name = project_name(project)
    log(f"hook {event} project={name} source={payload.get('source', '')} trigger={payload.get('trigger', '')}")
    details = os.environ.get("AUTOMATOR_NTFY_DETAILS") == "1"

    if event == "precompact":
        # stdout of PreCompact becomes extra instructions for the compaction summary.
        print(
            "Automator is on in this project. In the summary, keep a clear record of: the overall goal, "
            "what was finished, the exact step in progress and where it stopped, the next step, "
            "files changed, and open decisions. Right after compaction, HANDOFF.md must be brought up "
            "to date from this summary, then the work continues from the last point."
        )
        return 0

    if event == "sessionstart":
        source = payload.get("source", "")
        handoff = read_handoff(project)
        if handoff is None:
            ctx = ("Automator is on in this project, but HANDOFF.md is missing. The next step is to "
                   "create HANDOFF.md from the current state, then continue the work.")
        else:
            lead = ("The conversation was just compacted." if source == "compact"
                    else "The conversation was just cleared.")
            ctx = (f"Automator is on in this project. {lead} HANDOFF.md currently says:\n"
                   f"-----\n{handoff}\n-----\n"
                   "The next step is to update HANDOFF.md with anything newer from the summary, "
                   "then continue the work from its last point without waiting for the user.")
        emit("SessionStart", ctx)
        if source == "compact":
            notify(project, cfg, f"Compacted and resumed - {name}",
                   "Context was compacted. Claude reloaded HANDOFF.md and is continuing.",
                   tags="arrows_counterclockwise")
        return 0

    if event == "prompt":
        prompt = (payload.get("prompt") or "").strip()
        word = re.sub(r"[\s\.\!،,؟?]+", "", prompt)
        if word in RESUME_WORDS:
            handoff = read_handoff(project)
            body = handoff if handoff is not None else "(HANDOFF.md is missing in this project.)"
            emit("UserPromptSubmit",
                 "The user typed استمر, which in this project means: re-read HANDOFF.md and continue "
                 f"from its last point. HANDOFF.md currently says:\n-----\n{body}\n-----")
        return 0

    if event == "stop":
        if payload.get("stop_hook_active"):
            return 0
        msg = "Claude finished its turn and is waiting for you."
        if details:
            s = snippet(payload.get("last_assistant_message"))
            if s:
                msg += "\n" + s
        notify(project, cfg, f"Waiting for you - {name}", msg, tags="white_check_mark")
        return 0

    if event == "stopfailure":
        err = payload.get("error", "unknown")
        if err == "rate_limit":
            notify(project, cfg, f"Stopped on usage limit - {name}",
                   "Claude hit a rate or usage limit and stopped.", tags="no_entry", priority="high")
        else:
            notify(project, cfg, f"Stopped with an error - {name}",
                   f"Claude stopped because of an API error: {err}.", tags="warning", priority="high")
        return 0

    if event == "notification":
        notify(project, cfg, f"Needs your permission - {name}",
               "Claude is waiting for you to approve a step.", tags="lock", priority="high")
        return 0

    return 0


# ---------- main ----------

def main(argv):
    args = list(argv[1:])
    project_arg = None
    if "--project" in args:
        i = args.index("--project")
        if i + 1 < len(args):
            project_arg = args[i + 1]
            del args[i:i + 2]
        else:
            del args[i]
    if not args:
        print(__doc__)
        return 1
    cmd = args[0]
    if cmd == "hook":
        try:
            return hook(args[1] if len(args) > 1 else "")
        except Exception as e:  # noqa: BLE001 - a hook must never break the session
            log(f"hook error: {e!r}")
            return 0
    project = find_project(explicit=project_arg)
    if cmd == "on":
        topic = args[1] if len(args) > 1 and args[1].strip() else None
        return cmd_on(project, topic)
    if cmd == "off":
        return cmd_off(project)
    if cmd == "status":
        return cmd_status(project)
    if cmd == "test":
        return cmd_test(project)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
