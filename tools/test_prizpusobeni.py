#!/usr/bin/env python3
"""Přizpůsobení (hub/prizpusobeni.py): očištění vstupu, pokyn pro Clauda,
uložení do hub-config, export a import, a že pokyn dostane každý tab s Claudem
(core.cmd_agent).
Spuštění: python3 tools/test_prizpusobeni.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import core, prizpusobeni as P  # noqa: E402


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._stare = (core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh)
        core.CLAUDE_DIR = self.dir
        core.CONFIG_PATH = os.path.join(self.dir, "hub-config.json")
        core.CONFIG = dict(core.DEFAULTS)
        # refresh() by přepočítával celý hub; tady stačí znovu načíst konfig.
        core.refresh = lambda: core.CONFIG.update(core.load_config())

    def tearDown(self):
        core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh = self._stare
        shutil.rmtree(self.dir, ignore_errors=True)


class Normalizace(Zaklad):
    def test_vychozi(self):
        n = P.nacti()
        self.assertEqual(n, P.VYCHOZI)
        self.assertEqual(P.pokyn(n), "")

    def test_texty_se_oriznou_a_vycisti(self):
        n = P.normalizuj({"o_mne": "  Ahoj\x00\r\n\n\n\nsvěte  " + "x" * 5000,
                          "veta": "  Co\n dnes   postavíme?  ", "neznamy": 1})
        self.assertTrue(n["o_mne"].startswith("Ahoj\n\nsvěte"))
        self.assertLessEqual(len(n["o_mne"]), P.MAX_TEXT)
        self.assertNotIn("\x00", n["o_mne"])
        self.assertEqual(n["veta"], "Co dnes postavíme?")
        self.assertNotIn("neznamy", n)

    def test_spatne_volby(self):
        for zmena in ({"osloveni": "onikat"}, {"delka": "x"}, {"jazyk": "fr"},
                      {"akcent": "red"}, {"akcent": "#12345"}, {"rychle": "ahoj"}):
            with self.assertRaises(ValueError, msg=zmena):
                P.normalizuj(zmena)
        with self.assertRaises(ValueError):
            P.normalizuj("nic")

    def test_akcent(self):
        self.assertEqual(P.normalizuj({"akcent": "#E0356B"})["akcent"], "#e0356b")
        self.assertEqual(P.normalizuj({"akcent": ""})["akcent"], "")

    def test_rychle_zpravy(self):
        n = P.normalizuj({"rychle": [{"nazev": "", "text": "Shrň e-maily"}, {"text": "  "},
                                     "Přelož:", 5] + [{"text": f"z{i}"} for i in range(20)]})
        self.assertEqual(n["rychle"][0], {"nazev": "Shrň e-maily", "text": "Shrň e-maily"})
        self.assertEqual(n["rychle"][1], {"nazev": "Přelož:", "text": "Přelož:"})
        self.assertEqual(len(n["rychle"]), P.MAX_RYCHLE)

    def test_rozbity_config_nespadne(self):
        core.CONFIG["prizpusobeni"] = {"o_mne": "Jsem Jura", "osloveni": "onikat", "akcent": "zelená"}
        n = P.nacti()
        self.assertEqual(n["o_mne"], "Jsem Jura")
        self.assertEqual(n["osloveni"], "")
        self.assertEqual(n["akcent"], "")
        core.CONFIG["prizpusobeni"] = "nesmysl"
        self.assertEqual(P.nacti(), P.VYCHOZI)


class Pokyn(Zaklad):
    def test_pokyn_ze_vsech_casti(self):
        t = P.pokyn({"o_mne": "Dělám e-shopy.", "osloveni": "ty", "delka": "strucne",
                     "jazyk": "cs", "jak_odpovidat": "Kód komentuj anglicky."})
        self.assertIn("## Osobní nastavení uživatele", t)
        self.assertIn("O mně:\nDělám e-shopy.", t)
        for kus in ("Tykej mi.", "Odpovídej stručně", "Odpovídej česky", "Kód komentuj anglicky."):
            self.assertIn(kus, t)

    def test_vypnuto_nic(self):
        self.assertEqual(P.pokyn({"o_mne": "Dělám e-shopy.", "pokyny_zapnute": False}), "")

    def test_jen_uvod_bez_pokynu(self):
        # Věta, rychlé zprávy a barva se Claudovi neposílají.
        self.assertEqual(P.pokyn({"veta": "Ahoj", "rychle": ["x"], "akcent": "#ffffff"}), "")


class Ulozeni(Zaklad):
    def test_uloz_zmeni_jen_predane(self):
        P.uloz({"o_mne": "Jsem Jura", "osloveni": "ty"})
        P.uloz({"delka": "podrobne"})
        with open(core.CONFIG_PATH, encoding="utf-8") as fh:
            ulozeno = json.load(fh)["prizpusobeni"]
        self.assertEqual((ulozeno["o_mne"], ulozeno["osloveni"], ulozeno["delka"]),
                         ("Jsem Jura", "ty", "podrobne"))
        self.assertEqual(P.nacti()["delka"], "podrobne")

    def test_nahradit_vrati_vychozi(self):
        P.uloz({"o_mne": "Jsem Jura", "akcent": "#3fb950"})
        self.assertEqual(P.uloz({}, nahradit=True), P.VYCHOZI)

    def test_ostatni_klice_zustanou(self):
        with open(core.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"muj_jmeno": "Jura", "theme": "dark"}, fh)
        P.uloz({"veta": "Jdeme na to"})
        with open(core.CONFIG_PATH, encoding="utf-8") as fh:
            cfg = json.load(fh)
        self.assertEqual((cfg["muj_jmeno"], cfg["theme"]), ("Jura", "dark"))

    def test_export_import(self):
        P.uloz({"o_mne": "Jsem Jura", "rychle": [{"text": "Shrň e-maily"}], "akcent": "#4c97f0"})
        soubor = json.loads(json.dumps(P.export()))
        P.uloz({}, nahradit=True)
        P.importuj(soubor)
        n = P.nacti()
        self.assertEqual((n["o_mne"], n["akcent"], n["rychle"][0]["text"]),
                         ("Jsem Jura", "#4c97f0", "Shrň e-maily"))
        with self.assertRaises(ValueError):
            P.importuj({"o_mne": "bez značky"})

    def test_stav(self):
        P.uloz({"o_mne": "Jsem Jura"})
        s = P.stav()
        self.assertTrue(s["ok"])
        self.assertIn("Jsem Jura", s["pokyn"])
        self.assertEqual(s["limity"]["rychle"], P.MAX_RYCHLE)


class Tab(Zaklad):
    def test_cmd_agent_dostane_pokyn(self):
        P.uloz({"o_mne": "Jsem testovací Jura 7f3a.", "osloveni": "vy"})
        script, _env = core.cmd_agent(self.dir, "claude")
        self.assertIn("Jsem testovací Jura 7f3a.", script)
        self.assertIn("Vykej mi.", script)
        # I pokračování konverzace (pokyn se předává při každém spuštění).
        script, _env = core.cmd_agent(self.dir, "claude", resume=str(uuid.uuid4()))
        self.assertIn("Jsem testovací Jura 7f3a.", script)
        P.uloz({"pokyny_zapnute": False})
        script, _env = core.cmd_agent(self.dir, "claude")
        self.assertNotIn("Jsem testovací Jura 7f3a.", script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
