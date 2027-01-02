#!/usr/bin/env python3
"""The API key ran out of credit: administrators hear about it once and before
anybody complains, the person on that key is told why and whom to write to, and
nothing is ever stopped on a guess. Plus: an administrator lets single external
accounts of their own onto the server subscription.

    python3 tools/test_kredit.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-kredit-")
os.environ["HOME"] = TMP
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_DB"] = os.path.join(TMP, "accounts.db")

from gateway import config, kredit, oznameni, posta, predplatna, shared, tym, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402
from hub import core, cteni, stopka  # noqa: E402

KEY, OWN = "sk-ant-api03-" + "k" * 40, "sk-ant-api03-" + "o" * 40
TOK = "sk-ant-oat01-" + "a" * 90
EMPTY, OK, UNKNOWN = {"ok": False, "druh": "kredit"}, {"ok": True}, {"ok": False, "druh": "nevim"}


class Base(unittest.TestCase):
    def setUp(self):
        for name in os.listdir(TMP):
            p = os.path.join(TMP, name)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        os.makedirs(config.GATEWAY_DIR)
        self.a = Accounts(config.DB_PATH)
        self.addCleanup(self.a.db.close)
        shared.ACCOUNTS = self.a
        for email, name, role in (("owner@firm.test", "Olga Hlavní", "admin"), ("admin@firm.test", "Adam", "admin"),
                                  ("ext@x.test", "Externista", "user"), ("mine@x.test", "Můj druhý", "user")):
            self.a.add(email, "heslo-heslo-1", name=name, role=role)
        for email in ("ext@x.test", "mine@x.test"):
            self.a.set_external(email, True)
        self.o, self.adm, self.ext, self.mine = (self.a.get(e) for e in (
            "owner@firm.test", "admin@firm.test", "ext@x.test", "mine@x.test"))
        with open(config.API_KEY_FILE, "w", encoding="utf-8") as fh:
            fh.write(KEY)
        sid = workspace.save_predplatne(workspace.SERVER, TOK, "administrátor", label="Max")
        workspace.set_active_predplatne(workspace.SERVER, sid)
        predplatna.LIMITY = predplatna._limity.Limity(fetch=lambda _t: {"ok": True})
        self.answer, self.asked = {KEY: EMPTY, OWN: OK}, []
        kredit.STAVY = kredit._limity.Limity(ttl=0, fetch=self.fetch)
        mock.patch.object(kredit._limity, "MIN_OBNOVA", -1).start()
        self.mail = mock.patch.object(posta, "poslat").start()
        mock.patch.object(posta, "nastaveni", return_value={"host": "x"}).start()
        self.addCleanup(mock.patch.stopall)

    def fetch(self, key):
        self.asked.append(key)
        return dict(self.answer[key])

    def check(self):
        return [c for c, _ in kredit.zkontroluj(self.a.list(), log=lambda _t: None)]

    def bell(self, user):
        return [o["title"] for o in oznameni.pro(user["id"])["oznameni"]]


class Person(Base):
    def test_told_why_and_whom_to_write(self):
        st = predplatna.stopka(self.ext)
        self.assertTrue(st["kredit"])
        for part in ("došel kredit", "Chyba není u tebe", "Olga Hlavní", "owner@firm.test"):
            self.assertIn(part, st["text"])
        self.assertNotIn(KEY, json.dumps(st))

    def test_administrator_gets_a_link_instead(self):
        workspace.nastav_volbu(self.adm, zdroj="vlastni")
        os.makedirs(config.API_KEYS_DIR, exist_ok=True)
        with open(workspace._own_key_path(self.adm), "w", encoding="utf-8") as fh:
            fh.write(KEY)
        st = predplatna.stopka(self.adm)
        self.assertEqual(st["odkaz"], kredit.DOBIT)
        self.assertNotIn("Napiš", st["text"])

    def test_nobody_is_stopped_on_a_guess(self):
        for answer in (OK, UNKNOWN):
            self.answer[KEY] = answer
            self.assertIsNone(predplatna.stopka(self.ext), answer)

    def test_others_are_not_affected(self):
        self.assertIsNone(predplatna.stopka(self.o))                  # the server subscription
        workspace.save_predplatne(self.ext, TOK, "x")
        self.assertIsNone(predplatna.stopka(self.ext))                # a subscription of their own
        os.makedirs(config.API_KEYS_DIR, exist_ok=True)
        with open(workspace._own_key_path(self.mine), "w", encoding="utf-8") as fh:
            fh.write(OWN)
        self.assertIsNone(predplatna.stopka(self.mine))               # another key, with credit
        self.assertNotIn(KEY, self.asked)

    def test_topped_up_works_at_once(self):
        kredit.STAVY = kredit._limity.Limity(ttl=3600, fetch=self.fetch)
        self.assertTrue(predplatna.stopka(self.ext))
        self.answer[KEY] = OK
        self.assertIsNone(predplatna.stopka(self.ext))

    def test_server_running_on_the_key(self):
        workspace.set_active_predplatne(workspace.SERVER, workspace.API)
        self.assertTrue(predplatna.stopka(self.adm)["kredit"])
        self.answer[KEY] = OK
        self.assertIsNone(predplatna.stopka(self.adm))


class Answer(unittest.TestCase):
    def ask(self, code, message):
        err = urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(json.dumps(
            {"error": {"message": message}}).encode()))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            return kredit._zeptej(KEY)["druh"]

    def test_only_the_credit_message_counts(self):
        self.assertEqual(self.ask(400, "Your credit balance is too low to access the Anthropic API."), "kredit")
        self.assertEqual(self.ask(400, "messages: field required"), "nevim")
        self.assertEqual(self.ask(429, "rate limited"), "nevim")
        self.assertEqual(self.ask(529, "credit balance is too low"), "nevim")


class Administrators(Base):
    def test_announced_once_to_all_and_by_mail_to_the_owner(self):
        self.assertEqual(self.check(), ["dosel"])
        for who in (self.o, self.adm):
            self.assertEqual(self.bell(who), ["Na klíči API došel kredit"])
        self.assertEqual(self.bell(self.ext), [])
        self.assertEqual([c.args[0] for c in self.mail.call_args_list], ["owner@firm.test"])
        self.assertIn("Externista", self.mail.call_args.args[2])
        self.assertEqual(self.check(), [])                            # also after a restart: it is on disk
        self.assertEqual(self.mail.call_count, 1)
        with open(kredit._path(), encoding="utf-8") as fh:
            self.assertNotIn(KEY, fh.read())

    def test_unknown_changes_nothing_and_topping_up_is_announced(self):
        self.check()
        self.answer[KEY] = UNKNOWN
        self.assertEqual(self.check(), [])
        self.answer[KEY] = OK
        self.assertEqual(self.check(), ["dobity"])
        self.assertEqual(self.bell(self.o), ["Kredit na klíči API je dobitý"])    # replaces the red one
        self.answer[KEY] = EMPTY
        self.assertEqual(self.check(), ["dosel"])                     # the next time counts again

    def test_key_nobody_uses_is_not_watched(self):
        for u in (self.ext, self.mine):
            workspace.nastav_volbu(u, povoleno=True, zdroj="server")
        self.assertEqual(self.check(), [])
        self.assertEqual(self.asked, [])

    def test_mail_failure_keeps_the_bell(self):
        self.mail.side_effect = RuntimeError("x")
        self.assertEqual(self.check(), ["dosel"])
        self.assertEqual(len(self.bell(self.o)), 1)

    def test_overview_names_the_people(self):
        self.check()
        k = kredit.prehled(self.a.list(), cekat=2)
        self.assertEqual((k["dosel"], k["lide"]), (True, ["Externista", "Můj druhý"]))
        self.assertGreater(k["od"], 0)


class OwnAccounts(Base):
    def act(self, who, **form):
        return tym.act(self.a, who, form, None, "https://server.test")

    def test_one_by_one_onto_the_server_subscription(self):
        row = {r["email"]: r for r in self.act(self.o, akce="server-stav")["lide"] if r["externi"]}
        self.assertEqual({e: (r["povoleno"], r["jede"]) for e, r in row.items()},
                         {"ext@x.test": (False, "klic"), "mine@x.test": (False, "klic")})
        self.act(self.o, akce="predplatne-povolit", id=self.mine["id"], zapnout=True)
        out = self.act(self.o, akce="server-stav")
        self.assertEqual({r["email"]: r["jede"] for r in out["lide"] if r["externi"]},
                         {"ext@x.test": "klic", "mine@x.test": "server"})
        self.assertEqual(out["kredit"]["lide"], ["Externista"])
        self.assertIsNone(predplatna.stopka(self.mine))
        with self.assertRaises(ValueError):                           # the bulk switch leaves the rest alone
            self.act(self.o, akce="vsichni-na-server")
        self.act(self.o, akce="predplatne-povolit", id=self.mine["id"], zapnout=False)
        self.assertEqual(workspace.pristup_claude(self.mine)["klic"], KEY)

    def test_people_and_the_name_of_a_subscription(self):
        out = self.act(self.o, akce="server-stav")
        self.assertEqual(len(out["lide"]), len([r for r in self.a.list() if not r["disabled"]]))
        row = next(r for r in out["lide"] if r["email"] == "ext@x.test")
        self.assertEqual((row["externi"], row["jede"], row["stoji"]), (True, "klic", True))
        sid = out["items"][0]["id"]
        out = self.act(self.o, akce="server-udaje", id_predplatneho=sid, nazev="Hlavní", email="max@x.test")
        self.assertEqual((out["items"][0]["label"], out["items"][0]["email"]), ("Hlavní", "max@x.test"))
        with self.assertRaises(ValueError):
            self.act(self.o, akce="server-udaje", id_predplatneho=sid, nazev="Hlavní", email="nesmysl")
        self.assertNotIn("sk-ant", repr(out))

    def test_members_cannot(self):
        with self.assertRaises(PermissionError):
            self.act(self.ext, akce="predplatne-povolit", id=self.ext["id"], zapnout=True)


class Space(unittest.TestCase):
    """In the space the gateway's key is in the environment and approved."""

    def test_the_stop_holds_although_a_key_is_set(self):
        st = {"kredit": True, "text": "x"}
        with open(os.path.join(TMP, ".claude.json"), "w", encoding="utf-8") as fh:
            json.dump({"customApiKeyResponses": {"approved": [KEY[-20:], OWN[-20:]]}}, fh)
        proj = os.path.join(TMP, "proj", ".claude")
        os.makedirs(proj, exist_ok=True)
        with open(os.path.join(proj, "settings.json"), "w", encoding="utf-8") as fh:
            json.dump({"env": {"ANTHROPIC_API_KEY": OWN}}, fh)
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}), mock.patch.object(core, "HOME", TMP):
            self.assertTrue(stopka.plati_pro(st, "claude", TMP))
            self.assertFalse(stopka.plati_pro({"predplatne": True, "text": "x"}, "claude", TMP))
            self.assertFalse(stopka.plati_pro(st, "claude", os.path.dirname(proj)))   # a key of their own
            self.assertFalse(stopka.plati_pro(st, "codex", TMP))

    def test_the_chat_explains_the_english_error(self):
        entry = {"type": "assistant", "isApiErrorMessage": True,
                 "message": {"content": [{"type": "text", "text": "Credit balance is too low"}]}}
        self.assertIn("došel kredit", cteni._bloky_zpravy(entry)[0]["text"])
        with mock.patch.dict(stopka._cache, {"data": {"stopka": {"kredit": True, "text": "Napiš Olze."}}}):
            self.assertEqual(cteni._bloky_zpravy(entry)[0]["text"], "Napiš Olze.")
        entry.pop("isApiErrorMessage")                                # Claude only talking about it
        self.assertEqual(cteni._bloky_zpravy(entry)[0]["text"], "Credit balance is too low")


class BranaPreskociPrazdnyKlic(unittest.TestCase):
    """Brána sama (i Aladin na WhatsAppu) nesahá po klíči bez kreditu, když má kam jinam."""

    def prihlaseni(self, stav, sub, vlastni=False, key=KEY):
        from gateway import rozbor
        with mock.patch.object(workspace, "api_key", lambda *a: key), \
                mock.patch.object(workspace, "predplatne", lambda u: sub), \
                mock.patch.object(kredit, "stav", lambda k, cekat=0.0: stav), \
                mock.patch.object(rozbor.os.path, "isfile", lambda p: vlastni):
            return rozbor._prihlaseni({"id": 1})

    def test_prazdny_klic_a_predplatne(self):
        self.assertEqual(self.prihlaseni("dosel", {"token": TOK})[0], {"CLAUDE_CODE_OAUTH_TOKEN": TOK})

    def test_klic_ktery_jede_ma_prednost(self):
        for stav in ("ok", ""):          # "" = nedá se zjistit, nic se nemění
            self.assertEqual(self.prihlaseni(stav, {"token": TOK})[0], {"ANTHROPIC_API_KEY": KEY})

    def test_bez_predplatneho_vlastni_prihlaseni_brany(self):
        env, domov = self.prihlaseni("dosel", None, vlastni=True)
        self.assertEqual((env, domov), ({}, os.path.expanduser("~")))

    def test_neni_kam_jinam(self):
        self.assertEqual(self.prihlaseni("dosel", None)[0], {"ANTHROPIC_API_KEY": KEY})
        self.assertIsNone(self.prihlaseni("dosel", None, key=""))

    def test_duvod_chyby(self):
        import subprocess
        from gateway import rozbor
        for out, kod, ceka in (("Credit balance is too low", 1, "kredit"), ("Invalid API key · Please run /login", 1, "prihlaseni"),
                               ("You've hit your limit · resets 5am", 1, "limit"), ("API Error: 529", 1, "pretizeni"),
                               ("", 0, "prazdna"), ("cokoliv", 3, "kod-3")):
            self.assertEqual(rozbor.duvod(subprocess.CompletedProcess([], kod, out, "")), ceka)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
