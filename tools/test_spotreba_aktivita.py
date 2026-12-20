#!/usr/bin/env python3
"""Statistics → Ostatní: per-person activity from server transcripts
(sessions, Claude's answers, projects by cost, models, last activity)."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gateway import spotreba  # noqa: E402


def _zapis(slozka, sid, kdy, model, kolik):
    os.makedirs(slozka, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(kdy))
    with open(os.path.join(slozka, sid + ".jsonl"), "w") as fh:
        fh.write(json.dumps({"type": "ai-title", "aiTitle": "Téma " + sid}) + "\n")
        fh.write(json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": [
            {"type": "tool_use", "name": "Bash"}, {"type": "tool_use", "name": "Edit"}]}}) + "\n")
        for i in range(kolik):
            fh.write(json.dumps({"timestamp": stamp, "requestId": f"r{i}", "message": {
                "id": f"m{i}", "model": model,
                "usage": {"input_tokens": 10, "output_tokens": 1000}}}) + "\n")
            fh.write(json.dumps({"type": "user", "timestamp": stamp, "message": {"role": "user", "content": f"dotaz {i}"}}) + "\n")
            # Same answer again (one line per block) must not be counted twice.
            fh.write(json.dumps({"timestamp": stamp, "requestId": f"r{i}", "message": {
                "id": f"m{i}", "model": model,
                "usage": {"input_tokens": 10, "output_tokens": 1000}}}) + "\n")


class Aktivita(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        pref = "-" + self.home.strip("/").replace("/", "-").replace(".", "-").replace("_", "-")
        root = os.path.join(self.home, ".claude", "projects")
        now = time.time()
        _zapis(os.path.join(root, pref + "-Desktop-eshop"), "s1", now, "claude-opus-5-5", 4)
        _zapis(os.path.join(root, pref + "-Desktop-eshop"), "s2", now - 86400, "claude-haiku-5-5", 2)
        _zapis(os.path.join(root, pref), "s3", now, "claude-opus-5-5", 1)
        # Older than the 7-day window: not counted.
        _zapis(os.path.join(root, pref + "-Desktop-stary"), "s4", now - 20 * 86400, "claude-opus-5-5", 9)
        self.hranice = time.strftime("%Y-%m-%d", time.gmtime(now - 6 * 86400))

    def test_souhrn(self):
        info = {}
        relace, _ = spotreba._clovek(self.home, {}, info)
        a = spotreba._aktivita(relace, info, self.hranice)
        self.assertEqual(a["sezeni"], 3)
        self.assertEqual(a["odpovedi"], 7)
        nazvy = [p["nazev"] for p in a["projekty"]]
        self.assertEqual(nazvy[0], "Desktop-eshop")
        self.assertIn("domov", nazvy)
        self.assertNotIn("Desktop-stary", nazvy)
        self.assertEqual(a["projekty"][0]["sezeni"], 2)
        self.assertEqual(a["modely"][0], {"nazev": "claude-opus-5-5", "odpovedi": 5})
        self.assertTrue(a["posledni"])
        self.assertEqual(a["prompty"], 7)
        self.assertEqual(sum(a["hodiny"]), 7)
        self.assertEqual(sum(a["dny_tydne"]), 7)
        self.assertEqual({t["titul"] for t in a["temata"]}, {"Téma s1", "Téma s2", "Téma s3"})
        self.assertEqual(a["nastroje"][0]["pocet"], 3)

    def test_stara_mezipamet_se_precte_znovu(self):
        cache = {}
        spotreba._clovek(self.home, cache, {})
        for c in cache.values():          # cache from an older gateway version
            for k in ("answers", "models", "last"):
                c.pop(k)
        info = {}
        spotreba._clovek(self.home, cache, info)
        self.assertTrue(all("answers" in c for c in cache.values()))
        self.assertEqual(sum(i["answers"] for i in info.values()), 16)  # incl. the old session (file is fresh)


if __name__ == "__main__":
    unittest.main()
