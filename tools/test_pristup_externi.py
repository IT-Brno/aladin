"""Sharing a space with external (public registration) accounts.

External people do not see the team in the picker (and the team does not see
them), but anyone can add an account by its e-mail — that is how an external
person shares their space, and how the team shares with them. The admin sees
everyone and may grant access into another person's space.

    python3 tools/test_pristup_externi.py
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-pristup-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import pristup, shared  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402


class PristupExterni(unittest.TestCase):
    def setUp(self):
        self.a = Accounts(os.path.join(TMP, f"acc-{self.id().rsplit('.', 1)[-1]}.db"))
        shared.ACCOUNTS = self.a
        self.a.add("sef@firma.cz", "heslo-heslo-1", name="Šéf", role="admin")
        self.a.add("clen@firma.cz", "heslo-heslo-2", name="Člen")
        self.a.add("tom@seznam.cz", "heslo-heslo-3", name="Tom", verejny=True)
        self.sef, self.clen, self.tom = (self.a.get(e) for e in ("sef@firma.cz", "clen@firma.cz", "tom@seznam.cz"))

    def test_seznamy(self):
        # External sees nobody in the picker, the member sees the team only, admin everyone.
        self.assertEqual(pristup.overview(self.a, self.tom)["lide"], [])
        self.assertTrue(pristup.overview(self.a, self.tom)["externi"])
        self.assertEqual([x["email"] for x in pristup.overview(self.a, self.clen)["lide"]], ["sef@firma.cz"])
        lide = pristup.overview(self.a, self.sef)["lide"]
        self.assertEqual([(x["email"], x["externi"]) for x in lide],
                         [("clen@firma.cz", False), ("tom@seznam.cz", True)])

    def test_externi_sdili_emailem(self):
        pristup.act(self.a, self.tom, {"akce": "pridat", "email": "SEF@firma.cz", "role": "predplatne"})
        self.assertEqual(self.a.access_detail(self.tom["id"], self.sef["id"]), ("predplatne", "osobne"))
        # and the team shares with him the same way
        pristup.act(self.a, self.clen, {"akce": "pridat", "email": "tom@seznam.cz", "role": "pomocnik"})
        self.assertEqual(self.a.access_role(self.clen["id"], self.tom["id"]), "pomocnik")

    def test_neznamy_email_rekne_co_dal(self):
        with self.assertRaises(ValueError) as e:
            pristup.act(self.a, self.tom, {"akce": "pridat", "email": "nikdo@x.cz", "role": "predplatne"})
        self.assertIn("zaregistruje", str(e.exception))
        with self.assertRaises(ValueError):
            pristup.act(self.a, self.tom, {"akce": "pridat", "email": "", "role": "predplatne"})

    def test_admin_do_ciziho_prostoru(self):
        pristup.act(self.a, self.sef, {"akce": "pridat", "email": "clen@firma.cz", "role": "pomocnik",
                                       "vlastnik": self.tom["id"]})
        self.assertEqual(self.a.access_role(self.tom["id"], self.clen["id"]), "pomocnik")
        self.assertEqual(pristup.read_log(self.tom["id"], 5)[0].get("admin"), self.sef["id"])
        with self.assertRaises(PermissionError):
            pristup.act(self.a, self.clen, {"akce": "pridat", "email": "sef@firma.cz", "role": "plny",
                                            "vlastnik": self.tom["id"]})
        # admin removes it again
        pristup.act(self.a, self.sef, {"akce": "odebrat", "host": self.clen["id"], "vlastnik": self.tom["id"]})
        self.assertIsNone(self.a.access_role(self.tom["id"], self.clen["id"]))

    def test_pomocnik_nemeni_agenty_ani_prizpusobeni(self):
        import json
        d = pristup.http_denied
        # Owner's custom agents and scheduled tasks: read and mention yes, changes no.
        for akce in ("uloz", "smaz", "plan-uloz", "plan-spust", "pamet-uloz", "podklad-pridat", "import", "pozastav"):
            self.assertTrue(d("pomocnik", "POST", "/api/agenti", "", json.dumps({"akce": akce}).encode()), akce)
            self.assertIsNone(d("plny", "POST", "/api/agenti", "", json.dumps({"akce": akce}).encode()), akce)
        for akce in ("", "zminka", "export", "pamet", "navrh"):
            self.assertIsNone(d("pomocnik", "POST", "/api/agenti", "", json.dumps({"akce": akce}).encode()), akce)
        self.assertTrue(d("pomocnik", "POST", "/api/agenti", "", b"[1]"))
        self.assertTrue(d("pomocnik", "POST", "/api/agenti", "", b"{nope"))
        for name in ("prizpusobeni", "pravy-panel"):
            self.assertTrue(d("pomocnik", "POST", "/api/" + name, "", b"{}"), name)
            self.assertIsNone(d("pomocnik", "GET", "/api/" + name, "", b""), name)


if __name__ == "__main__":
    unittest.main()
