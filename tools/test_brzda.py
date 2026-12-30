#!/usr/bin/env python3
"""The brake on a shared Claude subscription: the curve, who it applies to, and
that a held message waits in the queue and is delivered exactly once.

    python3 tools/test_brzda.py
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-brzda-")
os.environ["HOME"] = TMP
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")

from gateway import brzda, budik, predplatna, shared, tym, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402
from hub import core, fronta, naplanovane, restart, stopka  # noqa: E402
from hub import server as hub_server  # noqa: E402

H5, D7 = 5 * 3600, 7 * 86400
TOK = "sk-ant-oat01-" + "a" * 90


def limit(pct, left, key="session", age=0):
    iso = datetime.fromtimestamp(time.time() + left, timezone.utc).isoformat()
    return {"ok": True, "cas": time.time() - age, key: {"pct": pct, "resets": iso}}


class Curve(unittest.TestCase):
    def test_points_and_between(self):
        for hours, pct in ((5, 50), (4.5, 50), (4, 50), (3.5, 62.5), (3, 75), (2, 90), (1, 95),
                           (0.5, 98), (0.25, 99), (1 / 12, 99.5), (0, 99.5), (1.5, 92.5)):
            self.assertAlmostEqual(brzda.povoleno(hours * 3600, H5), pct, msg=hours)

    def test_week_has_the_same_shape(self):
        for share in (1, 0.8, 0.6, 0.4, 0.2, 0.1, 0.01):
            self.assertAlmostEqual(brzda.povoleno(share * D7, D7), brzda.povoleno(share * H5, H5))

    def test_wait_ends_where_the_curve_reaches_usage(self):
        for usage in (51, 62.5, 80, 93, 99.2):
            left = 4.5 * 3600
            wait = brzda.cekat_s(usage, left, H5)
            self.assertGreater(wait, 0)
            self.assertAlmostEqual(brzda.povoleno(left - wait, H5), usage, places=5)
        self.assertEqual(brzda.cekat_s(50, 4.5 * 3600, H5), 0)
        self.assertEqual(brzda.cekat_s(100, 1234, H5), 1234)      # only the reset helps

    def test_missing_or_stale_data_never_blocks(self):
        self.assertIsNotNone(brzda.vyhodnot(limit(80, 4 * 3600)))
        self.assertIsNone(brzda.vyhodnot(limit(40, 4 * 3600)))
        for data in (None, {}, {"ok": False, "cas": time.time()}, limit(99, 4 * 3600, age=3600),
                     limit(99, -10), {"ok": True, "cas": time.time(), "session": None}):
            self.assertIsNone(brzda.vyhodnot(data), data)
        self.assertEqual(brzda.vyhodnot(limit(70, 6 * 86400, "week"))["okno"], "týdenního")


class Who(unittest.TestCase):
    def setUp(self):
        self.a = Accounts(os.path.join(TMP, f"a-{self.id().rsplit('.', 1)[-1]}.db"))
        shared.ACCOUNTS = self.a
        for email, role in (("o@x.test", "admin"), ("member@x.test", "user"), ("solo@x.test", "user")):
            self.a.add(email, "heslo-heslo-1", role=role)
        self.o, self.member, self.solo = (self.a.get(e + "@x.test") for e in ("o", "member", "solo"))
        for u in (self.o, self.member, self.solo):
            workspace.zapomen_predplatna(u)
        workspace.save_predplatne(workspace.SERVER, TOK, "test")
        workspace.save_predplatne(self.solo, "sk-ant-oat01-" + "b" * 90, "test")
        with contextlib.suppress(FileNotFoundError):
            os.remove(brzda._cesta())
        mock.patch.object(predplatna.LIMITY, "zjisti",
                          return_value=({"brzda": limit(80, 4 * 3600)}, False)).start()
        self.addCleanup(mock.patch.stopall)

    def test_off_by_default_and_only_the_server_subscription(self):
        self.assertIsNone(brzda.stopka(self.member))
        tym.act(self.a, self.o, {"akce": "brzda", "zapnout": True})
        for user in (self.o, self.member):
            st = brzda.stopka(user)
            self.assertIn("Další zpráva půjde za", st["text"])
            self.assertIn("přepnout na Moje osobní", st["text"])
            self.assertGreater(st["do"], time.time())
        self.assertIsNone(brzda.stopka(self.solo))
        workspace.nastav_volbu(self.member, zdroj="vlastni")       # switched to their own
        self.assertIsNone(brzda.stopka(self.member))
        with self.assertRaises(PermissionError):
            tym.act(self.a, self.solo, {"akce": "brzda", "zapnout": False})


class ForWhom(unittest.TestCase):
    """The brake per person: only the chosen accounts are held."""

    def setUp(self):
        Who.setUp(self)

    def chosen(self, *users, by=None, hubs=None):
        return tym.act(self.a, by or self.o, {"akce": "brzda", "zapnout": True, "pro": "vybrane",
                                               "ucty": [u["id"] for u in users]}, hubs)

    def test_only_the_chosen_are_held_and_told_why(self):
        out = self.chosen(self.member)
        self.assertEqual((out["brzda_pro"], out["brzda_ucty"]), ("vybrane", [self.member["id"]]))
        self.assertIn("nastavená pro tvůj účet", brzda.stopka(self.member)["text"])
        self.assertIsNone(brzda.stopka(self.o))
        tym.act(self.a, self.o, {"akce": "brzda", "zapnout": False})
        self.assertEqual((brzda.stopka(self.member), brzda.pro_koho()), (None, "vybrane"))
        tym.act(self.a, self.o, {"akce": "brzda", "zapnout": True, "pro": "vsichni"})
        self.assertIsNotNone(brzda.stopka(self.o))

    def test_nobody_ticked_unknown_account_and_not_an_administrator(self):
        self.chosen(self.member)
        for ids in ([], [999]):
            with self.assertRaises(ValueError):
                tym.act(self.a, self.o, {"akce": "brzda", "pro": "vybrane", "ucty": ids})
        with self.assertRaises(PermissionError):
            self.chosen(self.solo, by=self.solo)
        self.assertEqual(tym.stav_brzdy(self.a)["brzda_ucty"], [self.member["id"]])

    def test_new_accounts_are_not_added_and_deleted_ones_leave(self):
        self.chosen(self.member, self.o)
        self.a.add("new@x.test", "heslo-heslo-1")
        self.assertIsNone(brzda.stopka(self.a.get("new@x.test")))
        self.a.remove("member@x.test")
        workspace.zapomen_predplatna(self.member)
        self.a.add("again@x.test", "heslo-heslo-1")
        self.assertEqual(tym.stav_brzdy(self.a)["brzda_ucty"], [self.o["id"]])
        self.assertFalse(brzda.vybrany({"id": self.o["id"], "email": "else@x.test"}))   # reused id

    def test_the_curve_counts_the_whole_server_subscription(self):
        self.chosen(self.member)
        brzda.stopka(self.member)
        self.assertEqual(predplatna.LIMITY.zjisti.call_args.args[0], {"brzda": TOK})

    def test_damaged_settings_keep_the_last_state(self):
        self.chosen(self.member)
        brzda.zapnuta()
        with open(brzda._cesta(), "w") as fh:
            fh.write('{"zapn')
        self.assertIsNotNone(brzda.stopka(self.member))
        with self.assertRaises(ValueError):
            tym.act(self.a, self.o, {"akce": "brzda", "zapnout": False})
        os.remove(brzda._cesta())

    def test_command_line(self):
        from gateway import admin
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for argv in (["brzda", "zapnout"], ["brzda", "pro", "member@x.test"]):
                args = admin.build_parser().parse_args(argv)
                args.func(self.a, args)
        self.assertIn("[x]", out.getvalue())
        self.assertEqual((brzda.vybrany(self.member), brzda.vybrany(self.o)), (True, False))
        args = admin.build_parser().parse_args(["brzda", "pro", "vybrane"])
        with self.assertRaises(ValueError):
            args.func(self.a, args)

    def test_change_reaches_running_spaces_and_releases_once(self):
        from gateway import server
        from hub import predplatne
        with mock.patch.object(server.threading, "Thread"):
            hubs = server.HubManager("none", 10, 1800)
        procs = {u["id"]: mock.Mock(user=u, uid=u["id"], brzda_mark=brzda.znacka(), auth_mark="", auth_pokus="")
                 for u in (self.member, self.o)}
        hubs.procs = procs
        told = []

        def post(proc, name, payload, timeout=20):
            told.append((proc.uid, payload["action"]))
            return predplatne.host_action(payload["action"], payload)
        with mock.patch.object(server, "hub_post", post):
            self.chosen(self.member, hubs=hubs)
            self.assertEqual(sorted(told), sorted((u, "stopka") for u in procs))

        # the space: held from a cached answer, told to ask again, sends once
        fronta._polozky[:] = []
        fronta._nacteno = True
        written = []
        for obj, name, value in (
                (fronta, "SOUBOR", os.path.join(TMP, "fronta-pro.json")), (core, "TEST_MODE", False),
                (core, "on_gateway", lambda: True), (core, "transcript_for", lambda s: ""),
                (fronta, "_session", lambda c: Session()), (fronta, "_pripraven", lambda s, c: True),
                (fronta, "_napis", lambda s, t: written.append(t)), (fronta, "_oznam", lambda *a, **k: None),
                (fronta, "_v_prepisu", lambda c, p: False),
                (stopka, "_z_brany", lambda: {"stopka": brzda.stopka(self.member)})):
            mock.patch.object(obj, name, value).start()
        stopka._cache.update(t=0.0, data=None)
        fronta.pridej("c1", "ahoj", "m1")
        fronta._krok()
        tym.act(self.a, self.o, {"akce": "brzda", "pro": "vybrane", "ucty": [self.o["id"]]})
        fronta._krok()
        self.assertEqual(written, [])                               # still the old answer
        self.assertTrue(predplatne.host_action("stopka", {})["ok"])
        self.assertTrue(fronta._probud.is_set())
        for _ in range(3):
            fronta._krok()
        self.assertEqual(written, ["ahoj"])


class Session:
    id, kind, exited, uspany, resume, chat_id = 1, "project", False, False, "", "c1"


class Queue(unittest.TestCase):
    def setUp(self):
        fronta._polozky[:] = []
        fronta._nacteno = True
        fronta.SOUBOR = os.path.join(TMP, "fronta.json")
        self.block = {"brzda": True, "text": "brzda", "do": time.time() + 60}
        self.written = []
        for name, value in (("_session", lambda c: Session()), ("_pripraven", lambda s, c: True),
                            ("_napis", lambda s, t: self.written.append(t)), ("_v_prepisu", lambda c, p: False),
                            ("_oznam", lambda *a, **k: None)):
            mock.patch.object(fronta, name, value).start()
        mock.patch.object(fronta.core, "transcript_for", return_value="").start()
        mock.patch.object(stopka, "zablokovano", lambda cerstve=False: self.block).start()
        self.addCleanup(mock.patch.stopall)

    def test_held_then_sent_exactly_once(self):
        self.assertTrue(fronta.podrz("c1", "ahoj"))
        fronta.ihned("c1", fronta.seznam("c1")[0]["id"])
        for _ in range(3):
            fronta._krok()
        self.assertEqual((self.written, fronta.seznam("c1")[0]["stav"]), ([], "ceka"))
        self.block = None
        for _ in range(3):
            fronta._krok()
        self.assertEqual(self.written, ["ahoj"])
        self.assertFalse(fronta.podrz("c1", "dál"))

    def test_expired_brake_does_not_block(self):
        mock.patch.stopall()
        with mock.patch.object(stopka, "stav", return_value={"stopka": {**self.block, "do": time.time() - 1}}):
            self.assertIsNone(stopka.zablokovano())

    def test_scheduled_task_waits(self):
        task = {"id": "u1", "zadani": "x", "nazev": "x"}
        with mock.patch.object(naplanovane, "_nacti", return_value=[task]):
            self.assertRaises(naplanovane.Pockat, naplanovane.spust, "u1", mock.Mock(sessions={}))

    def test_only_claude_on_the_subscription_is_held(self):
        project = os.path.join(TMP, "own-key")
        os.makedirs(os.path.join(project, ".claude"), exist_ok=True)
        with open(os.path.join(project, ".claude", "settings.json"), "w") as fh:
            json.dump({"apiKeyHelper": "print-key"}, fh)
        for agent, path, held in (("", "", True), ("claude", "", True), ("codex", "", False),
                                  ("claude", project, False)):
            self.assertEqual(stopka.plati_pro(self.block, agent, path), held, (agent, path))
            weekly = {"text": "weekly stop"}
            self.assertTrue(stopka.plati_pro(weekly, agent, path))
        codex = type("Codex", (Session,), {"agent": "codex"})
        mock.patch.object(fronta, "_session", lambda c: codex()).start()
        self.assertFalse(fronta.podrz("c1", "direct"))
        fronta.pridej("c1", "queued", "q1")
        fronta._krok()
        self.assertEqual(self.written, ["queued"])

    def test_window_learns_that_a_message_waits_for_the_brake(self):
        told = []
        mock.patch.object(fronta, "_oznam", lambda s, p, stav, text=None: told.append((stav, p.get("brzda")))).start()
        fronta.pridej("c1", "ahoj", "m1")
        fronta._krok()
        fronta._krok()
        self.assertEqual(told, [("brzda", int(self.block["do"]))])
        self.assertEqual(fronta.seznam("c1")[0]["brzda"], int(self.block["do"]))
        self.block = None
        fronta._krok()
        self.assertEqual([t[0] for t in told], ["brzda", "ceka", "odeslano"])
        self.assertNotIn("brzda", fronta.seznam("c1")[0])

    def test_held_message_does_not_keep_the_space_awake(self):
        fronta.pridej("c1", "ahoj", "m1")
        self.assertEqual(fronta.ceka_na_doruceni(), 0)
        self.block = None
        self.assertEqual(fronta.ceka_na_doruceni(), 1)
        mock.patch.object(fronta, "_session", lambda c: None).start()     # its tab was closed
        self.assertEqual(fronta.ceka_na_doruceni(), 0)


class Restarted(unittest.TestCase):
    """A message of a brand-new chat survives the restart of its space."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=TMP)
        fronta._polozky[:] = []
        fronta._pauza.clear()
        fronta._nacteno = True
        self.block = {"brzda": True, "text": "brzda", "do": time.time() + 600}
        self.written, self.opened = [], []
        for obj, name, value in (
                (fronta, "SOUBOR", os.path.join(self.tmp, "fronta.json")),
                (restart, "STATE_PATH", os.path.join(self.tmp, "restore.json")),
                (core, "TEST_MODE", False),
                (core, "transcript_for", lambda s: ""),
                (stopka, "zablokovano", lambda cerstve=False: self.block),
                (fronta, "_pripraven", lambda s, c: True),
                (fronta, "_napis", lambda s, t: self.written.append((s.chat_id, t))),
                (fronta, "_oznam", lambda *a, **k: None),
                (fronta, "_v_prepisu", lambda c, p: False)):
            mock.patch.object(obj, name, value).start()
        self.addCleanup(mock.patch.stopall)

    def tab(self, chat):
        return mock.Mock(id=1, kind="project", path=self.tmp, title="New", agent="claude", model="",
                         vault="", resume="", chat_id=chat, exited=False, uspany=False, started=time.time())

    def test_new_chat_message_survives_and_goes_once(self):
        old = hub_server.Hub()
        old.sessions = {1: self.tab("old-id")}
        mock.patch.object(hub_server, "HUB", old).start()
        fronta.pridej("old-id", "ahoj", "m1")
        self.assertEqual(restart.snapshot(old, "uspani"), 1)

        # a new process: memory gone, the queue and the tabs come from disk
        fronta._polozky[:] = []
        fronta._nacteno = False
        mock.patch.object(restart, "_TAKEN", False).start()
        new = hub_server.Hub()

        def opened(kind, path, title, cols, rows, **kw):
            self.opened.append(kw["resume"])
            new.sessions[1] = session = self.tab("new-id")
            return session
        new.open = opened
        hub_server.HUB = new
        mock.patch.object(hub_server.account, "zamceno", return_value=False).start()   # přihlášený k serveru
        self.assertEqual(new.obnov_pro_frontu(), 1)
        self.assertEqual(new.obnov_pro_frontu(), 0)
        for _ in range(2):
            fronta._krok()
        self.assertEqual(self.written, [])
        self.block = None
        for _ in range(3):
            fronta._krok()
        self.assertEqual(self.written, [("new-id", "ahoj")])
        self.assertEqual(self.opened, [""])

    def test_sleeping_new_chat_keeps_its_message(self):
        hub = hub_server.Hub()
        session = self.tab("old-id")
        session.uspany_chat = ""
        session.relaunch = lambda *a: setattr(session, "chat_id", "new-id")
        fronta.pridej("old-id", "ahoj", "m1")
        with mock.patch.object(hub, "_command_for", return_value=("", "", {})):
            hub.probud(session)
        self.assertEqual(fronta.cekajici_chaty(), {"new-id"})


class Waking(unittest.TestCase):
    """The gateway wakes a sleeping space once what waits in it may go."""

    def setUp(self):
        self.now = dt.datetime.now()
        self.home = tempfile.mkdtemp(dir=TMP)
        os.makedirs(os.path.join(self.home, ".claude"))
        self.hubs = mock.Mock(running=mock.Mock(return_value=False))
        self.accounts = mock.Mock()
        self.accounts.list.return_value = [{"id": 1}]
        self.accounts.by_id.return_value = {"id": 1}
        mock.patch.object(workspace, "home_for", lambda u: self.home).start()
        self.addCleanup(mock.patch.stopall)
        self.state = [set(), {}, {}]
        self.blocked = True

    def write(self, name, data):
        with open(os.path.join(self.home, ".claude", name), "w") as fh:
            json.dump(data, fh)

    def check(self, later=0):
        woken, last, tries = self.state
        return budik.check(self.accounts, self.hubs, woken, last, self.now + dt.timedelta(seconds=later),
                           tries=tries, blocked=lambda u: self.blocked)

    def test_queued_message(self):
        msg = {"id": "m1", "chat": "c1", "text": "x", "ts": self.now.timestamp() * 1000,
               "stav": "ceka", "typed": 0}
        self.write("hub-fronta.json", {"zpravy": [msg], "pauza": []})
        self.write("hub-restore.json", {"at": self.now.timestamp(), "duvod": "uspani",
                                        "tabs": [{"resume": "", "chat": "c1"}]})
        self.assertEqual(self.check(), [])
        self.blocked = False
        self.assertEqual(self.check(), [1])
        self.hubs.get.assert_called_with({"id": 1}, evict=False)
        self.assertEqual(self.check(60), [])                      # not every minute
        for n in range(1, 6):
            self.check(n * budik.AGAIN_S)
        self.assertEqual(self.hubs.get.call_count, budik.TRIES)   # nor for ever
        self.blocked = True
        self.check(7 * budik.AGAIN_S)
        self.blocked = False
        self.assertEqual(self.check(8 * budik.AGAIN_S), [1])      # a new wait, a new wake-up
        self.write("hub-restore.json", {"at": self.now.timestamp(), "tabs": []})
        self.assertEqual(self.check(10 * budik.AGAIN_S), [])      # its tab was closed

    def test_scheduled_task_older_than_twelve_hours(self):
        term = (self.now - dt.timedelta(hours=20)).replace(second=0, microsecond=0)
        task = {"id": "u1", "nazev": "x", "zapnuto": True, "od": int(term.timestamp()) - 60,
                "kdy": {"typ": "denne", "cas": term.strftime("%H:%M")}}
        mock.patch.object(naplanovane, "soubor", lambda: os.path.join(self.home, ".claude", "hub-naplanovane.json")).start()
        self.write("hub-naplanovane.json", {"ulohy": [dict(task)]})
        naplanovane._oznac_cekani("u1")
        self.assertEqual(naplanovane._splatne(self.now), ["u1"])
        self.assertEqual(self.check(), [])                        # still braked
        self.blocked = False
        self.assertEqual(self.check(), [1])
        self.write("hub-naplanovane.json", {"ulohy": [task]})     # not held by the brake: dropped
        self.assertEqual(naplanovane._splatne(self.now), [])


if __name__ == "__main__":
    unittest.main()
