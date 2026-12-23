#!/usr/bin/env python3
"""Vlastní obrazovka Aladina (hub/obrazovka.py). Živá část potřebuje Linux s xvfb,
xdotool a mousepad, jinak se přeskočí. Spuštění: python3 tools/test_obrazovka.py"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_DOMOV = tempfile.mkdtemp()
os.environ["CLAUDE_CONFIG_DIR"] = _DOMOV
from hub import atspi, obrazovka as O, pocitac  # noqa: E402
from gateway import pocitac as G  # noqa: E402


class Pravidla(unittest.TestCase):
    def test_jen_se_souhlasem(self):
        self.assertIn("obrazovka", pocitac.ASK_OPS)
        self.assertEqual(pocitac.ASK_OPS, G.ASK_OPS)
        self.assertIn("obrazovka", pocitac.OPS)
        self.assertNotIn("obrazovka", pocitac.ALLOWED["cteni"])
        self.assertEqual(pocitac._preview("obrazovka", {"akce": "otevrit", "co": "https://a.cz"}), "otevřít https://a.cz")
        self.assertIn("https://a.cz", G.summary("obrazovka", {"akce": "otevrit", "co": "https://a.cz"}))

    def test_vstupy(self):
        for spatne in ("", "ctrl+", "a b", "$(id)", "Return; rm"):
            with self.assertRaises(O.ObrazovkaError):
                O.klavesa(spatne)
        with self.assertRaises(O.ObrazovkaError):
            O._bod({"rozmer": [100, 100]}, 100, 5)

    def test_cizi_proces_neni_hlidac(self):
        self.assertFalse(O._je_hlidac(os.getpid()))
        self.assertFalse(O._je_hlidac(None))

    def test_jinde_nez_linux(self):
        with mock.patch.object(O.sys, "platform", "win32"):
            self.assertRaises(O.ObrazovkaError, O._over)

    def test_zamceny_snimek_poradi(self):
        with mock.patch.object(O, "zamceno", return_value=True):
            with self.assertRaisesRegex(pocitac.TaskError, "zamčený"):
                pocitac.op_screenshot({})

    def test_odkaz_a_jeho_text(self):
        radky = [{"app": "c", "role": "link", "name": "Více"}, {"app": "c", "role": "static", "name": "Více"}]
        self.assertEqual(atspi.pick(radky, "více")["role"], "link")


@unittest.skipIf(O.chybi() or not shutil.which("mousepad"), "chybí xvfb, xdotool nebo mousepad")
class Nazivo(unittest.TestCase):
    def test_napise_a_ulozi(self):
        self.addCleanup(O.zavri)
        cil = os.path.join(_DOMOV, "pokus.txt")
        O.pust_program(["mousepad", cil])
        for _ in range(50):
            if O.okna():
                break
            time.sleep(0.2)
        text = ("Příliš žluťoučký kůň úpěl ďábelské ódy @ {1} 50 % „ŤČŘ“ – €. Źdźbło…" * 6).strip()
        O.psat(text)
        O.klavesa("ctrl+s")
        for _ in range(40):
            if os.path.exists(cil) and os.path.getsize(cil):
                break
            time.sleep(0.2)
        with open(cil, encoding="utf-8") as fh:
            self.assertEqual(fh.read().strip(), text)
        self.assertGreater(os.path.getsize(O.snimek()), 2000)
        st = O.stav()
        self.assertTrue(O.zavri())
        self.assertIsNone(O.stav())
        time.sleep(1)
        self.assertFalse(os.path.exists(st["runtime"]))
        self.assertFalse(os.path.exists("/tmp/.X11-unix/X" + st["displej"][1:]))


if __name__ == "__main__":
    unittest.main()
