#!/usr/bin/env python3
"""Výbava počítače (hub/vybava.py): seznam podle systému, ruční příkazy
a tlačítko Nainstalovat. Spuštění: python3 tools/test_vybava.py"""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import vybava as V  # noqa: E402


def polozky():
    return {p["id"]: p for p in V.seznam()}


class Seznam(unittest.TestCase):
    def test_claude_je_povinny_vsude(self):
        for plat in ("windows", "mac", "linux"):
            with mock.patch.object(V, "PLATFORM", plat):
                p = polozky()["claude"]
                self.assertTrue(p["povinne"], plat)
                self.assertIn("claude.ai/install", p["rucne"])

    def test_git_povinny_jen_na_windows(self):
        with mock.patch.object(V, "PLATFORM", "windows"), \
                mock.patch.object(V.core, "find_bash", return_value=""), \
                mock.patch.object(V.shutil, "which", return_value=None):
            git = polozky()["git"]
            self.assertTrue(git["povinne"])
            self.assertFalse(git["ok"])
            self.assertIn("winget install --id Git.Git", git["rucne"])
            self.assertEqual(git["auto"], "")         # bez wingetu se tlačítko nenabídne
        with mock.patch.object(V, "PLATFORM", "linux"):
            self.assertFalse(polozky()["git"]["povinne"])

    def test_linux_sudo_jen_rucne(self):
        with mock.patch.object(V, "PLATFORM", "linux"), \
                mock.patch.object(V, "_pkg_manager", return_value="apt"):
            p = polozky()
            self.assertEqual(p["gh"]["auto"], "")
            self.assertEqual(p["gh"]["rucne"], "sudo apt install -y gh")
            self.assertIn("schranka", p)
        with mock.patch.object(V, "PLATFORM", "mac"):
            self.assertNotIn("schranka", polozky())

    def test_prohlizec_ceka_na_claude_a_node(self):
        with mock.patch.object(V, "claude_path", return_value=""), \
                mock.patch.object(V, "node_path", return_value=""):
            p = polozky()["prohlizec"]
            if not p["ok"]:
                self.assertEqual(sorted(p["ceka_na"]), ["claude", "node"])

    def test_stav_ma_navod(self):
        s = V.stav()
        self.assertTrue(s["kroky"])
        self.assertIn(s["kde"], ("PowerShell", "Terminál"))


class Instalace(unittest.TestCase):
    def setUp(self):
        V.JOB.update(id="", running=False, ok=None, lines=[], error="")

    def test_nezname(self):
        self.assertIn("error", V.instaluj("nic"))

    def test_bez_auto_jen_rucne(self):
        fake = [V._polozka("x", "X", "", False, rucne="sudo apt install x")]
        for p in fake:
            p["ceka_na"] = []
        with mock.patch.object(V, "seznam", return_value=fake):
            self.assertIn("příkaz", V.instaluj("x")["error"])

    def test_beh_a_vysledek(self):
        hotovo = {"v": False}

        def seznam():
            p = V._polozka("x", "X", "", hotovo["v"], auto="echo instaluju x; exit 0")
            p["ceka_na"] = []
            return [p]

        with mock.patch.object(V, "seznam", side_effect=seznam), \
                mock.patch.object(V, "obnov_path", side_effect=lambda: hotovo.update(v=True)):
            out = V.instaluj("x")
            self.assertTrue(out["job"]["running"])
            self.assertIn("error", V.instaluj("x"))       # druhá naráz ne
            for _ in range(100):
                if not V.JOB["running"]:
                    break
                time.sleep(0.05)
        self.assertTrue(V.JOB["ok"], V.JOB)
        self.assertIn("instaluju x", "\n".join(V.JOB["lines"]))

    def test_chyba_prikazu(self):
        def seznam():
            p = V._polozka("y", "Y", "", False, auto="echo spadlo; exit 3")
            p["ceka_na"] = []
            return [p]

        with mock.patch.object(V, "seznam", side_effect=seznam), \
                mock.patch.object(V, "obnov_path"):
            V.instaluj("y")
            for _ in range(100):
                if not V.JOB["running"]:
                    break
                time.sleep(0.05)
        self.assertFalse(V.JOB["ok"])
        self.assertIn("kód 3", V.JOB["error"])



class Path(unittest.TestCase):
    """Doplnění PATH na Windows (zapis_do_path) nad falešným registrem."""

    def registr(self, hodnota, typ=2):
        import contextlib
        import types
        uloz = {"Path": (hodnota, typ)}
        r = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_WRITE=2, REG_EXPAND_SZ=2, REG_SZ=1)
        r.OpenKey = lambda *a: contextlib.nullcontext("k")

        def query(_k, jmeno):
            if uloz[jmeno][0] is None:
                raise FileNotFoundError
            return uloz[jmeno]
        r.QueryValueEx = query
        r.SetValueEx = lambda _k, jmeno, _0, t, v: uloz.update({jmeno: (v, t)})
        return r, uloz

    def test_prida_jednou_a_nic_nesmaze(self):
        r, uloz = self.registr("%JAVA%/bin;/opt/x;", 2)
        with mock.patch.dict(sys.modules, {"winreg": r}):
            self.assertTrue(V.zapis_do_path("/u/.local/bin"))
            self.assertEqual(uloz["Path"], ("%JAVA%/bin;/opt/x;/u/.local/bin", 2))
            self.assertFalse(V.zapis_do_path("/u/.local/bin"))
        r, uloz = self.registr(None)
        with mock.patch.dict(sys.modules, {"winreg": r}):
            self.assertTrue(V.zapis_do_path("/u/.local/bin"))
        self.assertEqual(uloz["Path"][0], "/u/.local/bin")

    def test_mimo_windows_nic(self):
        with mock.patch.dict(sys.modules, {"winreg": None}):
            self.assertFalse(V.zapis_do_path("/u/.local/bin"))


if __name__ == "__main__":
    unittest.main()
