#!/usr/bin/env python3
"""Komunita (hub/komunita.py, gateway/komunita.py) a odebírání napojení
(hub/napojeni_odebrat.py).

Nejdůležitější je síto receptů: kolegům nesmí nikdy odejít token, API klíč,
heslo, OAuth údaje, hlavička, proměnná prostředí, cesta na disku ani paměť.
Proto tu je hodně zlých vstupů — a kontrola, že brána síto použije i na to,
co jí pošle hub (kterému nevěří), i na to, co už leží v registru.

Bez sítě a bez skutečného ~/.claude:  python3 tools/test_komunita.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-komunita-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ["HUB_GW_KOMUNITA_DIR"] = os.path.join(TMP, "komunita")

from hub import komunita as K  # noqa: E402
from hub import napojeni_odebrat as NO  # noqa: E402

# Tajemství, která se nesmí dostat ven — v každém tvaru, ve kterém je lidi píšou.
TAJNE = [
    "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    "sk-proj-1234567890abcdefABCDEF",
    "ghp_1234567890abcdefghijABCDEFGHIJ123456",
    "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz",
    "xoxb-" + "123456789012-1234567890123-AbCdEfGhIjKlMnOp",
    "AKIAIOSFODNN7EXAMPLE",
    "AIzaSyA1234567890abcdefghijklmnopqrstu",
    "ya29.a0AfH6SMBx1234567890abcdefghij",
    "EAAGm0PX4ZCpsBAKZBZCZA1234567890abcdefghijklmnop",
    "glpat-abcdefghij1234567890",
    "sk_live_" + "abcdefghijklmnop12345678",
    "npm_abcdefghijklmnopqrstuvwxyz0123456789",
    "hf_abcdefghijklmnopqrstuvwxyz0123456789",
    "-----BEGIN OPENSSH PRIVATE KEY-----",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
    "Authorization: Bearer abcdefghijklmnop1234567890",
    "heslo: Tajne123!",
    "password=hunter2hunter2",
    "API_KEY = 'abcd1234efgh'",
    "client_secret: GOCSPX-abcdefghijklmnop",
    "klíč: 1234abcd5678",
    "https://jan:heslo@example.com/mcp",
    "https://api.example.com/mcp?api_key=abcdef123456",
    "a8f5f167f44f4964e6c998dee827110c",                     # hex 32
    "Zt8qL3vR9xK2mN7pQ4wE6yU1iO5aS0dF",                     # náhodný base62
]
CESTY = [
    "/home/jura/projekty/tajne", "~/Desktop/klienti", "C:\\Users\\jura\\Documents",
    "C:/Users/jura", "/Users/jura/Library", "file:///etc/passwd", "\\\\server\\share\\x",
    "/opt/lampp/htdocs/eshop", "%USERPROFILE%\\x", "$HOME/.ssh",
]


def agent(**kw):
    a = {"nazev": "Copywriter", "popis": "Píše texty na web.", "ikona": "✍", "barva": "#2563eb",
         "pokyny": "Piš krátce a česky. Odkazuj na https://example.com/navod.", "styl": "strucny",
         "startery": ["Napiš popisek produktu"], "model": "sonnet", "effort": "high", "rezim": ""}
    a.update(kw)
    return {"druh": "agent", "agent": a}


class SitoTextu(unittest.TestCase):
    def test_tajemstvi_najde(self):
        for t in TAJNE:
            with self.subTest(t=t):
                self.assertTrue(K.najdi_problemy("Tady je to: " + t + " a dál."), t)

    def test_schovane_tajemstvi(self):
        """Neviditelné znaky a široké tvary písmen klíč neschovají."""
        for t in ("ghp_1234567890\u200babcdefghijABCDEFGHIJ123456",
                  "ｇｈｐ＿1234567890abcdefghijABCDEFGHIJ123456",
                  "sk-ant-\u2060api03-AbCdEfGhIjKlMnOpQrStUvWx",
                  "hes\u00adlo: Tajne123!"):
            with self.subTest(t=t):
                self.assertTrue(K.najdi_problemy(t), t)
                with self.assertRaises(K.Odmitnuto):
                    K.cisty_recept(agent(pokyny="Použij " + t))

    def test_cesty_najde(self):
        for c in CESTY:
            with self.subTest(c=c):
                self.assertIn("cesta na tvém počítači", K.najdi_problemy("Soubory jsou v " + c), c)

    def test_bezny_text_projde(self):
        for t in ("Piš česky a stručně.", "Odkaz: https://github.com/anthropics/claude-code/issues",
                  "Hesla sem nikdy nepiš — patří do napojení.", "Použij token, který máš v napojení.",
                  "Na adrese https://www.example.com/home/produkty najdeš katalog.",
                  "Klíč úspěchu je trpělivost.", "Odpovídej do 200 slov."):
            with self.subTest(t=t):
                self.assertEqual(K.najdi_problemy(t), [], t)


class SitoAdres(unittest.TestCase):
    def test_dobre_adresy(self):
        for u, cil in (("https://mcp.freelo.io/mcp", "https://mcp.freelo.io/mcp"),
                       ("https://MCP.Example.com/v1/mcp", "https://mcp.example.com/v1/mcp"),
                       ("https://api.githubcopilot.com/mcp/x/all", "https://api.githubcopilot.com/mcp/x/all"),
                       ("https://alba-rosa.cz/fileStorage/mcp", "https://alba-rosa.cz/fileStorage/mcp"),
                       ("https://mcp.example.com:443/sse", "https://mcp.example.com/sse")):
            with self.subTest(u=u):
                self.assertEqual(K.cista_url(u), cil)

    def test_zle_adresy(self):
        for u in ("http://mcp.example.com/mcp",                       # bez https
                  "https://user:pass@mcp.example.com/mcp",            # přihlášení
                  "https://token@mcp.example.com/mcp",
                  "https://mcp.example.com/mcp?key=abc123",           # parametr
                  "https://mcp.example.com/mcp?x=1",
                  "https://mcp.example.com/mcp#token=abc",
                  "https://mcp.example.com:8443/mcp",                 # port
                  "https://127.0.0.1/mcp", "https://10.0.0.5/mcp", "https://[::1]/mcp",
                  "https://localhost/mcp", "https://nas.local/mcp", "https://wiki.internal/mcp",
                  "https://intranet/mcp",
                  "https://actions.zapier.com/mcp/sk-ak-abcdefghijklmnop1234/sse",   # klíč v cestě
                  "https://mcp.zapier.com/api/mcp/s/3f2b8c1e-9d4a-4b7e-8c2f-1a2b3c4d5e6f/mcp",
                  "https://mcp.example.com/a8f5f167f44f4964e6c998dee827110c/mcp",
                  "https://mcp.example.com/u/Zt8qL3vR9xK2mN7pQ4wE6yU1/mcp",
                  "https://mcp.example.com/%2e%2e/mcp", "https://mcp.example.com/a b",
                  "https://mcp.example.com/mcp\\x", "javascript:alert(1)", "file:///etc/passwd",
                  "", "x" * 400):
            with self.subTest(u=u):
                with self.assertRaises(K.Odmitnuto):
                    K.cista_url(u)


class SitoReceptu(unittest.TestCase):
    def test_vystup_jen_zname_pole(self):
        """Cokoli navíc (env, headers, token, cesta…) z receptu tiše zmizí."""
        navic = {"env": {"API_KEY": "x"}, "headers": {"Authorization": "Bearer abc"}, "token": "ghp_x",
                 "oauth": {"clientSecret": "s"}, "command": "/home/x/bin/mcp", "args": ["--key", "x"],
                 "cesta": "/home/x", "pamet": "tajná paměť", "installPath": "/home/x/.claude"}
        for r, pole in (({"druh": "plugin", "id": "unslop@heydamir", "marketplace": "heydamir/unslop"},
                         {"druh", "id", "marketplace"}),
                        ({"druh": "skill", "name": "deploy"}, {"druh", "zdroj", "name"}),
                        ({"druh": "appka", "id": "hodiny"}, {"druh", "id"}),
                        ({"druh": "napojeni", "typ": "sluzba", "id": "freelo"}, {"druh", "typ", "id"}),
                        ({"druh": "napojeni", "typ": "katalog", "id": "context7"}, {"druh", "typ", "id"}),
                        ({"druh": "napojeni", "typ": "url", "nazev": "notion", "url": "https://mcp.notion.com/mcp"},
                         {"druh", "typ", "nazev", "url"}),
                        ({"druh": "napojeni", "typ": "claudeai", "nazev": "Gmail"}, {"druh", "typ", "nazev"})):
            with self.subTest(r=r):
                out = K.cisty_recept(dict(r, **navic))
                self.assertEqual(set(out), pole)
                self.assertNotIn("ghp_", json.dumps(out))
                self.assertNotIn("/home", json.dumps(out))

    def test_agent_bez_pameti_a_slozky(self):
        out = K.cisty_recept(dict(agent(pamet="tajemství z paměti", slozka="/home/jura/x", napojeni=["gmail"],
                                        verze=[{"pokyny": "stará verze s heslo: abc12345"}],
                                        plany=[{"zadani": "x"}], id="abcdef123456"), ))
        a = out["agent"]
        self.assertEqual(set(a), {"nazev", "popis", "ikona", "barva", "pokyny", "styl", "startery",
                                  "model", "effort", "rezim"})
        self.assertNotIn("paměti", json.dumps(out, ensure_ascii=False))
        # Agent uvnitř receptu taky jen známá pole (vnořená pole navíc pryč).
        out2 = K.cisty_recept({"druh": "agent", "agent": dict(agent()["agent"], pamet="x", slozka="/home/x")})
        self.assertNotIn("pamet", out2["agent"])
        self.assertNotIn("slozka", out2["agent"])

    def test_agent_s_tajemstvim_neprojde(self):
        for t in TAJNE + CESTY:
            for pole in ("pokyny", "popis", "nazev"):
                with self.subTest(t=t, pole=pole):
                    with self.assertRaises(K.Odmitnuto):
                        K.cisty_recept(agent(**{pole: "Text " + t}))
            with self.subTest(t=t, pole="startery"):
                with self.assertRaises(K.Odmitnuto):
                    K.cisty_recept(agent(startery=["ok", "Použij " + t]))

    def test_agent_rezim_bez_ptani_se_neprenasi(self):
        self.assertEqual(K.cisty_recept(agent(rezim="bypassPermissions"))["agent"]["rezim"], "")
        self.assertEqual(K.cisty_recept(agent(rezim="acceptEdits"))["agent"]["rezim"], "acceptEdits")
        self.assertEqual(K.cisty_recept(agent(model="x; rm -rf /"))["agent"]["model"], "")

    def test_zle_recepty(self):
        for r in ({"druh": "plugin", "id": "--force"}, {"druh": "plugin", "id": "x"},
                  {"druh": "plugin", "id": "a@b", "marketplace": "/home/jura/mkt"},
                  {"druh": "plugin", "id": "a@b", "marketplace": "http://example.com/m.git"},
                  {"druh": "plugin", "id": "a@b", "marketplace": "https://tok:en@github.com/a/b.git"},
                  {"druh": "plugin", "id": "a@b", "marketplace": "../a"},
                  {"druh": "plugin", "id": "a@b", "marketplace": "-x/--upload-pack"},
                  {"druh": "skill", "name": "../etc"}, {"druh": "skill", "name": "x", "zdroj": "moje"},
                  {"druh": "appka", "id": "../x"},
                  {"druh": "napojeni", "typ": "sluzba", "id": "vlastni"},
                  {"druh": "napojeni", "typ": "sluzba", "id": "neco"},
                  {"druh": "napojeni", "typ": "katalog", "id": "-rf"},
                  {"druh": "napojeni", "typ": "url", "nazev": "Notion!", "url": "https://mcp.notion.com/mcp"},
                  {"druh": "napojeni", "typ": "url", "nazev": "n", "url": "https://mcp.notion.com/mcp?token=abcdef"},
                  {"druh": "napojeni", "typ": "claudeai", "nazev": "ghp_1234567890abcdefghijABCDEFGHIJ123456"},
                  {"druh": "napojeni", "typ": "stdio", "command": "x"},
                  {"druh": "pamet"}, {"druh": ""}, "text", None, []):
            with self.subTest(r=r):
                with self.assertRaises(K.Odmitnuto):
                    K.cisty_recept(r)

    def test_klic_stabilni(self):
        a = K.cisty_recept({"druh": "napojeni", "typ": "url", "nazev": "notion", "url": "https://MCP.notion.com/mcp/"})
        b = K.cisty_recept({"druh": "napojeni", "typ": "url", "nazev": "jinak", "url": "https://mcp.notion.com/mcp"})
        self.assertEqual(K.klic(a), K.klic(b))
        self.assertEqual(K.klic(K.cisty_recept(agent())), K.klic(K.cisty_recept(agent(barva="#000000"))))

    def test_konstanty_sedi_s_hubem(self):
        from hub import connect, postavy
        self.assertEqual(set(K.SLUZBY), set(connect.SERVICES) - {"vlastni"})
        self.assertEqual(set(K.STYLY), set(postavy.STYLY))
        self.assertEqual(set(K.EFFORTY), set(postavy.EFFORTY))
        self.assertTrue(set(K.REZIMY_SDILENE) < set(postavy.REZIMY))
        self.assertNotIn("bypassPermissions", K.REZIMY_SDILENE)


class Inventar(unittest.TestCase):
    """Co hub nabídne ke sdílení z mého nastavení — klíče z konfigurace nikdy."""

    def setUp(self):
        from hub import connect, core, postavy
        self.dir = tempfile.mkdtemp()
        self.servers = {
            "notion": {"type": "http", "url": "https://mcp.notion.com/mcp"},
            "figma": {"type": "http", "url": "https://mcp.figma.com/mcp", "headers": {"X-Figma-Token": "figd_SECRET123"}},
            "zapier": {"type": "http", "url": "https://actions.zapier.com/mcp/sk-ak-abcdefghijklmnop1234/sse"},
            "beeper": {"type": "http", "url": "http://127.0.0.1:23373/v0/mcp"},
            "clockify-firma": {"type": "http", "url": "https://api.clockify.me/mcp-server/mcp",
                               "headers": {"x-api-key": "CLOCKIFYSECRET999"}},
            "context7": {"type": "http", "url": "https://mcp.context7.com/mcp"},
            "moje-db": {"type": "stdio", "command": "/home/jura/bin/db-mcp", "env": {"DB_PASSWORD": "pw123456"}},
            "playwright": {"type": "stdio", "command": "python3", "args": ["/x/tools/playwright_bridge.py"]},
            "sdilene-tomas": {"type": "stdio", "command": "python3", "args": ["/x/tools/sdilene_mcp.py"]},
        }
        self.patches = [
            mock.patch.object(connect, "_user_servers", lambda: dict(self.servers)),
            mock.patch.object(connect, "_google_accounts", lambda: []),
            mock.patch.object(core, "job_state", lambda name: {"result": {"servers": [
                {"name": "claude.ai Gmail"}, {"name": "claude.ai Notion"}]}}),
            mock.patch.object(postavy, "seznam", lambda: [{"id": "a1", "nazev": "Dobrý"}, {"id": "a2", "nazev": "Zlý"}]),
            mock.patch.object(postavy, "export", lambda aid: dict(
                {"aladin_agent": 1, **agent()["agent"]},
                **({"pokyny": "Přihlas se heslem: Tajne123!"} if aid == "a2" else {}),
                plany=[{"zadani": "x"}])),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_napojeni(self):
        inv = K._napojeni_inventar() + K._agenti_inventar()
        dump = json.dumps(inv, ensure_ascii=False)
        for tajne in ("figd_SECRET123", "CLOCKIFYSECRET999", "pw123456", "sk-ak-", "/home/jura", "Tajne123"):
            self.assertNotIn(tajne, dump)
        podle = {p["nazev"]: p for p in inv}
        self.assertTrue(podle["notion"]["sdilet"])
        self.assertEqual(podle["notion"]["recept"]["url"], "https://mcp.notion.com/mcp")
        self.assertEqual(podle["figma"]["recept"], {"druh": "napojeni", "typ": "url", "nazev": "figma",
                                                    "url": "https://mcp.figma.com/mcp"})
        self.assertFalse(podle["zapier"]["sdilet"])
        self.assertFalse(podle["beeper"]["sdilet"])
        self.assertFalse(podle["moje-db"]["sdilet"])
        self.assertEqual(podle["Clockify"]["recept"], {"druh": "napojeni", "typ": "sluzba", "id": "clockify"})
        self.assertTrue(podle["Clockify"]["auto"])
        self.assertEqual(podle["context7"]["recept"]["typ"], "katalog")
        self.assertIn("Gmail", podle)
        self.assertNotIn("playwright", podle)
        self.assertNotIn("sdilene-tomas", podle)
        self.assertTrue(podle["Dobrý"]["sdilet"] if "Dobrý" in podle else podle["Copywriter"]["sdilet"])
        zly = [p for p in inv if p["druh"] == "agent" and not p["sdilet"]]
        self.assertEqual(len(zly), 1)
        self.assertIn("heslo", zly[0]["proc_ne"])
        self.assertNotIn("plany", json.dumps([p["recept"] for p in inv if p["recept"]]))
        # Vlastní adresa a agenti se do „používám“ nepočítají sami.
        auto = {K.klic(r) for r in K._pouzivam(inv)}
        self.assertNotIn("napojeni:url:https://mcp.notion.com/mcp", auto)
        self.assertFalse(any(k.startswith("agent:") for k in auto))

    def test_bez_serveru_jen_vysvetleni(self):
        from hub import core
        with mock.patch.dict(os.environ, {"HUB_POCITAC_URL": "", "HUB_POCITAC_TOKEN": ""}), \
                mock.patch.dict(core.CONFIG, {"gw_server": "", "gw_token": ""}), \
                mock.patch.object(K, "inventar", lambda: []):
            out = K.prehled()
        self.assertFalse(out["dostupne"])
        self.assertIn("Nastavení → Účet", out["duvod"])
        data, code = K.api({"akce": "sdilet", "klic": "x"})
        self.assertEqual(code, 400)


class Pridani(unittest.TestCase):
    """„Přidat i mně“ — recept od kolegy (přes bránu) se před instalací prosívá znovu."""

    def test_zly_recept_od_brany_neprojde(self):
        for r in ({"druh": "napojeni", "typ": "url", "nazev": "x", "url": "https://a.example.com/mcp?key=abcdef12"},
                  {"druh": "plugin", "id": "--x@y"}, agent(pokyny="heslo: Tajne123!")):
            with self.subTest(r=r):
                data, code = K.api({"akce": "pridat", "recept": r})
                self.assertEqual(code, 400)
                self.assertFalse(data["ok"])

    def test_url_jen_cista_adresa(self):
        from hub import connect, core
        volano = {}

        def add_custom(label, url, client_id="", client_secret=""):
            volano.update(label=label, url=url, client_id=client_id, client_secret=client_secret)
            return {"ok": True, "name": label, "login": {"id": "L1", "url": "https://mcp.notion.com/authorize?x"}}
        with mock.patch.object(connect, "add_custom", add_custom), mock.patch.object(core, "on_gateway", lambda: True):
            out = K.pridat({"druh": "napojeni", "typ": "url", "nazev": "notion",
                            "url": "https://mcp.notion.com/mcp", "headers": {"Authorization": "Bearer x"},
                            "client_secret": "tajne"})
        self.assertEqual(volano, {"label": "notion", "url": "https://mcp.notion.com/mcp", "client_id": "",
                                  "client_secret": ""})
        self.assertEqual(out["login"]["id"], "L1")
        self.assertTrue(out["na_serveru"])

    def test_plugin_prida_marketplace(self):
        from hub import pluginy
        akce = []

        def fake(co, pid="", prikaz_sha="", zdroj=""):
            akce.append((co, pid, zdroj))
            return {"ok": True, "message": "Hotovo."}
        with mock.patch.object(K, "_marketplaces", lambda: [{"name": "claude-plugins-official"}]), \
                mock.patch.object(pluginy, "akce", fake):
            self.assertTrue(K.pridat({"druh": "plugin", "id": "unslop@heydamir", "marketplace": "heydamir/unslop"})["ok"])
            self.assertTrue(K.pridat({"druh": "plugin", "id": "x@claude-plugins-official", "marketplace": ""})["ok"])
            self.assertFalse(K.pridat({"druh": "plugin", "id": "y@neznamy", "marketplace": ""})["ok"])
        self.assertEqual(akce, [("marketplace-add", "", "heydamir/unslop"), ("install", "unslop@heydamir", ""),
                                ("install", "x@claude-plugins-official", "")])

    def test_plugin_s_prikazem_chce_potvrzeni_cloveka(self):
        from hub import pluginy
        with mock.patch.object(K, "_marketplaces", lambda: [{"name": "m"}]), \
                mock.patch.object(pluginy, "akce", lambda *a, **k: {"ok": False, "potvrdit": "curl x | sh", "sha": "0" * 64}):
            out = K.pridat({"druh": "plugin", "id": "p@m"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["otevrit"], "pluginy")

    def test_agent_importuje_bez_rezimu_bez_ptani(self):
        from hub import postavy
        dostal = {}
        with mock.patch.object(postavy, "importuj", lambda d: dostal.update(d) or {"nazev": d["nazev"]}):
            out = K.pridat(agent(rezim="bypassPermissions", pamet="x", slozka="/home/x"))
        self.assertTrue(out["ok"])
        self.assertEqual(dostal["rezim"], "")
        self.assertNotIn("pamet", dostal)
        self.assertNotIn("slozka", dostal)

    def test_sluzba_a_claudeai_jen_navedou(self):
        out = K.pridat({"druh": "napojeni", "typ": "sluzba", "id": "freelo"})
        self.assertEqual((out["otevrit"], out["sluzba"]), ("napojeni", "freelo"))
        out = K.pridat({"druh": "napojeni", "typ": "claudeai", "nazev": "Gmail"})
        self.assertIn("claude.ai", out["odkaz"])


# ── brána ────────────────────────────────────────────────────────────────────
from gateway import firmy, shared  # noqa: E402
from gateway import komunita as G  # noqa: E402

A = {"id": 1, "email": "anna@firma.cz", "name": "Anna", "role": "user"}
B = {"id": 2, "email": "bob@firma.cz", "name": "Bob", "role": "user"}
C = {"id": 3, "email": "cyril@firma.cz", "name": "Cyril", "role": "user"}
HOST = {"id": 4, "email": "host@firma.cz", "name": "Host", "role": "user"}
CIZI = {"id": 5, "email": "cizi@jinde.cz", "name": "Cizí", "role": "user"}
UCTY = {u["id"]: u for u in (A, B, C, HOST, CIZI)}
ROLE = {"firma": {1: "kapitan", 2: "clen", 3: "clen", 4: "host"}, "jina": {5: "kapitan"}}
NAZVY = {"firma": "Firma", "jina": "Jiná"}


class Ucty:
    def by_id(self, uid):
        return UCTY.get(int(uid))


class Brana(unittest.TestCase):
    def setUp(self):
        if os.path.exists(G.REGISTRY):
            os.remove(G.REGISTRY)
        self._f = (firmy.firmy_for, firmy.clenove, shared.ACCOUNTS)
        firmy.firmy_for = lambda user, data=None: [
            {"zkratka": s, "nazev": NAZVY[s], "role": r[user["id"]]} for s, r in ROLE.items() if user["id"] in r]
        firmy.clenove = lambda slug, data=None: [
            {"id": uid, "email": UCTY[uid]["email"], "name": UCTY[uid]["name"], "role": role}
            for uid, role in ROLE.get(slug, {}).items()]
        shared.ACCOUNTS = Ucty()

    def tearDown(self):
        firmy.firmy_for, firmy.clenove, shared.ACCOUNTS = self._f

    FREELO = {"druh": "napojeni", "typ": "sluzba", "id": "freelo"}
    PLUGIN = {"druh": "plugin", "id": "unslop@heydamir", "marketplace": "heydamir/unslop"}

    def test_pocty_pouziti(self):
        G.api(B, {"akce": "prehled", "pouzivam": [self.FREELO, self.PLUGIN]})
        G.api(C, {"akce": "prehled", "pouzivam": [self.FREELO]})
        G.api(CIZI, {"akce": "prehled", "pouzivam": [self.FREELO, self.FREELO]})
        out = G.api(A, {"akce": "prehled", "pouzivam": []})
        podle = {K.klic(p["recept"]): p for p in out["polozky"]}
        self.assertEqual(podle["napojeni:sluzba:freelo"]["pouziva"], 2)    # Bob a Cyril, cizí ne
        self.assertEqual(podle["plugin:unslop@heydamir"]["pouziva"], 1)
        self.assertEqual(podle["napojeni:sluzba:freelo"]["sdileli"], [])
        # Sám sebe nepočítám.
        out_b = G.api(B, {"akce": "prehled"})
        self.assertEqual({K.klic(p["recept"]): p["pouziva"] for p in out_b["polozky"]}["napojeni:sluzba:freelo"], 1)
        # Cizí firma nevidí nic z mé.
        self.assertEqual(G.api(CIZI, {"akce": "prehled"})["polozky"], [])

    def test_pouziti_jde_vypnout(self):
        G.api(B, {"akce": "prehled", "pouzivam": [self.FREELO]})
        G.api(B, {"akce": "nastaveni", "ukazovat": False})
        self.assertEqual(G.api(A, {"akce": "prehled"})["polozky"], [])
        G.api(B, {"akce": "prehled", "pouzivam": [self.FREELO]})        # vypnuto = neukládá se
        self.assertEqual(G.api(A, {"akce": "prehled"})["polozky"], [])
        with open(G.REGISTRY, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["lide"]["2"]["pouzivam"], [])

    def test_sdileni(self):
        url = {"druh": "napojeni", "typ": "url", "nazev": "notion", "url": "https://mcp.notion.com/mcp"}
        out = G.api(B, {"akce": "sdilet", "recept": url, "poznamka": "Na wiki projektů"})
        self.assertTrue(out["ok"])
        pa = G.api(A, {"akce": "prehled"})["polozky"]
        self.assertEqual(pa[0]["sdileli"], ["Bob"])
        self.assertEqual(pa[0]["poznamka"], "Na wiki projektů")
        self.assertEqual(pa[0]["recept"], url)
        self.assertEqual(G.api(HOST, {"akce": "prehled"})["polozky"][0]["sdileli"], ["Bob"])
        self.assertEqual(G.api(CIZI, {"akce": "prehled"})["polozky"], [])
        self.assertIn(K.klic(url), G.api(B, {"akce": "prehled"})["sdilim"])
        G.api(B, {"akce": "zrusit", "klic": K.klic(url)})
        self.assertEqual(G.api(A, {"akce": "prehled"})["polozky"], [])

    def test_host_nesdili(self):
        with self.assertRaises(PermissionError):
            G.api(HOST, {"akce": "sdilet", "recept": self.FREELO})
        self.assertFalse(G.api(HOST, {"akce": "prehled"})["muzu_sdilet"])
        with self.assertRaises(PermissionError):
            G.api(dict(A, verejny=1), {"akce": "prehled"})

    def test_brana_nevěří_hubu(self):
        """Hub v prostoru může poslat cokoli — do registru jde jen čistý recept."""
        zle = [
            {"druh": "napojeni", "typ": "url", "nazev": "z", "url": "https://x.example.com/mcp?token=abcdef123"},
            {"druh": "napojeni", "typ": "sluzba", "id": "freelo", "headers": {"Authorization": "Bearer ghp_x"}},
            agent(pokyny="heslo: Tajne123!"),
            {"druh": "napojeni", "typ": "stdio", "command": "/home/x/mcp", "env": {"KEY": "abc"}},
        ]
        for r in zle:
            if r.get("typ") == "sluzba":
                continue
            with self.subTest(r=r):
                with self.assertRaises(ValueError):
                    G.api(B, {"akce": "sdilet", "recept": r})
        G.api(B, {"akce": "sdilet", "recept": zle[1]})
        G.api(B, {"akce": "prehled", "pouzivam": zle + [self.FREELO]})
        with open(G.REGISTRY, encoding="utf-8") as fh:
            ulozeno = fh.read()
        for tajne in ("ghp_x", "Authorization", "abcdef123", "Tajne123", "/home/x", "headers", "env"):
            self.assertNotIn(tajne, ulozeno)
        with self.assertRaises(ValueError):
            G.api(B, {"akce": "sdilet", "recept": self.FREELO, "poznamka": "klíč je sk-ant-api03-abcdefghijklmnopqrstuvwx"})

    def test_registr_podstrceny_rucne(self):
        """Co by se do registru dostalo jinudy (starší verze, ruční zásah), ven nesmí."""
        os.makedirs(G.DIR, exist_ok=True)
        with open(G.REGISTRY, "w", encoding="utf-8") as fh:
            json.dump({"lide": {"2": {"ukazovat": True, "t": 9999999999, "pouzivam": [
                {"druh": "napojeni", "typ": "url", "nazev": "z", "url": "https://u:p@x.example.com/mcp"},
                self.FREELO], "sdilim": [
                {"recept": agent(pokyny="token=ghp_1234567890abcdefghijABCDEFGHIJ123456"), "firmy": ["firma"]},
                {"recept": dict(self.PLUGIN, env={"X": "y"}), "firmy": ["firma"]}]}}}, fh)
        out = G.api(A, {"akce": "prehled"})
        dump = json.dumps(out, ensure_ascii=False)
        for tajne in ("u:p@", "ghp_", '"env"'):
            self.assertNotIn(tajne, dump)
        self.assertEqual(sorted(K.klic(p["recept"]) for p in out["polozky"]),
                         ["napojeni:sluzba:freelo", "plugin:unslop@heydamir"])

    def test_limity(self):
        G.api(B, {"akce": "prehled", "pouzivam": [{"druh": "skill", "name": f"s{i}"} for i in range(1000)]})
        with open(G.REGISTRY, encoding="utf-8") as fh:
            self.assertEqual(len(json.load(fh)["lide"]["2"]["pouzivam"]), G.MAX_POUZIVAM)

    def test_smazany_ucet(self):
        G.api(B, {"akce": "sdilet", "recept": self.FREELO})
        G.forget_user(2)
        self.assertEqual(G.api(A, {"akce": "prehled"})["polozky"], [])


# ── odebrání napojení ────────────────────────────────────────────────────────
class Odebrani(unittest.TestCase):
    def setUp(self):
        from hub import core
        self.dir = tempfile.mkdtemp()
        self.proj = os.path.join(self.dir, "projekt")
        os.makedirs(self.proj)
        self.cj = {"mcpServers": {"notion": {"type": "http", "url": "https://mcp.notion.com/mcp"},
                                  "playwright": {"command": "python3", "args": ["/x/tools/playwright_bridge.py"]},
                                  "server-aladin": {"command": "python3", "args": ["/x/tools/server_napojeni_mcp.py", "aladin"]}},
                   "projects": {self.proj: {"mcpServers": {"jen-tu": {"type": "http", "url": "https://x.example.com/mcp"}}},
                                "/neni/takova/slozka": {"mcpServers": {"ztracene": {"url": "https://y.example.com/mcp"}}}}}
        self.patches = [mock.patch.object(core, "_claude_json", lambda: self.cj),
                        mock.patch.object(core, "CLAUDE_DIR", self.dir),
                        mock.patch.object(core, "claude_account", lambda: {"email": "jura@example.com"})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_doplnit_rika_kde_a_jak(self):
        data = {"servers": [
            {"name": "notion", "target": "https://mcp.notion.com/mcp", "state": "ok", "scope": "user"},
            {"name": "claude.ai Gmail", "target": "", "state": "ok", "scope": "account"},
            {"name": "plugin:figma:figma", "target": "", "state": "ok", "scope": ""},
            {"name": "playwright", "target": "python3 /x/tools/playwright_bridge.py", "state": "ok", "scope": "user"},
            {"name": "server-aladin", "target": "python3 /x/tools/server_napojeni_mcp.py aladin", "state": "ok", "scope": "user"},
            {"name": "sdilene-tomas", "target": "", "state": "ok", "scope": "user"},
            {"name": "repo-mcp", "target": "npx x", "state": "local", "scope": "project", "where": "/opt/repo"},
            {"name": "spravce", "target": "https://z.example.com", "state": "ok", "scope": ""},
        ]}
        out = NO.doplnit(data)
        podle = {s["name"]: s for s in out["servers"]}
        self.assertTrue(podle["notion"]["odebrat"]["lze"])
        self.assertFalse(podle["claude.ai Gmail"]["odebrat"]["lze"])
        self.assertIn("claude.ai", podle["claude.ai Gmail"]["odebrat"]["odkaz"])
        self.assertIn("jura@example.com", podle["claude.ai Gmail"]["odebrat"]["kde"])
        self.assertIn("plugin", podle["plugin:figma:figma"]["odebrat"]["jak"].lower())
        for n in ("playwright", "server-aladin", "sdilene-tomas", "repo-mcp", "spravce"):
            with self.subTest(n=n):
                self.assertFalse(podle[n]["odebrat"]["lze"])
                self.assertFalse(podle[n]["removable"])
                self.assertTrue(podle[n]["odebrat"]["jak"])
        self.assertIn(".mcp.json", podle["repo-mcp"]["odebrat"]["jak"])
        # Napojení jen pro složku (scope local) se objeví a jde odebrat; ve smazané složce ne.
        self.assertEqual(podle["jen-tu"]["scope"], "local")
        self.assertTrue(podle["jen-tu"]["odebrat"]["lze"])
        self.assertFalse(podle["ztracene"]["odebrat"]["lze"])
        self.assertIsNot(out["servers"][0], data["servers"][0])     # výsledek v keši se nemění

    def test_odebrat_odmitne_spravovane(self):
        with mock.patch("shutil.which", lambda x: "/usr/bin/claude"), \
                mock.patch.object(NO, "_run", side_effect=AssertionError("nemá se nic spouštět")):
            for name, scope in (("playwright", "user"), ("server-aladin", "user"), ("nic", "user"),
                                ("--help", "user"), ("ztracene", "local")):
                with self.subTest(name=name):
                    self.assertFalse(NO.odebrat(name, scope, "/neni/takova/slozka" if scope == "local" else "")["ok"])

    def test_odebrat_odhlasi_odebere_a_docisti(self):
        cred = os.path.join(self.dir, ".credentials.json")
        with open(cred, "w", encoding="utf-8") as fh:
            json.dump({"claudeAiOauth": {"accessToken": "NECHAT"},
                       "mcpOAuth": {"notion|abc": {"serverName": "notion", "accessToken": "PRYC"},
                                    "notion-firma|def": {"serverName": "notion-firma", "accessToken": "NECHAT2"}},
                       "mcpOAuthClientConfig": {"notion|abc": {"clientSecret": "PRYC2"}}}, fh)
        volano = []

        def run(argv, cwd):
            volano.append(argv[1:])
            if argv[2] == "remove":
                self.cj["mcpServers"].pop("notion", None)
            return 0, ""
        with mock.patch("shutil.which", lambda x: "/usr/bin/claude"), \
                mock.patch.object(NO, "_run", run), \
                mock.patch("hub.connect.write_claude_md", lambda: None), \
                mock.patch("hub.connect._recheck", lambda: None):
            out = NO.odebrat("notion")
        self.assertTrue(out["ok"], out)
        self.assertIn("nově otevřených chatech", out["detail"])
        self.assertEqual(volano, [["mcp", "logout", "notion"], ["mcp", "remove", "notion", "-s", "user"]])
        with open(cred, encoding="utf-8") as fh:
            zbylo = fh.read()
        self.assertNotIn("PRYC", zbylo)
        self.assertIn("NECHAT", zbylo)
        self.assertIn("NECHAT2", zbylo)

    def test_local_odebira_ve_slozce(self):
        volano = []

        def run(argv, cwd):
            volano.append((argv[1:], cwd))
            if argv[2] == "remove":
                self.cj["projects"][self.proj]["mcpServers"].pop("jen-tu", None)
            return 0, ""
        with mock.patch("shutil.which", lambda x: "/usr/bin/claude"), \
                mock.patch.object(NO, "_run", run), \
                mock.patch("hub.connect.write_claude_md", lambda: None), \
                mock.patch("hub.connect._recheck", lambda: None):
            out = NO.odebrat("jen-tu", "local", self.proj)
        self.assertTrue(out["ok"], out)
        self.assertEqual(volano[-1], (["mcp", "remove", "jen-tu", "-s", "local"], self.proj))

    def test_nepovedene_odebrani(self):
        with mock.patch("shutil.which", lambda x: "/usr/bin/claude"), \
                mock.patch.object(NO, "_run", lambda argv, cwd: (1, "chyba CLI")):
            out = NO.odebrat("notion")
        self.assertFalse(out["ok"])
        self.assertIn("chyba CLI", out["detail"])

    def test_docisteni_neprepise_cerstvy_soubor(self):
        cred = os.path.join(self.dir, ".credentials.json")
        with open(cred, "w", encoding="utf-8") as fh:
            json.dump({"mcpOAuth": {"x|1": {"serverName": "x"}}}, fh)
        puvodni = os.stat
        hovory = {"n": 0}

        def stat(path, *a, **kw):
            st = puvodni(path, *a, **kw)
            if path == cred:
                hovory["n"] += 1
                if hovory["n"] > 1:                 # Claude Code mezitím zapsal
                    return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid, st.st_gid,
                                           st.st_size, st.st_atime, st.st_mtime + 5, st.st_ctime))
            return st
        with mock.patch("os.stat", stat):
            self.assertEqual(NO.docistit_prihlaseni("x"), 0)
        with open(cred, encoding="utf-8") as fh:
            self.assertIn("x|1", fh.read())


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
