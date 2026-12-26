#!/usr/bin/env python3
"""Seznam souborů chatu se čte po přírůstcích (hub/cteni.py): stejný výsledek,
i když přepis přibývá po kouskách, a po kratším přepsání se začne znovu."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub import cteni  # noqa: E402


def _zapis(cesta):
    return (json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Write", "input": {"file_path": cesta}}]}}) + "\n").encode()


class Prirustky(unittest.TestCase):
    def setUp(self):
        self.slozka = tempfile.TemporaryDirectory()
        self.prepis = os.path.join(self.slozka.name, "chat.jsonl")

    def tearDown(self):
        self.slozka.cleanup()

    def _pridej(self, data, rezim="ab"):
        with open(self.prepis, rezim) as fh:
            fh.write(data)

    def test_po_kouskach(self):
        data = _zapis("/a.txt") + _zapis("/b.txt")
        self._pridej(data[:len(data) - 20], "wb")           # druhý řádek rozepsaný
        self.assertEqual(cteni.soubory_chatu(self.prepis), {"/a.txt"})
        self._pridej(data[len(data) - 20:])
        self.assertEqual(cteni.soubory_chatu(self.prepis), {"/a.txt", "/b.txt"})
        self._pridej(_zapis("/c.txt"))
        self.assertEqual(cteni.soubory_chatu(self.prepis), {"/a.txt", "/b.txt", "/c.txt"})

    def test_kratsi_prepis_zacne_znovu(self):
        self._pridej(_zapis("/a.txt") + _zapis("/b.txt"), "wb")
        cteni.soubory_chatu(self.prepis)
        self._pridej(_zapis("/d.txt"), "wb")
        self.assertEqual(cteni.soubory_chatu(self.prepis), {"/d.txt"})

    def test_vraceny_seznam_je_kopie(self):
        self._pridej(_zapis("/a.txt"), "wb")
        cteni.soubory_chatu(self.prepis).add("/cizi")
        self.assertEqual(cteni.soubory_chatu(self.prepis), {"/a.txt"})


if __name__ == "__main__":
    unittest.main()
