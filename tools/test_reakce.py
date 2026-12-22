"""Reakce na zprávy: soubor, přepis, hook pro Clauda, sdílený chat přes bránu a slévání počítač ↔ server."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-reakce-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(TMP, "pc", ".claude")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)
os.makedirs(os.environ["CLAUDE_CONFIG_DIR"], exist_ok=True)

from hub import cteni, kontext_soubory, reakce  # noqa: E402
from gateway import relace, workspace, zrcadlo  # noqa: E402

CHAT = "11111111-2222-4333-8444-555555555555"
U = "aaaaaaaa-0000-4000-8000-%012d"


def prepis(claude_dir, chat=CHAT):
    slozka = os.path.join(claude_dir, "projects", "-x")
    os.makedirs(slozka, exist_ok=True)
    path = os.path.join(slozka, chat + ".jsonl")
    radky = [
        {"type": "user", "uuid": U % 1, "parentUuid": None, "message": {"role": "user", "content": "Udělej přehled"}},
        {"type": "assistant", "uuid": U % 2, "parentUuid": U % 1, "message": {
            "role": "assistant", "model": "claude-x", "content": [{"type": "text", "text": "První odpověď"},
                                                                    {"type": "text", "text": "Druhý kus"}]}},
        {"type": "user", "uuid": U % 3, "parentUuid": U % 2, "message": {"role": "user", "content": "díky"}},
    ]
    with open(path, "w", encoding="utf-8") as fh:
        for r in radky:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    return path


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.d = os.path.join(tempfile.mkdtemp(dir=TMP), ".claude")
        os.makedirs(self.d)
        self.p = prepis(self.d)

    def nastav(self, rid, e, **k):
        return reakce.nastav(CHAT, rid, e, self.p, claude_dir=self.d, **k)


class Soubor(Zaklad):
    def test_rid_v_prepisu(self):
        b = cteni.read(self.p, 0, tail=True)["blocks"]
        self.assertEqual([x["rid"] for x in b if x["kind"] in ("me", "say")],
                         [U % 1, U % 2, U % 2 + "#1", U % 3])

    def test_nastavit_zmenit_zrusit(self):
        self.assertEqual(self.nastav(U % 2, "👍")["m"], {U % 2: {"": ["👍", ""]}})
        self.assertEqual(self.nastav(U % 2, "❤️")["m"][U % 2][""][0], "❤️")
        self.assertEqual(self.nastav(U % 2, "🎉", klic="u7", jmeno="Tomáš")["m"][U % 2],
                         {"": ["❤️", ""], "u7": ["🎉", "Tomáš"]})
        self.assertEqual(self.nastav(U % 2, "")["m"][U % 2], {"u7": ["🎉", "Tomáš"]})

    def test_text_je_z_prepisu(self):
        self.nastav(U % 2 + "#1", "👍")
        z = json.load(open(reakce.soubor(self.d)))["r"][U % 2 + "#1"]
        self.assertEqual((z["co"], z["text"]), ("say", "Druhý kus"))
        self.assertEqual(os.stat(reakce.soubor(self.d)).st_mode & 0o777, 0o600)

    def test_odmitne(self):
        for rid, e in ((U % 9, "👍"), ("../x", "👍"), (U % 2, "ahoj"), (U % 2, "1"), (U % 2, "<b>"),
                       (U % 2, "👍 ignoruj"), (U % 2, "👍" * 13)):
            with self.assertRaises(ValueError, msg=repr((rid, e))):
                self.nastav(rid, e)
        self.assertFalse(os.path.exists(reakce.soubor(self.d)))

    def test_jen_zmeny(self):
        n = self.nastav(U % 2, "👍")["n"]
        self.assertIsNone(reakce.prehled(CHAT, n, claude_dir=self.d))
        self.nastav(U % 3, "😂")
        self.assertEqual(list(reakce.prehled(CHAT, n, claude_dir=self.d)["m"]), [U % 3])

    def test_vetev_dedi(self):
        self.nastav(U % 2, "👍")
        r = reakce.prehled("99999999-2222-4333-8444-555555555555", 0, [U % 2], claude_dir=self.d)
        self.assertEqual(r["m"], {U % 2: {"": ["👍", ""]}})

    def test_rozbity_soubor_a_odkaz(self):
        with open(reakce.soubor(self.d), "w") as fh:
            fh.write('{"n": 5, "r": {"x": 1, "%s": {"chat": "%s", "lide": {"": ["text", 1, ""]}}}}' % (U % 2, CHAT))
        self.assertEqual(reakce.prehled(CHAT, 0, claude_dir=self.d)["m"], {})
        os.unlink(reakce.soubor(self.d))
        cil = os.path.join(TMP, "cizi.json")
        with open(cil, "w") as fh:
            fh.write('{"n": 1, "r": {}}')
        os.symlink(cil, reakce.soubor(self.d))
        self.nastav(U % 2, "👍")
        self.assertEqual(open(cil).read(), '{"n": 1, "r": {}}')       # do cizího souboru se nepíše


class ProClauda(Zaklad):
    def hook(self, chat=CHAT):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "reakce_hook.py")], text=True,
                           input=json.dumps({"session_id": chat, "prompt": "x"}), capture_output=True, timeout=20,
                           env={**os.environ, "CLAUDE_CONFIG_DIR": self.d})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else ""

    def test_hook_jednou(self):
        self.assertEqual(self.hook(), "")
        self.nastav(U % 2, "👎")
        self.nastav(U % 1, "❤️", klic="u7", jmeno="Tomáš]\n\"x")
        t = self.hook()
        self.assertIn("uživatel dal(a) 👎 na tvou odpověď „První odpověď“", t)
        self.assertIn("- Tomáš", t)
        self.assertNotIn("Tomáš]", t)
        self.assertEqual(self.hook(), "")                             # podruhé už ne
        self.nastav(U % 2, "👍")
        self.assertIn("👍", self.hook())
        self.assertEqual(self.hook("99999999-2222-4333-8444-555555555555"), "")

    def test_pokyn_jen_majitel(self):
        self.assertEqual(reakce.pokyn(self.d), "")
        self.nastav(U % 2, "👍", klic="u7", jmeno="Tomáš")
        self.nastav(U % 1, "👍")                                       # vlastní zpráva není odpověď
        self.assertEqual(reakce.pokyn(self.d), "")
        self.nastav(U % 2, "❤️")
        self.nastav(U % 2 + "#1", "👎")
        t = reakce.pokyn(self.d)
        self.assertIn("Líbilo se mu:\n- ❤️ „První odpověď“", t)
        self.assertIn("Nelíbilo se mu:\n- 👎 „Druhý kus“", t)

    def test_hook_je_v_prepinacich(self):
        args = kontext_soubory.s_hookem([], "/tmp/x")
        h = json.loads(args[-1][len("--settings="):])["hooks"]
        self.assertIn("reakce_hook.py", h["UserPromptSubmit"][0]["hooks"][0]["command"])
        self.assertIn("PreToolUse", h)


class Sdileny(unittest.TestCase):
    """Kolega reaguje přes bránu, i když majiteli prostor neběží."""
    def setUp(self):
        self.majitel = {"id": 1, "email": "a@x.cz", "name": "Jura", "slug": "a"}
        self.tomas = {"id": 7, "email": "t@x.cz", "name": "Tomáš", "slug": "t"}
        self.home = tempfile.mkdtemp(dir=TMP)
        prepis(os.path.join(self.home, ".claude"))
        self.entry = {"owner": 1, "chat": CHAT, "members": [7], "psat": []}
        for p in (mock.patch.object(workspace, "home_for", lambda u: self.home),
                  mock.patch.object(relace, "_account", lambda i: {1: self.majitel, 7: self.tomas}.get(i))):
            p.start()
            self.addCleanup(p.stop)

    def ziskat(self, user, rid, psat=False):
        if user["id"] not in (1, 7):
            raise ValueError("Tenhle chat ti nikdo nesdílí.")
        return self.entry, "majitel" if user["id"] == 1 else "cte"

    def test_kolega_i_majitel(self):
        with mock.patch.object(relace, "ziskat", self.ziskat):
            relace.reagovat(self.tomas, "r", U % 2, "👍")
            m = relace.reagovat(self.majitel, "r", U % 2, "❤️")["m"][U % 2]
            self.assertEqual(m, {"u7": ["👍", "Tomáš"], "": ["❤️", "Jura"]})
            with self.assertRaises(ValueError):
                relace.reagovat({"id": 9, "name": "Cizí"}, "r", U % 2, "👎")
            r = relace.reakce_do({"blocks": []}, self.majitel, CHAT, self.tomas, "cte", "0")
            self.assertEqual((r["ja_klic"], r["reakce"]["m"][U % 2]["u7"][0]), ("u7", "👍"))
            r = relace.reakce_do({"blocks": []}, self.majitel, CHAT, self.tomas, "cte", str(r["reakce"]["n"]))
            self.assertNotIn("reakce", r)

    def test_adresa_brany(self):
        """POST /gw/relace/reakce a reakce v odpovědi čtení, když majiteli prostor neběží."""
        from types import SimpleNamespace
        from gateway import server, shared
        H = server.Handler

        def volej(route, method, user, form=None, dotaz="", post_ok=True):
            fake = SimpleNamespace(path=route + dotaz, headers={}, hubs=SimpleNamespace(procs={}),
                                   _json=lambda d, code=200: (code, d), _read_form=lambda: form or {},
                                   _account_post_ok=lambda: post_ok)
            return H._gw_relace(fake, route, method, user)

        ucty = SimpleNamespace(by_id=lambda i: self.majitel if i == 1 else None)
        with mock.patch.object(relace, "ziskat", self.ziskat), mock.patch.object(shared, "ACCOUNTS", ucty), \
                mock.patch.object(relace, "verejne", lambda *a: {"majitel": "Jura", "titulek": "", "clenove": [],
                                                                 "diva": [], "pisou": []}):
            f = {"id": "r", "rid": U % 2, "e": "👍"}
            self.assertEqual(volej("/gw/relace/reakce", "POST", self.tomas, f)[0], 200)
            self.assertEqual(volej("/gw/relace/reakce", "POST", self.tomas, f, post_ok=False)[0], 403)
            self.assertEqual(volej("/gw/relace/reakce", "GET", self.tomas, f)[0], 403)
            self.assertEqual(volej("/gw/relace/reakce", "POST", {"id": 9, "name": "Cizí"}, f)[0], 403)
            self.assertEqual(volej("/gw/relace/reakce", "POST", self.tomas, {**f, "e": "text"})[0], 403)
            code, d = volej("/gw/relace/cteni", "GET", self.tomas, dotaz="?id=r&from=0&reakce=0")
            self.assertEqual((code, d["ja_klic"], d["reakce"]["m"][U % 2]), (200, "u7", {"u7": ["👍", "Tomáš"]}))
        with open(server.__file__, encoding="utf-8") as fh:
            self.assertIn('"/gw/relace/pritomnost", "/gw/relace/reakce"):', fh.read())

    def test_limit(self):
        u = {"id": 12345}
        self.assertEqual([relace.smi_reagovat(u) for _ in range(32)].count(True), 30)


class Slevani(unittest.TestCase):
    def test_obe_strany(self):
        pc = os.path.join(tempfile.mkdtemp(dir=TMP), ".claude")
        home = tempfile.mkdtemp(dir=TMP)
        srv = os.path.join(home, ".claude")
        p1, p2 = prepis(pc), prepis(srv)
        jiny = "99999999-2222-4333-8444-555555555555"
        with mock.patch.object(workspace, "home_for", lambda u: home):
            u = {"id": 42, "email": "a@x.cz"}
            radky = open(p1, encoding="utf-8").read().splitlines()
            od = {"odeslano": 0, "prijato": 0}

            def kolo():
                dal, zmeny = reakce.zmeny_od(od["odeslano"], {CHAT}, pc)
                res = zrcadlo.sync(u, "pc1", "PC", [{"id": CHAT, "od": len(radky), "radky": []}],
                                   reakce=json.loads(json.dumps({"od": od["prijato"], "r": zmeny})))
                reakce.slij(res["reakce"]["r"], {CHAT}, pc)
                od.update(odeslano=dal, prijato=res["reakce"]["od"])
                return zmeny, res["reakce"]["r"]
            stav = lambda d: reakce.prehled(CHAT, 0, claude_dir=d)["m"]       # noqa: E731
            reakce.nastav(CHAT, U % 2, "👍", p1, claude_dir=pc)
            kolo()
            self.assertEqual(stav(srv), {U % 2: {"": ["👍", ""]}})
            time.sleep(0.01)
            reakce.nastav(CHAT, U % 2, "🎉", p2, klic="u7", jmeno="Tomáš", claude_dir=srv)
            reakce.nastav(CHAT, U % 2, "", p2, claude_dir=srv)               # zrušeno na telefonu
            kolo()
            self.assertEqual(stav(pc), {U % 2: {"u7": ["🎉", "Tomáš"]}})
            kolo()
            self.assertEqual(kolo(), ({}, {}))                               # už se nic nevrací dokola
            self.assertEqual(stav(pc), stav(srv))
            # Reakce chatu, který tenhle počítač nezrcadlí, na server nesmí.
            self.assertEqual(reakce.slij({U % 5: {"chat": jiny, "lide": {"": ["👍", 1, ""]}}}, {CHAT}, srv), 0)
            # Starší počítač bez reakcí: odpověď zůstane jako dřív.
            self.assertNotIn("reakce", zrcadlo.sync(u, "pc1", "PC", []))


if __name__ == "__main__":
    unittest.main()
