#!/usr/bin/env python3
"""Nastavení (hub/static/settings.js): každá věc jednou, odkazy a hledání míří na existující místa.

    python3 tools/test_nastaveni.py
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cti(*cesta):
    with open(os.path.join(ROOT, *cesta), encoding="utf-8") as f:
        return f.read()


JS = cti("hub", "static", "settings.js")


def usek(od, do):
    i = JS.index(od)
    return JS[i:JS.index(do, i)]


STRANKY = re.findall(r"^    \['(\w+)',\s+'([^']+)',", usek("const SECTIONS = [", "\n  ];"), re.M)
POD = re.findall(r"^    '(\w+/\w+)':", usek("const PODSTRANKY = {", "\n  };"), re.M)
STARE = dict(re.findall(r"(\w+): '([\w/]+)'", usek("const STARE = {", "};")))
VOLBY = re.findall(r"^    \['([^']+)', '([\w/]+)', '([^']*)'(?:, '(\w+)')?\]", usek("const VOLBY = [", "\n  ];"), re.M)
CESTY = {i for i, _ in STRANKY} | set(POD)


class Nastaveni(unittest.TestCase):
    def test_stranky_jsou_jednou(self):
        self.assertGreater(len(STRANKY), 10)
        for sloupec in (0, 1):
            hodnoty = [s[sloupec] for s in STRANKY]
            self.assertEqual(len(hodnoty), len(set(hodnoty)))

    def test_stare_odkazy_nekam_vedou(self):
        self.assertTrue(set(STARE.values()) <= CESTY, set(STARE.values()) - CESTY)
        # Staré jméno nesmí přebít stránku, která existuje.
        self.assertFalse(set(STARE) & {i for i, _ in STRANKY} - {"uloziste"})

    def test_hledani_miri_na_skutecne_volby(self):
        self.assertGreater(len(VOLBY), 40)
        zdroje = JS.replace(usek("const VOLBY = [", "\n  ];"), "") + "".join(
            cti("hub", "static", f) for f in ("prizpusobit.js", "synchronizace.js", "profilovka.js", "pocitac.js",
                                              "predplatne.js"))
        for nazev, cesta, _, komu in VOLBY:
            self.assertIn(cesta, CESTY, nazev)
            self.assertIn(komu, ("", "pc", "server", "dev"), nazev)
            if nazev in ("Projekty v panelu vlevo", "Google, GitHub a další služby", "Nové chaty"):
                continue                      # skládané jméno / celá stránka
            self.assertIn(nazev, zdroje, "volba z hledání na stránce není: " + nazev)

    def test_odkazy_z_kodu(self):
        """`tab: '…'` v ostatních skriptech a „sekce“ v tipech musí Nastavení znát."""
        zname = {i for i, _ in STRANKY} | set(STARE)
        for f in ("hub.js", "predplatne.js", "synchronizace.js", "tabule.js"):
            for t in re.findall(r"HubSettings\.open\([^;]*?tab: '(\w+)'", cti("hub", "static", f)):
                self.assertIn(t, zname, f)
        for t in re.findall(r'"typ": "nastaveni", "sekce": "(\w+)"', cti("hub", "tipy.py")):
            self.assertIn(t, zname)

    def test_ucet_po_castech(self):
        """`ucet(cast)` vrací blok dřív, než proběhne zbytek funkce — konstanta pod ním by spadla."""
        telo = usek("  function ucet(cast) {", "\n  }\n")
        self.assertEqual(re.findall(r"^    (?:const|let) ([A-Z_]{3,})", telo, re.M), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
