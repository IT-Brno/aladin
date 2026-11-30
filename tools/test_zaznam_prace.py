#!/usr/bin/env python3
"""Nahrávání práce: hub/rozsireni.zaznam zapisuje po dnech, pocitac_mcp.prohlizec_zaznam čte."""
import importlib
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))


class Zaznam(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["CLAUDE_CONFIG_DIR"] = self.tmp
        from hub import core, rozsireni
        core.CLAUDE_DIR = self.tmp
        self.roz = rozsireni
        import pocitac_mcp
        self.mcp = importlib.reload(pocitac_mcp)

    def test_zapis_a_cteni(self):
        now = time.time() * 1000
        r = self.roz.zaznam({"udalosti": [
            {"t": now - 3000, "typ": "start", "co": "začal nahrávat práci"},
            {"t": now - 2000, "typ": "klik", "co": "klik na tlačítko „Uložit“", "url": "https://a.cz/x", "title": "A"},
            {"t": now - 1500, "typ": "posun", "co": "posunul stránku na 50 %", "title": "A"},
            {"t": now - 1400, "typ": "posun", "co": "posunul stránku na 50 %", "title": "A"},
            {"t": now - 1000, "typ": "zlo", "co": "x"},
            "nesmysl",
        ]})
        self.assertEqual(r["ulozeno"], 4)
        den = time.strftime("%Y-%m-%d")
        soubor = os.path.join(self.tmp, "hub-zaznam-prace", den + ".jsonl")
        self.assertEqual(len(open(soubor).read().splitlines()), 4)
        out = self.mcp.t_prohlizec_zaznam({})
        self.assertIn("Uložit", out)
        self.assertIn("(×2)", out)
        self.assertNotIn("zlo", out)

    def test_bez_zaznamu(self):
        out = self.mcp.t_prohlizec_zaznam({"den": "2020-01-01"})
        self.assertIn("záznam práce není", out)

    def test_spatny_den(self):
        with self.assertRaises(ValueError):
            self.mcp.t_prohlizec_zaznam({"den": "../x"})

    def test_casove_okno(self):
        t = time.mktime(time.strptime(time.strftime("%Y-%m-%d") + " 00:00", "%Y-%m-%d %H:%M")) * 1000
        if time.time() * 1000 - t < 3 * 3600 * 1000:
            self.skipTest("těsně po půlnoci")
        self.roz.zaznam({"udalosti": [{"t": t + 3600_000, "typ": "klik", "co": "ranni"},
                                      {"t": t + 2 * 3600_000, "typ": "klik", "co": "pozdejsi"}]})
        out = self.mcp.t_prohlizec_zaznam({"od": "01:30"})
        self.assertIn("pozdejsi", out)
        self.assertNotIn("ranni", out)

    def test_chybi_udalosti(self):
        with self.assertRaises(self.roz.ChybaRozsireni):
            self.roz.zaznam({})


if __name__ == "__main__":
    unittest.main()
