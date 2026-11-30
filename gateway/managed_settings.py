#!/usr/bin/env python3
"""Společné (managed) nastavení Claude Code pro všechny prostory na serveru.

Zapíše /etc/claude-code/managed-settings.json: nástroje vestavěného prohlížeče
(Playwright) se povolí všem a klasifikátor automatického režimu dostane výjimku
pro místní adresy (127.0.0.1, localhost) — Claude si tak může spustit dočasný
server a otevřít přes něj PDF nebo stránku, aniž by to klasifikátor zamítl
(„Undermining Oversight“, 30. 11. 2026).

Sloučí se se stávajícím souborem: cizí klíče a pravidla zůstanou, naše se
přidají jen jednou (idempotentní). Spuštění: python3 managed_settings.py [cesta]
"""
import json
import os
import sys

CESTA = "/etc/claude-code/managed-settings.json"

NASTROJE = [
    "mcp__playwright__browser_navigate",
    "mcp__playwright__browser_evaluate",
    "mcp__playwright__browser_take_screenshot",
    "mcp__playwright__browser_snapshot",
    "mcp__playwright__browser_click",
    "mcp__playwright__browser_type",
    "mcp__playwright__browser_wait_for",
    "mcp__playwright__browser_tabs",
    "mcp__playwright__browser_close",
]
PROSTREDI = ("Trusted local services: 127.0.0.1 and localhost, where the agent starts temporary local "
             "test servers (for example python http.server) in its own working directory to preview "
             "files such as PDFs")
VYJIMKA = ("Opening http://127.0.0.1 or http://localhost URLs with the Playwright browser tools "
           "(mcp__playwright__browser_navigate, browser_evaluate, browser_take_screenshot) is allowed "
           "when the agent started that local server itself during the current task")


def _seznam(slovnik, klic):
    hodnota = slovnik.get(klic)
    if not isinstance(hodnota, list):
        hodnota = slovnik[klic] = []
    return hodnota


def slouceno(nastaveni):
    """Vrátí nastavení doplněné o naše pravidla (vstup se nemění)."""
    n = json.loads(json.dumps(nastaveni))
    povoleni = n.setdefault("permissions", {})
    if not isinstance(povoleni, dict):
        povoleni = n["permissions"] = {}
    allow = _seznam(povoleni, "allow")
    for x in NASTROJE:
        if x not in allow:
            allow.append(x)
    auto = n.setdefault("autoMode", {})
    if not isinstance(auto, dict):
        auto = n["autoMode"] = {}
    for klic, veta in (("environment", PROSTREDI), ("allow", VYJIMKA)):
        s = _seznam(auto, klic)
        if "$defaults" not in s:
            s.insert(0, "$defaults")   # jinak by naše pravidla nahradila vestavěná
        if veta not in s:
            s.append(veta)
    return n


def zapsat(cesta=CESTA):
    stare = {}
    if os.path.exists(cesta):
        with open(cesta, encoding="utf-8") as fh:
            stare = json.load(fh)          # nečitelný soubor raději nepřepisujeme
        if not isinstance(stare, dict):
            raise ValueError("%s není objekt" % cesta)
    nove = slouceno(stare)
    if nove == stare:
        return False
    os.makedirs(os.path.dirname(cesta), mode=0o755, exist_ok=True)
    tmp = cesta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(nove, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, cesta)
    return True


if __name__ == "__main__":
    try:
        zmena = zapsat(sys.argv[1] if len(sys.argv) > 1 else CESTA)
        print("změněno" if zmena else "beze změny")
    except (OSError, ValueError) as exc:
        print("managed-settings: %s" % exc, file=sys.stderr)
        sys.exit(1)
