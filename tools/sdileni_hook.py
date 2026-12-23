#!/usr/bin/env python3
"""Hook sdíleného chatu: co smí Claude, když píše někdo jiný než majitel (hub/sdileni.py).

* PreToolUse — běží před každým nástrojem. Tah od ostatních smí jen to, co majitel
  povolil; zbytek se odmítne („deny“ platí i v režimu bez ptaní).
* UserPromptSubmit (`--zprava`) — k omezené zprávě přidá Claudovi, co smí, a k další
  zprávě majitele, že pro ni omezení neplatí.

Zapojuje ho hub při spuštění tabu (hub/kontext_soubory.s_hookem). Chat bez omezení
pozná podle toho, že k němu není soubor, a hned končí. Když se u omezeného chatu
něco pokazí, nástroj se odmítne — chyba nesmí nic odemknout.
"""
import json
import os
import re
import sys


def _odmitni(duvod):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": duvod}}))


def main():
    vstup = json.loads(sys.stdin.read() or "{}")
    chat = str(vstup.get("session_id") or "")
    tag = os.environ.get("HUB_TAB") or ""
    slozka = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
                          "hub-sdileni")
    if not any(os.path.exists(os.path.join(slozka, j + ".json"))
               for j in (chat, "tab-" + re.sub(r"[^A-Za-z0-9-]", "_", tag)) if j):
        return
    zprava = "--zprava" in sys.argv
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        from hub import sdileni
        stav = sdileni.nacti(chat, tag)
        if not stav:
            return
        o, jmena = stav["omezeni"], stav.get("kdo") or []
        if zprava:
            if jmena:
                print(json.dumps({"hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit", "additionalContext":
                        sdileni.pokyn(o) if sdileni.od_ciziho(vstup.get("prompt"), jmena) else sdileni.POKYN_MAJITEL}}))
            return
        if not stav.get("vadny"):
            prepis = sdileni.hlavni_prepis(vstup.get("transcript_path"))
            agent = vstup.get("agent_id")
            if not jmena or not (sdileni.cizi_agent(chat, agent, prepis, jmena) if agent
                                 else sdileni.cizi_tah(prepis, jmena)):
                return
        ne = sdileni.proc_ne(o, vstup.get("tool_name"), vstup.get("tool_input"), str(vstup.get("cwd") or ""),
                             [t["cesta"] for t in sdileni.trezory()], stav.get("prilohy") or [])
        if ne:
            _odmitni("Zamčeno majitelem chatu: " + ne + ". Zprávu napsal někdo, s kým chat sdílí, a tohle mu majitel "
                     "nepovolil. Neobcházej to; řekni, co by bylo potřeba povolit.")
    except Exception as exc:                 # radši nic nepustit než pustit všechno
        if not zprava:
            _odmitni("Zamčeno: omezení sdíleného chatu nejde ověřit (%s)." % type(exc).__name__)


if __name__ == "__main__":
    try:
        main()
    except ValueError:
        pass
