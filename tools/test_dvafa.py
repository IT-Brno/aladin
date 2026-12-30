"""Povinné dvoufázové ověření (gateway/dvafa.py) na všech cestách přihlášení.

Pravidlo serveru (povinné / odklad), tokeny podle toho, čím se člověk
prokázal, a každá cesta dovnitř: heslo v prohlížeči i v appce, Google,
passkey bez hesla (jen s 2FA), párování appky (/zarizeni), změna hesla,
zapnutí z hubu (/gw/2fa/setup), napojení z appky Claude (MCP OAuth),
WhatsApp a správa týmu (pravidlo, reset, poslední správce).

Brána běží v tomhle procesu na náhodném portu na loopbacku, s dočasnou
složkou — nikdy proti ostrému serveru.

    python3 tools/test_dvafa.py
"""
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-dvafa-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ.pop("HUB_GW_2FA_FILE", None)
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import dvafa, mcp, server, shared, totp, tym, whatsapp  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

DEN = 86400
HESLO = "heslo-heslo-123"


def kod(secret, posun=0):
    return totp.code_at(secret, int(time.time() // totp.STEP) + posun)


class Pravidlo(unittest.TestCase):
    """Výklad pravidla bez brány."""

    def setUp(self):
        self.p = dvafa.Pravidlo(os.path.join(TMP, f"p-{self.id().rsplit('.', 1)[-1]}.json"))

    def test_vychozi_povinne_bez_odkladu(self):
        st = self.p.nacti()
        self.assertTrue(st["povinne"])
        self.assertEqual(st["odklad_dni"], 0)
        self.assertFalse(st["ulozene"])
        self.assertFalse(dvafa.Pravidlo(self.p.path + "x", default=False).nacti()["povinne"])

    def test_odklad_od_zapnuti_nebo_od_zalozeni(self):
        self.p.uloz(True, 7, "a@x.cz", now=1000.0)
        self.assertEqual(self.p.odklad_do({"created": 0}), 1000 + 7 * DEN)
        self.assertEqual(self.p.odklad_do({"created": 5000}), 5000 + 7 * DEN)
        # Opakované uložení odklad neprodlouží, změna délky ano.
        self.p.uloz(True, 7, "a@x.cz", now=9000.0)
        self.assertEqual(self.p.nacti()["od"], 1000.0)
        self.p.uloz(True, 3, "a@x.cz", now=9000.0)
        self.assertEqual(self.p.nacti()["od"], 9000.0)
        self.assertEqual(self.p.uloz(True, 999).get("odklad_dni"), dvafa.ODKLAD_MAX)

    def test_token_ok(self):
        bez, s = {"created": 0, "totp_secret": ""}, {"created": 0, "totp_secret": "ABC"}
        self.p.uloz(True, 0)
        self.assertTrue(self.p.token_ok(s, dvafa.MFA_PLNE))
        self.assertFalse(self.p.token_ok(s, dvafa.MFA_HESLO))
        self.assertFalse(self.p.token_ok(bez, dvafa.MFA_PLNE))     # Google bez 2FA z dřívějška
        self.p.uloz(True, 7)
        self.assertTrue(self.p.token_ok(bez, dvafa.MFA_HESLO))
        self.assertFalse(self.p.token_ok(bez, dvafa.MFA_ZADNE))    # z doby před 2FA nikdy
        self.assertFalse(self.p.token_ok(bez, dvafa.MFA_HESLO, now=time.time() + 8 * DEN))
        self.p.uloz(False, 0)
        self.assertTrue(self.p.token_ok(bez, dvafa.MFA_ZADNE))
        self.assertTrue(self.p.splnuje(bez))

    def test_pevne_bez_souboru(self):
        self.assertFalse(dvafa.Pevne(True).token_ok({"totp_secret": ""}, 1))
        self.assertTrue(dvafa.Pevne(False).token_ok({"totp_secret": ""}, 0))

    def test_cesky(self):
        self.assertEqual(dvafa.cesky_zbyva(DEN), "1 den")
        self.assertEqual(dvafa.cesky_zbyva(3 * DEN - 5), "3 dny")
        self.assertEqual(dvafa.cesky_zbyva(7 * DEN), "7 dní")
        self.assertEqual(dvafa.cesky_zbyva(90), "1 hodinu")


class Brana(unittest.TestCase):
    """Skutečná brána na loopbacku, cesty přihlášení přes HTTP."""

    @classmethod
    def setUpClass(cls):
        cls.a = Accounts(os.path.join(TMP, "accounts.db"), require_mfa=True)
        cls.pravidlo = dvafa.Pravidlo(os.path.join(TMP, "dvafa.json"))
        cls.a.pravidlo = cls.pravidlo
        shared.ACCOUNTS = cls.a
        cls.gw = server.Gateway(("127.0.0.1", 0), cls.a, None)
        cls.port = cls.gw.server_address[1]
        cls.host = f"127.0.0.1:{cls.port}"
        threading.Thread(target=cls.gw.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.gw.shutdown()
        cls.gw.server_close()

    def setUp(self):
        n = self.id().rsplit(".", 1)[-1]
        self.email = f"{n}@x.cz"
        self.uid = self.a.add(self.email, HESLO, name=n)
        self.pravidlo.uloz(True, 0, now=time.time())
        server._tickets.clear()
        with self.a._lock:
            self.a.db.execute("DELETE FROM login_fails")

    # ── HTTP ────────────────────────────────────────────────────────────────
    def req(self, method, path, form=None, token=None, json_=False, hub=False, cookies=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Origin": "http://" + self.host}
        body = None
        if form is not None:
            if json_ or hub:
                body = json.dumps(form)
                headers["Content-Type"] = "application/json"
            else:
                body = urllib.parse.urlencode(form)
                headers["Content-Type"] = "application/x-www-form-urlencoded"
        if json_:
            headers["Accept"] = "application/json"
        if hub:
            headers["X-Hub-Account"] = "1"
        if token:
            headers["Cookie"] = "gw_session=" + token
        if cookies:
            headers["Cookie"] = "; ".join(filter(None, [headers.get("Cookie"), cookies]))
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read().decode("utf-8", "replace")
        cookie = r.getheader("Set-Cookie") or ""
        c.close()
        m = re.search(r"gw_session=([^;]+)", cookie)
        return r.status, data, (m.group(1) if m and m.group(1) else None)

    def platny(self, token):
        return self.req("GET", "/gw/account", token=token)[0] == 200

    def zapnout_2fa(self):
        secret = totp.new_secret()
        self.a.enable_totp(self.uid, secret)
        return secret

    @staticmethod
    def ticket(page):
        return re.search(r'name=ticket value="([^"]+)"', page).group(1)

    @staticmethod
    def klic(page):
        return re.search(r"<code class=key>([^<]+)</code>", page).group(1).replace(" ", "")

    # ── heslo v prohlížeči ──────────────────────────────────────────────────
    def test_bez_2fa_po_hesle_jen_nastaveni_bez_odkladu(self):
        st, page, tok = self.req("POST", "/login", {"email": self.email, "password": HESLO})
        self.assertIn("Zapni dvoufázové ověření", page)
        self.assertIsNone(tok)                                    # žádné přihlášení
        self.assertNotIn("Nastavím později", page)
        # „Později“ bez odkladu brána odmítne, i když ho někdo pošle ručně.
        st, page, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "pozdeji": "1"})
        self.assertIsNone(tok)
        self.assertIn("Odklad už vypršel", page)
        # Nastavení: QR → první kód → záložní kódy + plné přihlášení.
        secret = self.klic(page)
        st, page, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "code": kod(secret)})
        self.assertIn("Záložní kódy", page)
        self.assertTrue(self.platny(tok))
        self.assertEqual(self.a.token_mfa(tok), dvafa.MFA_PLNE)
        self.assertTrue(self.a.twofa(self.uid)["enabled"])

    def test_odklad_pusti_s_pruhem_a_po_odkladu_konci(self):
        self.pravidlo.uloz(True, 7)
        st, page, tok = self.req("POST", "/login", {"email": self.email, "password": HESLO})
        self.assertIn("Nastavím později · zbývá 7 dní", page)
        st, page, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "pozdeji": "1"})
        self.assertTrue(self.platny(tok))
        self.assertEqual(self.a.token_mfa(tok), dvafa.MFA_HESLO)
        acc = json.loads(self.req("GET", "/gw/account", token=tok)[1])
        self.assertTrue(acc["dvafa"]["musi_nastavit"])
        self.assertGreater(acc["dvafa"]["zbyva_s"], 6 * DEN)
        # Odklad vypršel (pravidlo zapnuté před osmi dny, účet je starší).
        with self.a._lock:
            self.a.db.execute("UPDATE users SET created = ? WHERE id = ?", (time.time() - 30 * DEN, self.uid))
        self.pravidlo.uloz(False, 0)
        self.pravidlo.uloz(True, 7, now=time.time() - 8 * DEN)
        self.assertFalse(self.platny(tok))
        st, page, tok2 = self.req("POST", "/login", {"email": self.email, "password": HESLO})
        self.assertIn("Zapni dvoufázové ověření", page)
        self.assertNotIn("Nastavím později", page)
        self.assertIsNone(tok2)

    def test_appka_odklad_nedostane(self):
        self.pravidlo.uloz(True, 7)
        st, data, _ = self.req("POST", "/login", {"email": self.email, "password": HESLO}, json_=True)
        d = json.loads(data)
        self.assertEqual(d["need"], "setup")
        self.assertNotIn("token", d)
        st, data, _ = self.req("POST", "/login/2fa", {"ticket": d["ticket"], "pozdeji": "1"}, json_=True)
        self.assertNotIn("token", json.loads(data))
        st, data, _ = self.req("POST", "/login/2fa", {"ticket": d["ticket"], "code": kod(d["secret"])},
                               json_=True)
        d = json.loads(data)
        self.assertEqual(len(d["recovery"]), totp.RECOVERY_COUNT)
        self.assertEqual(self.a.token_mfa(d["token"]), dvafa.MFA_PLNE)

    def test_s_2fa_chce_kod_nebo_zalozni(self):
        self.zapnout_2fa()
        codes = self.a.new_recovery(self.uid)
        st, page, tok = self.req("POST", "/login", {"email": self.email, "password": HESLO})
        self.assertIn("Opiš šesticiferný kód", page)
        self.assertIsNone(tok)
        st, page, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "code": codes[0]})
        self.assertTrue(self.platny(tok))

    # ── Google ──────────────────────────────────────────────────────────────
    def google(self):
        with mock.patch.object(server.google_login, "dokoncit", return_value=self.email):
            return self.req("GET", "/login/google/callback?code=c&state=s")

    def test_google_bez_2fa_neobejde(self):
        st, page, tok = self.google()
        self.assertIsNone(tok)
        self.assertIn("Zapni dvoufázové ověření", page)
        # Token „Google“ z doby před povinným 2FA (mfa=1 bez ověření) už neplatí.
        stary = self.a.issue_token(self.a.by_id(self.uid), "Google · starý", mfa=True)
        self.assertFalse(self.platny(stary))

    def test_google_s_2fa_plati_za_oba_kroky(self):
        self.zapnout_2fa()
        st, page, tok = self.google()
        self.assertTrue(self.platny(tok))
        self.assertEqual(self.a.token_mfa(tok), dvafa.MFA_PLNE)

    # ── párování appky, změna hesla, zapnutí z hubu ─────────────────────────
    def test_parovani_appky_chce_plne_prihlaseni(self):
        self.pravidlo.uloz(True, 7)
        tok = self.a.issue_token(self.a.by_id(self.uid), "odklad")
        st, data, _ = self.req("POST", "/gw/zarizeni", {"label": "PC"}, json_=True)
        n = json.loads(data)["n"]
        st, page, _ = self.req("POST", "/zarizeni", {"n": n}, token=tok)
        self.assertEqual(st, 303)                                    # zapamatovat, kam se vrátit
        st, page, _ = self.req("GET", "/zarizeni?n=" + n, token=tok, cookies="hub_zar=" + n)
        self.assertIn("Zapni dvoufázové ověření", page)              # rovnou tady, bez „později“
        self.assertNotIn("Nastavím později", page)
        st, data, _ = self.req("GET", "/gw/zarizeni?n=" + n)
        self.assertEqual(json.loads(data)["stav"], "ceka")          # appka token nedostala

    def test_parovani_appky_zapne_overeni_cestou(self):
        """Kdo ověření nemá, zapne si ho na téže stránce a brána ho vrátí potvrdit appku."""
        st, data, _ = self.req("POST", "/gw/zarizeni", {"label": "PC"}, json_=True)
        n = json.loads(data)["n"]
        st, page, _ = self.req("POST", "/login", {"email": self.email, "password": HESLO}, cookies="hub_zar=" + n)
        ticket = re.search(r'name=ticket value="([^"]+)"', page).group(1)
        klic = re.search(r'data-klic="([^"]+)"', page).group(1)
        st, page, tok = self.req("POST", "/login/2fa", {"ticket": ticket, "code": totp.code_at(klic, int(time.time()) // 30)}, cookies="hub_zar=" + n)
        self.assertIn("/zarizeni?n=" + n, page)                      # záložní kódy a dál k appce
        st, page, _ = self.req("GET", "/zarizeni?n=" + n, token=tok)
        self.assertIn("Povolit", page)
        self.req("POST", "/zarizeni", {"n": n}, token=tok)
        st, data, _ = self.req("GET", "/gw/zarizeni?n=" + n)
        self.assertTrue(self.platny(json.loads(data)["token"]))

    def test_parovani_appky_bez_povinneho_overeni(self):
        self.pravidlo.uloz(False, 0)
        tok = self.a.issue_token(self.a.by_id(self.uid), "heslem")
        st, data, _ = self.req("POST", "/gw/zarizeni", {"label": "PC"}, json_=True)
        n = json.loads(data)["n"]
        self.req("POST", "/zarizeni", {"n": n}, token=tok)
        st, data, _ = self.req("GET", "/gw/zarizeni?n=" + n)
        appka = json.loads(data)["token"]
        self.assertTrue(self.platny(appka))
        self.assertEqual(self.a.token_mfa(appka), dvafa.MFA_HESLO)   # za plné přihlášení se nevydává

    def test_zmena_hesla_nepovysi_odklad(self):
        self.pravidlo.uloz(True, 7)
        tok = self.a.issue_token(self.a.by_id(self.uid), "odklad")
        st, data, novy = self.req("POST", "/gw/password", {"current": HESLO, "new": "nove-heslo-456"},
                                  token=tok, hub=True)
        self.assertEqual(st, 200, data)
        self.assertEqual(self.a.token_mfa(novy), dvafa.MFA_HESLO)

    def test_zapnuti_z_hubu_povysi_tenhle_prohlizec(self):
        self.pravidlo.uloz(True, 7)
        tok = self.a.issue_token(self.a.by_id(self.uid), "odklad")
        jinde = self.a.issue_token(self.a.by_id(self.uid), "jiné zařízení")
        st, data, _ = self.req("POST", "/gw/2fa/setup", {"akce": "start"}, token=tok)
        self.assertEqual(st, 403)                                    # bez hlavičky hubu ne
        st, data, _ = self.req("POST", "/gw/2fa/setup", {"akce": "start"}, token=tok, hub=True)
        d = json.loads(data)
        self.assertIn("<svg", d["qr"])
        st, data, _ = self.req("POST", "/gw/2fa/setup", {"akce": "potvrdit", "code": "000000"},
                               token=tok, hub=True)
        self.assertEqual(st, 400)
        st, data, _ = self.req("POST", "/gw/2fa/setup", {"akce": "potvrdit", "code": kod(d["secret"])},
                               token=tok, hub=True)
        self.assertEqual(st, 200, data)
        self.assertEqual(len(json.loads(data)["recovery"]), totp.RECOVERY_COUNT)
        self.assertTrue(self.platny(tok))
        self.assertEqual(self.a.token_mfa(tok), dvafa.MFA_PLNE)
        self.assertFalse(self.platny(jinde))       # jinde jen heslem → přihlásit znovu s kódem
        st, data, _ = self.req("POST", "/gw/2fa/setup", {"akce": "start"}, token=tok, hub=True)
        self.assertEqual(st, 400)                                    # už zapnuté

    def test_nastaveni_prezije_navrat_z_aplikace(self):
        """Odskok do ověřovací aplikace a nové načtení: tentýž prohlížeč má stejný
        klíč, jiný dostane jiný — a špatný kód účet nezamkne."""
        udaje = {"email": self.email, "password": HESLO}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)

        def prihlas(cookie=""):
            c.request("POST", "/login", urllib.parse.urlencode(udaje),
                      {"Content-Type": "application/x-www-form-urlencoded", "Cookie": cookie,
                       "Origin": "http://" + self.host})
            r = c.getresponse()
            page = r.read().decode()
            return page, (r.getheader("Set-Cookie") or "").split(";")[0], \
                page.split('data-klic="')[1].split('"')[0]
        page, cookie, klic = prihlas()
        self.assertIn("otpauth://totp/", page)
        self.assertTrue(cookie.startswith("hub_2fa="))
        self.assertEqual(prihlas(cookie)[2], klic)
        self.assertNotEqual(prihlas()[2], klic)
        page = prihlas(cookie)[0]
        for _ in range(6):
            st, chyba, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "code": "000000"})
            self.assertIn("Kód nesedí", chyba)
            self.assertNotIn("zablok", chyba)
        st, _page, tok = self.req("POST", "/login/2fa", {"ticket": self.ticket(page), "code": kod(klic)})
        self.assertTrue(self.platny(tok))
        self.assertNotIn(self.uid, [k[0] for k in server._2fa_rozdelane])   # po zapnutí se zahodí

    # ── MCP (napojení z appky Claude) ───────────────────────────────────────
    def test_mcp_bez_2fa_nedostane_napojeni(self):
        self.pravidlo.uloz(True, 7)                 # ani s odkladem
        rid = mcp._req_new({"client_id": "c", "client_name": "Claude", "redirect_uri": "https://claude.ai/cb",
                            "state": "", "scope": "", "challenge": "a" * 43, "resource": "r"})
        st, page, _ = self.req("POST", "/oauth/authorize",
                               {"req": rid, "krok": "heslo", "email": self.email, "password": HESLO})
        self.assertIn("nastav si ověření kódem z aplikace", page)
        # Napojení z doby, kdy povinné nebylo, s povinným přestane platit.
        self.pravidlo.uloz(False, 0)
        pair = self.a.oauth_issue(self.uid, "c", "")
        self.assertTrue(self.a.oauth_user(pair["access_token"], ""))
        self.pravidlo.uloz(True, 0)
        self.assertIsNone(self.a.oauth_user(pair["access_token"], ""))
        self.assertIsNone(self.a.oauth_refresh(pair["refresh_token"], "c"))

    # ── správa týmu ─────────────────────────────────────────────────────────
    def test_tym_pravidlo_reset_a_prehled(self):
        admin_id = self.a.add("sef-" + self.email, HESLO, role="admin")
        admin = self.a.by_id(admin_id)
        # Kdo nemá 2FA sám, povinné nezapne (odhlásil by se).
        with self.assertRaises(ValueError):
            tym.act(self.a, admin, {"akce": "dvafa-pravidlo", "povinne": True, "odklad_dni": 7})
        self.a.enable_totp(admin_id, totp.new_secret())
        out = tym.act(self.a, admin, {"akce": "dvafa-pravidlo", "povinne": True, "odklad_dni": 7})
        self.assertEqual(out["dvafa"]["odklad_dni"], 7)
        lide = {c["email"]: c for c in tym.people(self.a)}
        self.assertTrue(lide["sef-" + self.email]["overeni"])
        self.assertFalse(lide[self.email]["overeni"])
        self.assertGreater(lide[self.email]["overeni_do"], time.time() + 6 * DEN)
        # Reset 2FA člověka: ověření pryč, všechna zařízení odhlášená.
        secret = self.zapnout_2fa()
        tok = self.a.issue_token(self.a.by_id(self.uid), "x", mfa=True)
        self.assertTrue(self.platny(tok))
        tym.act(self.a, admin, {"akce": "overeni", "id": self.uid})
        self.assertFalse(self.a.twofa(self.uid)["enabled"])
        self.assertFalse(self.platny(tok))
        self.assertTrue(secret)
        # Sám sobě správce 2FA nevynuluje (pojistka proti zamčení posledního správce).
        with self.assertRaises(ValueError):
            tym.act(self.a, admin, {"akce": "overeni", "id": admin_id})
        # Vypnutí povinnosti jde vždycky.
        out = tym.act(self.a, admin, {"akce": "dvafa-pravidlo", "povinne": False})
        self.assertFalse(out["dvafa"]["povinne"])

    # ── WhatsApp ────────────────────────────────────────────────────────────
    def test_whatsapp_clen_bez_2fa(self):
        user = self.a.by_id(self.uid)
        with mock.patch.object(whatsapp, "_load", return_value={
                "propojeni": {str(self.uid): {"telefon": "420777000111", "overeno": True}},
                "blokace": {}, "zadosti": {}}), \
                mock.patch.object(whatsapp, "cislo_firmy", return_value={"telefon": "1"}), \
                mock.patch.object(whatsapp, "povoleny_host", return_value=None), \
                mock.patch.object(whatsapp, "cisla_spravcu", return_value=[]), \
                mock.patch.object(whatsapp.firmy, "role", return_value="clen"):
            self.assertIsNone(whatsapp.ucet_podle_cisla("420777000111", "f"))
            r = whatsapp.rozhodni("f", {"typ": "dm", "od": "420777000111", "text": "ahoj"})
            self.assertEqual(r["akce"], "bez_2fa")
            self.zapnout_2fa()
            self.assertEqual(whatsapp.ucet_podle_cisla("420777000111", "f")["id"], user["id"])


if __name__ == "__main__":
    unittest.main()
