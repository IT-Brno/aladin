#!/usr/bin/env python3
"""Zpráva z chatu má odejít, jakmile Claude Code ukázal pole pro zprávu — ne
až po pevných 10 s od startu. Spuštění: python3 tools/test_rychlost.py"""
import os
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import fronta, server  # noqa: E402


def tab(started, pripraven_at=0.0):
    return types.SimpleNamespace(started=started, _pripraven_at=pripraven_at)


class Rozjezd(unittest.TestCase):
    def test_pole_videt_staci_chvilka(self):
        ted = time.time()
        self.assertTrue(fronta._rozjeto(tab(ted - 2, ted - 1)))

    def test_pole_prave_naskocilo(self):
        ted = time.time()
        self.assertFalse(fronta._rozjeto(tab(ted - 2, ted - 0.1)))

    def test_bez_pole_strop(self):
        ted = time.time()
        self.assertFalse(fronta._rozjeto(tab(ted - 3)))
        self.assertTrue(fronta._rozjeto(tab(ted - fronta.ROZJEZD_S - 1)))


class Pripravenost(unittest.TestCase):
    def novy(self, kind="project"):
        s = server.Session.__new__(server.Session)
        s.kind = kind
        s._pripraven_at = 0.0
        s._pripraven_okno = ""
        return s

    def test_pole_s_patickou(self):
        s = self.novy()
        s._hlidej_pripravenost("\x1b[1m❯\x1b[0m Try \"write a test\"\r\n")
        self.assertFalse(s._pripraven_at)
        s._hlidej_pripravenost("\x1b[2m⏵⏵ bypass permissions on (shift+tab to cycle)\x1b[0m")
        self.assertTrue(s._pripraven_at)

    def test_dialog_duvery_neni_pole(self):
        s = self.novy()
        s._hlidej_pripravenost("Do you trust the files in this folder?\r\n❯ 1. Yes, I trust this folder\r\n"
                               "Enter to confirm · Esc to cancel")
        self.assertFalse(s._pripraven_at)

    def test_terminal_se_nehlida(self):
        s = self.novy("terminal")
        s._hlidej_pripravenost("❯ ? for shortcuts")
        self.assertFalse(s._pripraven_at)


if __name__ == "__main__":
    unittest.main()
