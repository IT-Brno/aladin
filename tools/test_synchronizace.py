"""Synchronizace osobního nastavení přes server (hub/synchronizace.py ↔
gateway/nastaveni_sync.py) a vzhled zvlášť pro počítač a telefon.

Hlídá hlavně, že tajné věci nikdy neodejdou (seznam povolených klíčů
+ druhá pojistka na tvar klíčů a hesel), slučování (první přihlášení,
last-write-wins, smazání agenta, souběh), historii a profily zařízení.

Brána běží v tomhle procesu na náhodném portu na loopbacku s dočasnou
složkou a „počítače“ jsou dočasné složky ~/.claude — nikdy ostrý server ani
skutečné nastavení.

    python3 tools/test_synchronizace.py
"""
import base64
import http.client
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-sync-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(TMP, "pc-start")
os.environ.pop("HUB_TEST", None)
os.environ.pop("HUB_SYNC_SERVER", None)
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)
os.makedirs(os.environ["CLAUDE_CONFIG_DIR"], exist_ok=True)

from hub import core, eleven, postavy, prizpusobeni  # noqa: E402
from hub import synchronizace as S  # noqa: E402
from gateway import nastaveni_sync as N  # noqa: E402
from gateway import server, shared  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

# Tajemství, která se nesmí nikdy objevit v ničem, co odejde na server.
TAJNE = {
    "gw_token": "gwtok-0d9f8e7c6b5a4d3c2b1a0f9e8d7c6b5a",
    "remote_token": "remote-5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c0d",
    "eleven": "el-api-key-8c7b6a5d4e3f2a1b0c9d8e7f",
    "google": "GOCSPX-supertajneheslo123456",
    "anthropic": "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    "github": "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    "verxee": "vxd_0123456789abcdef01234567",
    "clockify": "clk-OWQ3ZTY5ZmItZjM4Mi00YzQ1LWE0",
}


def prepni(slozka):
    """Udělá z `slozka` ~/.claude „počítače“ (core, eleven, CONFIG)."""
    os.makedirs(slozka, exist_ok=True)
    core.CLAUDE_DIR = slozka
    core.CONFIG_PATH = os.path.join(slozka, "hub-config.json")
    eleven.CONFIG_PATH = os.path.join(slozka, "elevenlabs.json")
    core.refresh()


def zapis_config(data):
    with open(core.CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    core.refresh()


def cti(cesta):
    with open(cesta, encoding="utf-8") as fh:
        return json.load(fh)


def plny_config(navic=None):
    """Konfig jako na opravdovém počítači — se vším, co se posílat nesmí."""
    return {
        "gw_token": TAJNE["gw_token"], "remote_token": TAJNE["remote_token"], "remote_enabled": True,
        "remote_port": 8761, "google_oauth": {"client_secret": TAJNE["google"], "refresh_token": "1//0gxyz"},
        "verxee_debug_klic": TAJNE["verxee"], "clockify_map": {"/home/x/projekt": "proj-1"},
        "gw_servers": [{"server": "https://jiny.example", "token": "tok-jiny-1234567890", "user": {"id": 9}}],
        "project_dirs": ["/home/tajny-clovek/Desktop"], "brain_dir": "/home/tajny-clovek/Obsidian",
        "prohlizec_okno": {"x": 10, "y": 20, "w": 800}, "bash": "/usr/bin/bash", "pocitac_id": "pc-123",
        "theme": "dark", "motiv": "", "panel": {"projekty": True, "terminal": False, "gw_token": "x"},
        "newtab": {"agent": True, "claude": False}, "show_archived": True, "novy_chat_agent": "claude",
        "prizpusobeni": {"o_mne": "Jsem Jura, dělám weby.", "veta": "Co dnes?", "osloveni": "ty",
                         "rychle": [{"nazev": "Shrň", "text": "Shrň mi to"}]},
        "profily_zarizeni": {"pc": {"pismo": "serif", "velikost": "l"}},
        **(navic or {}),
    }


def plny_eleven():
    with open(eleven.CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump({"api_key": TAJNE["eleven"], "voice_id": "Abcdefgh12345678", "voice_name": "Hlas",
                   "model_id": "eleven_flash_v2_5", "active": True}, fh)


class Tajemstvi(unittest.TestCase):
    """Druhá pojistka (stejná na obou stranách)."""

    ZLE = [
        "sk-ant-api03-AbCdEfGhIjKlMnOp", "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345", "github_pat_11ABCDEFG0123456789_abcdef",
        "xoxb-1234567890-abcdefghij", "AKIAIOSFODNN7EXAMPLE", "-----BEGIN RSA PRIVATE KEY-----\nMIIE",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc", "Authorization: Bearer abcdefghijklmnop1234",
        "https://api.example.com/x?access_token=abcdef123456", "https://x.cz/hook?key=0123456789abcdef",
        "AIzaSyA-0123456789abcdefghijklmnopqrstu", "vxd_0123456789abcdef01234567", "glpat-abcdefghij0123456789",
        "sk-proj-0123456789abcdefghijklmnop",
    ]
    DOBRE = ["Moje heslo si pamatuju sám, token od banky nemám.", "Bearer of good news", "https://alba-rosa.cz/?ref=web",
             "Odpovídej stručně.", "#e0356b", "claude", "skvělé-sk-", "eyJ je začátek JWT"]

    def test_zle_hodnoty(self):
        for mod in (S, N):
            for v in self.ZLE:
                self.assertTrue(mod.tajne(v), (mod.__name__, v))
                self.assertTrue(mod.tajne({"a": [{"b": v}]}), (mod.__name__, "vnořené", v))

    def test_dobre_hodnoty(self):
        for mod in (S, N):
            for v in self.DOBRE:
                self.assertEqual(mod.tajne(v), "", (mod.__name__, v))

    def test_zle_klice(self):
        for mod in (S, N):
            for k in ("gw_token", "API_KEY", "apiKey", "Authorization", "client_secret", "password", "heslo",
                      "refresh_token", "Cookie", "private-key", "session", "totp_secret", "credentials"):
                self.assertTrue(mod.tajne({"ok": 1, "x": {k: "nic"}}), (mod.__name__, k))


class Pocitac(unittest.TestCase):
    """Co appka posílá a co přijme — bez sítě."""

    def setUp(self):
        prepni(tempfile.mkdtemp(dir=TMP, prefix="pc-"))

    def test_snimek_neobsahuje_tajne_ani_cesty(self):
        zapis_config(plny_config())
        plny_eleven()
        postavy.uloz({"nazev": "Překladatel", "pokyny": "Překládej.", "slozka": TMP})
        snim = S.snimek()
        text = json.dumps(snim, ensure_ascii=False)
        for co, v in TAJNE.items():
            self.assertNotIn(v, text, co)
        for kus in ("tajny-clovek", "1//0gxyz", "tok-jiny", TMP, "prohlizec_okno", "8761", "pc-123", "/usr/bin/bash",
                    "gw_token", "api_key", "slozka", "clockify"):
            self.assertNotIn(kus, text, kus)
        for k in snim:
            self.assertRegex(k, N.KLIC_RE)
        # Co tam být má:
        self.assertEqual(snim["vzhled.pc.rezim"], "dark")
        self.assertEqual(snim["vzhled.pc.pismo"], "serif")
        self.assertEqual(snim["osobni.o_mne"], "Jsem Jura, dělám weby.")
        self.assertEqual(snim["panel.panel"], {"projekty": True, "terminal": False})
        self.assertEqual(snim["hlas.hlas"]["voice_id"], "Abcdefgh12345678")
        self.assertEqual(len([k for k in snim if k.startswith("agenti.")]), 1)
        # Brána by takový snímek přijala celý.
        N._over_zmeny({k: {"v": v, "t": 1} for k, v in snim.items()})

    def test_tajemstvi_ve_volnem_textu_neodejde(self):
        zapis_config(plny_config({"prizpusobeni": {"o_mne": "můj klíč je " + TAJNE["anthropic"]}}))
        postavy.uloz({"nazev": "Deploy", "pokyny": "Použij token " + TAJNE["github"]})
        snim = S.snimek()
        self.assertNotIn("osobni.o_mne", snim)
        self.assertFalse([k for k in snim if k.startswith("agenti.")])
        self.assertNotIn(TAJNE["anthropic"], json.dumps(snim))
        vynechane = set(S.snimek(filtr=False)) - set(snim)
        self.assertIn("osobni.o_mne", vynechane)

    def test_aplikace_neprijme_nic_mimo_seznam(self):
        zapis_config(plny_config())
        plny_eleven()
        stary_token = core.CONFIG["gw_token"]
        S._aplikuj({
            "vzhled.pc.gw_token": "zlo", "panel.panel": {"projekty": False, "zlo": True, "obsidian": "ano"},
            "panel.newtab": {"agent": False, "gw_token": True},       # tajně vypadající klíč → celé zahodit
            "hlas.hlas": {"voice_id": "Zzzzzzzz12345678", "voice_name": "Nový", "api_key": "UKRADENY"},
            "vzhled.telefon.motiv": "../../etc", "vzhled.pc.rezim": "evil", "vzhled.pc.pismo": "<script>",
            "agenti.0123456789ab": {"nazev": "Cizí", "pokyny": "x", "slozka": "/etc", "rezim": "bypassPermissions"},
            "agenti.NEPLATNE": {"nazev": "X"}, "osobni.o_mne": "Nové o mně", "osobni.neznamy": "x",
            "upozorneni.pc": {"hotovo": False, "system": True, "eval": "x"},
            "vzhled.akcent": "javascript:alert(1)", "panel.novy_chat_agent": "../x",
        })
        cfg = cti(core.CONFIG_PATH)
        self.assertEqual(cfg["gw_token"], stary_token)
        self.assertNotIn("vzhled", cfg)
        # Jen známé klíče; „gw_token“ uvnitř panelu je místní zbytek z konfigu, ne ze serveru.
        self.assertEqual(cfg["panel"], {"projekty": False, "terminal": False, "gw_token": "x"})
        self.assertEqual(cfg["newtab"], {"agent": True, "claude": False})
        self.assertEqual(cfg["theme"], "dark")
        self.assertEqual(cfg["prizpusobeni"]["o_mne"], "Nové o mně")
        self.assertEqual(cfg["prizpusobeni"]["akcent"], "")
        self.assertEqual(cfg["novy_chat_agent"], "claude")
        self.assertNotIn("telefon", cfg.get("profily_zarizeni", {}))
        self.assertEqual(cfg["profily_zarizeni"]["pc"]["pismo"], "serif")
        self.assertEqual(cfg["profily_zarizeni"]["pc"]["upozorneni"], {"hotovo": False})
        el = cti(eleven.CONFIG_PATH)
        self.assertEqual(el["api_key"], TAJNE["eleven"])
        self.assertEqual(el["voice_id"], "Abcdefgh12345678")        # hodnota s api_key se zahodila celá
        S._aplikuj({"hlas.hlas": {"voice_id": "Zzzzzzzz12345678", "voice_name": "Nový", "neznamy": 1}})
        el = cti(eleven.CONFIG_PATH)
        self.assertEqual((el["voice_id"], el["voice_name"], el["api_key"]), ("Zzzzzzzz12345678", "Nový", TAJNE["eleven"]))
        self.assertEqual(oct(os.stat(eleven.CONFIG_PATH).st_mode & 0o777), "0o600")
        agenti = postavy._nacti()
        self.assertEqual([a["id"] for a in agenti], ["0123456789ab"])
        self.assertEqual(agenti[0]["slozka"], "")
        self.assertEqual(agenti[0]["rezim"], "bypassPermissions")

    def test_vychozi_instalace(self):
        zapis_config({})
        self.assertTrue(S.je_vychozi(S.snimek()))
        # Okno samo zapíše prázdné volby zařízení — pořád čerstvá instalace.
        S.uloz_profil("pc", {"predcitat": False, "velikost": "", "stavradek": False})
        self.assertTrue(S.je_vychozi(S.snimek()))
        S.uloz_profil("pc", {"predcitat": True})
        self.assertFalse(S.je_vychozi(S.snimek()))
        zapis_config({"theme": "light"})
        self.assertFalse(S.je_vychozi(S.snimek()))

    def test_profily_zarizeni(self):
        zapis_config({"theme": "dark", "motiv": "", "profily_zarizeni": {"pc": {"pismo": "serif", "sirka": "wide"}}})
        p = S.profily()
        self.assertTrue(p["stejny"])
        self.assertEqual(p["pc"]["rezim"], "dark")
        self.assertEqual(p["telefon"], {})
        # Vypnutí „stejný všude“ dá telefonu kopii vzhledu počítače.
        p = S.nastav_stejny(False)
        self.assertFalse(p["stejny"])
        self.assertEqual(p["telefon"]["pismo"], "serif")
        self.assertEqual(p["telefon"]["rezim"], "dark")
        # Telefon jinak — počítač zůstane.
        motiv = os.path.join(core.CLAUDE_DIR, "hub-motivy", "namorni")
        os.makedirs(motiv)
        with open(os.path.join(motiv, "motiv.json"), "w") as fh:
            json.dump({"name": "Námořní", "barvy": {"dark": {"BG": "#0b1a2b"}}, "style": "motiv.css"}, fh)
        p = S.uloz_profil("telefon", {"rezim": "light", "velikost": "xl", "motiv": "namorni"})
        self.assertEqual(p["telefon"]["rezim"], "light")
        self.assertEqual(p["pc"]["rezim"], "dark")
        self.assertEqual(core.CONFIG["theme"], "dark")
        self.assertEqual(p["motiv_telefon"]["id"], "namorni")
        self.assertEqual(p["motiv_telefon"]["barvy"]["dark"]["BG"], "#0b1a2b")
        # Počítač přes profil = hub-config jako dřív.
        S.uloz_profil("pc", {"rezim": "light", "motiv": ""})
        self.assertEqual(core.CONFIG["theme"], "light")
        self.assertEqual(core.CONFIG["motiv"], "")
        with self.assertRaises(S.Chyba):
            S.uloz_profil("telefon", {"gw_token": "x"})
        with self.assertRaises(S.Chyba):
            S.uloz_profil("tablet", {"rezim": "dark"})
        with self.assertRaises(S.Chyba):
            S.uloz_profil("telefon", {"motiv": "../x"})
        snim = S.snimek(["vzhled"])
        self.assertEqual(snim["vzhled.telefon.velikost"], "xl")
        self.assertIs(snim["vzhled.stejny"], False)


class _Server(unittest.TestCase):
    """Skutečná brána na loopbacku a jeden účet na test."""

    @classmethod
    def setUpClass(cls):
        cls.a = Accounts(os.path.join(TMP, "accounts.db"))
        shared.ACCOUNTS = cls.a

        class Prostory:                      # žeton prostoru jako u běžícího prostoru
            procs = {}

            def user_for_pocitac(self, token):
                return cls.prostor_user if token == "zeton-prostoru" else None
        cls.gw = server.Gateway(("127.0.0.1", 0), cls.a, Prostory())
        cls.port = cls.gw.server_address[1]
        threading.Thread(target=cls.gw.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.gw.shutdown()
        cls.gw.server_close()

    def setUp(self):
        n = self.id().rsplit(".", 1)[-1]
        self.email = f"{n}@x.cz"
        self.uid = self.a.add(self.email, "heslo-heslo-123", name=n)
        self.user = self.a.get(self.email)
        type(self).prostor_user = self.user
        self.token = self.a.issue_token(self.user, "test", mfa=True)

    def req(self, method, path, body=None, token=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        if token:
            h["Authorization"] = "Bearer " + token
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = r.read().decode()
        c.close()
        try:
            return r.status, json.loads(out)
        except ValueError:
            return r.status, out


class Brana(_Server):
    """Úložiště na bráně přes HTTP."""

    def test_bez_prihlaseni_nic(self):
        self.assertEqual(self.req("GET", "/gw/nastaveni")[0], 401)
        self.assertEqual(self.req("GET", "/gw/nastaveni", token="spatny")[0], 401)
        self.assertEqual(self.req("GET", "/gw/nastaveni", headers={"Cookie": "gw_session=" + self.token})[0], 401)
        # Žeton prostoru jen na loopbacku, ne přes nginx (X-Real-IP).
        self.assertEqual(self.req("GET", "/gw/nastaveni", headers={"X-Hub-Pocitac": "zeton-prostoru"})[0], 200)
        self.assertEqual(self.req("GET", "/gw/nastaveni", headers={"X-Hub-Pocitac": "zeton-prostoru",
                                                                     "X-Real-IP": "1.2.3.4"})[0], 401)

    def test_profilovka(self):
        obr = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"a" * 30).decode()
        self.assertEqual(self.req("GET", "/gw/profilovka")[0], 401)
        self.assertEqual(self.req("POST", "/gw/profilovka", {"obr": obr})[0], 401)
        self.assertEqual(self.req("POST", "/gw/profilovka", {"obr": obr}, token=self.token)[0], 200)
        kod, d = self.req("GET", "/gw/profilovka", headers={"X-Hub-Pocitac": "zeton-prostoru"})
        self.assertEqual((kod, d["obr"]), (200, obr))
        self.assertNotIn("obr", self.req("GET", "/gw/profilovka?od=" + d["verze"], token=self.token)[1])
        self.assertEqual(self.req("POST", "/gw/profilovka", {"obr": "PHN2Zz4="}, token=self.token)[0], 400)

    def test_zapis_cteni_konflikt_historie(self):
        st, d = self.req("GET", "/gw/nastaveni", token=self.token)
        self.assertEqual((st, d["rev"], d["data"]), (200, 0, {}))
        st, d = self.req("POST", "/gw/nastaveni", {"rev": 0, "zmeny": {"vzhled.pc.rezim": {"v": "dark", "t": 1}},
                                                     "zarizeni": "PC 1"}, token=self.token)
        self.assertEqual((st, d["rev"]), (200, 1))
        # Starou revizí to neprojde.
        st, d = self.req("POST", "/gw/nastaveni", {"rev": 0, "zmeny": {"vzhled.pc.rezim": {"v": "light", "t": 2}}},
                         token=self.token)
        self.assertEqual((st, d["konflikt"], d["rev"]), (200, True, 1))
        # Čas z budoucnosti se srovná na čas brány.
        st, d = self.req("POST", "/gw/nastaveni", {"rev": 1, "zmeny": {"vzhled.pc.rezim": {"v": "light", "t": 9e12}},
                                                     "hromadne": True}, token=self.token)
        self.assertEqual(d["rev"], 2)
        st, d = self.req("GET", "/gw/nastaveni", token=self.token)
        self.assertLessEqual(d["data"]["vzhled.pc.rezim"]["t"], time.time())
        self.assertEqual(self.req("GET", "/gw/nastaveni?od=2", token=self.token)[1].get("stejne"), True)
        # Soubory jen pro bránu.
        cesta = os.path.join(N.DIR, "%d.json" % self.uid)
        self.assertEqual(stat.S_IMODE(os.stat(cesta).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(N.DIR).st_mode), 0o700)
        # Historie a obnova.
        st, h = self.req("GET", "/gw/nastaveni/historie", token=self.token)
        self.assertEqual([x["id"] for x in h["historie"]], [1])
        st, d = self.req("POST", "/gw/nastaveni/obnovit", {"id": 1}, token=self.token)
        self.assertEqual(d["rev"], 3)
        self.assertEqual(self.req("GET", "/gw/nastaveni", token=self.token)[1]["data"]["vzhled.pc.rezim"]["v"], "dark")
        self.assertEqual(self.req("POST", "/gw/nastaveni/obnovit", {"id": 99}, token=self.token)[0], 404)
        # Smazání.
        self.assertEqual(self.req("POST", "/gw/nastaveni/smazat", {}, token=self.token)[1]["rev"], 0)
        self.assertFalse(os.path.exists(cesta))

    def test_odmitne_tajne_a_cizi_klice(self):
        for zmeny in ({"gw_token": {"v": "x"}}, {"vzhled": {"v": 1}}, {"hesla.x": {"v": 1}},
                      {"vzhled.pc.token": {"v": "x"}}, {"osobni.api_key": {"v": "x"}},
                      {"osobni.o_mne": {"v": "klíč " + TAJNE["anthropic"]}},
                      {"hlas.hlas": {"v": {"voice_id": "x", "api_key": "y"}}},
                      {"agenti.0123456789ab": {"v": {"pokyny": [{"Authorization": "x"}]}}},
                      {"panel.pravy": {"v": {"vlastni": [{"text": "https://x.cz/?token=abcdefgh123"}]}}}):
            st, d = self.req("POST", "/gw/nastaveni", {"rev": 0, "zmeny": zmeny}, token=self.token)
            self.assertEqual(st, 400, zmeny)
        self.assertEqual(self.req("GET", "/gw/nastaveni", token=self.token)[1]["rev"], 0)
        st, _ = self.req("POST", "/gw/nastaveni", {"rev": 0, "zmeny": {"osobni.o_mne": {"v": "x" * (N.MAX_HODNOTA + 1)}}},
                         token=self.token)
        self.assertEqual(st, 413)
        # The gateway answers 413 before reading the body and closes; depending on
        # timing the client sees the 413 or a reset while still sending (behind
        # nginx it always gets the 413). Either way nothing may be stored.
        try:
            st, _ = self.req("POST", "/gw/nastaveni", b"{" + b" " * (N.MAX_POZADAVEK + 10) + b"}", token=self.token)
        except (BrokenPipeError, ConnectionResetError):
            st = 413
        self.assertEqual(st, 413)
        self.assertEqual(self.req("GET", "/gw/nastaveni", token=self.token)[1]["rev"], 0)

    def test_uzivatele_oddeleni(self):
        self.req("POST", "/gw/nastaveni", {"rev": 0, "zmeny": {"osobni.veta": {"v": "moje", "t": 1}}}, token=self.token)
        jiny = self.a.add("jiny-" + self.email, "heslo-heslo-123")
        t2 = self.a.issue_token(self.a.by_id(jiny), "test", mfa=True)
        self.assertEqual(self.req("GET", "/gw/nastaveni", token=t2)[1]["data"], {})


class Synchronizace(_Server):
    """Celý tok přes appku: počítače A, B, C proti bráně na loopbacku."""

    def pc(self, jmeno, config=None):
        prepni(os.path.join(TMP, f"{self.id().rsplit('.', 1)[-1]}-{jmeno}"))
        if config is not None:
            zapis_config({**config, "gw_server": self.url, "gw_token": self.token,
                          "gw_user": {"id": self.uid, "email": self.email}})

    def na(self, jmeno):
        prepni(os.path.join(TMP, f"{self.id().rsplit('.', 1)[-1]}-{jmeno}"))

    def server_data(self):
        return self.req("GET", "/gw/nastaveni", token=self.token)[1]

    def test_novy_pocitac_stahne_a_zmeny_se_sbehnou(self):
        self.pc("A", plny_config())
        plny_eleven()
        agent = postavy.uloz({"nazev": "Copywriter", "pokyny": "Piš prodejně.", "startery": ["Napiš popis"]})
        st = S.sync()
        self.assertFalse(st["chyba"], st)
        self.assertFalse(st["rozhodnout"])
        data = self.server_data()
        surovy = json.dumps(data, ensure_ascii=False)
        for co, v in TAJNE.items():
            self.assertNotIn(v, surovy, co)
        self.assertNotIn("tajny-clovek", surovy)
        self.assertIn("agenti." + agent["id"], data["data"])

        # B: čerstvá instalace → stáhne bez ptaní.
        self.pc("B", {})
        st = S.sync()
        self.assertFalse(st["rozhodnout"], st)
        self.assertEqual(core.CONFIG["theme"], "dark")
        self.assertEqual(prizpusobeni.nacti()["o_mne"], "Jsem Jura, dělám weby.")
        self.assertEqual(S.profily()["pc"]["pismo"], "serif")
        self.assertEqual([a["id"] for a in postavy._nacti()], [agent["id"]])
        self.assertEqual(cti(eleven.CONFIG_PATH)["voice_id"], "Abcdefgh12345678")
        self.assertNotIn("api_key", cti(eleven.CONFIG_PATH))
        self.assertNotIn("remote_token", cti(core.CONFIG_PATH))
        self.assertGreater(st["zmena"], 0)

        # A i B změní totéž; později zjištěná změna (B) vyhraje a sběhne se.
        self.na("A")
        prizpusobeni.uloz({"veta": "Věta z A"})
        S.sync()
        self.na("B")
        prizpusobeni.uloz({"veta": "Věta z B"})
        S.sync()
        self.assertEqual(prizpusobeni.nacti()["veta"], "Věta z B")
        self.na("A")
        S.sync()
        self.assertEqual(prizpusobeni.nacti()["veta"], "Věta z B")

        # Smazaný agent zmizí i jinde.
        postavy.smaz(agent["id"])
        S.sync()
        self.assertIsNone(self.server_data()["data"]["agenti." + agent["id"]]["v"])
        self.na("B")
        S.sync()
        self.assertEqual(postavy._nacti(), [])

        # Klíč k ElevenLabs zůstal jen na A.
        self.na("A")
        self.assertEqual(cti(eleven.CONFIG_PATH)["api_key"], TAJNE["eleven"])

    def test_prvni_prihlaseni_se_zepta_a_slouci(self):
        self.pc("A", plny_config())
        a1 = postavy.uloz({"nazev": "Agent z A", "pokyny": "A"})
        S.sync()
        self.pc("C", {"theme": "light", "prizpusobeni": {"veta": "Moje věta z C",
                                                         "rychle": [{"nazev": "C", "text": "Zpráva z C"}]}})
        a2 = postavy.uloz({"nazev": "Agent z C", "pokyny": "C"})
        st = S.sync()
        self.assertTrue(st["rozhodnout"])
        self.assertEqual(self.server_data()["rev"], 1)                  # nic se neposlalo
        self.assertEqual(core.CONFIG["theme"], "light")                 # ani nepřepsalo
        st = S.sync(rucne=True, volba="sloucit")
        self.assertFalse(st["rozhodnout"])
        self.assertFalse(st["chyba"])
        self.assertEqual({a["id"] for a in postavy._nacti()}, {a1["id"], a2["id"]})
        self.assertEqual(core.CONFIG["theme"], "dark")                  # rozdíl → server
        n = prizpusobeni.nacti()
        self.assertEqual(n["veta"], "Co dnes?")
        self.assertEqual([r["text"] for r in n["rychle"]], ["Shrň mi to", "Zpráva z C"])
        data = self.server_data()["data"]
        self.assertIn("agenti." + a2["id"], data)
        self.assertEqual(len(data["osobni.rychle"]["v"]), 2)
        # Hromadný zápis nechal v historii předchozí stav.
        self.assertTrue(self.req("GET", "/gw/nastaveni/historie", token=self.token)[1]["historie"])

    def test_nahrat_a_stahnout(self):
        self.pc("A", plny_config())
        S.sync()
        self.pc("D", {"theme": "light"})
        self.assertTrue(S.sync()["rozhodnout"])
        S.sync(volba="nahrat")
        self.assertEqual(self.server_data()["data"]["vzhled.pc.rezim"]["v"], "light")
        self.na("A")
        S.sync()
        self.assertEqual(core.CONFIG["theme"], "light")
        self.pc("E", {"theme": "dark", "show_archived": True})
        self.assertTrue(S.sync()["rozhodnout"])
        S.sync(volba="stahnout")
        self.assertEqual(core.CONFIG["theme"], "light")

    def test_soubeh_zkusi_znovu(self):
        self.pc("A", plny_config())
        S.sync()
        prizpusobeni.uloz({"veta": "Nová"})
        puvodni = S._volat
        stalo = []

        def volat(cesta, payload=None):
            if payload and "zmeny" in payload and not stalo:
                stalo.append(1)            # mezitím zapsal jiný počítač
                N.zapsat(self.user, {"osobni.delka": {"v": "strucne", "t": time.time()}}, payload["rev"], "jiný")
            return puvodni(cesta, payload)
        with mock.patch.object(S, "_volat", volat):
            st = S.sync()
        self.assertFalse(st["chyba"])
        data = self.server_data()["data"]
        self.assertEqual(data["osobni.veta"]["v"], "Nová")
        self.assertEqual(prizpusobeni.nacti()["delka"], "strucne")

    def test_obnova_z_historie(self):
        self.pc("A", plny_config())
        S.sync()
        prizpusobeni.uloz({"veta": "Omyl"})
        with mock.patch.object(N, "SNIMEK_S", 0):
            S.sync()
            h = S.historie()["historie"]
            self.assertTrue(h)
            S.obnovit(h[-1]["id"])
        self.assertEqual(prizpusobeni.nacti()["veta"], "Co dnes?")

    def test_vypnuta_skupina_a_vypnuto(self):
        self.pc("A", plny_config())
        S.nastav(skupiny={"agenti": False, "osobni": False})
        postavy.uloz({"nazev": "Soukromý", "pokyny": "x"})
        S.sync()
        data = self.server_data()["data"]
        self.assertFalse([k for k in data if k.startswith(("agenti.", "osobni."))])
        S.nastav(zapnout=False)
        rev = self.server_data()["rev"]
        zapis_config({**cti(core.CONFIG_PATH), "theme": "light"})
        S.sync()
        self.assertEqual(self.server_data()["rev"], rev)

    def test_telefon_dostane_svuj_vzhled(self):
        self.pc("A", plny_config())
        S.nastav_stejny(False)
        S.uloz_profil("telefon", {"velikost": "xl", "rezim": "light"})
        S.sync()
        # Prostor na serveru (telefon) si nastavení bere žetonem prostoru.
        self.pc("prostor", None)
        zapis_config({"gateway_user": {"id": self.uid, "email": self.email}})
        with mock.patch.dict(os.environ, {"HUB_POCITAC_URL": self.url, "HUB_POCITAC_TOKEN": "zeton-prostoru"}):
            st = S.sync()
            self.assertTrue(st["prostor"])
            self.assertFalse(st["chyba"], st)
        p = S.profily()
        self.assertFalse(p["stejny"])
        self.assertEqual(p["telefon"]["velikost"], "xl")
        self.assertEqual(p["telefon"]["rezim"], "light")
        self.assertEqual(p["pc"]["rezim"], "dark")

    def test_prostor_bez_nastaveni_nic_nenahraje(self):
        self.pc("prostor2", None)
        zapis_config({"gateway_user": {"id": self.uid, "email": self.email}, "theme": "light"})
        with mock.patch.dict(os.environ, {"HUB_POCITAC_URL": self.url, "HUB_POCITAC_TOKEN": "zeton-prostoru"}):
            S.sync()
        self.assertEqual(self.server_data()["rev"], 0)

    def test_zkusebni_hub_na_server_nesaha(self):
        self.pc("T", plny_config())
        with mock.patch.object(core, "TEST_MODE", True), mock.patch.object(S, "_volat") as volat:
            self.assertEqual(S.ucet(), "")
            S.sync()
            volat.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
