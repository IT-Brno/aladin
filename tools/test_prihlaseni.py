#!/usr/bin/env python3
"""Appka na počítači bez přihlášení k serveru chat nepustí — oknem ani přes API — a nic
přitom neztratí. Výpadek nikoho nezamkne. Spuštění: python3 tools/test_prihlaseni.py"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

DOMOV = tempfile.mkdtemp()
os.environ.update(HOME=DOMOV, USERPROFILE=DOMOV, HUB_TEST="1")
os.makedirs(os.path.join(DOMOV, ".claude"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub import account, baterie, core, fronta, naplanovane, restart, server  # noqa: E402

A, B = "https://a.example.com", "https://b.example.com"


def tearDownModule():
    shutil.rmtree(DOMOV, ignore_errors=True)


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(core.CONFIG)
        self.volani = account._call
        self.nastav()

    def tearDown(self):
        account._call = self.volani
        core.CONFIG.clear()
        core.CONFIG.update(self.cfg)

    def nastav(self, token="", ostatni=(), user=None):
        core.save_config({"gw_server": A, "gw_token": token, "gw_user": user, "gw_servers": [
            {"server": s, "token": t, "user": {"email": "x@example.com"}} for s, t in ostatni]})


class Zamek(Zaklad):
    def test_bez_prihlaseni_zamceno(self):
        self.assertTrue(account.zamceno())
        core.CONFIG.update(gw_server="", gw_token="")
        self.assertTrue(account.zamceno())

    def test_ulozene_prihlaseni_staci(self):
        self.nastav(token="t")
        self.assertFalse(account.zamceno())
        self.nastav(ostatni=[(B, "t")])               # přihlášený jen k druhému serveru
        self.assertFalse(account.zamceno())
        self.nastav(ostatni=[(B, "")])
        self.assertTrue(account.zamceno())

    def test_prostor_na_serveru_se_nezamyka(self):
        puvodni, core.on_gateway = core.on_gateway, lambda: True
        try:
            self.assertFalse(account.zamceno())
        finally:
            core.on_gateway = puvodni

    def _odpovez(self, kod, telo):
        def urlopen(*_a, **_k):
            raise urllib.error.HTTPError(A, kod, "x", {}, io.BytesIO(telo))
        return urlopen

    def test_401_jen_od_brany(self):
        """Holé 401 od proxy nebo hotelové wifi přihlášení nezahodí."""
        self.nastav(token="t")
        puvodni = account.urllib.request.urlopen
        try:
            for telo, druh in ((b"<html>Login</html>", account.OFFLINE), (b"", account.OFFLINE),
                               ('{"error": "Neplatný token."}'.encode(), account.AUTH)):
                account.urllib.request.urlopen = self._odpovez(401, telo)
                self.assertEqual(account._call("/gw/me", token="t", base=A)[2], druh, telo)
        finally:
            account.urllib.request.urlopen = puvodni

    def test_vypadek_nezamkne(self):
        self.nastav(token="t")                         # i bez známého jména (gw_user)
        account._call = lambda *a, **k: (None, "neodpovídá", account.OFFLINE)
        st = account.status()
        self.assertTrue(st["logged_in"] and st["offline"])
        self.assertEqual(core.CONFIG["gw_token"], "t")
        self.assertFalse(account.zamceno())

    def test_zrusene_prihlaseni_zamkne(self):
        self.nastav(token="t", user={"email": "x@example.com"})
        account._call = lambda *a, **k: (None, "Neplatný token.", account.AUTH)
        self.assertTrue(account.status()["expired"])
        self.assertTrue(account.zamceno())
        self.assertEqual(core.CONFIG["gw_user"], {"email": "x@example.com"})   # předvyplní e-mail

    def test_druhy_server_drzi_otevreno_jen_platny(self):
        self.nastav(token="t", ostatni=[(B, "b")])
        account._call = lambda cesta, token="", base="", **k: (
            (None, "Neplatný token.", account.AUTH) if token == "t" else ({"user": {}}, "", ""))
        account.status()
        self.assertFalse(account.zamceno())
        account._call = lambda *a, **k: (None, "x", account.OFFLINE)
        account.status()
        self.assertFalse(account.zamceno())            # nedostupný neznamená odhlášený
        account._call = lambda *a, **k: (None, "x", account.AUTH)
        account.status()
        self.assertTrue(account.zamceno())

    def test_jedno_tlacitko_overi_adresu_a_vrati_odkaz(self):
        volano = []

        def brana(cesta, base="", **k):
            volano.append(cesta)
            if cesta == "/gw/info":
                return ({"app": "claude-code-hub"}, "", "") if base == A else ({"x": 1}, "", "")
            return ({"n": "abc"}, "", "") if cesta == "/gw/zarizeni" else (None, "ne", account.HTTP)
        account._call = brana
        self.assertEqual(account.browser_start("a.example.com")["url"], A + "/zarizeni?n=abc")
        volano.clear()
        self.assertIn("něco jiného než server", account.browser_start(B)["error"])
        self.assertNotIn("/gw/zarizeni", volano)
        self.assertEqual(account.browser_start(" ")["error"], "Zadej adresu serveru.")

    def test_cekani_prezije_vypadek(self):
        account._call = lambda *a, **k: (None, "neodpovídá", account.OFFLINE)
        self.assertEqual(account.browser_poll(A, "abc"), {"stav": "ceka"})
        account._call = lambda *a, **k: (None, "Přihlášení vypršelo.", account.HTTP)
        self.assertEqual(account.browser_poll(A, "abc")["error"], "Přihlášení vypršelo.")

    def test_bez_prohlizece_se_to_pozna(self):
        bin_ = tempfile.mkdtemp()
        cesta = os.environ["PATH"]
        try:
            for kod in (0, 3):
                with open(os.path.join(bin_, "xdg-open"), "w") as f:
                    f.write("#!/bin/sh\nexit %d\n" % kod)
                os.chmod(os.path.join(bin_, "xdg-open"), 0o755)
                os.environ["PATH"] = bin_ + os.pathsep + cesta
                if not core.IS_WINDOWS and not core.IS_MAC:
                    self.assertEqual(core.open_path("https://a.example.com", overit=True), kod == 0)
        finally:
            os.environ["PATH"] = cesta
            shutil.rmtree(bin_, ignore_errors=True)


class Spici:
    uspany = True
    exited = False
    _fronta = ["čekající zpráva"]
    started = 0
    _vystup_at = _vstup_at = 0.0


class NicSeNeztrati(Zaklad):
    def test_novy_chat_nejde_zadnou_cestou(self):
        for kind in ("project", "shell", "install:claude"):
            with self.assertRaises(account.NutnePrihlaseni):
                server.Hub().open("x", kind, DOMOV, 80, 24)

    def test_uspany_tab_spi_dal(self):
        s = Spici()
        server.Session.probud(s)
        self.assertTrue(s.uspany)
        self.assertEqual(s._fronta, ["čekající zpráva"])
        self.assertFalse(fronta._pripraven(s, "/nic"))

    def test_plan_pocka(self):
        u = naplanovane.uloz({"nazev": "a", "zadani": "a", "slozka": DOMOV,
                              "opakovani": {"typ": "denne", "cas": "07:00"}})
        with self.assertRaises(naplanovane.Pockat) as e:
            naplanovane.spust(u["id"], server.Hub())
        self.assertTrue(e.exception.brzda)             # termín zůstane, dokud se nepřihlásí

    def test_baterie_seznam_zustane(self):
        baterie._stav["chaty"] = ["c1"]
        try:
            baterie.pokracuj(server.Hub())
            self.assertEqual(baterie._stav["chaty"], ["c1"])
        finally:
            baterie._stav["chaty"] = []

    def test_taby_z_minula_pockaji_na_prihlaseni(self):
        stare = (restart._TAKEN, restart._ZAMCENY_START)
        with open(restart.STATE_PATH, "w", encoding="utf-8") as fh:
            json.dump({"at": time.time() - 5 * 3600, "duvod": "restart",
                       "tabs": [{"kind": "project", "path": DOMOV, "title": "a", "resume": "r"}]}, fh)
        try:
            restart._TAKEN = False
            server.HUB.obnov_pro_frontu()
            self.assertTrue(os.path.exists(restart.STATE_PATH))
            restart.pocka_na_prihlaseni()
            core.TEST_MODE = False
            taby, _ = restart.take()                   # po přihlášení, i po víc než hodině
            self.assertEqual([t["title"] for t in taby], ["a"])
        finally:
            core.TEST_MODE = True
            restart._TAKEN, restart._ZAMCENY_START = stare


class Api(Zaklad):
    """Skutečný server appky: zamčeno, přihlášení, odhlášení."""

    def setUp(self):
        super().setUp()
        self.httpd = server.HubHTTPServer("tok")
        self.url = "http://127.0.0.1:%d/api/" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.zpravy = []
        self.puvodni = server.HUB.broadcast
        server.HUB.broadcast = self.zpravy.append

    def tearDown(self):
        server.HUB.broadcast = self.puvodni
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def api(self, jmeno, data=None):
        req = urllib.request.Request(self.url + jmeno + "?t=tok", None if data is None else json.dumps(data).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    def test_obnova_vrati_prazdno_a_soubor_necha(self):
        with open(restart.STATE_PATH, "w", encoding="utf-8") as fh:
            fh.write("{}")
        self.assertEqual(self.api("restore")["tabs"], [])
        self.assertTrue(os.path.exists(restart.STATE_PATH))
        os.remove(restart.STATE_PATH)

    def test_okna_se_dozvi_o_zmene(self):
        self.nastav(token="t")
        account._call = lambda *a, **k: (None, "Neplatný token.", account.AUTH)
        self.assertTrue(self.api("account", {"action": "status"})["zamceno"])
        time.sleep(0.2)
        self.assertIn({"t": "prihlaseni", "zamceno": True}, self.zpravy)
        self.assertTrue(self.api("state")["config"]["zamceno"])
        self.zpravy.clear()
        self.api("account", {"action": "status"})
        time.sleep(0.2)
        self.assertEqual([z for z in self.zpravy if z.get("t") == "prihlaseni"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
