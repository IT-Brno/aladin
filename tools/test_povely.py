#!/usr/bin/env python3
"""Okamžité povely a připomínky (hub/povely.py, pripominky.py, cas_reci.py). Počítač se nesahá.

    python3 tools/test_povely.py
"""
import datetime
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="hub-povely-")
sys.path.insert(0, ROOT)
from hub import cas_reci, povely, pripominky, stroj                # noqa: E402


class Rozpoznani(unittest.TestCase):
    def test_povely(self):
        for text, akce, zbytek in (
                ("ztlum", "hlasitost", {"ticho": True}), ("Hlasitost na 40 %", "hlasitost", {"na": 40}),
                ("Aladine, prosím ztlum to.", "hlasitost", {"ticho": True}), ("další písnička", "prehravac", {"co": "dalsi"}),
                ("kolik je hodin?", "cas", {}), ("zamkni počítač", "zamkni", {})):
            with self.subTest(text):
                p = povely.rozpoznej(text)
                self.assertEqual(p, {"akce": akce, **zbytek})

    def test_minutka(self):
        p = povely.rozpoznej("minutka na 10 minut")
        self.assertEqual((p["akce"], p["druh"]), ("pripomen", "minutka"))
        self.assertAlmostEqual(p["kdy"] - time.time(), 600, delta=3)

    def test_ostatni_jde_claudovi(self):
        for text in ("ztlum barvy na webu", "oprav košík", "otevři nastavení", "udělej minutku do appky", "", "hlasitost\n40",
                     "co mám na obrazovce", "nastav hlasitost videa na webu na 40", "x" * 300):
            with self.subTest(text):
                p = povely.rozpoznej(text)
                self.assertIsNone(p)


class Pripominky(unittest.TestCase):
    def setUp(self):
        pripominky.zrus()

    def test_zazni_jednou(self):
        pripominky.pridej("pečení", time.time() - 1)
        pripominky.pridej("schůzka", time.time() + 3600)
        ja, host = mock.Mock(guest=None), mock.Mock(guest={"name": "Host"})
        hub = mock.Mock(conns={ja, host})
        with mock.patch.dict(pripominky._hub, {"hub": hub}), mock.patch.object(pripominky, "oznam_systemu") as oznam:
            pripominky.krok()
            pripominky.krok()
        self.assertEqual(oznam.call_count, 1)
        self.assertEqual(ja.send_json.call_args[0][0]["text"], "pečení")
        host.send_json.assert_not_called()
        self.assertEqual([p["text"] for p in pripominky.seznam()], ["schůzka"])

    def test_soubor_jen_pro_me(self):
        pripominky.pridej("tajné", time.time() + 60)
        if os.name != "nt":
            self.assertEqual(os.stat(pripominky._soubor()).st_mode & 0o777, 0o600)

    def test_strop(self):
        for i in range(pripominky.NEJVIC):
            pripominky.pridej(str(i), time.time() + 60)
        self.assertIsNone(pripominky.pridej("navíc", time.time() + 60))

    def test_povel_ji_zalozi(self):
        r = povely.proved(povely.rozpoznej("připomeň mi za 20 minut pečení"))
        self.assertEqual(r["akce"], "pripomen")
        self.assertEqual(pripominky.seznam()[0]["text"], "Pečení")


class Vykonani(unittest.TestCase):
    def test_hlasitost(self):
        with mock.patch.object(stroj, "hlasitost", return_value=40) as h:
            self.assertTrue(povely.proved({"akce": "hlasitost", "na": 40})["zprava"])
        h.assert_called_once()

    def test_kdyz_to_pocitac_neumi_dostane_to_claude(self):
        with mock.patch.object(stroj, "hlasitost", return_value=None):
            self.assertIsNone(povely.proved({"akce": "hlasitost", "na": 40}))


class Cas(unittest.TestCase):
    def test_delka(self):
        self.assertEqual(cas_reci.delka(cas_reci.holy("půl hodiny")), 1800)
        self.assertEqual(cas_reci.delka("5 minut"), 300)

    def test_zitra(self):
        ted = datetime.datetime(2026, 12, 24, 10, 0)
        self.assertEqual(cas_reci.najdi(cas_reci.holy("zítra v 8"), ted)[0], datetime.datetime(2026, 12, 25, 8, 0))


if __name__ == "__main__":
    unittest.main()
