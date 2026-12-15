#!/usr/bin/env python3
"""Kopie chatu na server s obřím řádkem (obrázek v base64): jde zmenšená a platná,
ostatní řádky beze změny, dávka se vejde pod limit nginx před bránou.
Spuštění: python3 tools/test_zrcadlo_velky_radek.py"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hub import zrcadlo  # noqa: E402
from gateway import zrcadlo as brana  # noqa: E402


def radek(uuid, content, role="user"):
    return json.dumps({"type": role, "uuid": uuid, "parentUuid": "p-" + uuid, "sessionId": "s",
                       "message": {"role": role, "content": content}}, ensure_ascii=False)


class VelkyRadek(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".jsonl")
        obrazek = {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                               "data": "A" * (30 * 1024 * 1024)}}
        self.radky = [radek("a", "ahoj, přílohu posílám"),
                      radek("b", [{"type": "text", "text": "tady"}, obrazek]),
                      radek("c", [{"type": "tool_result", "content": "x" * (5 * 1024 * 1024)}]),
                      radek("d", "díky")]
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(self.radky) + "\n")

    def tearDown(self):
        os.unlink(self.path)

    def test_vse_projde_zmensene_a_platne(self):
        out, ofset, kola = [], 0, 0
        while ofset < os.path.getsize(self.path):
            kus, ofset = zrcadlo._nove_radky(self.path, ofset, zrcadlo.DAVKA)
            self.assertTrue(kus)
            self.assertLess(len(json.dumps({"chaty": [{"radky": kus}]})), 25 * 1024 * 1024)
            out += kus
            kola += 1
        self.assertEqual(len(out), 4)                    # stejný počet řádků = čísla řádků sedí
        self.assertEqual(out[0], self.radky[0])          # malé řádky beze změny
        self.assertEqual(out[3], self.radky[3])
        self.assertEqual(brana._platne_radky(out), out)  # server je přijme
        b = json.loads(out[1])
        self.assertEqual((b["uuid"], b["parentUuid"]), ("b", "p-b"))
        self.assertEqual(b["message"]["content"][0], {"type": "text", "text": "tady"})
        self.assertIn("Obrázek zůstal jen na počítači", b["message"]["content"][1]["text"])
        self.assertLess(len(out[2]), zrcadlo.MAX_RADEK)
        self.assertIn("Zbytek textu", out[2])

    def test_neplatny_obri_radek_neshodi_davku(self):
        with open(self.path, "w") as fh:
            fh.write("{" + "x" * (3 * 1024 * 1024) + "\n" + radek("z", "ok") + "\n")
        out, _ofset = zrcadlo._nove_radky(self.path, 0, zrcadlo.DAVKA)
        self.assertEqual(len(out), 2)
        self.assertEqual(brana._platne_radky(out), out)


if __name__ == "__main__":
    unittest.main()
