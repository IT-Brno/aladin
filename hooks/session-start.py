#!/usr/bin/env python3
"""
SessionStart hook: hand Claude the things it cannot find on its own at the start
of a session — how this user wants things done, which skills the Obsidian vault
holds, and where the last session left off.

The user's rules (notes of type feedback) matter most after a compaction: Claude
Code itself reloads only the one-line index MEMORY.md, so a long chat used to
fall back to old habits every time the conversation was summarized. The full
text goes in, newest first, and the newer note wins when two disagree.

Prints one JSON object on stdout, the shape Claude Code expects from a hook.
Anything that goes wrong is swallowed: a broken hook must never be the reason a
session refuses to start, so the worst case is an empty additionalContext.

Paths come from ~/.claude/hub-config.json (brain_dir), same as the rest of the
hub; without a config it falls back to ~/Obsidian/Claude-Brain.
"""
import json
import os
import re
import sys

HOME = os.path.expanduser("~")
CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
CONFIG_PATH = os.path.join(CLAUDE_DIR, "hub-config.json")

# A whole session-state file plus a long category list can crowd out the actual
# conversation, so the state gets a ceiling and loses its oldest part first.
MAX_STATE_CHARS = 12000

# Claude Code cuts hook output at 10,000 characters and then hands over only a
# preview, so everything together has to stay under it — rules first.
MAX_OUTPUT_CHARS = 9500
MAX_RULES_CHARS = 7000
MAX_RULE_CHARS = 1800

# A chat this big (mostly pictures) gets summarized several times a day and each
# time loses detail; Claude then suggests carrying on in a new one.
BIG_CHAT_BYTES = 150 * 1024 * 1024


def brain_dir():
    try:
        # utf-8-sig: PowerShell 5.1 likes to leave a BOM behind
        with open(CONFIG_PATH, encoding="utf-8-sig") as fh:
            configured = json.load(fh).get("brain_dir")
        if configured:
            return os.path.expanduser(configured)
    except Exception:
        pass
    return os.path.join(HOME, "Obsidian", "Claude-Brain")


def skill_categories(brain):
    """Category folder names under <vault>/skills — not the skills themselves.

    A vault can hold several hundred skills; listing them all would spend the
    context window on a menu. The categories are enough for Claude to know what
    is there and go read the one it needs.
    """
    root = os.path.join(brain, "skills")
    try:
        return [d for d in sorted(os.listdir(root))
                if not d.startswith("_") and os.path.isdir(os.path.join(root, d))]
    except Exception:
        return []


def session_state(brain):
    path = os.path.join(brain, "memory", "session-state.md")
    if not os.path.isfile(path):
        path = os.path.join(CLAUDE_DIR, "session-state.md")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except Exception:
        return ""
    if len(text) > MAX_STATE_CHARS:
        text = "…(zkráceno)…\n" + text[-MAX_STATE_CHARS:]
    return text


def hook_input():
    """What Claude Code sent on stdin; {} when run by hand or on anything odd."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def memory_dirs(brain, data):
    """The memory folder of this project first, then the shared one in the vault."""
    dirs = []
    transcript = data.get("transcript_path")
    if isinstance(transcript, str) and transcript:
        dirs.append(os.path.join(os.path.dirname(os.path.expanduser(transcript)), "memory"))
    dirs.append(os.path.join(brain, "memory"))
    seen, out = set(), []
    for d in dirs:
        real = os.path.realpath(d)
        if real not in seen and os.path.isdir(real):
            seen.add(real)
            out.append(real)
    return out


def user_rules(dirs):
    """Notes of type feedback, newest first: [(name, text)]."""
    found = []
    for d in dirs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            if not name.endswith(".md") or name == "MEMORY.md":
                continue
            path = os.path.join(d, name)
            try:
                with open(path, encoding="utf-8-sig", errors="replace") as fh:
                    text = fh.read(20000)
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            head, body = "", text
            m = re.match(r"---\s*\n(.*?)\n---\s*\n?(.*)", text, re.S)
            if m:
                head, body = m.groups()
            typed = re.search(r"^\s*type:\s*[\"']?(\w+)", head, re.M)
            if (typed.group(1) if typed else name.split("_")[0].split("-")[0]) != "feedback":
                continue
            body = body.strip()
            if body:
                found.append((mtime, name, body))
    return [(name, body) for _, name, body in sorted(found, reverse=True)]


def big_chat(data):
    """Advice for a chat that keeps being summarized, "" for a normal one."""
    if data.get("source") != "compact":
        return ""
    try:
        size = os.path.getsize(os.path.expanduser(str(data.get("transcript_path") or "")))
    except OSError:
        return ""
    if size < BIG_CHAT_BYTES:
        return ""
    return (f"Tahle konverzace je obří ({size / 1024 ** 3:.1f} GB, hlavně obrázky) a pořád dokola se zkracuje, "
            "takže se z ní ztrácejí podrobnosti. Až dokončíš rozdělaný krok, zapiš do paměti, co je potřeba "
            "vědět dál (rozhodnutí, cesty k souborům, kde se skončilo), a jednou větou uživateli navrhni, ať "
            "pokračuje v novém chatu. Místo na disku ani limit souboru to není. Víckrát to nepřipomínej.")


def rules_text(rules, limit):
    out, used, left = [], 0, []
    for name, body in rules:
        if len(body) > MAX_RULE_CHARS:
            body = body[:MAX_RULE_CHARS].rstrip() + f" …(celé v {name})"
        piece = f"### {name}\n{body}"
        if used + len(piece) > limit:
            left.append(name)
            continue
        out.append(piece)
        used += len(piece)
    if left:
        names = ", ".join(left)
        out.append("Další pravidla si přečti, když se týkají úkolu: "
                   + (names if len(names) < 600 else names[:600] + "…"))
    return "\n\n".join(out)


def main():
    parts = []
    try:
        brain = brain_dir()
        data = hook_input()
        rules = user_rules(memory_dirs(brain, data))
        if rules:
            parts.append(
                "--- PRAVIDLA UŽIVATELE (z paměti, nejnovější první) ---\n"
                "Drž se jich v celé konverzaci bez připomínání. Když si dvě odporují, platí novější; "
                "co uživatel řekl v téhle konverzaci později, platí nad nimi. Když některé pravidlo "
                "opraví nebo změní, hned přepiš jeho poznámku (starou verzi z ní odstraň) i řádek v MEMORY.md.")
            if data.get("source") == "compact":
                parts.append("Konverzace se právě zkrátila, takže ze začátku si pamatuješ jen souhrn. Než budeš "
                             "pokračovat, porovnej další krok s těmihle pravidly.")
            parts.append(rules_text(rules, MAX_RULES_CHARS))
            parts.append("--- KONEC PRAVIDEL ---\n")
        advice = big_chat(data)
        if advice:
            parts.append(advice + "\n")
        cats = skill_categories(brain)
        if cats:
            parts.append("Available skill categories: " + ", ".join(cats))
            parts.append(f"Use skills from {brain}/skills/<category>/<skill>/"
                         "SKILL.md when relevant.")
        state = session_state(brain)
        if state.strip():
            room = MAX_OUTPUT_CHARS - len("\n".join(parts)) - 60
            if rules and len(state) > room:
                state = state[:max(room, 0)].rsplit("\n", 1)[0] + "\n…(zkráceno)…" if room > 400 else ""
            if state:
                parts.append("\n--- PREVIOUS SESSION STATE ---")
                parts.append(state)
    except Exception:
        parts = []
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": "\n".join(parts),
    }}))


if __name__ == "__main__":
    main()
