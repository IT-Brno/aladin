#!/usr/bin/env python3
"""Agent threads (hub/vlakno.py) and the task-to-agent conversion.
Run: python3 tools/test_vlakno.py"""
import json
import os
import sys
import threading
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hub import core, naplanovane as N, postavy as P, vlakno as V  # noqa: E402
from test_postavy import Zaklad, FalesnyHub  # noqa: E402


class Vlakno(Zaklad):
    def setUp(self):
        super().setUp()
        self._cfg = core.CONFIG.get("agenti_sekce")
        core.CONFIG["agenti_sekce"] = True
        V._CACHE.clear()

    def tearDown(self):
        core.CONFIG["agenti_sekce"] = self._cfg
        super().tearDown()

    def chat(self, aid, *turns, start=10):
        cid = str(uuid.uuid4())
        folder = os.path.join(self.dir, "projects", "-tmp")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, cid + ".jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for i, (who, text) in enumerate(turns):
                content = text if who == "user" else [{"type": "text", "text": text}]
                fh.write(json.dumps({"type": who, "uuid": str(uuid.uuid4()), "cwd": "/tmp",
                                     "timestamp": f"2026-11-27T{start}:{i:02d}:00Z",
                                     "message": {"role": who, "content": content,
                                                 "usage": {"input_tokens": 7}}}) + "\n")
        os.utime(path, (1_700_000_000 + start, 1_700_000_000 + start))
        P.priradit(cid, aid)
        return cid

    def test_merged_and_run_condensed(self):
        a = self.novy()
        chat = self.chat(a["id"], ("user", "Ahoj"), ("assistant", "Zdravím."), start=10)
        run = self.chat(a["id"], ("user", N.BEZ_CLOVEKA + "Projdi poštu"), ("assistant", "Čtu."),
                        ("assistant", "Hotovo, 2 koncepty."), start=11)
        data = V.thread(a["id"])
        self.assertEqual([m["kdo"] for m in data["zpravy"]], ["ja", "agent", "beh", "agent"])
        self.assertEqual(data["zpravy"][-1]["text"], "Hotovo, 2 koncepty.")
        self.assertEqual([c["id"] for c in data["chaty"]], [run, chat])
        self.assertEqual(data["chaty"][1]["tokeny"], 7)

    def test_reply_to_a_run_is_shown_whole(self):
        a = self.novy()
        self.chat(a["id"], ("user", N.BEZ_CLOVEKA + "Brief"), ("assistant", "Tady je."),
                  ("user", "Díky, pošli to"), ("assistant", "Posílám."), ("assistant", "Odesláno."))
        self.assertEqual([m["text"] for m in V.thread(a["id"])["zpravy"]][1:],
                         ["Tady je.", "Díky, pošli to", "Posílám.", "Odesláno."])

    def test_limit_and_foreign_chats(self):
        a, b = self.novy(), self.novy(nazev="Jiný")
        self.chat(a["id"], *[("user", f"z{i}") for i in range(5)])
        self.chat(b["id"], ("user", "cizí"))
        data = V.thread(a["id"], 2)
        self.assertEqual(([m["text"] for m in data["zpravy"]], data["starsi"]), (["z3", "z4"], True))
        with self.assertRaises(P.Chyba):
            V.thread("../x")

    def test_scheduled_run_is_recorded_and_prompt_points_to_the_thread(self):
        a = self.novy(pamet=False)
        self.chat(a["id"], ("user", "Pamatuj si modrou"))
        u = N.uloz({"nazev": "Brief", "zadani": "Udělej brief", "postava": a["id"], "slozka": self.dir,
                    "kdy": {"typ": "denne", "cas": "07:00"}})
        hub, run = FalesnyHub(), str(uuid.uuid4())
        opened = hub.open
        def open_with_chat(*args, **kw):
            s = opened(*args, **kw)
            s.chat_id = run
            return s
        hub.open = open_with_chat
        N.spust(u["id"], hub)
        self.assertEqual(V._runs(a["id"]), {run: "Brief"})
        self.assertIn("vlakno.md", P.pokyn(a["id"]))
        self.assertIn("Pamatuj si modrou", open(V.path_md(a["id"]), encoding="utf-8").read())
        self.assertTrue(any(x.startswith("--add-dir=") for x in P.spusteni(a["id"])[2]))
        self.assertNotIn("vlakno.md", P.pokyn(a["id"], prenosny=True))
        core.CONFIG["agenti_sekce"] = False
        self.assertNotIn("vlakno.md", P.pokyn(a["id"]))

    def test_parallel_conversion_makes_one_agent_per_task(self):
        for i in range(3):
            N.uloz({"nazev": f"u{i}", "zadani": "x", "slozka": self.dir, "kdy": {"typ": "denne"}})
        threads = [threading.Thread(target=P.prevest_ulohy) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(P._nacti()), 3)


del Zaklad
if __name__ == "__main__":
    unittest.main()
