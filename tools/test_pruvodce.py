#!/usr/bin/env python3
"""Ukázky v průvodci a prohlídce: ke každému kroku existuje obrázek (a video) pro oba vzhledy."""
import os
import re

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub", "static")


def cti(jmeno):
    with open(os.path.join(STATIC, jmeno), encoding="utf-8") as fh:
        return fh.read()


def main():
    ukazky = dict(re.findall(r"^    '((?:on|to)-\d\d)': \{(.*)\},$", cti("pruvodce.js"), re.M))
    assert len(ukazky) == 18, sorted(ukazky)
    cekane = set()
    for uid, popis in ukazky.items():
        assert "alt: '" in popis, uid
        for vzhled in ([""] if "jeden: true" in popis else ["-dark", "-light"]):
            cekane.add(f"ala-{uid}{vzhled}.webp")
            if "video: true" in popis:
                cekane.add(f"ala-{uid}{vzhled}.mp4")
    slozka = os.path.join(STATIC, "pruvodce")
    mame = set(os.listdir(slozka))
    assert mame == cekane, ("chybí", sorted(cekane - mame), "navíc", sorted(mame - cekane))
    for jmeno in mame:
        velikost = os.path.getsize(os.path.join(slozka, jmeno))
        assert 1000 < velikost < 1_500_000, (jmeno, velikost)

    onboarding = cti("onboarding.js")
    blok = onboarding[onboarding.index("const UKAZKY = {"):]
    pouzite = set(re.findall(r"'((?:on|to)-\d\d)'", blok[:blok.index("};")]))
    pouzite |= set(re.findall(r"\bm: '((?:on|to)-\d\d)'", cti("prohlidka.js")))
    pouzite |= set(re.findall(r"ukazka\('((?:on|to)-\d\d)'\)", cti("setup.js")))
    assert pouzite == set(ukazky), ("nepoužité nebo neznámé", sorted(pouzite ^ set(ukazky)))
    assert cti("index.html").index("/pruvodce.js") < cti("index.html").index("/onboarding.js")
    print("OK — ukázky v průvodci")


if __name__ == "__main__":
    main()
