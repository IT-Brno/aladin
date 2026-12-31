#!/usr/bin/env python3
"""People in teams of agents (gateway/tymy.py): who may read, write and what they see.
Run: python3 tools/test_tymy_lide.py"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-tymy-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_DB"] = os.path.join(TMP, "accounts.db")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import config, oznameni, shared, tymy as G, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

T1, T2 = "a" * 12, "b" * 12


class Lide(unittest.TestCase):
    def setUp(self):
        for f in os.listdir(TMP):
            if f.startswith("accounts.db"):
                os.remove(os.path.join(TMP, f))
        if os.path.exists(G.REGISTRY):
            os.remove(G.REGISTRY)
        G._ZVONEK.clear()
        G._DIVA.clear()
        self.a = Accounts(config.DB_PATH)
        self.addCleanup(self.a.db.close)
        shared.ACCOUNTS = self.a
        for e in ("zakladatel", "jana", "petr", "cizi"):
            self.a.add(e + "@firm.test", "heslo-heslo-1", role="user", name=e.capitalize())
        self.z, self.j, self.p, self.c = (self.a.get(e + "@firm.test") for e in ("zakladatel", "jana", "petr", "cizi"))
        self.zvonek, self.kam = [], []
        patch = mock.patch.object(oznameni, "pridat", lambda uid, email, title, text="", **kw: (self.zvonek.append((uid, title)), self.kam.append(kw["meta"]["tym"])))
        patch.start()
        self.addCleanup(patch.stop)
        self.dir = os.path.join(workspace.home_for(self.z), ".claude")
        os.makedirs(os.path.join(self.dir, "hub-tymy"), exist_ok=True)
        self.zapis({"tymy": [{"id": T1, "nazev": "Zákazníci", "agenti": ["x" * 12]}, {"id": T2, "nazev": "Provoz", "agenti": []}],
                    "vazby": [], "ukoly": []})

    def zapis(self, data):
        with open(os.path.join(self.dir, "hub-tymy.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def pust(self, **kw):
        return G.nastav(self.z, T1, ["jana@firm.test", "petr@firm.test"], ["jana@firm.test"], **kw)

    def test_who_may_what(self):
        rid, e, pribyl = self.pust()
        self.assertTrue(pribyl)
        self.assertEqual([G.role(u, e) for u in (self.z, self.j, self.p, self.c)], ["majitel", "pise", "cte", ""])
        G.ziskat(self.j, rid, psat=True)
        for who, psat in ((self.p, True), (self.c, False)):
            with self.assertRaises(ValueError):
                G.ziskat(who, rid, psat=psat)
        self.assertEqual([t["nazev"] for t in G.seznam(self.j)["semnou"]], ["Zákazníci"])
        self.assertEqual(G.seznam(self.c), {"moje": [], "semnou": []})
        self.assertEqual({u for u, _ in self.zvonek}, {self.j["id"], self.p["id"]})
        self.assertEqual(self.kam[0], {"co": "sdileny", "id": rid})     # „Otevřít tým“ in the bell
        self.assertFalse(self.pust()[2])                    # the same people again: no second bell
        self.assertEqual(len(self.zvonek), 2)

    def test_the_default_is_only_talking(self):
        _, e, _ = self.pust()
        self.assertEqual((e["omezeni"]["mcp"], e["omezeni"]["soubory"], e["omezeni"]["prikazy"]), ([], "nic", False))
        _, e, _ = self.pust(omezeni=None)                   # chosen by the founder: everything
        self.assertIsNone(e["omezeni"])
        _, e, _ = self.pust()                               # a change of people keeps the choice
        self.assertIsNone(e["omezeni"])

    def test_only_own_teams(self):
        with self.assertRaises(ValueError):
            G.nastav(self.j, T1, ["petr@firm.test"], [])
        for tym in ("../x", "c" * 12, ""):
            with self.assertRaises(ValueError):
                G.nastav(self.z, tym, ["petr@firm.test"], [])

    def test_externists_stay_out(self):
        self.a.db.execute("UPDATE users SET verejny = 1 WHERE email = 'cizi@firm.test'")
        self.a.db.commit()
        rid, e, _ = G.nastav(self.z, T1, ["cizi@firm.test", "jana@firm.test"], [])
        self.assertEqual(e["members"], [self.j["id"]])
        with self.assertRaises(ValueError):
            G.nastav(self.a.get("cizi@firm.test"), T1, ["jana@firm.test"], [])

    def test_older_messages_only_with_permission(self):
        rid, e, _ = self.pust()
        a = G.cteni_args(self.j, rid, e, "pise")
        self.assertTrue(a["clen"] and time.time() - a["od"] < 5 and not a["behy"])
        rid, e, _ = self.pust(historie=True, behy=True)
        a = G.cteni_args(self.j, rid, e, "pise")
        self.assertEqual((a["od"], a["behy"], a["clen"]), (0, True, True))
        self.assertFalse(G.cteni_args(self.z, rid, e, "majitel")["clen"])

    def test_reading_while_the_space_sleeps(self):
        with open(os.path.join(self.dir, "hub-agenti.json"), "w", encoding="utf-8") as fh:
            json.dump({"agenti": [{"id": "x" * 12, "nazev": "Balíky", "popis": "", "pokyny": "tajné zadání"}]}, fh)
        with open(os.path.join(self.dir, "hub-tymy", T1 + ".jsonl"), "w", encoding="utf-8") as fh:
            for i, text in enumerate(("staré", "nové")):
                fh.write(json.dumps({"id": f"{i}" * 10, "ts": time.time() + (100 if i else -100), "kdo": "clovek", "klic": "",
                                     "jmeno": "", "text": text, "komu": []}) + "\n")
        rid, e, _ = self.pust()
        d = G.cteni_offline(self.z, G.cteni_args(self.j, rid, e, "pise"))
        self.assertEqual([z["text"] for z in d["zpravy"]], ["nové"])
        self.assertNotIn("tajné zadání", json.dumps(d, ensure_ascii=False))

    def test_bell_only_for_members_who_are_not_looking(self):
        rid, e, _ = self.pust()
        self.zvonek.clear()
        klice = [G.klic(self.j), G.klic(self.c), "u999", ""]
        self.assertEqual(G.upozorni(self.z, {"tym": T1, "klice": klice, "od": "Balíky", "text": "ahoj"})["komu"], 2)
        self.assertEqual(self.zvonek[0], (self.j["id"], "Balíky ti píše v týmu „Zákazníci“"))
        G.cteni_args(self.j, rid, e, "pise")                # Jana has the conversation open
        self.assertEqual(G.upozorni(self.z, {"tym": T1, "klice": [G.klic(self.j)]})["komu"], 0)
        self.assertEqual(G.upozorni(self.j, {"tym": T1, "klice": klice})["komu"], 0)     # not her team
        for _ in range(60):
            G.upozorni(self.z, {"tym": T1, "klice": [G.klic(self.p)]})
        self.assertLessEqual(sum(u == self.p["id"] for u, _ in self.zvonek), G.ZVONEK_ZA_HODINU)

    def test_leaving_dissolving_and_deleted_account(self):
        rid, e, _ = self.pust()
        self.assertEqual([p["jmeno"] for p in G.lide(e)], ["Zakladatel", "Jana", "Petr"])
        G.odejit(self.j, rid)
        self.assertEqual(G.seznam(self.j)["semnou"], [])
        self.zapis({"tymy": [], "vazby": [], "ukoly": []})
        self.assertEqual(G.seznam(self.p)["semnou"], [])    # the founder dissolved the team
        G.forget_user(self.z["id"])
        self.assertEqual(G._load(), {})


if __name__ == "__main__":
    unittest.main()
