"""Subscriptions: whose it is (e-mail), removing always works, the overview of people."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.TemporaryDirectory(prefix="hub-predplatne-")
os.environ["HOME"] = TMP.name
os.environ["HUB_TEST"] = "1"

from hub import core, limity, predplatne, ucet_claude  # noqa: E402

A, B = "a" * 8, "b" * 8
TOK = {A: "sk-ant-oat01-" + "a" * 90, B: "sk-ant-oat01-" + "b" * 90}
ACCT = {"emailAddress": "ja@x.test", "organizationUuid": "org-ja", "organizationType": "claude_max",
        "organizationRateLimitTier": "default_claude_max_20x"}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


class Base(unittest.TestCase):
    def setUp(self):
        self.assertTrue(core.CLAUDE_DIR.startswith(TMP.name))          # never the real account
        self.cred = os.path.join(core.CLAUDE_DIR, ".credentials.json")
        self.ucet = os.path.join(core.HOME, ".claude.json")
        write(self.ucet, {"oauthAccount": ACCT})
        write(self.cred, {"claudeAiOauth": {"accessToken": "x"}, "mcpOAuth": {"google": 1}})
        self.subs("", A, B)
        predplatne._LIMITY.clear()

    def subs(self, active, *ids):
        predplatne._lokal_uloz([{"id": i, "label": i[0].upper(), "token": TOK[i], "created": int(time.time())}
                                for i in ids], active)

    def fake_claude(self, works=True):
        exe = os.path.join(TMP.name, "claude")
        with open(exe, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n" + (f"rm -f '{self.cred}'; echo '{{}}' > '{self.ucet}'\n" if works else "exit 1\n"))
        os.chmod(exe, 0o755)
        return mock.patch.object(predplatne, "claude_bin", lambda: exe)


class Whose(Base):
    def test_only_a_personal_plan_says_who(self):
        self.assertEqual(ucet_claude.z_prihlaseni(ACCT), ("org-ja", {"email": "ja@x.test", "tarif": "max20"}))
        self.assertIsNone(ucet_claude.z_prihlaseni({**ACCT, "organizationType": "claude_team"}))
        self.assertIsNone(ucet_claude.z_prihlaseni({**ACCT, "emailAddress": ""}))

    def test_remembered_after_switching_the_account(self):
        ucet_claude.zname()
        write(self.ucet, {"oauthAccount": {**ACCT, "emailAddress": "druhy@x.test", "organizationUuid": "org-2"}})
        self.assertEqual({k: v["email"] for k, v in ucet_claude.zname().items()},
                         {"org-ja": "ja@x.test", "org-2": "druhy@x.test"})
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(ucet_claude._path()).st_mode), 0o600)

    def test_email_is_filled_in_by_the_organization(self):
        fetch = lambda t: {"ok": True, "org": "org-ja" if t == TOK[A] else "org-cizi"}  # noqa: E731
        predplatne._LIMITY["x"] = limity.Limity(fetch=fetch)
        predplatne.lokal_stav(limity=True, cekat=3)
        out = {p["id"]: p for p in predplatne.lokal_stav(limity=True, cekat=3)["predplatna"]}
        self.assertEqual((out[A]["email"], out[A]["tarif_nazev"]), ("ja@x.test", "Max 20×"))
        self.assertEqual(out[B]["email"], "")
        self.assertNotIn("sk-ant", json.dumps(out))

    def test_many_windows_ask_at_once(self):
        """A second request must not wait for a thread the first one has not started yet."""
        real, errors = threading.Thread.start, []
        lim = limity.Limity(ttl=0, fetch=lambda t: {"ok": True})

        def slow(t):
            time.sleep(0.02)
            real(t)

        def ask():
            try:
                lim.zjisti({"x": "tok"}, cekat=1)
            except RuntimeError as exc:
                errors.append(exc)
        windows = [threading.Thread(target=ask) for _ in range(8)]
        with mock.patch.object(threading.Thread, "start", slow):
            for w in windows:
                real(w)
            for w in windows:
                w.join()
        self.assertEqual(errors, [])

    def test_rename_takes_the_email_too(self):
        predplatne.akce("lokal-prejmenovat", {"id": B, "label": "Doma", "email": "doma@x.test"}, {})
        out = {p["id"]: p for p in predplatne.lokal_stav()["predplatna"]}
        self.assertEqual((out[B]["label"], out[B]["email"]), ("Doma", "doma@x.test"))


@unittest.skipIf(os.name != "posix", "the fake claude is a shell script")
class SignOut(Base):
    def test_moves_to_the_chosen_one_and_keeps_connections(self):
        with self.fake_claude():
            self.assertTrue(predplatne.lokal_odhlas(B))
        self.assertEqual(predplatne._lokal_nacti()[1], B)
        with open(self.cred, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"mcpOAuth": {"google": 1}})

    def test_the_used_subscription_stays(self):
        self.subs(A, A, B)
        with self.fake_claude():
            self.assertFalse(predplatne.lokal_odhlas(B))
        self.assertEqual(predplatne._lokal_nacti()[1], A)

    def test_the_only_one_can_go_too(self):
        self.subs("")
        with self.fake_claude():
            self.assertTrue(predplatne.lokal_odhlas())
        self.assertEqual(core.claude_account(), {})

    def test_removing_the_used_one_without_a_login(self):
        self.subs(A, A, B)
        predplatne.lokal_odeber(A)
        self.assertEqual(predplatne._lokal_nacti()[1], "")             # signed in: back to the login
        self.subs(A, A, B)
        write(self.ucet, {})
        predplatne.lokal_odeber(A)
        self.assertEqual(predplatne._lokal_nacti()[1], B)

    def test_failure_is_said(self):
        with self.fake_claude(works=False):
            out = predplatne.akce("lokal-odhlasit", {"dalsi": B}, {})
        self.assertIn("odhlásit nepodařilo", out["error"])
        self.assertEqual(predplatne._lokal_nacti()[1], "")


class Page(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(ROOT, "hub", "static", name), encoding="utf-8") as fh:
            return fh.read()

    def test_every_row_can_be_removed(self):
        js = self.read("predplatne.js")
        row = js[js.index("    function radek(it) {"):js.index("    function kresli() {")]
        self.assertEqual(row.count("link('Odebrat'"), 3)               # login, own key/login in the space, added

    @unittest.skipUnless(__import__("shutil").which("node"), "no Node")
    def test_sentence_about_the_limit(self):
        js = ("global.window = global; global.document = {}; global.addEventListener = () => {};"
              "require(%s); const P = global.HubPredplatne;"
              "const l = (w, s) => ({ok: true, week: {pct: w}, session: {pct: s}});"
              "console.log(JSON.stringify([l(34, 12), l(86, 12), l(100, 3), l(20, 100), {ok: false, druh: 'vyprselo', chyba: 'X'}, null]"
              ".map((x) => [P.stupenLimitu(x), P.limitVeta(x)])));" % json.dumps(os.path.join(ROOT, "hub/static/predplatne.js")))
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual([x[0] for x in out], ["", "blizko", "nad", "nad", "nad", ""])
        self.assertEqual(out[0][1], "Limit stačí, za týden vyčerpáno 34 %.")
        self.assertIn("Týdenní limit je vyčerpaný", out[2][1])
        self.assertIn("Pětihodinový limit je vyčerpaný", out[3][1])


if __name__ == "__main__":
    unittest.main()
