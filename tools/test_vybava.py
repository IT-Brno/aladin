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


if __name__ == "__main__":
    unittest.main()
