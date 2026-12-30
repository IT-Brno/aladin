"""Správa předplatného hostem (gateway/server.py _gw_pristup_predplatne):
the guest sees all of the owner's subscriptions (without tokens), their
e-mails, limits and the space's usage, and may switch, rename, set the
e-mail and remove them. Tokens never leave the gateway.

    python3 tools/test_sprava_predplatneho.py
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-sprava-predplatneho-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import predplatna, pristup, server, shared, spotreba, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

TOK1 = "sk-ant-oat01-" + "a" * 90
TOK2 = "sk-ant-oat01-" + "b" * 90


class FakeHandler:
    """Just enough of server.Handler for the subscription endpoint."""

    def __init__(self, accounts, owner, role, form=None, path="/gw/pristup/predplatne"):
        self.accounts, self.owner, self.role, self.form, self.path = accounts, owner, role, form or {}, path
        self.hubs = None
        self.notices = []
        self.preved = 0

    _gw_pristup_predplatne = server.Handler._gw_pristup_predplatne
    _predplatne_stav = server.Handler._predplatne_stav

    def _space_here(self, user):
        return (self.owner, self.role) if self.role else None

    def _read_form(self):
        return self.form

    def _account_post_ok(self):
        return True

    def _json(self, obj, code=200):
        return code, json.loads(json.dumps(obj))

    def _preved_prihlaseni(self, user):
        self.preved += 1

    def _owner_notice(self, owner, text):
        self.notices.append(text)


class SpravaPredplatneho(unittest.TestCase):
    def setUp(self):
        self.a = Accounts(os.path.join(TMP, f"acc-{self.id().rsplit('.', 1)[-1]}.db"))
        shared.ACCOUNTS = self.a
        self.a.add("tom@seznam.cz", "heslo-heslo-1", name="Tom", verejny=True)
        self.a.add("jura@firma.cz", "heslo-heslo-2", name="Jura", role="admin")
        self.tom, self.jura = self.a.get("tom@seznam.cz"), self.a.get("jura@firma.cz")
        workspace.zapomen_predplatna(self.tom)         # same account id in every test
        self.s1 = workspace.save_predplatne(self.tom, TOK1, "appka", label="Pro — doma")
        self.s2 = workspace.save_predplatne(self.tom, TOK2, "appka", label="Max — práce")
        lim = {self.s1: {"ok": True, "session": {"pct": 12, "resets": ""}, "week": {"pct": 40, "resets": ""}}}
        mock.patch.object(predplatna, "limity", return_value={"limity": lim, "limity_pocita": False}).start()
        mock.patch.object(spotreba, "stopka_pro", return_value={"radek": {"tyden": 3.5, "dnes": 1.0}}).start()
        self.addCleanup(mock.patch.stopall)

    def call(self, form=None, role="predplatne", method=None):
        h = FakeHandler(self.a, self.tom, role, form)
        return h, h._gw_pristup_predplatne("POST" if form is not None else "GET", self.jura)

    def test_prehled_vsech_bez_tokenu(self):
        _, (code, d) = self.call()
        self.assertEqual(code, 200)
        self.assertEqual([p["label"] for p in d["rezim"]["predplatna"]], ["Pro — doma", "Max — práce"])
        self.assertEqual(d["limity"][self.s1]["week"]["pct"], 40)
        self.assertEqual(d["spotreba"]["tyden"], 3.5)
        self.assertEqual(d["vlastnik_email"], "tom@seznam.cz")
        self.assertNotIn("sk-ant-oat01", json.dumps(d))

    def test_prepnout_upravit_odebrat(self):
        h, (code, d) = self.call({"akce": "aktivovat", "id": self.s1})
        self.assertEqual(code, 200)
        self.assertEqual(d["rezim"]["aktivni"], self.s1)
        self.assertEqual(h.preved, 1)
        self.assertIn("Pro — doma", h.notices[0])
        _, (code, d) = self.call({"akce": "upravit", "id": self.s1, "nazev": "Pro — Tom", "email": "tom@gmail.com"})
        p = next(x for x in d["rezim"]["predplatna"] if x["id"] == self.s1)
        self.assertEqual((p["label"], p["email"]), ("Pro — Tom", "tom@gmail.com"))
        _, (code, d) = self.call({"akce": "upravit", "id": self.s1, "email": "neni-email"})
        self.assertEqual(code, 400)
        _, (code, d) = self.call({"akce": "upravit", "id": self.s1, "tarif": "max20"})
        p = next(x for x in d["rezim"]["predplatna"] if x["id"] == self.s1)
        self.assertEqual((p["tarif"], p["tarif_nazev"], p["email"]), ("max20", "Max 20×", "tom@gmail.com"))
        _, (code, d) = self.call({"akce": "upravit", "id": self.s1, "tarif": "ultra"})
        self.assertEqual(code, 400)
        h, (code, d) = self.call({"akce": "odebrat", "id": self.s2})
        self.assertEqual([p["id"] for p in d["rezim"]["predplatna"]], [self.s1])
        self.assertIn("Max — práce", h.notices[0])
        self.assertIn("predplatne-odebrat", [e["akce"] for e in pristup.read_log(self.tom["id"], 50)])

    def test_email_a_tarif_pri_pripojeni(self):
        # what the guest typed before signing in lands on the new subscription
        run = predplatna.cekej(self.tom, label="Max — druhé", email="druhe@firm.test", tarif="max5")
        meta = predplatna.vyzvedni_meta(self.tom, run)
        sid = workspace.save_predplatne(self.tom, "sk-ant-oat01-" + "c" * 90, "v prostoru", label=meta["label"],
                                        replace=meta["replace"], email=meta["email"], tarif=meta["tarif"])
        p = next(x for x in workspace.predplatna_verejne(self.tom)[0] if x["id"] == sid)
        self.assertEqual((p["label"], p["email"], p["tarif_nazev"]), ("Max — druhé", "druhe@firm.test", "Max 5×"))
        # a bad e-mail never throws away a valid token
        sid2 = workspace.save_predplatne(self.tom, "sk-ant-oat01-" + "d" * 90, "x", email="spatne", tarif="nic")
        p = next(x for x in workspace.predplatna_verejne(self.tom)[0] if x["id"] == sid2)
        self.assertEqual((p["email"], p["tarif"]), ("", ""))
        # signing in with a bad e-mail is refused up front
        _, (code, d) = self.call({"akce": "prihlasit", "email": "spatne"})
        self.assertEqual(code, 400)

    def test_bez_pristupu_nic(self):
        _, (code, d) = self.call(role=None)
        self.assertEqual(code, 403)
        _, (code, d) = self.call({"akce": "smazat-vse"})
        self.assertEqual(code, 403)


if __name__ == "__main__":
    unittest.main()
