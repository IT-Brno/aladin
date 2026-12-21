#!/usr/bin/env python3
"""Hook PreToolUse pro taby s Claudem: čtení souborů v kontextu bez ptaní.

Soubory v kontextu (hub/kontext_soubory.py) dostane Claude při spuštění jako
`--add-dir` a pravidla oprávnění. Co člověk přidá do už běžícího chatu, by ve
výchozím režimu vyvolalo dotaz na povolení — tenhle hook ho ušetří: když
Read/Grep/Glob míří na položku z kontextu tohoto chatu (nebo dovnitř složky
z kontextu), odpoví „allow“ — stejně u jednoduchého Bash příkazu jen pro čtení
(ls, find, grep, cat…, viz kontext_soubory.povolit_bash). Na všechno ostatní
mlčí a rozhoduje Claude Code jako obvykle. Tajemství (~/.ssh, přihlášení…)
nepustí nikdy.

Volá se: python3 kontext_hook.py [složka projektu]; vstup je JSON od Claude Code.
Spadnout nesmí — při jakékoli chybě prostě nic neřekne.
"""
import json
import os
import sys


def main():
    try:
        vstup = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(vstup, dict):
        return
    ti = vstup.get("tool_input") if isinstance(vstup.get("tool_input"), dict) else {}
    bash = vstup.get("tool_name") == "Bash"
    cesta = ti.get("command") if bash else (ti.get("file_path") or ti.get("path") or ti.get("notebook_path"))
    if not cesta or not isinstance(cesta, str) or (bash and "/" not in cesta):
        return
    projekt = sys.argv[1] if len(sys.argv) > 1 else ""
    session = str(vstup.get("session_id") or "")
    # Rychlá cesta (hook běží u každého čtení): chat ani projekt v seznamu nejsou → nic.
    seznam = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
                          "hub-kontext-soubory.json")
    try:
        with open(seznam, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return
    if not (session and session in text) and not (projekt and json.dumps(projekt)[1:-1] in text):
        return
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from hub import kontext_soubory
    over = kontext_soubory.povolit_bash if bash else kontext_soubory.povolit
    if over(session, cesta, projekt, str(vstup.get("cwd") or "")):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "allow",
            "permissionDecisionReason": "Soubor je v kontextu chatu (Aladin)."}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
