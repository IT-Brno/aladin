#!/usr/bin/env python3
"""Widget na ploše (hub/widget.py, hub/static/widget.*, chat-radek.js).

    python3 tools/test_widget.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="hub-widget-")
sys.path.insert(0, ROOT)
from hub import appka, core, widget                                # noqa: E402


class Spojeni:
    def __init__(self, je_widget):
        self.widget = je_widget


class Hub:
    def __init__(self, *conns):
        self.conns, self.zpravy = set(conns), []

    def broadcast(self, zprava):
        self.zpravy.append(zprava)


class Widget(unittest.TestCase):
    def setUp(self):
        self.domov = tempfile.mkdtemp(prefix="hub-widget-home-")
        self.addCleanup(shutil.rmtree, self.domov, True)
        self.spusteno = []
        for p in (mock.patch.object(appka, "spust", lambda *a: self.spusteno.append(a)),
                  mock.patch.object(appka, "spustitelny", lambda: "/appka"),
                  mock.patch.object(appka, "verze", lambda: "1.3.0"),
                  mock.patch.object(core, "HOME", self.domov),
                  mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": os.path.join(self.domov, ".config")}),
                  mock.patch.dict(widget._url, {"url": "http://127.0.0.1:1/?t=x"})):
            p.start()
            self.addCleanup(p.stop)

    def test_zapnuti_otevre_okno_a_vypnuti_ho_zavre(self):
        hub = Hub()
        with mock.patch.object(widget, "po_prihlaseni") as po:
            self.assertEqual(widget.nastav(True, hub), "")
            self.assertEqual(self.spusteno, [("http://127.0.0.1:1/?t=x", "--widget")])
            self.assertEqual(widget.nastav(False, hub), "")
        self.assertEqual(hub.zpravy, [{"t": "widget-zavri"}])
        self.assertEqual([c.args for c in po.call_args_list], [(True,), (False,)])

    def test_stara_appka_se_nepusti(self):
        # Verze před 1.3.0 přepínač nezná a otevřela by druhé hlavní okno.
        with mock.patch.object(appka, "verze", lambda: "1.2.5"):
            self.assertIn("novější", widget.nastav(True, Hub()))
        self.assertEqual(self.spusteno, [])

    def test_klik_jde_do_hlavniho_okna(self):
        hub = Hub(Spojeni(True), Spojeni(False))
        self.assertTrue(widget.ukaz(hub, "abc"))
        self.assertEqual(hub.zpravy, [{"t": "widget-ukaz", "chat": "abc"}])
        sam = Hub(Spojeni(True))                       # jen widget: otevře se nové okno
        self.assertTrue(widget.ukaz(sam, "abc"))
        self.assertEqual((sam.zpravy, self.spusteno), ([], [("http://127.0.0.1:1/?t=x&chat=abc",)]))

    @unittest.skipIf(core.IS_WINDOWS, "na Windows registr")
    def test_po_prihlaseni(self):
        with mock.patch.object(core, "TEST_MODE", False):
            widget.po_prihlaseni(True)
            soubory = [os.path.join(d, f) for d, _, fs in os.walk(self.domov) for f in fs]
            self.assertEqual(len(soubory), 1)
            with open(soubory[0], encoding="utf-8") as fh:
                self.assertIn("--widget", fh.read())
            widget.po_prihlaseni(False)
            widget.po_prihlaseni(False)                 # podruhé nic nerozbije
            self.assertFalse(os.path.exists(soubory[0]))

    @unittest.skipUnless(shutil.which("node"), "bez node")
    def test_druhy_chatu(self):
        """Barva řádku: telefon a prohlížeč ze serveru se nesmí tvářit jako chat z počítače."""
        js = """
const fs = require('fs');
var ZRCADLO = {pripojeno: true, server: [], chaty: [
  {id: 'web', updated: 9, title: 'w', prohlizec: true}, {id: 'tel', updated: 8, title: 't', volani: 'x'},
  {id: 'mob', updated: 7, title: 'm'}, {id: 'fir', updated: 6, title: 'f', firma: 'bb'}, {id: 'sdi', updated: 5, title: 's', sdileny: true},
  {id: 'jiny', updated: 4, title: 'j', drzi: 'pc'}]}, RELACE = {moje: [{chat: 'moje'}]};
const onServer = () => false, prostorCesty = () => '';
eval(fs.readFileSync(process.argv[1], 'utf8').replace("'use strict';", '') +
  ";console.log(JSON.stringify(Object.fromEntries(slucZrcadlo([{id: 'pc', updated: 3}, {id: 'moje', updated: 2}]).map((c) => [c.id, druhChatu(c)]))))");
"""
        out = subprocess.run(["node", "-e", js, os.path.join(ROOT, "hub", "static", "chat-radek.js")],
                             capture_output=True, text=True, timeout=20)
        self.assertEqual(json.loads(out.stdout or "null"), {
            "pc": "osobni", "moje": "sdileny", "web": "prohlizec", "tel": "volani", "mob": "server",
            "fir": "firma", "sdi": "sdileny"}, out.stderr)


if __name__ == "__main__":
    unittest.main()
