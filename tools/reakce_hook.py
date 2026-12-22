#!/usr/bin/env python3
"""Hook UserPromptSubmit pro taby s Claudem: reakce na zprávy (👍 👎 ❤️ …).

Když člověk (nebo kolega ve sdíleném chatu) v Aladinu označí zprávu reakcí,
Claude to dostane jako krátký kontext s další zprávou (hub/reakce.py). Zapojuje
se přepínačem `--settings` při spuštění tabu (hub/kontext_soubory.s_hookem).

Vstup je JSON od Claude Code. Spadnout ani zdržet zprávu nesmí.
"""
import json
import os
import sys


def main():
    try:
        vstup = json.load(sys.stdin)
    except ValueError:
        return
    chat = str(vstup.get("session_id") or "") if isinstance(vstup, dict) else ""
    # Rychlá cesta (běží u každé zprávy): v tomhle chatu žádná reakce není → nic.
    slozka = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        with open(os.path.join(slozka, "hub-reakce.json"), encoding="utf-8") as fh:
            if not chat or chat not in fh.read():
                return
    except OSError:
        return
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from hub import reakce
    text = reakce.novinky_pro_clauda(chat, slozka)
    if text:
        out = json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": text}}, ensure_ascii=True)
        print(out)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
