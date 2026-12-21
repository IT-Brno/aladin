#!/usr/bin/env python3
"""Panel vpravo (hub/pravy_panel.py): očištění vstupu, limity, vlastní akce
(popisky, příkazy, jen http(s) odkazy), uložení do hub-config a endpoint
/api/pravy-panel.
Spuštění: python3 tools/test_pravy_panel.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import core, pravy_panel as P  # noqa: E402


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._stare = (core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh)
        core.CLAUDE_DIR = self.dir
        core.CONFIG_PATH = os.path.join(self.dir, "hub-config.json")
        core.CONFIG = dict(core.DEFAULTS)
        core.refresh = lambda: core.CONFIG.update(core.load_config())

    def tearDown(self):
        core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh = self._stare
        shutil.rmtree(self.dir, ignore_errors=True)


def akce(**kw):
    return {"nazev": "Shrň den", "typ": "prompt", "text": "Shrň, co jsme dnes udělali.", **kw}


class Sekce(Zaklad):
    def test_vychozi(self):
        n = P.nacti()
        self.assertEqual(n["sekce"], ["prehled", "akce", "stopky"])
        self.assertEqual((n["skryte_sekce"], n["poradi_akci"], n["skryte_akce"], n["vlastni"]), ([], [], [], []))

    def test_poradi_a_zakladni_vzdy_zustanou(self):
        n = P.normalizuj({"sekce": ["stopky", "plugin:moje-pocasi", "STOPKY", "nesmysl", "<script>", 5]})
        # Duplicitní/neplatné ven, chybějící základní sekce na konec.
        self.assertEqual(n["sekce"], ["stopky", "plugin:moje-pocasi", "prehled", "akce"])

    def test_skryte_sekce(self):
        n = P.normalizuj({"skryte_sekce": ["prehled", "prehled", "x y", "plugin:a:b"]})
        self.assertEqual(n["skryte_sekce"], ["prehled", "plugin:a:b"])

    def test_limit_poctu_id(self):
        n = P.normalizuj({"poradi_akci": [f"skill:s{i}" for i in range(500)],
                          "sekce": [f"plugin:p{i}" for i in range(100)]})
        self.assertEqual(len(n["poradi_akci"]), P.MAX_AKCI)
        self.assertLessEqual(len(n["sekce"]), P.MAX_SEKCI + len(P.ZAKLADNI_SEKCE))

    def test_spatne_typy(self):
        for zmena in ({"sekce": "akce"}, {"skryte_akce": {"a": 1}}, {"vlastni": "ahoj"}):
            with self.assertRaises(ValueError, msg=zmena):
                P.normalizuj(zmena)
        with self.assertRaises(ValueError):
            P.normalizuj(["nic"])

    def test_id_akci(self):
        n = P.normalizuj({"poradi_akci": ["skill:deploy", "plugin:pocasi:dnes", "vlastni:ab12",
                                          "plugin:jen-id", "javascript:alert(1)", "skill:"]})
        # vlastni:ab12 neexistuje → pryč; plugin bez slugu a nesmysly taky.
        self.assertEqual(n["poradi_akci"], ["skill:deploy", "plugin:pocasi:dnes"])


class Vlastni(Zaklad):
    def test_prompt(self):
        n = P.normalizuj({"vlastni": [akce(ikona="i-note")]})
        v = n["vlastni"][0]
        self.assertRegex(v["id"], r"^[a-f0-9]{8}$")
        self.assertEqual((v["nazev"], v["ikona"], v["typ"]), ("Shrň den", "i-note", "prompt"))

    def test_popisek_se_vycisti_a_orizne(self):
        v = P.normalizuj({"vlastni": [akce(nazev="  Ahoj\x00\n\t  světe\u202e\x85 " + "x" * 200)]})["vlastni"][0]
        self.assertTrue(v["nazev"].startswith("Ahoj světe"))
        self.assertLessEqual(len(v["nazev"]), P.MAX_NAZEV)
        for zly in ("\x00", "\n", "\t", "\u202e", "\x85"):
            self.assertNotIn(zly, v["nazev"])

    def test_html_v_popisku_zustane_textem(self):
        # Kreslí se přes textContent; server jen nesmí nic rozbít ani zahodit.
        v = P.normalizuj({"vlastni": [akce(nazev="<img src=x onerror=alert(1)>")]})["vlastni"][0]
        self.assertEqual(v["nazev"], "<img src=x onerror=alert(1)>"[:P.MAX_NAZEV])

    def test_text_limit(self):
        v = P.normalizuj({"vlastni": [akce(text="a" * 10000)]})["vlastni"][0]
        self.assertEqual(len(v["text"]), P.MAX_TEXT)

    def test_prazdne_a_spatne(self):
        for spatna in (akce(nazev="   "), akce(text=""), akce(typ="shell"),
                       {"nazev": "X", "typ": "agent", "agent": "../etc"},
                       {"nazev": "X", "typ": "agent"}, "text", None):
            with self.assertRaises(ValueError, msg=spatna):
                P.normalizuj({"vlastni": [spatna]})

    def test_neznama_ikona_vychozi(self):
        v = P.normalizuj({"vlastni": [akce(ikona="i-neexistuje\"><script>")]})["vlastni"][0]
        self.assertEqual(v["ikona"], P.VYCHOZI_IKONA)

    def test_limit_poctu(self):
        P.normalizuj({"vlastni": [akce() for _ in range(P.MAX_VLASTNICH)]})
        with self.assertRaises(ValueError):
            P.normalizuj({"vlastni": [akce() for _ in range(P.MAX_VLASTNICH + 1)]})

    def test_id_unikatni_a_zachovane(self):
        n = P.normalizuj({"vlastni": [akce(id="abc"), akce(id="abc"), akce(id="ZLÉ ID")]})
        ids = [v["id"] for v in n["vlastni"]]
        self.assertEqual(ids[0], "abc")
        self.assertEqual(len(set(ids)), 3)

    def test_slash(self):
        n = P.normalizuj({"vlastni": [akce(typ="slash", text="status"),
                                      akce(typ="slash", text="/screenshot …"),
                                      akce(typ="slash", text="/review\nrm -rf /")]})
        self.assertEqual([v["text"] for v in n["vlastni"]], ["/status", "/screenshot …", "/review rm -rf /"])
        for zly in ("/", "/ x", "//x", "/" + "a" * 100, "/a;b"):
            with self.assertRaises(ValueError, msg=zly):
                P.normalizuj({"vlastni": [akce(typ="slash", text=zly)]})
        v = P.normalizuj({"vlastni": [akce(typ="slash", text="/a " + "x" * 1000)]})["vlastni"][0]
        self.assertLessEqual(len(v["text"]), P.MAX_SLASH)

    def test_url_jen_http(self):
        for dobra in ("https://example.com", "http://localhost:8080/x?y=1#z", "HTTPS://Example.com/ě"):
            v = P.normalizuj({"vlastni": [akce(typ="url", text=dobra)]})["vlastni"][0]
            self.assertEqual(v["text"], dobra)
        for zla in ("javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,x", "file:///etc/passwd",
                    "ftp://example.com", "//example.com", "example.com", "https://", "https:///x",
                    "https://exa mple.com", "https://example.com/\x00", "https://example.com\n.evil",
                    "https:\\\\evil.com", "https://@", " ", "https://" + "a" * 3000, "vbscript:x"):
            with self.assertRaises(ValueError, msg=zla):
                P.normalizuj({"vlastni": [akce(typ="url", text=zla)]})

    def test_agent(self):
        v = P.normalizuj({"vlastni": [{"nazev": "Překlad", "typ": "agent", "agent": "0123456789ab",
                                       "text": "Přelož:"}]})["vlastni"][0]
        self.assertEqual((v["agent"], v["text"]), ("0123456789ab", "Přelož:"))
        v = P.normalizuj({"vlastni": [{"nazev": "Jen chat", "typ": "agent", "agent": "x1"}]})["vlastni"][0]
        self.assertEqual(v["text"], "")
        # Agent nemá cizí klíče z jiného typu a naopak.
        v = P.normalizuj({"vlastni": [akce(agent="0123456789ab", navic=1)]})["vlastni"][0]
        self.assertNotIn("agent", v)
        self.assertNotIn("navic", v)

    def test_smazana_vlastni_zmizi_z_poradi(self):
        n = P.normalizuj({"vlastni": [akce(id="aa"), akce(id="bb")],
                          "poradi_akci": ["vlastni:bb", "skill:deploy", "vlastni:aa"],
                          "skryte_akce": ["vlastni:aa"]})
        n = P.normalizuj({"vlastni": [n["vlastni"][1]]}, n)
        self.assertEqual(n["poradi_akci"], ["vlastni:bb", "skill:deploy"])
        self.assertEqual(n["skryte_akce"], [])


class Ulozeni(Zaklad):
    def test_uloz_zmeni_jen_predane(self):
        P.uloz({"skryte_sekce": ["stopky"]})
        P.uloz({"vlastni": [akce()]})
        with open(core.CONFIG_PATH, encoding="utf-8") as fh:
            ulozeno = json.load(fh)[P.KLIC]
        self.assertEqual(ulozeno["skryte_sekce"], ["stopky"])
        self.assertEqual(len(ulozeno["vlastni"]), 1)

    def test_nahradit_vrati_vychozi(self):
        P.uloz({"skryte_sekce": ["stopky"], "vlastni": [akce()]})
        self.assertEqual(P.uloz({}, nahradit=True), P.VYCHOZI)

    def test_chyba_nic_nezapise(self):
        P.uloz({"skryte_sekce": ["akce"]})
        with self.assertRaises(ValueError):
            P.uloz({"vlastni": [akce(typ="url", text="javascript:alert(1)")], "skryte_sekce": []})
        self.assertEqual(P.nacti()["skryte_sekce"], ["akce"])

    def test_ostatni_klice_zustanou(self):
        with open(core.CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump({"muj_jmeno": "Jura", "prizpusobeni": {"veta": "Ahoj"}}, fh)
        P.uloz({"skryte_sekce": ["prehled"]})
        with open(core.CONFIG_PATH, encoding="utf-8") as fh:
            cfg = json.load(fh)
        self.assertEqual((cfg["muj_jmeno"], cfg["prizpusobeni"]), ("Jura", {"veta": "Ahoj"}))

    def test_rozbity_config_nespadne(self):
        core.CONFIG[P.KLIC] = {"sekce": "nesmysl", "skryte_sekce": ["stopky"],
                               "vlastni": [akce(), {"nazev": "zlá", "typ": "url", "text": "javascript:x"}, 7]}
        n = P.nacti()
        self.assertEqual(n["sekce"], ["prehled", "akce", "stopky"])
        self.assertEqual(n["skryte_sekce"], ["stopky"])
        self.assertEqual([v["nazev"] for v in n["vlastni"]], ["Shrň den"])
        core.CONFIG[P.KLIC] = "nesmysl"
        self.assertEqual(P.nacti(), P.VYCHOZI)

    def test_stav(self):
        s = P.stav()
        self.assertTrue(s["ok"])
        self.assertEqual(s["limity"]["vlastni"], P.MAX_VLASTNICH)
        self.assertIn("i-bolt", s["ikony"])


class Endpoint(unittest.TestCase):
    """/api/pravy-panel na skutečném zkušebním hubu (dočasné ~/.claude a domov)."""

    @classmethod
    def setUpClass(cls):
        import re
        import subprocess
        import time
        import urllib.parse
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.tmp = tempfile.mkdtemp(prefix="hub-pravy-panel-")
        cls.cfg, home = os.path.join(cls.tmp, "claude"), os.path.join(cls.tmp, "home")
        os.makedirs(cls.cfg)
        os.makedirs(home)
        env = {"HOME": home, "USERPROFILE": home, "PATH": os.environ.get("PATH", ""),
               "LANG": "C.UTF-8", "CLAUDE_CONFIG_DIR": cls.cfg, "HUB_TEST": "1"}
        cls.hub = subprocess.Popen([sys.executable, os.path.join(root, "claude-hub.py"), "--no-browser", "--test"],
                                   cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        url, konec = "", time.time() + 30
        while time.time() < konec and not url:
            line = cls.hub.stdout.readline()
            if not line and cls.hub.poll() is not None:
                break
            m = re.search(r"http://127\.0\.0\.1:\d+/\?t=[\w-]+", line)
            url = m.group(0) if m else ""
        if not url:
            cls.tearDownClass()
            raise unittest.SkipTest("zkušební hub nenastartoval")
        cls.u = urllib.parse.urlsplit(url)
        cls.token = urllib.parse.parse_qs(cls.u.query)["t"][0]

    @classmethod
    def tearDownClass(cls):
        import subprocess
        cls.hub.terminate()
        try:
            cls.hub.wait(10)
        except subprocess.TimeoutExpired:
            cls.hub.kill()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def volej(self, body=None):
        import http.client
        c = http.client.HTTPConnection(self.u.hostname, self.u.port, timeout=10)
        try:
            c.request("GET" if body is None else "POST", f"/api/pravy-panel?t={self.token}",
                      body=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type": "application/json",
                               "Origin": f"http://{self.u.hostname}:{self.u.port}"})
            r = c.getresponse()
            return r.status, json.loads(r.read().decode("utf-8"))
        finally:
            c.close()

    def ulozeno(self):
        with open(os.path.join(self.cfg, "hub-config.json"), encoding="utf-8") as fh:
            return json.load(fh).get(P.KLIC)

    def test_get_post_chyba_a_reset(self):
        kod, d = self.volej()
        self.assertEqual(kod, 200)
        self.assertEqual(d["nastaveni"], P.VYCHOZI)
        kod, d = self.volej({"nastaveni": {"skryte_sekce": ["stopky"], "sekce": ["akce", "prehled"],
                                           "vlastni": [akce(id="ab12")], "poradi_akci": ["vlastni:ab12"]}})
        self.assertEqual(kod, 200)
        self.assertEqual(d["nastaveni"]["sekce"], ["akce", "prehled", "stopky"])
        self.assertEqual(self.ulozeno()["vlastni"][0]["id"], "ab12")
        # Špatná adresa: 400 s větou pro člověka a nic se nezmění.
        kod, d = self.volej({"nastaveni": {"vlastni": [akce(typ="url", text="javascript:alert(1)")]}})
        self.assertEqual(kod, 400)
        self.assertIn("http", d["error"])
        self.assertEqual(self.ulozeno()["vlastni"][0]["typ"], "prompt")
        for zle in ({"nastaveni": "nesmysl"}, {"nastaveni": {"sekce": "nesmysl"}}):
            kod, d = self.volej(zle)
            self.assertEqual(kod, 400, zle)
        kod, d = self.volej({})               # prázdná změna = nic se nemění
        self.assertEqual((kod, d["nastaveni"]["skryte_sekce"]), (200, ["stopky"]))
        kod, d = self.volej({"nahradit": True})
        self.assertEqual((kod, d["nastaveni"]), (200, P.VYCHOZI))
        self.assertEqual(self.ulozeno(), P.VYCHOZI)


if __name__ == "__main__":
    unittest.main(verbosity=2)
