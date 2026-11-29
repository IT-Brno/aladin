#!/usr/bin/env python3
"""
Auto-save session state when Claude Code exits.
Captures: recent files, git status, working directory, project context.
Works even when the user just closes the window.

Paths come from ~/.claude/hub-config.json (project_dirs, brain_dir); without a
config it falls back to sensible defaults and writes the state into ~/.claude/.
"""
import os
import json
import shutil
import subprocess
import datetime
import time

HOME = os.path.expanduser("~")
CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
CONFIG_PATH = os.path.join(CLAUDE_DIR, "hub-config.json")

DEFAULTS = {
    "project_dirs": ["~/Desktop", "~/Projects", "~/dev", "/opt/lampp/htdocs"],
    "brain_dir": "~/Obsidian/Claude-Brain",
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            cfg.update({k: v for k, v in json.load(fh).items() if v})
    except Exception:
        pass
    return cfg


CONFIG = load_config()
PROJECT_DIRS = [p for p in (os.path.expanduser(d) for d in CONFIG["project_dirs"])
                if os.path.isdir(p)]
MEMORY_DIR = os.path.join(os.path.expanduser(CONFIG["brain_dir"]), "memory")
# Vault when it exists, otherwise keep the state next to the Claude config.
STATE_DIR = MEMORY_DIR if os.path.isdir(MEMORY_DIR) else CLAUDE_DIR
STATE_FILE = os.path.join(STATE_DIR, "session-state.md")


# Windows would flash a console window for every git call without this.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def run(cmd, cwd=None, timeout=3):
    try:
        # errors="replace": git ani claude nemusí na Windows mluvit UTF-8
        # a dekódování ve čtecím vlákně by jinak skončilo výjimkou.
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           errors="replace", cwd=cwd, timeout=timeout,
                           creationflags=_NO_WINDOW)
        return r.stdout.strip()
    except Exception:
        return ""


def _project_state(base, d):
    path = os.path.join(base, d)
    if not os.path.isdir(os.path.join(path, ".git")):
        return None
    # One `git status --branch` instead of separate status + branch calls.
    out = run("git status --porcelain --branch", cwd=path)
    lines = out.split("\n") if out else []
    branch = ""
    if lines and lines[0].startswith("## "):
        branch = lines.pop(0)[3:].split("...")[0].replace("No commits yet on ", "")
    status = [l for l in lines if l.strip()]
    last_commit = run("git log -1 --format='%ar: %s'", cwd=path)
    if not (status or last_commit):
        return None
    return {
        "name": d,
        "path": path,
        "branch": branch,
        "dirty": bool(status),
        "changed_files": len(status),
        "last_commit": last_commit,
    }


def find_active_projects():
    """Git repos in the configured project folders, with their current state.

    Checked in parallel: sequentially it was ~3 s for ~120 folders."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    for base in PROJECT_DIRS:
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        jobs.extend((base, d) for d in names)
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda j: _project_state(*j), jobs))
    return [p for p in results if p]


def find_recent_files():
    """Files modified in the last 2 hours across the configured project folders."""
    recent = []
    for sd in PROJECT_DIRS:
        result = run(f"find '{sd}' -maxdepth 4 -type f -mmin -120 "
                     f"-not -path '*/node_modules/*' -not -path '*/.git/*' "
                     f"-not -path '*/vendor/*' -not -name '*.log' "
                     f"2>/dev/null | head -20")
        if result:
            recent.extend(result.split('\n'))

    return recent[:15]


def shorten(path):
    for base in PROJECT_DIRS:
        if path.startswith(base + "/"):
            return path[len(base) + 1:]
    return path.replace(HOME + "/", "~/")


def main():
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    projects = find_active_projects()
    recent = find_recent_files()

    # Build project table
    proj_table = "| Projekt | Branch | Stav | Poslední commit |\n"
    proj_table += "|---------|--------|------|----------------|\n"

    active_projects = []
    for p in projects:
        status = "🔴 Uncommitted" if p["dirty"] else "✅ Clean"
        if p["dirty"]:
            status += f" ({p['changed_files']} files)"
        proj_table += f"| {p['name']} | {p['branch']} | {status} | {p['last_commit']} |\n"
        if p["dirty"]:
            active_projects.append(p["name"])

    if not projects:
        proj_table += "| (žádné git projekty) | — | — | — |\n"

    # Build recent files section
    recent_section = ""
    if recent:
        recent_section = "\n## Naposledy upravené soubory\n\n"
        for f in recent:
            recent_section += f"- `{shorten(f)}`\n"

    # Determine what was likely worked on
    summary = "Neznámý kontext"
    if active_projects:
        summary = f"Práce na: {', '.join(active_projects)}"
    elif recent:
        dirs = set(os.path.basename(os.path.dirname(f)) for f in recent)
        if dirs:
            summary = f"Editováno v: {', '.join(sorted(dirs))}"

    # Read existing state to preserve manual "Další kroky" if any
    next_steps = "- (auto-detected, no manual notes)"
    if os.path.isfile(STATE_FILE):
        # Bez vysloveného kódování se tu bere locale (na české Windows cp1250)
        # a hook spadne na každém tahu, jen co se do souboru dostane jeden
        # nečitelný bajt — session-state.md si navíc píše víc nástrojů.
        old = open(STATE_FILE, encoding="utf-8", errors="replace").read()
        if "## Další kroky" in old:
            steps_section = old.split("## Další kroky")[-1].strip()
            lines = [l for l in steps_section.split("\n") if l.strip().startswith("- [")]
            if lines:
                next_steps = "\n".join(lines)

    scanned = ", ".join(PROJECT_DIRS) or "(žádná složka nenakonfigurována)"
    content = f"""# Session State

Automaticky uloženo při ukončení session.

---

## Poslední session

- **Datum**: {now}
- **Kontext**: {summary}

## Projekty ({scanned})

{proj_table}
{recent_section}
## Další kroky

{next_steps}
"""

    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(content)


def sync_vault():
    """Pošle paměť do gitu, když si to uživatel v nastavení zapnul.

    Běží jako poslední krok Stop hooku, takže musí být tichý a rychlý: když
    není co poslat nebo push nevyjde, session tím nesmí spadnout.
    """
    if not CONFIG.get("vault_autosync"):
        return
    brain = os.path.expanduser(CONFIG.get("brain_dir") or "")
    if not brain or not os.path.isdir(os.path.join(brain, ".git")):
        return
    git = shutil.which("git")
    if not git:
        return
    try:
        changed = subprocess.run([git, "status", "--porcelain"], cwd=brain,
                                 capture_output=True, text=True, timeout=30,
                                 creationflags=_NO_WINDOW)
        if not changed.stdout.strip():
            return
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        subprocess.run([git, "add", "-A"], cwd=brain,
                       capture_output=True, timeout=120,
                       creationflags=_NO_WINDOW)
        subprocess.run([git, "commit", "-q", "-m", f"paměť: {stamp}"], cwd=brain,
                       capture_output=True, timeout=120,
                       creationflags=_NO_WINDOW)
        subprocess.run([git, "push", "-q", "origin", "HEAD"], cwd=brain,
                       capture_output=True, timeout=180,
                       creationflags=_NO_WINDOW)
    except Exception:
        pass                      # záloha se nepovedla — session tím nekončí hůř


CHILD_FLAG = "HUB_SAVE_SESSION_CHILD"
STAMP_FILE = os.path.join(CLAUDE_DIR, ".save-session.last")
# A Stop hook fires after every single answer; the overview of all projects
# does not need refreshing more often than this.
MIN_GAP_S = 120


def _recently_ran():
    try:
        return time.time() - os.path.getmtime(STAMP_FILE) < MIN_GAP_S
    except OSError:
        return False


def _detach():
    """Run the real work in a detached child and return at once.

    Claude Code waits for every Stop hook before the turn counts as finished,
    so ~3 s of git calls here delayed every answer (and the next message)."""
    import sys
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True, "cwd": HOME,
              "env": {**os.environ, CHILD_FLAG: "1"}}
    if os.name == "nt":
        kwargs["creationflags"] = (subprocess.DETACHED_PROCESS |
                                   subprocess.CREATE_NEW_PROCESS_GROUP | _NO_WINDOW)
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], **kwargs)
        return True
    except Exception:
        return False


def work():
    try:
        os.makedirs(os.path.dirname(STAMP_FILE), exist_ok=True)
        with open(STAMP_FILE, "w") as fh:
            fh.write(str(time.time()))
    except OSError:
        pass
    main()
    sync_vault()


if __name__ == "__main__":
    import sys
    if os.environ.get(CHILD_FLAG):
        work()
    else:
        try:
            sys.stdin.read()              # hook payload — not needed, just drain it
        except Exception:
            pass
        if not _recently_ran() and not _detach():
            work()                         # could not detach: do it inline as before
