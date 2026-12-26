#!/usr/bin/env python3
"""Index hledání (hub/hledani_index.py): dočítá přírůstky, pozná nahrazený i
smazaný přepis, rozbitý index nevadí a soubor vidí jen vlastník."""
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub import core, hledani, hledani_index  # noqa: E402


def _zprava(text, role="user"):
    return (json.dumps({"type": role, "message": {"content": text}}, ensure_ascii=False) + "\n").encode()


class Index(unittest.TestCase):
    def setUp(self):
        self.slozka = tempfile.TemporaryDirectory()
        self.puvodni = core.CLAUDE_DIR
        core.CLAUDE_DIR = self.slozka.name
        self.prepis = os.path.join(self.slozka.name, "chat.jsonl")

    def tearDown(self):
        hledani_index.zavri()
        core.CLAUDE_DIR = self.puvodni
        self.slozka.cleanup()

    def _pis(self, data, rezim="ab"):
        with open(self.prepis, rezim) as fh:
            fh.write(data)

    def _najdi(self, dotaz):
        nalezy, pocet = hledani._projdi_soubor(
            self.prepis, hledani._slova(dotaz), False, threading.Event(),
            time.monotonic() + 30, os.stat(self.prepis))
        return pocet, [n["text"] for n in nalezy]

    def test_prirustky_a_rozepsany_radek(self):
        self._pis(_zprava("první faktura"), "wb")
        self.assertEqual(self._najdi("faktura")[0], 1)
        druhy = _zprava("druhá faktura")
        self._pis(druhy[:-1])                              # ještě bez konce řádku
        self.assertEqual(self._najdi("faktura")[0], 2)
        self._pis(druhy[-1:])
        self.assertEqual(self._najdi("faktura")[0], 2)     # nezapočítal se dvakrát

    def test_nahrazeny_prepis(self):
        self._pis(_zprava("stará faktura") + _zprava("a ještě něco navíc"), "wb")
        self._najdi("faktura")
        self._pis(_zprava("nová smlouva"), "wb")
        self.assertEqual(self._najdi("faktura")[0], 0)
        self.assertEqual(self._najdi("smlouva")[0], 1)

    def test_nahrazeny_delsim_se_stejnym_cislem_souboru(self):
        self._pis(_zprava("stará faktura"), "wb")
        self._najdi("faktura")
        self._pis(_zprava("nová smlouva") * 20, "wb")       # stejný soubor, jiný a delší obsah
        self.assertEqual(self._najdi("faktura")[0], 0)
        self.assertEqual(self._najdi("smlouva")[0], 20)

    def test_smazany_chat_zmizi(self):
        self._pis(_zprava("tajemství"), "wb")
        self._najdi("tajemstvi")
        hledani_index.uklid([])
        with open(hledani_index.cesta(), "rb") as fh:
            self.assertNotIn("tajemství".encode(), fh.read())

    def test_rozbity_index(self):
        self._pis(_zprava("faktura"), "wb")
        with open(hledani_index.cesta(), "wb") as fh:
            fh.write(b"tohle neni databaze" * 100)
        self.assertEqual(self._najdi("faktura")[0], 1)     # z přepisu
        self.assertEqual(self._najdi("faktura")[0], 1)     # z nového indexu
        self.assertTrue(os.path.exists(hledani_index.cesta()))

    @unittest.skipIf(os.name == "nt", "práva souborů")
    def test_jen_pro_vlastnika(self):
        self._pis(_zprava("x y"), "wb")
        hledani_index.dopln(self.prepis, os.stat(self.prepis))
        self.assertEqual(stat.S_IMODE(os.stat(hledani_index.cesta()).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
