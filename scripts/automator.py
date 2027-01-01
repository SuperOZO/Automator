#!/usr/bin/env python3
"""Automator: keeps long Claude Code builds going across context compaction.

Usage:
  automator.py on [TOPIC] [--project DIR]      full mode: handoff file + CLAUDE.md lines + alerts
  automator.py alerts [TOPIC] [--project DIR]  alerts only: no CLAUDE.md lines, no handoff file
  automator.py off [--project DIR]             turn off in a project
  automator.py status [--project DIR]       show the project's state
  automator.py test [--project DIR]         send a test phone notification
  automator.py hook EVENT                   called by hooks/hooks.json (reads JSON on stdin)

Per-project state lives in <project>/.claude/automator.json:
  {"mode": "full" | "alerts" | "off", "handoff_path": "HANDOFF.md", "ntfy_topic": "..."}
Environment variables override the file, so a project can use the plugin with no file at all:
  AUTOMATOR_MODE=full|alerts|off, AUTOMATOR_HANDOFF=path/to/handoff.md,
  AUTOMATOR_NTFY_TOPIC, AUTOMATOR_NTFY_SERVER,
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


def make_block(handoff):
    return (f"{BLOCK_START}\n## Automator\n"
            f"- At the start of a session, read {handoff} and continue from its last point.\n"
            f"- After every finished step, update {handoff}: the next step, where you stopped, what was done, and anything tried that did not work.\n"
            f"- When the user types \"استمر\", re-read {handoff} and continue from the last point.\n"
            f"- If a question is waiting for the owner, ask it and wait instead of continuing.\n"
            f"{BLOCK_END}\n")

HANDOFF_TEMPLATE = """# HANDOFF

Claude updates this file after every finished step. Keep it short. Newest state first.

## Next step
-

## Stopped at
-

## Open questions for the owner
- none

## Tried and did not work
- (one line each: what was tried, why it failed; do not try it again)

## Goal
-

## Done so far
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


def get_mode(cfg):
    env = (os.environ.get("AUTOMATOR_MODE") or "").strip().lower()
    if env in ("full", "alerts", "off"):
        return env
    mode = str(cfg.get("mode", "")).lower()
    if mode in ("full", "alerts", "off"):
        return mode
    if "enabled" in cfg:  # files written by version 0.1/0.2
        return "full" if cfg.get("enabled") else "off"
    return "off"


def handoff_rel(cfg):
    path = (os.environ.get("AUTOMATOR_HANDOFF") or cfg.get("handoff_path") or HANDOFF_NAME).strip()
    if os.path.isabs(path) or ".." in path.split("/"):
        return HANDOFF_NAME
    return path


def trigger_file(payload):
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id", "")))[:80] or "nosession"
    return f"/tmp/automator-compact-{sid}"


def ntfy_settings(cfg):
    topic = os.environ.get("AUTOMATOR_NTFY_TOPIC") or cfg.get("ntfy_topic") or ""
    server = os.environ.get("AUTOMATOR_NTFY_SERVER") or cfg.get("ntfy_server") or "https://ntfy.sh"
    return topic.strip(), server.rstrip("/")


def read_handoff(project, cfg):
    path = os.path.join(project, handoff_rel(cfg))
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    if len(text) > MAX_HANDOFF_CHARS:
        text = text[:MAX_HANDOFF_CHARS] + "\n[... the handoff file is longer; read the full file ...]"
    return text


def notify(project, cfg, title, message, tags="", priority="default"):
    """Send a push notification through ntfy. Returns (ok, detail)."""
    topic, server = ntfy_settings(cfg)
    if not topic:
        log(f"notify {title!r} skipped: no ntfy topic set")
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

def _read_bytes_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8")


def add_block(project, cfg):
    """Append the block once. Returns the exact text added ('' if already there)."""
    path = os.path.join(project, CLAUDE_MD)
    text = _read_bytes_text(path) if os.path.exists(path) else ""
    if BLOCK_START in text:
        return ""
    sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    added = sep + make_block(handoff_rel(cfg))
    with open(path, "wb") as f:
        f.write((text + added).encode("utf-8"))
    return added


def remove_block(project, added=None):
    """Remove exactly what add_block added, so CLAUDE.md goes back byte for byte."""
    path = os.path.join(project, CLAUDE_MD)
    if not os.path.exists(path):
        return False
    text = _read_bytes_text(path)
    if added and text.endswith(added):
        new = text[: -len(added)]
    elif added and added in text:
        new = text.replace(added, "", 1)
    else:
        pattern = re.compile(r"\n*" + re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END) + r"\n?", re.S)
        new, count = pattern.subn("", text, count=1)
        if not count:
            return False
    if new.strip() == "" and not added:
        new = ""
    with open(path, "wb") as f:
        f.write(new.encode("utf-8"))
    if new == "":
        os.remove(path)
    return True


def set_topic(cfg, topic):
    if topic:
        if not TOPIC_RE.match(topic):
            print("ERROR: topic may only use letters, digits, - and _ (max 64).")
            return False
        cfg["ntfy_topic"] = topic
    return True


def cmd_on(project, topic=None):
    cfg = load_config(project)
    if not set_topic(cfg, topic):
        return 1
    cfg.pop("enabled", None)
    cfg["mode"] = "full"
    added = add_block(project, cfg)
    if added:
        cfg["claude_md_added"] = added
    save_config(project, cfg)
    rel = handoff_rel(cfg)
    handoff = os.path.join(project, rel)
    created = False
    if not os.path.exists(handoff):
        os.makedirs(os.path.dirname(handoff) or project, exist_ok=True)
        with open(handoff, "w", encoding="utf-8") as f:
            f.write(HANDOFF_TEMPLATE)
        created = True
    t, _ = ntfy_settings(cfg)
    print(f"Automator is ON (full) in {project_name(project)}. Nothing was committed.")
    print(f"- {CONFIG_REL}: mode full")
    print(f"- {CLAUDE_MD}: automator lines {'added' if added else 'already there'}")
    print(f"- {rel}: {'created from template' if created else 'kept as is'}")
    print(f"- phone alerts: {'topic set' if t else 'no ntfy topic yet'}")
    return 0


def cmd_alerts(project, topic=None):
    cfg = load_config(project)
    if not set_topic(cfg, topic):
        return 1
    cfg.pop("enabled", None)
    removed = remove_block(project, cfg.pop("claude_md_added", None))
    cfg["mode"] = "alerts"
    save_config(project, cfg)
    t, _ = ntfy_settings(cfg)
    print(f"Automator is ON (alerts only) in {project_name(project)}. Nothing was committed.")
    print(f"- {CONFIG_REL}: mode alerts")
    print(f"- {CLAUDE_MD}: {'automator lines removed' if removed else 'not touched'}")
    print(f"- phone alerts: {'topic set' if t else 'no ntfy topic yet'}")
    return 0


def cmd_off(project):
    cfg = load_config(project)
    cfg.pop("enabled", None)
    removed = remove_block(project, cfg.pop("claude_md_added", None))
    cfg["mode"] = "off"
    save_config(project, cfg)
    print(f"Automator is OFF in {project_name(project)}. Nothing was committed.")
    print(f"- {CONFIG_REL}: mode off (hooks do nothing here now)")
    print(f"- {CLAUDE_MD}: automator lines {'removed' if removed else 'were not there'}")
    print(f"- {handoff_rel(cfg)}: kept")
    if os.environ.get("AUTOMATOR_MODE"):
        print(f"- note: AUTOMATOR_MODE={os.environ['AUTOMATOR_MODE']} is set in the environment and wins over this file")
    return 0


def cmd_status(project):
    cfg = load_config(project)
    t, server = ntfy_settings(cfg)
    claude_md = os.path.join(project, CLAUDE_MD)
    has_block = os.path.exists(claude_md) and BLOCK_START in _read_bytes_text(claude_md)
    rel = handoff_rel(cfg)
    src = "env" if os.environ.get("AUTOMATOR_MODE") else "file"
    print(f"Project: {project_name(project)}")
    print(f"- mode: {get_mode(cfg)} (from {src})")
    print(f"- CLAUDE.md lines: {'present' if has_block else 'none'}")
    print(f"- handoff file: {rel} ({'present' if os.path.exists(os.path.join(project, rel)) else 'missing'})")
    tsrc = "env" if os.environ.get("AUTOMATOR_NTFY_TOPIC") else ("file" if cfg.get("ntfy_topic") else "none")
    print(f"- ntfy topic: {'set (' + tsrc + ')' if t else 'not set'}, server {server}")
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

def running_background(payload):
    tasks = payload.get("background_tasks") or []
    return [x for x in tasks if isinstance(x, dict)
            and str(x.get("status", "running")).lower() in ("running", "pending", "in_progress")]


def hook(event):
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        payload = {}
    project = find_project(payload=payload)
    cfg = load_config(project)
    mode = get_mode(cfg)
    if mode == "off":
        return 0
    full = mode == "full"
    name = project_name(project)
    rel = handoff_rel(cfg)
    log(f"hook {event} mode={mode} project={name} source={payload.get('source', '')} trigger={payload.get('trigger', '')}")
    details = os.environ.get("AUTOMATOR_NTFY_DETAILS") == "1"

    if event == "precompact":
        try:
            with open(trigger_file(payload), "w", encoding="utf-8") as f:
                f.write(str(payload.get("trigger", "")))
        except OSError:
            pass
        if full:
            # stdout of PreCompact becomes extra instructions for the compaction summary.
            print(
                "Automator is on in this project. In the summary, keep a clear record of: the overall goal, "
                "what was finished, the exact step in progress and where it stopped, the next step, approaches that failed, "
                f"files changed, and open questions for the owner. Right after compaction, {rel} must be "
                "brought up to date from this summary."
            )
        return 0

    if event == "sessionstart":
        source = payload.get("source", "")
        trigger = ""
        if source == "compact":
            try:
                with open(trigger_file(payload), encoding="utf-8") as f:
                    trigger = f.read().strip()
                os.remove(trigger_file(payload))
            except OSError:
                pass
        if full:
            handoff = read_handoff(project, cfg)
            if handoff is None:
                ctx = (f"Automator is on in this project, but {rel} is missing. The next step is to "
                       f"create {rel} from the current state, then continue the work.")
            else:
                lead = ("The conversation was just compacted." if source == "compact"
                        else "The conversation was just cleared.")
                ctx = (f"Automator is on in this project. {lead} {rel} currently says:\n"
                       f"-----\n{handoff}\n-----\n"
                       f"The next step is to update {rel} with anything newer from the summary, then "
                       "continue the work from its last point. If a question is waiting for the owner, "
                       "ask it and wait instead of continuing.")
            emit("SessionStart", ctx)
        if source == "compact" and trigger == "auto":
            notify(project, cfg, f"Compacted and resumed - {name}",
                   "Context was compacted automatically. Claude is continuing from the handoff file.",
                   tags="arrows_counterclockwise")
        return 0

    if event == "prompt":
        prompt = (payload.get("prompt") or "").strip()
        word = re.sub(r"[\s\.\!،,؟?]+", "", prompt)
        if word in RESUME_WORDS:
            handoff = read_handoff(project, cfg)
            body = handoff if handoff is not None else f"({rel} is missing in this project.)"
            emit("UserPromptSubmit",
                 f"The user typed استمر, which in this project means: re-read {rel} and continue "
                 f"from its last point. {rel} currently says:\n-----\n{body}\n-----")
        return 0

    if event == "stop":
        if payload.get("stop_hook_active"):
            return 0
        if running_background(payload):
            log("stop: background work still running, no alert")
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
    if cmd == "alerts":
        topic = args[1] if len(args) > 1 and args[1].strip() else None
        return cmd_alerts(project, topic)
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
