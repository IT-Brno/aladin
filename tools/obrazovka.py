#!/usr/bin/env python3
"""Vlastní obrazovka pro Aladina z příkazové řádky (hub/obrazovka.py) — jede i při
zamčeném počítači.

  obrazovka.py otevrit <adresa|soubor|složka>     otevře v prohlížeči / výchozím programu
  obrazovka.py program <příkaz> [argumenty…]      pustí libovolný program
  obrazovka.py snimek [cesta.png]                 vyfotí obrazovku a vypíše cestu
  obrazovka.py prvky [aplikace]                   tlačítka a pole podle názvů
  obrazovka.py klik <název>  |  klik <x> <y> [levy|pravy|dvakrat]
  obrazovka.py psat <text>                        píše tam, kde je kurzor
  obrazovka.py klavesa <Return|ctrl+s|…>
  obrazovka.py rolovat <kolik> [x y]              záporné = nahoru
  obrazovka.py okna | stav | zavrit

Okna na ploše člověka, čitelná i pod zámkem:
  obrazovka.py plocha                             seznam jeho oken
  obrazovka.py plocha <název> [cesta.png]         vyfotí jedno z nich
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import obrazovka as O  # noqa: E402


def _ui(fn):
    from hub import atspi, kurzor
    kurzor.ukaz = lambda *a, **k: None            # kurzor Aladina patří na displej člověka
    try:
        out = getattr(atspi, fn)(json.load(sys.stdin))
    except atspi.UiError as exc:
        out = {"chyba": str(exc)}
    print(json.dumps(out, ensure_ascii=False))


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    co, zb = argv[0], argv[1:]
    if co == "_hlidac":
        O.hlidac(int(zb[0]), int(zb[1]))
    elif co == "_ui" and zb and zb[0] in ("op_list", "op_click", "op_type"):
        _ui(zb[0])
    elif co == "_okna":
        print(json.dumps(O.okna_gtk(zb[0], json.load(sys.stdin)), ensure_ascii=False))
    elif co == "plocha":
        if zb:
            print(O.snimek_okna(zb[0], zb[1] if len(zb) > 1 else "")["snimek"])
        else:
            for o in O.okna_uzivatele():
                print(f"{o['program']}: {o['nazev']}")
    elif co == "otevrit":
        for o in O.otevri(" ".join(zb))["okna"]:
            print(f"okno: {o['nazev']}")
    elif co == "program":
        print("běží, pid", O.pust_program(zb))
    elif co == "snimek":
        print(O.snimek(zb[0] if zb else ""))
    elif co == "prvky":
        print(O.ui("op_list", {"app": " ".join(zb), "limit": 150})["text"])
    elif co == "klik":
        if len(zb) >= 2 and zb[0].isdigit() and zb[1].isdigit():
            jak = zb[2] if len(zb) > 2 else "levy"
            print(O.klik(zb[0], zb[1], 3 if jak == "pravy" else 1, 2 if jak == "dvakrat" else 1)["clicked"])
        else:
            print(O.ui("op_click", {"name": " ".join(zb)})["clicked"])
    elif co == "psat":
        print(O.psat(" ".join(zb))["typed"], "znaků")
    elif co == "klavesa":
        print(O.klavesa(zb[0] if zb else "")["key"])
    elif co == "rolovat":
        print(O.rolovat(*(zb or ["5"]))["scrolled"])
    elif co == "okna":
        for o in O.okna():
            print(o["id"], o["nazev"], *o["box"])
    elif co == "stav":
        st = O.stav()
        print(f"běží na {st['displej']}, {st['rozmer'][0]}×{st['rozmer'][1]}" if st else "neběží")
        print("počítač je zamčený:", {True: "ano", False: "ne", None: "nevím"}[O.zamceno()])
    elif co == "zavrit":
        print("zavřeno" if O.zavri() else "neběžela")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except O.ObrazovkaError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
