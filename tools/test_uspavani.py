#!/usr/bin/env python3
"""Uspávání nečinných tabů (hub/uspavani.py): výchozí doby a procesy tabu
i bez /proc (Mac, Windows). Spuštění: python3 tools/test_uspavani.py"""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import uspavani as U  # noqa: E402


class Vychozi(unittest.TestCase):
    def test_pocitac_15_minut(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {}), \
                mock.patch.object(U.core, "on_gateway", return_value=False):
            self.assertEqual(U.limit(), 15 * 60)

    def test_server_5_minut(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {}), \
                mock.patch.object(U.core, "on_gateway", return_value=True):
            self.assertEqual(U.limit(), 5 * 60)

    def test_nastaveni_vypnuto(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {"uspat_taby_min": 0}):
            self.assertEqual(U.limit(), 0)


class Procesy(unittest.TestCase):
    TABULKA = {
        100: (1, "bash.exe", 5000),
        101: (100, "claude.exe", 400000),
        102: (101, "node.exe", 110000),
        103: (102, "node.exe", 90000),
        200: (1, "explorer.exe", 80000),
    }

    def test_jmeno(self):
        self.assertEqual(U._jmeno("claude.exe"), "claude")
        self.assertEqual(U._jmeno("/Users/x/.local/bin/claude"), "claude")
        self.assertEqual(U._jmeno("CLAUDE.EXE"), "claude")

    def test_strom_bez_proc(self):
        with mock.patch.object(U, "_PROC", False), \
                mock.patch.object(U, "_tabulka", return_value=self.TABULKA):
            procesy = U._procesy_relace(100)
        self.assertEqual(sorted(p for p, _, _ in procesy), [100, 101, 102, 103])
        self.assertIn("claude", [c for _, c, _ in procesy])

    def test_tabulka_se_drzi(self):
        U._TABULKA.update(t=time.time(), data={1: (0, "x", 1)})
        self.assertEqual(U._tabulka(), {1: (0, "x", 1)})

    def test_zije_pywinpty(self):
        class Win:
            def isalive(self):
                return True
        self.assertTrue(U._zije(Win()))
        self.assertFalse(U._zije(None))


if __name__ == "__main__":
    unittest.main()
