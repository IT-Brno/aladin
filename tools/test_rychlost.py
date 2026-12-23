#!/usr/bin/env python3
"""Čtení po přírůstcích a mezipaměti: rychlejší cesta musí dát totéž co čtení od
začátku. Spuštění: python3 tools/test_rychlost.py"""
import json
import os
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

os.environ["HUB_TEST"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import core, prohlizec_proxy, restart, server, stats  # noqa: E402

ZACATEK = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def prepis(rnd, kolik):
    """Řádky vymyšleného chatu: zadání, odpovědi (i opakované) a fronta."""
    out, fronta = [], []
    for i in range(kolik):
        ts = (ZACATEK + timedelta(seconds=i)).isoformat().replace("+00:00", "Z")
        co = rnd.choice(["user", "assistant", "assistant", "enqueue", "dequeue", "remove", "popAll", "vysledek"])
        if co == "user":
            e = {"type": "user", "timestamp": ts, "message": {"role": "user", "content": f"zadání {i} žluťoučké"}}
        elif co == "assistant":
            e = {"type": "assistant", "timestamp": ts, "requestId": f"r{i // 3}",
                 "message": {"id": f"m{i // 3}", "model": "claude-opus-5-6", "role": "assistant",
                             "usage": {"input_tokens": rnd.randrange(99), "output_tokens": rnd.randrange(999)},
                             "content": [{"type": "text", "text": "ano"}]}}
        elif co == "vysledek":
            e = {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "content": "x" * rnd.randrange(300)}]}}
        else:
            e = {"type": "queue-operation", "timestamp": ts, "operation": co}
            if co == "enqueue":
                fronta.append(f"zpráva {i}")
                e["content"] = fronta[-1]
            elif co == "remove":
                e["content"] = rnd.choice(fronta) if fronta else "nic"
        out.append(json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\n")
    return out


class Prirustky(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "chat.jsonl")

    def zapis(self, data, jak="wb"):
        with open(self.path, jak) as fh:
            fh.write(data)

    def oboji(self):
        return restart._fronta_a_prace(self.path, 0), stats._scan_file(self.path)

    def od_zacatku(self):
        """Tentýž soubor pod jiným jménem = čte se celý, bez paměti."""
        jiny = os.path.join(self.dir.name, f"kopie-{random.random()}.jsonl")
        with open(self.path, "rb") as a, open(jiny, "wb") as b:
            b.write(a.read())
        return restart._fronta_a_prace(jiny, 0), stats._scan_file(jiny)

    def test_po_kouskach_je_totez(self):
        for seed in range(8):
            rnd = random.Random(seed)
            data = b"".join(prepis(rnd, 120))
            self.zapis(b"")
            pred = 0
            # Řezy kdekoli, i uprostřed řádku a písmene s háčkem.
            for rez in sorted(rnd.randrange(len(data)) for _ in range(9)) + [len(data)]:
                self.zapis(data[pred:rez], "ab")
                pred = rez
                self.assertEqual(self.oboji(), self.od_zacatku(), (seed, rez))

    def test_prepsany_soubor_zacina_znovu(self):
        a, b = b"".join(prepis(random.Random(1), 80)), b"".join(prepis(random.Random(2), 200))
        self.zapis(a)
        self.oboji()
        self.zapis(b)                           # delší, ale jiný
        self.assertEqual(self.oboji(), self.od_zacatku())
        self.zapis(a[:a.index(b"\n") + 1])      # zkrácený (převinutí chatu)
        self.assertEqual(self.oboji(), self.od_zacatku())

    def test_cte_jen_nove(self):
        radky = prepis(random.Random(3), 100)
        self.zapis(b"".join(radky[:90]))
        stats._scan_file(self.path)
        self.zapis(b"".join(radky[90:]), "ab")
        with mock.patch.object(stats, "_odpoved") as odp:
            stats._scan_file(self.path)
        self.assertEqual(odp.call_count, sum(b'"usage"' in r for r in radky[90:]))


class Mezipameti(unittest.TestCase):
    def test_claude_json_se_obnovi(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(core, "CLAUDE_DIR", os.path.join(d, ".claude")):
            path = os.path.join(d, ".claude.json")
            self.assertEqual(core._claude_json(), {})
            for obsah in ({"a": 1}, {"a": 22}):
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(obsah, fh)
                self.assertEqual(core._claude_json(), obsah)
            with mock.patch.object(core.json, "load", side_effect=AssertionError("čte znovu")):
                self.assertEqual(core._claude_json(), {"a": 22})
            os.remove(path)
            self.assertEqual(core._claude_json(), {})

    def test_git_se_pusti_az_po_zmene(self):
        with tempfile.TemporaryDirectory() as d:
            head = os.path.join(d, "HEAD")
            with open(head, "w", encoding="utf-8") as fh:
                fh.write("1")
            with mock.patch.object(core, "run", side_effect=["první", "druhý"]) as run:
                self.assertEqual([core._git_pamet(head, ["git", "x"]) for _ in range(3)], ["první"] * 3)
                with open(head, "w", encoding="utf-8") as fh:
                    fh.write("22")
                self.assertEqual(core._git_pamet(head, ["git", "x"]), "druhý")
            self.assertEqual(run.call_count, 2)

    def test_zapis_mostu(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "1.json")
            for obsah in ({"pid": 1}, {"pid": 22}):
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(obsah, fh)
                self.assertEqual(prohlizec_proxy._zapis_mostu(path), obsah)


class Odesilani(unittest.TestCase):
    def test_bez_cekani_na_potvrzeni(self):
        """Hlavičky a tělo jdou zvlášť; s Naglem to bylo 40 ms na každý dotaz."""
        self.assertTrue(server.Handler.disable_nagle_algorithm)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gateway", "server.py"),
                  encoding="utf-8") as fh:
            brana = fh.read()
        self.assertIn("disable_nagle_algorithm = True", brana)


if __name__ == "__main__":
    unittest.main()
