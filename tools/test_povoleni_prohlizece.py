#!/usr/bin/env python3
"""Jednorázové povolení nástrojů vestavěného prohlížeče v settings.json
(prohlizec.povol_nastroje). Spuštění: python3 tools/test_povoleni_prohlizece.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import prohlizec as P  # noqa: E402


class Povoleni(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.dir
        self.cesta = os.path.join(self.dir, "settings.json")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def cti(self):
        with open(self.cesta, encoding="utf-8") as fh:
            return json.load(fh)

    def test_bez_souboru_ho_zalozi(self):
        self.assertTrue(P.povol_nastroje())
        self.assertEqual(self.cti(), {"permissions": {"allow": ["mcp__playwright"]}})

    def test_ostatni_nastaveni_zustane(self):
        with open(self.cesta, "w", encoding="utf-8") as fh:
            json.dump({"model": "opus", "hooks": {"Stop": []},
                       "permissions": {"allow": ["Bash(git status)"], "deny": ["Read(.env)"]}}, fh)
        P.povol_nastroje()
        d = self.cti()
        self.assertEqual(d["permissions"]["allow"], ["Bash(git status)", "mcp__playwright"])
        self.assertEqual(d["permissions"]["deny"], ["Read(.env)"])
        self.assertEqual((d["model"], d["hooks"]), ("opus", {"Stop": []}))

    def test_jednou_a_odebrani_se_nevraci(self):
        self.assertTrue(P.povol_nastroje())
        d = self.cti()
        d["permissions"]["allow"] = []
        with open(self.cesta, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        self.assertFalse(P.povol_nastroje())
        self.assertEqual(self.cti()["permissions"]["allow"], [])

    def test_uz_povoleno_se_nezdvoji(self):
        with open(self.cesta, "w", encoding="utf-8") as fh:
            json.dump({"permissions": {"allow": ["mcp__playwright__browser_navigate"]}}, fh)
        P.povol_nastroje()
        self.assertEqual(self.cti()["permissions"]["allow"], ["mcp__playwright__browser_navigate"])

    def test_nečitelný_soubor_se_nenici(self):
        with open(self.cesta, "w", encoding="utf-8") as fh:
            fh.write('{ "a": 1, // komentář\n}')
        self.assertFalse(P.povol_nastroje())
        with open(self.cesta, encoding="utf-8") as fh:
            self.assertIn("komentář", fh.read())


class Automode(Povoleni):
    def test_vyjimka_se_zapise_jednou_a_zachova_cizi(self):
        with open(self.cesta, "w", encoding="utf-8") as fh:
            json.dump({"foo": 1, "autoMode": {"allow": ["moje pravidlo"]}}, fh)
        self.assertTrue(P.povol_automode())
        d = json.load(open(self.cesta, encoding="utf-8"))
        self.assertEqual(d["foo"], 1)
        self.assertEqual(d["autoMode"]["allow"][:2], ["$defaults", "moje pravidlo"])
        self.assertIn(P.AUTOMODE_VYJIMKA, d["autoMode"]["allow"])
        self.assertIn(P.AUTOMODE_PROSTREDI, d["autoMode"]["environment"])
        self.assertFalse(P.povol_automode())

    def test_nectitelny_soubor_zustane(self):
        with open(self.cesta, "w", encoding="utf-8") as fh:
            fh.write("{rozbité")
        self.assertFalse(P.povol_automode())
        self.assertEqual(open(self.cesta, encoding="utf-8").read(), "{rozbité")


if __name__ == "__main__":
    unittest.main()
