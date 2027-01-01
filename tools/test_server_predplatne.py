"""The server-wide subscription: administrators keep one list for the server,
every internal account runs on the active one unless its person chose their own.
A running space takes the change over, nothing falls back silently, and no token
ever leaves the gateway.

    python3 tools/test_server_predplatne.py
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-serverpd-")
os.environ["HOME"] = TMP
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_DB"] = os.path.join(TMP, "accounts.db")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import admin, config, kredit, predplatna, server, shared, spotreba, tym, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

TOK = {k: "sk-ant-oat01-" + k * 90 for k in "abcd"}
KEY = "sk-ant-api03-" + "k" * 40
HESLO = "heslo-heslo-1"
RELEASED = "2e2bb63"
S = workspace.SERVER


class FakeProc:
    """A running space: remembers what login the gateway pushed into it."""

    def __init__(self, user):
        self.user, self.uid = user, user["id"]
        self.auth_zamek = threading.Lock()
        self.auth_pokus = ""
        env = workspace.session_env(user)
        self.auth_mark = workspace.otisk_prihlaseni(env)
        self.token = env.get("CLAUDE_CODE_OAUTH_TOKEN", "")
        self.pushes = 0
        self.picked = self.coded = False
        self.run = self.code = ""

    def alive(self):
        return True


def fake_post(proc, name, payload, timeout=20):
    if name == "predplatne-host" and payload.get("action") == "prihlaseni":
        proc.pushes += 1
        proc.token = payload["env"]["CLAUDE_CODE_OAUTH_TOKEN"]
        return {"ok": True}
    if payload.get("action") == "start":
        proc.run, proc.coded, proc.picked = payload.get("run"), False, False
    if payload.get("action") == "vyzvednout":
        proc.picked = True
        return {"token": TOK["c"], "run": proc.run}
    if payload.get("action") == "kod":                   # the person pasted the code
        proc.coded, proc.code = True, payload.get("code")
    if payload.get("action") == "stav" and proc.coded:   # like the hub: a token is handed over once
        return {"state": "done" if proc.picked else "token", "url": "", "run": proc.run}
    return {"state": "waiting", "url": "https://login.test/x", "run": proc.run}


def manager():
    with mock.patch.object(server.threading, "Thread"):          # no reaper in the test
        return server.HubManager("none", 10, 1800)


class Handler:
    """Just enough of server.Handler for the subscription and team endpoints."""

    def __init__(self, accounts, user, form=None, path="/gw/claude", hubs=None):
        self.accounts, self.me, self.form, self.path = accounts, user, form or {}, path
        self.hubs, self.headers = hubs, {}

    for _n in ("_gw_claude", "_predplatne_pridat", "_predplatne_pridani", "_vyzvedni_predplatne",
               "_preved_prihlaseni", "_gw_team", "_gw_pristup_predplatne", "_predplatne_stav"):
        locals()[_n] = getattr(server.Handler, _n)
    del _n

    def _bearer_token(self):
        return ""

    def _user(self):
        return self.me

    _bearer = _user

    def _read_form(self):
        return self.form

    def _account_post_ok(self):
        return True

    def _https(self):
        return True

    def _public_host(self):
        return "server.test"

    def _hub_call(self, proc, name, payload, timeout=20):
        return server.hub_post(proc, name, payload, timeout)

    def _json(self, obj, code=200):
        return code, json.loads(json.dumps(obj))


def reset():
    for f in os.listdir(TMP):
        if f.startswith("accounts.db"):
            os.remove(os.path.join(TMP, f))
    for d in (config.CLAUDE_TOKENS_DIR, config.API_KEYS_DIR, workspace.USERS_ROOT):
        shutil.rmtree(d, ignore_errors=True)
    with contextlib.suppress(FileNotFoundError):
        os.remove(config.API_KEY_FILE)


def write_key(path, key):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(key)


class Base(unittest.TestCase):
    def setUp(self):
        reset()
        self.a = Accounts(config.DB_PATH)
        self.addCleanup(self.a.db.close)
        shared.ACCOUNTS = self.a
        for email, extra in (("owner@firm.test", {"role": "admin"}), ("admin@firm.test", {"role": "admin"}),
                             ("stats@firm.test", {}), ("member@firm.test", {}), ("own@firm.test", {}),
                             ("ext@x.test", {}), ("reg@mail.test", {"verejny": True})):
            self.a.add(email, HESLO, **extra)
        self.a.set_stats("stats@firm.test", True)
        self.a.set_external("ext@x.test", True)
        self.o, self.adm, self.stats, self.m, self.own, self.ext, self.reg = (self.a.get(e) for e in (
            "owner@firm.test", "admin@firm.test", "stats@firm.test", "member@firm.test",
            "own@firm.test", "ext@x.test", "reg@mail.test"))
        self.answer = {"ok": True, "session": {"pct": 10, "resets": None}, "week": {"pct": 40, "resets": None}}
        predplatna.LIMITY = predplatna._limity.Limity(fetch=lambda tok: dict(self.answer))
        kredit.STAVY = kredit._limity.Limity(fetch=lambda _key: {"ok": True})
        spotreba._plan.update(lide={}, klic={}, cas={}, bezi=False)
        mock.patch.object(server, "hub_post", side_effect=fake_post).start()
        self.addCleanup(mock.patch.stopall)

    def token(self, user):
        return workspace.session_env(user).get("CLAUDE_CODE_OAUTH_TOKEN", "")

    def act(self, who, hubs=None, **form):
        return tym.act(self.a, who, form, hubs, "https://server.test")

    def claude(self, who, form=None, query="", hubs=None):
        h = Handler(self.a, who, form, "/gw/claude" + query, hubs)
        return h._gw_claude("POST" if form is not None else "GET")

    def server_add(self, key="a", who=None, hubs=None):
        return self.act(who or self.adm, hubs, akce="server-pridat", token=TOK[key], nazev=key.upper())

    def sid(self, label):
        return next(it["id"] for it in workspace.server_predplatne()[0] if it["label"] == label)


class ServerList(Base):
    def test_every_administrator_manages_it(self):
        out = self.server_add("a", self.adm)
        self.assertEqual((out["aktivni"], out["items"][0]["active"]), (self.sid("A"), True))
        self.server_add("b", self.o)
        self.assertEqual(workspace.server_predplatne()[1], self.sid("A"))      # adding does not switch
        self.act(self.adm, akce="server-aktivovat", id_predplatneho=self.sid("B"))
        self.act(self.o, akce="server-prejmenovat", id_predplatneho=self.sid("B"), nazev="Firma")
        self.assertEqual(self.token(self.m), TOK["b"])
        self.act(self.adm, akce="server-odebrat", id_predplatneho=self.sid("A"))
        self.assertEqual([it["label"] for it in workspace.server_predplatne()[0]], ["Firma"])

    def test_api_key_entered_in_settings(self):
        with mock.patch.object(admin, "_check_key", return_value=""):
            out = self.act(self.adm, akce="server-klic-ulozit", klic=KEY)
            self.assertEqual((out["klic_api"], out["aktivni"]), (True, workspace.API))
            self.assertNotIn("sk-ant", json.dumps(out))
            self.assertEqual(os.stat(config.API_KEY_FILE).st_mode & 0o777, 0o600)
            # A subscription added by sign-in does not take over by itself.
            self.server_add("a")
            self.assertEqual(workspace.server_predplatne()[1], workspace.API)
            for bad in ("", "heslo", TOK["a"], KEY + " x"):
                with self.assertRaises(ValueError):
                    self.act(self.adm, akce="server-klic-ulozit", klic=bad)
        self.assertEqual(workspace.api_key(), KEY)
        with mock.patch.object(admin, "_check_key", return_value="Odmítnuto."):
            with self.assertRaises(ValueError):
                self.act(self.adm, akce="server-klic-ulozit", klic=KEY + "z")
        self.assertEqual(workspace.api_key(), KEY)
        out = self.act(self.adm, akce="server-klic-smazat")
        self.assertEqual((out["klic_api"], out["stav"], workspace.api_key()), (False, "zadne", ""))

    def test_others_cannot(self):
        self.server_add()
        for who in (self.stats, self.m, self.ext):
            for akce in tym.SERVER_ACTIONS:
                with self.assertRaises(PermissionError):
                    self.act(who, akce=akce, token=TOK["b"], id_predplatneho=self.sid("A"))
            code, _ = self.claude(who, {"pridat": "start", "cil": "server"}, hubs=manager())
            self.assertEqual(code, 403)

    def test_adding_by_login_goes_to_the_server(self):
        hubs = manager()
        hubs.procs[self.adm["id"]] = FakeProc(self.adm)
        hubs.get = lambda user, evict=True: hubs.procs[user["id"]]
        self.claude(self.adm, {"pridat": "start", "cil": "server"}, hubs=hubs)
        code, out = self.claude(self.adm, {"pridat": "kod", "kod": "1"}, hubs=hubs)
        self.assertEqual((code, out["pridani"]["state"]), (200, "done"))
        self.assertEqual([it["token"] for it in workspace.server_predplatne()[0]], [TOK["c"]])
        self.assertEqual(workspace.predplatna(self.adm)[0], [])
        self.assertNotIn("sk-ant", json.dumps(out))

    def test_login_finished_after_losing_the_role_is_refused(self):
        hubs = manager()
        hubs.procs[self.adm["id"]] = FakeProc(self.adm)
        hubs.get = lambda user, evict=True: hubs.procs[user["id"]]
        self.claude(self.adm, {"pridat": "start", "cil": "server"}, hubs=hubs)
        self.a.set_role("admin@firm.test", "user")
        code, _ = self.claude(self.a.get("admin@firm.test"), {"pridat": "kod", "kod": "1"}, hubs=hubs)
        self.assertEqual((code, hubs.procs[self.adm["id"]].code), (403, ""))
        self.assertEqual(workspace.server_predplatne()[0], [])


class WhoRunsOnIt(Base):
    def test_internal_accounts_without_their_own(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        self.server_add()
        for u in (self.o, self.adm, self.stats, self.m):
            self.assertEqual(self.token(u), TOK["a"], u["email"])
        self.assertEqual(self.token(self.own), TOK["d"])
        for u in (self.ext, self.reg):
            self.assertEqual(self.token(u), "", u["email"])
            self.assertEqual(self.claude(u, {"zdroj": "server"})[0], 403)

    def test_administrator_allows_an_external_account(self):
        self.server_add()
        with self.assertRaises(ValueError):
            self.act(self.adm, akce="predplatne-zdroj", id=self.ext["id"], zdroj="server")
        out = self.act(self.adm, akce="predplatne-povolit", id=self.ext["id"], zapnout=True)
        self.assertEqual((out["zdroj"], out["server_povolen"]), ("server", True))
        self.assertEqual(self.token(self.ext), TOK["a"])
        self.act(self.adm, akce="predplatne-povolit", id=self.ext["id"], zapnout=False)
        self.assertEqual(self.token(self.ext), "")

    def test_each_person_switches_and_keeps_their_own(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        self.server_add()
        code, st = self.claude(self.own, {"zdroj": "server"})
        self.assertEqual((code, st["zdroj"], st["mode"], self.token(self.own)), (200, "server", "predplatne", TOK["a"]))
        self.assertEqual((len(st["predplatna"]), st["aktivni"], st["server"]["stav"]), (1, "", "ok"))
        self.assertEqual(self.claude(self.own, {"zdroj": "vlastni"})[1]["zdroj"], "vlastni")
        self.assertEqual(self.token(self.own), TOK["d"])
        # switching to "my own" with nothing connected never uses the server
        self.claude(self.m, {"zdroj": "vlastni"})
        self.assertEqual(self.token(self.m), "")
        self.assertEqual(self.claude(self.m, {"zdroj": "cokoli"})[0], 400)

    def test_connecting_ones_own_switches_to_it(self):
        self.server_add()
        self.assertEqual(self.token(self.m), TOK["a"])
        workspace.save_predplatne(self.m, TOK["b"], "appka")
        self.assertEqual(self.token(self.m), TOK["b"])
        workspace.odeber_predplatne(self.m, workspace.predplatna(self.m)[1], "server")
        self.assertEqual(self.token(self.m), TOK["a"])

    def test_own_login_in_the_space_stays(self):
        path = os.path.join(workspace.home_for(self.m), ".claude")
        os.makedirs(path)
        with open(os.path.join(path, ".credentials.json"), "w") as fh:
            json.dump({"claudeAiOauth": {"accessToken": "own"}}, fh)
        self.server_add()
        self.assertEqual((self.token(self.m), workspace.claude_state(self.m)["mode"]), ("", "ucet"))

    def test_switch_everybody(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        workspace.save_predplatne(self.o, TOK["b"], "appka")
        out = self.server_add()
        self.assertEqual(out["zmeni"], 1)                       # the owner's account is not counted
        out = self.act(self.adm, akce="vsichni-na-server")
        self.assertEqual((out["prepnuto"], out["zmeni"]), (1, 0))
        self.assertEqual((self.token(self.own), self.token(self.o)), (TOK["a"], TOK["b"]))
        self.assertEqual(workspace.predplatna(self.own)[0][0]["token"], TOK["d"])
        self.assertEqual(self.token(self.ext), "")
        out = self.act(self.o, akce="vsichni-na-server")
        self.assertEqual((out["prepnuto"], self.token(self.o)), (1, TOK["a"]))

    def test_switch_of_a_deleted_account_is_not_inherited(self):
        workspace.nastav_volbu(self.reg, povoleno=True)
        other = {**self.reg, "email": "someone@else.test"}        # sqlite reuses ids
        self.assertFalse(workspace.server_povolen(other))
        workspace.zapomen_predplatna(self.reg)
        self.assertFalse(workspace.server_povolen(self.reg))


class SeveralOfOnesOwn(Base):
    def two(self):
        one = workspace.save_predplatne(self.m, TOK["b"], "appka", label="Max")
        two = workspace.save_predplatne(self.m, TOK["d"], "appka", label="Pro")
        return one, two

    def test_server_and_back_remembers_the_last_personal_one(self):
        one, two = self.two()
        self.server_add()
        self.claude(self.m, {"activate": one})
        self.claude(self.m, {"zdroj": "server"})
        self.assertEqual(self.token(self.m), TOK["a"])
        self.claude(self.m, {"zdroj": "vlastni"})
        self.assertEqual(self.token(self.m), TOK["b"])
        self.claude(self.m, {"zdroj": "server"})
        st = self.claude(self.m, {"activate": two})[1]          # picking one switches to it
        self.assertEqual((st["zdroj"], st["aktivni"], self.token(self.m)), ("vlastni", two, TOK["d"]))

    def test_removing_the_one_in_use_asks_what_next(self):
        one, two = self.two()
        self.server_add()
        for dalsi in ("", "nic", two):
            code, out = self.claude(self.m, {"remove": True, "id": two, "dalsi": dalsi})
            self.assertEqual((code, out["error"]), (400, workspace.JAK_DAL), dalsi)
        self.assertEqual(self.token(self.m), TOK["d"])
        self.claude(self.m, {"remove": True, "id": two, "dalsi": one})
        self.assertEqual(self.token(self.m), TOK["b"])
        self.claude(self.m, {"remove": True, "id": one, "dalsi": "server"})
        self.assertEqual((self.token(self.m), workspace.zdroj_predplatneho(self.m)), (TOK["a"], "server"))

    def test_removing_an_unused_one_asks_nothing_and_picks_nothing(self):
        one, two = self.two()
        self.server_add()
        self.claude(self.m, {"zdroj": "server"})
        self.assertEqual(self.claude(self.m, {"remove": True, "id": two})[0], 200)
        self.assertEqual(self.token(self.m), TOK["a"])
        code, out = self.claude(self.m, {"zdroj": "vlastni"})     # the remembered one is gone
        self.assertEqual(code, 400)
        self.assertEqual(self.token(self.m), TOK["a"])
        self.claude(self.m, {"activate": one})
        self.assertEqual(self.token(self.m), TOK["b"])

    def test_the_only_one_can_go_when_there_is_nothing_else(self):
        sid = workspace.save_predplatne(self.m, TOK["b"], "appka")
        self.assertEqual(self.claude(self.m, {"remove": True, "id": sid})[0], 200)
        self.assertEqual(self.token(self.m), "")

    def test_administrator_switches_between_the_server_and_each_personal_one(self):
        one, two = self.two()
        self.server_add()
        out = self.act(self.adm, akce="predplatne-zdroj", id=self.m["id"], zdroj="server")
        self.assertEqual(self.token(self.m), TOK["a"])
        self.assertEqual([it["label"] for it in out["predplatna"]], ["Max", "Pro"])
        out = self.act(self.adm, akce="predplatne-aktivovat", id=self.m["id"], id_predplatneho=one)
        self.assertEqual((out["zdroj"], self.token(self.m)), ("vlastni", TOK["b"]))
        with self.assertRaises(ValueError):
            self.act(self.adm, akce="predplatne-odebrat", id=self.m["id"], id_predplatneho=one)
        out2 = self.act(self.adm, akce="predplatne-odebrat", id=self.m["id"], id_predplatneho=one, dalsi=two)
        self.assertEqual(self.token(self.m), TOK["d"])
        self.assertNotIn("sk-ant", json.dumps([out, out2]))


class NoSilentFallback(Base):
    def test_installed_api_key_keeps_working(self):
        write_key(config.API_KEY_FILE, KEY)
        env = workspace.session_env(self.m)
        self.assertEqual(env["ANTHROPIC_API_KEY"], KEY)
        out = self.server_add()                        # a new subscription does not switch the server
        self.assertEqual(out["aktivni"], "api")
        self.assertEqual(workspace.session_env(self.m)["ANTHROPIC_API_KEY"], KEY)
        self.act(self.adm, akce="server-aktivovat", id_predplatneho=self.sid("A"))
        env = workspace.session_env(self.m)
        self.assertEqual((env.get("CLAUDE_CODE_OAUTH_TOKEN"), env.get("ANTHROPIC_API_KEY")), (TOK["a"], None))
        self.act(self.adm, akce="server-aktivovat", id_predplatneho="api")
        self.assertEqual(workspace.session_env(self.m)["ANTHROPIC_API_KEY"], KEY)
        self.assertNotIn(KEY, json.dumps(self.act(self.adm, akce="server-stav")))

    def test_removing_the_active_one(self):
        write_key(config.API_KEY_FILE, KEY)
        self.server_add("a")
        self.server_add("b")
        self.act(self.adm, akce="server-aktivovat", id_predplatneho=self.sid("A"))
        out = self.act(self.adm, akce="server-odebrat", id_predplatneho=self.sid("A"))
        self.assertEqual((out["aktivni"], out["stav"]), ("", "chybi"))
        env = workspace.session_env(self.m)
        self.assertFalse({"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"} & set(env))
        st = self.claude(self.m)[1]
        self.assertEqual((st["server_chybi"], st["server"]["stav"]), (True, "chybi"))
        self.assertIn("Nastavení → Předplatné", predplatna.stopka(self.m)["text"])
        self.claude(self.m, {"zdroj": "vlastni"})
        self.assertIsNone(predplatna.stopka(self.m))
        # even with the whole list gone the key does not silently come back
        self.act(self.adm, akce="server-odebrat", id_predplatneho=self.sid("B"))
        self.assertNotIn("ANTHROPIC_API_KEY", workspace.session_env(self.stats))

    def test_invalid_login(self):
        self.server_add()
        self.assertIsNone(predplatna.stopka(self.m))
        predplatna.LIMITY = predplatna._limity.Limity(fetch=lambda t: {"ok": False, "druh": "vyprselo"})
        self.assertEqual(self.act(self.adm, akce="server-stav")["stav"], "neplatne")
        self.assertIn("neplatí", predplatna.stopka(self.m)["text"])
        self.assertEqual(self.claude(self.m, query="?limity=1")[1]["server"]["stav"], "neplatne")
        self.assertEqual(self.token(self.m), TOK["a"])          # nothing else took its place

    def test_space_holds_only_claude_on_it(self):
        from hub import stopka
        st = {"predplatne": True, "do": 0, "text": "x"}
        self.assertTrue(stopka.plati_pro(st, "claude", TMP))
        self.assertFalse(stopka.plati_pro(st, "codex", TMP))


class RunningSpaces(Base):
    def spaces(self, *users):
        hubs = manager()
        hubs.procs = {u["id"]: FakeProc(u) for u in users}
        return hubs, [hubs.procs[u["id"]] for u in users]

    def test_changes_arrive_at_once(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        hubs, (member, own, ext) = self.spaces(self.m, self.own, self.ext)
        self.server_add("a", hubs=hubs)
        self.assertEqual((member.token, own.pushes, ext.pushes), (TOK["a"], 0, 0))
        self.server_add("b", hubs=hubs)
        self.assertEqual(member.pushes, 1)                     # nothing changed for anyone
        self.act(self.adm, hubs, akce="server-aktivovat", id_predplatneho=self.sid("B"))
        self.assertEqual(member.token, TOK["b"])
        self.claude(self.own, {"zdroj": "server"}, hubs=hubs)
        self.assertEqual(own.token, TOK["b"])
        self.act(self.adm, hubs, akce="predplatne-zdroj", id=self.own["id"], zdroj="vlastni")
        self.assertEqual(own.token, TOK["d"])
        self.act(self.adm, hubs, akce="vsichni-na-server")
        self.assertEqual(own.token, TOK["b"])
        self.act(self.adm, hubs, akce="server-odebrat", id_predplatneho=self.sid("B"))
        self.assertEqual((member.token, own.token), ("", ""))

    def test_change_from_the_command_line_within_a_minute(self):
        self.server_add("a")
        self.server_add("b")
        hubs, (member,) = self.spaces(self.m)
        with contextlib.redirect_stdout(io.StringIO()):
            args = admin.build_parser().parse_args(["predplatne", "use", "--server", "--id", self.sid("B")])
            args.func(self.a, args)
        hubs._dorovnej(member)
        self.assertEqual(member.token, TOK["b"])
        hubs._dorovnej(member)
        self.assertEqual(member.pushes, 1)

    def test_tab_without_a_conversation_moves_over_with_its_queue(self):
        from hub import core, fronta, restart, server as hub_server
        hub = hub_server.Hub()
        tab = mock.Mock(id=1, kind="project", agent="claude", path=TMP, model="", vault="", resume="",
                        chat_id="old-id", exited=False, uspany=False, started=time.time() - 600)
        tab.relaunch = lambda *a: setattr(tab, "chat_id", "new-id")
        hub.sessions = {1: tab}
        fronta._polozky[:] = []
        fronta._nacteno = True
        with mock.patch.object(fronta, "SOUBOR", os.path.join(TMP, "fronta.json")), \
                mock.patch.object(fronta, "_oznam"), \
                mock.patch.object(core, "transcript_for", return_value=""), \
                mock.patch.object(restart, "_resume_for", return_value=""), \
                mock.patch.object(hub, "_command_for", return_value=("", TMP, {})), \
                mock.patch.object(hub_server.threading, "Thread") as thread:
            fronta.pridej("old-id", "ahoj", "m1")
            hub.prenacti_chaty()
            thread.call_args.kwargs["target"]()
            self.assertEqual(fronta.cekajici_chaty(), {"new-id"})


def break_file(path, content='{"v": 2, "items": [{"id"'):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class NothingChangesSilently(Base):
    """Findings of the independent review: a source never changes by itself."""

    def tokens_file(self, name):
        return os.path.join(config.CLAUDE_TOKENS_DIR, name)

    def test_damaged_choices_keep_the_last_good_state_and_are_not_overwritten(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        self.server_add()
        self.claude(self.own, {"zdroj": "server"})
        self.claude(self.m, {"zdroj": "vlastni"})
        path = self.tokens_file("volby.json")
        for bad in ('{"5": {"zd', json.dumps({str(self.m["id"]): "server"})):
            break_file(path, bad)
            self.assertEqual((self.token(self.own), self.token(self.m)), (TOK["a"], ""))
            for who, form in ((self.stats, {"zdroj": "vlastni"}), (self.own, {"zdroj": "vlastni"})):
                code, out = self.claude(who, form)
                self.assertEqual((code, "volby.json" in out["error"]), (400, True))
            with self.assertRaises(ValueError):
                self.act(self.adm, akce="vsichni-na-server")
            self.assertIn("volby.json", self.claude(self.own)[1]["chyba"])
            self.assertEqual(read(path), bad)
        os.remove(path + ".dobra")                    # nothing to go by: nothing is assumed
        self.assertEqual((self.token(self.own), self.token(self.stats)), ("", ""))
        self.assertIn("volby.json", predplatna.stopka(self.stats)["text"])
        self.assertTrue(workspace.nezname(self.own))

    def test_damaged_personal_file_never_turns_into_the_server(self):
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        workspace.nastav_volbu(self.own, zdroj="")        # as after the upgrade: nothing written
        self.server_add()
        path = self.tokens_file("%d.json" % self.own["id"])
        hubs = manager()
        hubs.procs = {self.own["id"]: FakeProc(self.own)}
        self.assertEqual(self.token(self.own), TOK["d"])
        break_file(path)
        self.assertEqual(self.token(self.own), TOK["d"])              # the last good copy
        os.remove(path + ".dobra")
        self.assertEqual(self.token(self.own), "")
        self.assertEqual(workspace.volba(self.own)["zdroj"], "")
        hubs._dorovnej(hubs.procs[self.own["id"]])
        hubs.preved_prihlaseni(self.own)
        self.assertEqual(hubs.procs[self.own["id"]].pushes, 0)        # the running space keeps its login
        self.assertIsNotNone(predplatna.stopka(self.own))
        with self.assertRaises(ValueError):
            workspace.save_predplatne(self.own, TOK["b"], "appka")
        self.assertEqual(read(path), '{"v": 2, "items": [{"id"')

    def test_bulk_switch_needs_a_working_server_and_somebody_to_switch(self):
        with self.assertRaises(ValueError):                           # nothing on the server
            self.act(self.adm, akce="vsichni-na-server")
        workspace.save_predplatne(self.own, TOK["d"], "appka")
        self.server_add()
        self.act(self.adm, akce="server-odebrat", id_predplatneho=self.sid("A"))
        with self.assertRaises(ValueError):                           # nothing active
            self.act(self.adm, akce="vsichni-na-server")
        self.server_add("b")
        self.act(self.adm, akce="server-aktivovat", id_predplatneho=self.sid("B"))
        predplatna.LIMITY = predplatna._limity.Limity(fetch=lambda t: {"ok": False, "druh": "vyprselo"})
        with self.assertRaises(ValueError):                           # login refused
            self.act(self.adm, akce="vsichni-na-server")
        self.assertEqual(self.token(self.own), TOK["d"])
        predplatna.LIMITY = predplatna._limity.Limity(fetch=lambda t: dict(self.answer))
        self.assertEqual(self.act(self.adm, akce="vsichni-na-server")["prepnuto"], 1)
        with self.assertRaises(ValueError):                           # nobody left
            self.act(self.adm, akce="vsichni-na-server")

    def test_allowed_external_from_registration_keeps_the_weekly_limit(self):
        from gateway import registrace
        self.server_add()
        workspace.nastav_volbu(self.reg, povoleno=True, zdroj="server")
        limit = {"stopka": {"do": 0, "text": "limit"}}
        with mock.patch.object(self.a, "from_registration", return_value=True):
            self.assertEqual(self.token(self.reg), TOK["a"])
            self.assertIsNotNone(registrace.stopka(dict(limit), self.reg)["stopka"])
            workspace.save_predplatne(self.reg, TOK["d"], "appka")
            self.assertIsNone(registrace.stopka(dict(limit), self.reg)["stopka"])

    def login(self):
        hubs = manager()
        hubs.procs[self.adm["id"]] = FakeProc(self.adm)
        hubs.get = lambda user, evict=True: hubs.procs[user["id"]]
        workspace.save_predplatne(self.adm, TOK["b"], "appka")
        self.claude(self.adm, {"pridat": "start", "cil": "server"}, hubs=hubs)
        return hubs, hubs.procs[self.adm["id"]]

    def test_late_or_unknown_login_is_stored_nowhere(self):
        for lose in ("expired", "forgotten", "other run"):
            hubs, proc = self.login()
            proc.coded = True
            path = self.tokens_file("cekajici.json")
            if lose == "expired":
                later = time.time() + predplatna.CEKANI + 5
                with mock.patch.object(predplatna.time, "time", return_value=later):
                    out = self.claude(self.adm, query="?pridani=1", hubs=hubs)[1]
            else:
                if lose == "forgotten":
                    os.remove(path)
                else:
                    proc.run = "somethingelse"
                out = self.claude(self.adm, query="?pridani=1", hubs=hubs)[1]
            self.assertEqual(out["pridani"]["state"], "error", lose)
            self.assertEqual(workspace.server_predplatne()[0], [], lose)
            self.assertEqual([it["token"] for it in workspace.predplatna(self.adm)[0]], [TOK["b"]], lose)
            self.assertEqual(self.token(self.adm), TOK["b"], lose)

    def test_login_target_survives_a_gateway_restart(self):
        hubs, proc = self.login()
        proc.coded = True
        self.assertTrue(predplatna.ceka(self.adm)["server"])         # read from disk, not memory
        self.claude(self.adm, query="?pridani=1", hubs=hubs)
        self.assertEqual([it["token"] for it in workspace.server_predplatne()[0]], [TOK["c"]])

    def guest(self, guest, owner, hubs, form=None):
        h = Handler(self.a, guest, form, "/gw/pristup/predplatne", hubs)
        h._space_here = lambda user: (owner, "predplatne")
        h._owner_notice = lambda *a: None
        return h._gw_pristup_predplatne("POST" if form is not None else "GET", guest)

    def test_guest_cannot_see_or_finish_the_server_login(self):
        hubs, proc = self.login()
        code, out = self.guest(self.stats, self.adm, hubs)
        self.assertEqual((code, out["prihlaseni"]["url"], out["prihlaseni"]["state"]), (200, "", "idle"))
        for akce in ("kod", "zrusit", "prihlasit"):
            self.assertEqual(self.guest(self.stats, self.adm, hubs, {"akce": akce, "kod": "evil"})[0], 409)
        proc.coded = True
        self.guest(self.stats, self.adm, hubs)                       # polling collects nothing
        self.assertFalse(proc.picked)
        self.assertEqual(proc.code, "")

    def test_removed_api_key_stops_instead_of_using_the_login_in_the_space(self):
        write_key(config.API_KEY_FILE, KEY)
        path = os.path.join(workspace.home_for(self.m), ".claude")
        os.makedirs(path)
        self.assertEqual(workspace.session_env(self.stats)["ANTHROPIC_API_KEY"], KEY)
        with open(os.path.join(path, ".credentials.json.pred-predplatnym"), "w") as fh:
            fh.write("{}")
        workspace.nastav_volbu(self.m, zdroj="server")
        os.remove(config.API_KEY_FILE)
        for u in (self.m, self.stats):
            st = self.claude(u)[1]
            self.assertEqual((st["zdroj"], st["server_chybi"], st["mode"]), ("server", True, "zadne"))
            self.assertIn("nemá klíč", predplatna.stopka(u)["text"])
        self.assertIsNone(predplatna.stopka(self.adm))               # never set to the server

    def test_disconnect_needs_to_say_which_one(self):
        from hub import predplatne as hub_predplatne
        one = workspace.save_predplatne(self.m, TOK["b"], "appka")
        workspace.save_predplatne(self.m, TOK["d"], "appka")
        self.server_add()
        code, out = self.claude(self.m, {"remove": True})            # the older desktop app
        self.assertEqual((code, "aktualizuj" in out["error"]), (400, True))
        self.assertEqual((len(workspace.predplatna(self.m)[0]), self.token(self.m)), (2, TOK["d"]))
        sent = []

        def call(path, token="", payload=None, **kw):
            sent.append(payload)
            return {"aktivni": one}, "", ""
        with mock.patch.object(hub_predplatne.account, "_call", call):
            hub_predplatne.disconnect()
        self.assertEqual(sent[-1], {"remove": True, "id": one})
        with contextlib.redirect_stdout(io.StringIO()):
            args = admin.build_parser().parse_args(["predplatne", "remove", self.m["email"]])
            with self.assertRaises(ValueError):
                args.func(self.a, args)

    def test_members_do_not_see_the_name_of_the_server_subscription(self):
        self.act(self.adm, akce="server-pridat", token=TOK["a"], nazev="tajny-nazev")
        st = self.claude(self.m, query="?limity=1&cekat=2")[1]
        self.assertEqual(st["label"], "Předplatné serveru")
        self.assertNotIn("tajny-nazev", json.dumps(st))

    def test_damaged_server_list_is_not_added_to(self):
        self.server_add("a")
        path = self.tokens_file("server.json")
        break_file(path)
        self.assertEqual(self.token(self.m), TOK["a"])
        with self.assertRaises(ValueError):
            self.server_add("b")
        self.assertIn("server.json", self.act(self.adm, akce="server-stav")["chyba"])
        hubs = manager()
        hubs.get = lambda *a, **k: self.fail("no login may start")
        self.assertEqual(self.claude(self.adm, {"pridat": "start", "cil": "server"}, hubs=hubs)[0], 400)
        os.remove(path + ".dobra")
        self.assertEqual(self.token(self.m), "")
        self.assertIn("poškozená", predplatna.stopka(self.m)["text"])
        with self.assertRaises(ValueError):
            self.server_add("b")
        self.assertEqual(read(path), '{"v": 2, "items": [{"id"')

    def test_own_connected_on_the_older_version_stays_after_upgrading_again(self):
        self.server_add()
        workspace.save_predplatne(self.own, TOK["b"], "appka")
        for u in (self.m, self.own):
            self.claude(u, {"zdroj": "server"})
            # what the released version writes when somebody connects their own
            break_file(self.tokens_file("%d.json" % u["id"]),
                       json.dumps({"token": TOK["d"], "created": 1, "label": "appka"}))
            self.assertEqual((self.token(u), workspace.zdroj_predplatneho(u)), (TOK["d"], "vlastni"))
        sid = workspace.predplatna(self.m)[1]
        workspace.rename_predplatne(self.m, sid, "Moje")              # rewritten in the new shape
        self.assertEqual(self.token(self.m), TOK["d"])
        self.claude(self.own, {"zdroj": "server"})                    # an explicit choice still works
        self.assertEqual(self.token(self.own), TOK["a"])


class Secrets(Base):
    def test_token_in_no_response_and_no_log(self):
        hubs = manager()
        hubs.procs = {u["id"]: FakeProc(u) for u in (self.adm, self.m)}
        hubs.get = lambda user, evict=True: hubs.procs[user["id"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            print(json.dumps(self.server_add("a", hubs=hubs)))
            print(json.dumps(self.server_add("b", hubs=hubs)))
            print(json.dumps(self.act(self.adm, hubs, akce="server-aktivovat", id_predplatneho=self.sid("B"))))
            print(json.dumps(self.act(self.adm, hubs, akce="predplatne-stav", id=self.m["id"])))
            workspace.nastav_volbu(self.m, zdroj="vlastni")
            print(json.dumps(self.act(self.adm, hubs, akce="vsichni-na-server")))
            for u in (self.adm, self.m):
                for q in ("", "?limity=1&cekat=2"):
                    print(json.dumps(self.claude(u, query=q, hubs=hubs)))
            print(json.dumps(Handler(self.a, self.adm, hubs=hubs, path="/gw/tym")._gw_team("GET", self.adm)))
            print(json.dumps(spotreba.prehled(self.a.list())))
            for argv in (["predplatne", "status"], ["predplatne", "list", "--server"]):
                args = admin.build_parser().parse_args(argv)
                args.func(self.a, args)
        self.assertIn("server", out.getvalue())
        self.assertNotIn("sk-ant", out.getvalue())
        store = os.path.join(config.CLAUDE_TOKENS_DIR, "server.json")
        self.assertEqual(os.stat(store).st_mode & 0o777, 0o600)
        for root, _dirs, files in os.walk(TMP):
            for f in files:
                path = os.path.join(root, f)
                if path in (store, store + ".dobra"):          # the last good copy
                    self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
                    continue
                with open(path, "rb") as fh:
                    self.assertNotIn(b"sk-ant-oat01", fh.read(), path)


class Upgrade(unittest.TestCase):
    """Data written by the released version, read by this one and back again."""

    def setUp(self):
        reset()
        self.old = tempfile.mkdtemp(dir=TMP)
        tar = subprocess.run(["git", "-C", ROOT, "archive", RELEASED, "gateway", "hub"],
                             capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", self.old], input=tar, check=True)

    def released(self, code):
        prelude = ("from gateway import config, shared, workspace\n"
                   "from gateway.accounts import Accounts\n"
                   "a = Accounts(config.DB_PATH); shared.ACCOUNTS = a\n")
        env = {**os.environ, "PYTHONPATH": self.old}
        out = subprocess.run([sys.executable, "-c", prelude + code], cwd=self.old, env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.split()

    def test_upgrade_and_rollback(self):
        self.released(f"""
a.add('boss@firm.test', {HESLO!r}, role='admin'); a.add('own@firm.test', {HESLO!r}); a.add('new@firm.test', {HESLO!r})
workspace.save_predplatne(a.get('own@firm.test'), {TOK['d']!r}, 'appka')
""")
        a = Accounts(config.DB_PATH)
        self.addCleanup(a.db.close)
        shared.ACCOUNTS = a
        own, new = a.get("own@firm.test"), a.get("new@firm.test")
        token = lambda u: workspace.session_env(u).get("CLAUDE_CODE_OAUTH_TOKEN", "")   # noqa: E731
        self.assertEqual((token(own), token(new)), (TOK["d"], ""))          # nothing changes by itself
        tym.act(a, a.get("boss@firm.test"), {"akce": "server-pridat", "token": TOK["a"]})
        self.assertEqual((token(own), token(new)), (TOK["d"], TOK["a"]))
        workspace.nastav_volbu(own, zdroj="server")
        self.assertEqual(token(own), TOK["a"])
        # rollback: the released version ignores the server's list and finds its own data
        out = self.released("""
for e in ('own@firm.test', 'new@firm.test'):
    print(workspace.session_env(a.get(e)).get('CLAUDE_CODE_OAUTH_TOKEN', '-'))
""")
        self.assertEqual(out, [TOK["d"], "-"])
        self.assertEqual(token(own), TOK["a"])                              # and forward again


if __name__ == "__main__":
    unittest.main()
