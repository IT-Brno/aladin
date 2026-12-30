"""Roles: one hlavní administrátor (`owner`), administrators (members and
everybody's subscriptions), správce (statistics only) and members, internal or
external. No token ever leaves the gateway.

    python3 tools/test_role_predplatneho.py
"""
import argparse
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-role-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_DB"] = os.path.join(TMP, "accounts.db")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import admin, config, pristup, shared, tym, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

TOK = {k: "sk-ant-oat01-" + k * 90 for k in "abc"}
PASSWORD = "heslo-heslo-1"


def registrace_count(accounts):
    from gateway import registrace
    return len(registrace.verejni(accounts))


class Roles(unittest.TestCase):
    def setUp(self):
        for f in os.listdir(TMP):
            if f.startswith("accounts.db"):
                os.remove(os.path.join(TMP, f))
        for d in (config.CLAUDE_TOKENS_DIR, config.API_KEYS_DIR):
            for f in os.listdir(d) if os.path.isdir(d) else ():
                os.remove(os.path.join(d, f))
        self.a = Accounts(config.DB_PATH)
        self.addCleanup(self.a.db.close)
        shared.ACCOUNTS = self.a
        for email, role in (("owner@firm.test", "admin"), ("stats@firm.test", "admin"),
                            ("manager@firm.test", "admin"), ("user@firm.test", "user")):
            self.a.add(email, PASSWORD, role=role)
        self.o, self.s, self.m, self.u = (self.a.get(e + "@firm.test")
                                          for e in ("owner", "stats", "manager", "user"))
        self.a.set_role("stats@firm.test", "user")
        self.a.set_stats("stats@firm.test", True)       # stats = správce
        self.s = self.a.get("stats@firm.test")

    def act(self, who, **form):
        return tym.act(self.a, who, form, base="https://server.test")

    def test_pozvanka_emailem(self):
        """The invitation really creates the account, with the chosen role and type."""
        from unittest import mock
        for email, form in (("novy@firm.test", {}), ("host@firm.test", {"typ": "externi"}),
                            ("stat@firm.test", {"role": "spravce"})):
            with mock.patch.object(tym.posta, "poslat") as poslat:
                out = self.act(self.m, akce="clen-pozvat", email=email, jmeno="Nový", **form)
            self.assertTrue(out["poslano"])
            self.assertIn("https://server.test/pozvanka?t=", poslat.call_args[0][2])
            u = self.a.get(email)
            self.assertEqual(u["role"], "user")
            self.assertEqual(bool(self.a.by_id(u["id"])["verejny"]), form.get("typ") == "externi")

    def denied(self, who, **form):
        with self.assertRaises(PermissionError):
            self.act(who, **form)

    def test_upgrade_admins_are_administrators(self):
        path = os.path.join(TMP, "accounts.db.old")
        db = sqlite3.connect(path)
        db.executescript("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE,"
                         " name TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT 'user',"
                         " salt BLOB NOT NULL, hash BLOB NOT NULL, created REAL NOT NULL,"
                         " disabled INTEGER NOT NULL DEFAULT 0, verejny INTEGER NOT NULL DEFAULT 0);"
                         "INSERT INTO users VALUES (1,'u@x.test','','user','','',1,0,1),"
                         " (2,'first@x.test','','admin','','',2,0,0), (3,'second@x.test','','admin','','',3,0,0);")
        db.commit()
        db.close()
        for _ in range(2):                       # repeated start changes nothing
            old = Accounts(path)
            rows = {r["email"]: (r["owner"], r["stats"], r["z_registrace"]) for r in old.list()}
            self.assertTrue(old.manages_subscriptions({"id": 3}))
            old.db.close()
            self.assertEqual(rows, {"u@x.test": (0, 0, 1), "first@x.test": (1, 0, 0),
                                    "second@x.test": (0, 0, 0)})

    def test_exactly_one_owner_and_protected(self):
        self.assertEqual([r["email"] for r in self.a.list() if r["owner"]], ["owner@firm.test"])
        for call in (lambda: self.a.set_role("owner@firm.test", "user"),
                     lambda: self.a.set_disabled("owner@firm.test"),
                     lambda: self.a.remove("owner@firm.test")):
            self.assertRaises(ValueError, call)
        self.a.set_owner("stats@firm.test")
        self.assertEqual([r["email"] for r in self.a.list() if r["owner"]], ["stats@firm.test"])

    def row(self, user):
        return next(r for r in self.a.list() if r["id"] == user["id"])

    def test_only_owner_grants_administrator(self):
        self.denied(self.m, akce="role", id=self.u["id"], role="admin")
        self.denied(self.m, akce="pozvat", email="new@firm.test", role="admin")
        self.denied(self.m, akce="clen-pozvat", email="new@firm.test", role="admin")
        self.act(self.o, akce="role", id=self.u["id"], role="admin")
        self.assertTrue(self.a.manages_subscriptions(self.u))
        self.denied(self.m, akce="role", id=self.u["id"], role="user")
        self.act(self.o, akce="role", id=self.u["id"], role="user")
        self.assertFalse(self.a.manages_subscriptions(self.u))

    def test_nobody_else_changes_the_owner(self):
        uid = self.o["id"]
        for form in (dict(akce="jmeno", jmeno="x"), dict(akce="heslo"), dict(akce="blokovat", zapnout=True),
                     dict(akce="predplatne-pridat", token=TOK["a"]), dict(akce="predplatne-odpojit"),
                     dict(akce="apiklic-odebrat"), dict(akce="predplatne-zdroj", zdroj="server"),
                     dict(akce="role", role="spravce"), dict(akce="typ", typ="externi"),
                     dict(akce="odemknout"), dict(akce="web-pryc"), dict(akce="zrusit")):
            self.denied(self.m, id=uid, **form)
        self.denied(self.m, akce="posta-ulozit")
        self.act(self.m, akce="predplatne-stav", id=uid)
        with self.assertRaises(PermissionError):
            pristup.act(self.a, self.m, {"akce": "pridat", "vlastnik": uid,
                                         "email": "manager@firm.test", "role": "predplatne"})

    def test_administrator_manages_members_and_statistics_role(self):
        self.act(self.m, akce="role", id=self.u["id"], role="spravce")
        self.assertTrue(self.a.sees_statistics(self.u))
        self.assertFalse(self.a.manages_subscriptions(self.u))
        self.assertEqual(self.a.get("user@firm.test")["role"], "user")
        self.act(self.m, akce="role", id=self.u["id"], role="user")
        self.assertFalse(self.a.sees_statistics(self.u))
        out = self.act(self.m, akce="pozvat", email="new@firm.test", role="spravce")
        self.assertTrue(self.a.sees_statistics(self.a.get(out["email"])))

    def test_statistics_role_does_nothing_else(self):
        for action in tym.SUBS_ACTIONS + tym.SERVER_ACTIONS + ("role", "typ", "pozvat", "clen-pozvat", "heslo", "blokovat",
                                          "zrusit", "jmeno", "web", "dvafa-pravidlo", "posta-test"):
            self.denied(self.s, akce=action, id=self.u["id"], token=TOK["b"], role="user")
        self.assertFalse(self.a.manages_subscriptions(self.s))
        self.assertEqual(self.a.company_level(self.s), self.a.company_level(self.u))

    def test_external_and_back(self):
        from gateway import firmy, registrace, spotreba
        self.act(self.o, akce="role", id=self.u["id"], role="spravce")
        self.act(self.m, akce="typ", id=self.u["id"], typ="externi")
        row = self.row(self.u)
        self.assertEqual((row["verejny"], row["z_registrace"], row["stats"]), (1, 0, 0))
        user = self.a.get("user@firm.test")
        self.assertEqual((shared.people(user), self.a.company_level(user), firmy.role(user, firmy.LEGACY)),
                         ([], "none", ""))
        with self.assertRaises(ValueError):
            self.act(self.m, akce="role", id=self.u["id"], role="spravce")
        with self.assertRaises(ValueError):
            self.act(self.o, akce="role", id=self.u["id"], role="admin")
        # an invited external member is not swept away as an unfinished registration
        self.a.invite_new(self.u["id"], "x")
        self.assertEqual(registrace.uklid(self.a, now=time.time() + 30 * 86400), [])
        self.assertEqual(registrace.verejni(self.a), [])
        self.act(self.m, akce="typ", id=self.u["id"], typ="interni")
        self.assertEqual(self.row(self.u)["verejny"], 0)
        with self.assertRaises(ValueError):                  # administrators stay internal
            self.act(self.o, akce="typ", id=self.m["id"], typ="externi")
        # a registrant taken into the team loses the trial stop limit
        self.a.add("reg@x.test", PASSWORD, verejny=True)
        nast = registrace.nastaveni()
        spotreba.set_limity("reg@x.test", usd=nast["usd"], tokeny=nast["tokeny"], stopka=True)
        self.act(self.m, akce="typ", id=self.a.get("reg@x.test")["id"], typ="interni")
        self.assertNotIn("reg@x.test", spotreba.limity())

    def test_new_external_member(self):
        out = self.act(self.m, akce="pozvat", email="ext@x.test", typ="externi")
        self.assertEqual((self.row(self.a.get(out["email"]))["verejny"], registrace_count(self.a)), (1, 0))
        with self.assertRaises(ValueError):
            self.act(self.m, akce="pozvat", email="e2@x.test", typ="externi", role="spravce")

    def test_manager_connects_switches_removes_without_seeing_token(self):
        out = [self.act(self.m, akce="predplatne-pridat", id=self.u["id"], token=TOK["a"], nazev="A"),
               self.act(self.m, akce="predplatne-pridat", id=self.u["id"], token=TOK["b"], nazev="B")]
        first = out[1]["predplatna"][0]["id"]
        out.append(self.act(self.m, akce="predplatne-aktivovat", id=self.u["id"], id_predplatneho=first))
        self.assertEqual(workspace.predplatne(self.u)["token"], TOK["a"])
        out.append(self.act(self.m, akce="predplatne-odebrat", id=self.u["id"], id_predplatneho=first,
                            dalsi=out[1]["predplatna"][1]["id"]))
        out.append(self.act(self.m, akce="predplatne-stav", id=self.u["id"]))
        out.append(self.act(self.m, akce="predplatne-odpojit", id=self.u["id"],
                            id_predplatneho=out[1]["predplatna"][1]["id"]))
        out.append(tym.people(self.a, viewer=self.m))
        self.assertIsNone(workspace.predplatne(self.u))
        self.assertNotIn("sk-ant", json.dumps(out))

    def test_no_takeover_of_protected_accounts(self):
        other = self.a.get("user@firm.test")
        self.act(self.o, akce="role", id=other["id"], role="admin")
        for action in ("heslo", "overeni", "heslo-odkaz", "blokovat"):
            self.denied(self.m, akce=action, id=other["id"], zapnout=True)
        self.act(self.o, akce="role", id=other["id"], role="user")
        workspace.save_predplatne(self.u, TOK["a"], "test")
        self.denied(self.m, akce="heslo", id=self.u["id"])
        out = self.act(self.m, akce="heslo-odkaz", id=self.u["id"])   # no mail server here
        self.assertNotIn("odkaz", out)
        self.assertNotIn("text", out)

    def test_external_loses_team_access(self):
        from gateway import mcp_sdilene, relace, tabule_sdilene
        vault = shared.create(self.u, "Team vault", ["manager@firm.test"])["slug"]
        pristup.act(self.a, self.o, {"akce": "pridat", "vlastnik": self.o["id"],
                                     "email": "user@firm.test", "role": "plny"})
        self.assertEqual(self.a.access_role(self.o["id"], self.u["id"]), "plny")
        conn = {"owner": self.m["id"], "members": [self.m["id"], self.u["id"]]}
        chat = {"owner": self.m["id"], "members": [self.u["id"]], "psat": [self.u["id"]]}
        board = {"zakladatel": self.m["id"], "clenove": [self.m["id"], self.u["id"]]}

        def reach():
            user = self.a.get("user@firm.test")
            return (bool(shared.vaults_for(user)), mcp_sdilene._is_member(conn, user),
                    bool(relace.role(user, chat)), tabule_sdilene._smi(user, board))

        self.assertEqual(reach(), (True,) * 4)
        self.act(self.m, akce="typ", id=self.u["id"], typ="externi")
        self.assertEqual(reach(), (False,) * 4)
        self.assertIsNone(self.a.access_role(self.o["id"], self.u["id"]))
        with self.assertRaises(ValueError):
            shared.write_note(self.a.get("user@firm.test"), vault, "a.md", "text")
        self.act(self.m, akce="typ", id=self.u["id"], typ="interni")
        self.assertEqual(reach(), (True,) * 4)
        # a personal grant is not handed back by itself
        self.assertIsNone(self.a.access_role(self.o["id"], self.u["id"]))

    def test_statistics_row_has_no_subscription(self):
        from gateway import spotreba
        row = spotreba.jen_statistiky({"id": 1, "tyden": 2, "zdroj": "server", "plan": {"ok": True},
                                       "procenta": {"pct": 5}, "limity": {}, "stopka": {},
                                       "aktivita": {"sezeni": 1, "temata": [{"titul": "x"}],
                                                   "projekty": [{"nazev": "client-x"}]}})
        for key in ("zdroj", "plan", "procenta", "limity", "stopka"):
            self.assertNotIn(key, row)
        self.assertEqual(row["aktivita"], {"sezeni": 1, "temata": [], "projekty": []})

    def test_foreign_space_access(self):
        add = {"akce": "pridat", "vlastnik": self.u["id"], "email": "stats@firm.test"}
        for who, role in ((self.s, "predplatne"), (self.s, "plny"), (self.m, "plny")):
            with self.assertRaises(PermissionError):
                pristup.act(self.a, who, dict(add, role=role))
        pristup.act(self.a, self.m, dict(add, role="predplatne"))
        pristup.act(self.a, self.o, dict(add, role="plny"))

    def test_disconnect_own_key_and_login(self):
        os.makedirs(config.API_KEYS_DIR, exist_ok=True)
        with open(os.path.join(config.API_KEYS_DIR, str(self.u["id"])), "w") as fh:
            fh.write("sk-ant-api-own")
        self.assertTrue(workspace.remove_own_api_key(self.u))
        self.assertFalse(workspace.has_own_api_key(self.u))
        home = workspace.home_for(self.u)
        os.makedirs(os.path.join(home, ".claude"), exist_ok=True)
        path = os.path.join(home, ".claude", ".credentials.json")
        with open(path, "w") as fh:
            json.dump({"claudeAiOauth": {"x": 1}, "mcpOAuth": {"y": 2}}, fh)
        self.assertTrue(workspace.remove_own_login(self.u))
        with open(path) as fh:
            self.assertEqual(json.load(fh), {"mcpOAuth": {"y": 2}})

    def test_cli(self):
        workspace.save_predplatne(self.u, TOK["a"], "test")
        workspace.save_predplatne(self.u, TOK["b"], "test")
        sid = workspace.predplatna_verejne(self.u)[0][0]["id"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for action in ("list", "use", "remove"):
                admin.cmd_predplatne(self.a, argparse.Namespace(action=action, email="user@firm.test", id=sid,
                                                              server=False, na=None,
                                                              dalsi=workspace.predplatna_verejne(self.u)[0][-1]["id"]))
            admin.cmd_role(self.a, argparse.Namespace(email="user@firm.test", role="spravce"))
            admin.cmd_list(self.a, argparse.Namespace())
            admin.cmd_prava(self.a, argparse.Namespace())
            admin.cmd_majitel(self.a, argparse.Namespace(email=""))
        self.assertEqual(len(workspace.predplatna(self.u)[0]), 1)
        self.assertTrue(self.a.sees_statistics(self.u))
        self.assertIn("správce", out.getvalue())
        self.assertNotIn("sk-ant", out.getvalue())


if __name__ == "__main__":
    unittest.main()
