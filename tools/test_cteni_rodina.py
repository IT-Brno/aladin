"""Veřejný odkaz ukazuje celý chat: okna zpět, předchozí chaty a větve rodiny (hub/cteni.py)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import cteni  # noqa: E402

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
C = "33333333-3333-4333-8333-333333333333"


def _user(t):
    return {"type": "user", "uuid": "u" + t, "message": {"role": "user", "content": t}}


class Rodina(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self._w(A, [_user("a1"), _user("a2"), _user("a3")])
        self._w(B, [{"type": "derived-from", "sessions": [{"id": A, "via": "branch"}]}, _user("b1"),
                    {"type": "custom-title", "customTitle": "Vetev B"}])
        self._w(C, [{"type": "derived-from", "sessions": [{"id": A, "via": "branch"}]}, _user("c1")])
        self.pb = os.path.join(self.d, B + ".jsonl")

    def _w(self, i, radky):
        with open(os.path.join(self.d, i + ".jsonl"), "w") as fh:
            fh.write("\n".join(json.dumps(x) for x in radky) + "\n")

    def test_predkove_a_vetve(self):
        r = cteni.rodina(self.pb)
        self.assertEqual(r["predkove"], [A])
        self.assertEqual([v["id"] for v in r["vetve"]], [C])      # sourozenec je větev rodiny

    def test_prvni_okno_a_predchozi_chat(self):
        r = cteni.sdilene_cteni(self.pb, okno=True)
        self.assertEqual([b.get("text") for b in r["blocks"]], ["b1"])
        self.assertEqual(r["zacatek"], 0)
        self.assertEqual(r["predkove_v"], [A])
        pred = cteni.sdilene_cteni(self.pb, v=A, konec=0)
        self.assertEqual([b.get("text") for b in pred["blocks"]], ["a1", "a2", "a3"])

    def test_cizi_chat_se_nepusti(self):
        with self.assertRaises(ValueError):
            cteni.sdilene_cteni(self.pb, v="44444444-4444-4444-8444-444444444444")

    def test_okna_zpet_pokryji_cely_prepis(self):
        radky = [_user(f"zprava {i} " + "x" * 200) for i in range(400)]
        self._w(A, radky)
        pa = os.path.join(self.d, A + ".jsonl")
        texty, konec = [], 0
        for _ in range(50):
            r = cteni.read_pred(pa, konec, velikost=20_000)
            texty = [b.get("text") for b in r["blocks"]] + texty
            if r["zacatek"] == 0:
                break
            konec = r["zacatek"]
        self.assertEqual(len(texty), 400)
        self.assertTrue(texty[0].startswith("zprava 0 "))


if __name__ == "__main__":
    unittest.main()
