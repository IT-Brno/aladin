#!/usr/bin/env python3
"""Tipy pro tebe (hub/tipy.py): pravidla nad souhrnem používání, sběr
z history.jsonl a přepisů (přírůstkově), skrývání tipů, anonymní souhrn
pro rozbor a čtení odpovědi Clauda.
Spuštění: python3 tools/test_tipy.py"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import core, tipy as T  # noqa: E402

TED = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))   # pondělí v poledne


def fakta(**kw):
    """Fakta jako ze sber(), ve kterých žádné pravidlo nezabere."""
    f = {"ted": TED, "domov": "/home/x", "zprav": 10, "dni_aktivni": 1, "kratke_podil": 0.1,
         "projekty": {}, "zminky": 1, "velka_vlozeni": 0, "opakovana_vlozeni": 0, "opakovane": [],
         "hodiny": [0] * 24, "nastroje": {}, "napojeni_pouziti": {}, "compact": 0, "dlouhe_chaty": 0,
         "nejvetsi_mb": 0, "chatu": 0, "modely": {},
         "agenti": [{"id": "a0", "nazev": "Pomocník", "pouzito": 9, "chatu": 3}],
         "plany": [{"postava": "a0", "zadani": "Shrň týden."}], "napojena": [],
         "projekty_seznam": [], "pamet": True, "hlas": True, "prohlizec": False, "skilly": 0,
         "server": False}
    f.update(kw)
    return f


def stav(**kw):
    s = {"skryte": {}, "pouzito": {"mic": 1, "mobil": 1, "hledani": 1}, "napojeni_videno": {}}
    s.update(kw)
    return s


def ids(tipy):
    return [t["id"] for t in tipy]


class Pravidla(unittest.TestCase):
    def test_nic_nezabere(self):
        self.assertEqual(T.pravidla(fakta(), stav()), [])

    def test_ranni_zprava_agent_s_planem(self):
        o = {"klic": "priprav prehled emailu", "text": "Připrav přehled e-mailů a schůzek", "pocet": 6, "dni": 5,
             "rano": True, "median_min": 7 * 60 + 40, "vsedni": True}
        t = T.pravidla(fakta(opakovane=[o]), stav())[0]
        self.assertTrue(t["id"].startswith("rano:"))
        self.assertEqual(t["akce"]["typ"], "agent-navrh")
        plan = t["akce"]["navrh"]["plan"]
        self.assertEqual(plan["kdy"], {"typ": "pracovni", "cas": "07:25"})
        self.assertEqual(plan["zadani"], o["text"])
        self.assertIn(o["text"], t["akce"]["navrh"]["startery"])
        self.assertIn("07:25", t["text"])

    def test_opakovana_zprava_agent_bez_planu(self):
        o = {"klic": "commitni a pushni", "text": "commitni a pushni", "pocet": 6, "dni": 5,
             "rano": False, "median_min": 900, "vsedni": False}
        t = T.pravidla(fakta(opakovane=[o]), stav())
        self.assertEqual(ids(t), ["opakovane:commitni a pushni"])
        self.assertNotIn("plan", t[0]["akce"]["navrh"])
        # Tři výskyty ještě nestačí.
        self.assertEqual(T.pravidla(fakta(opakovane=[dict(o, pocet=3)]), stav()), [])

    def test_obri_chaty(self):
        t = T.pravidla(fakta(dlouhe_chaty=3, nejvetsi_mb=120), stav())
        self.assertEqual(ids(t), ["dlouhe-chaty"])
        self.assertIn("120 MB", t[0]["text"])
        self.assertEqual(t[0]["akce"], {"typ": "novy-chat"})
        self.assertEqual(T.pravidla(fakta(dlouhe_chaty=1), stav()), [])

    def test_agenti(self):
        self.assertEqual(ids(T.pravidla(fakta(zprav=40, agenti=[], plany=[]), stav())), ["agenti-prvni"])
        a = [{"id": "a1", "nazev": "Překladatel", "pouzito": 0, "chatu": 0}]
        t = T.pravidla(fakta(agenti=a, plany=[], zminky=0), stav())
        self.assertEqual(ids(t), ["zminka", "plany"])
        self.assertEqual(t[0]["akce"], {"typ": "prompt", "text": "@Překladatel "})
        self.assertEqual(t[1]["akce"], {"typ": "agent", "id": "a1"})
        # Zmínky používá a plán má → nic.
        self.assertEqual(T.pravidla(fakta(agenti=a, zminky=2, plany=[{"postava": "a1", "zadani": "x"}]), stav()), [])

    def test_nevyuzite_napojeni(self):
        stare = {"claude_ai_Gmail": TED - 30 * 86400, "figma": TED - 30 * 86400, "canva": TED - 86400}
        f = fakta(napojena=["claude_ai_Gmail", "figma", "canva"], napojeni_pouziti={"figma": 4})
        t = T.pravidla(f, stav(napojeni_videno=stare))
        self.assertEqual(ids(t), ["napojeni:claude_ai_Gmail"])   # figma se používá, canva je čerstvá
        self.assertEqual(t[0]["akce"]["typ"], "prompt")
        self.assertIn("e-mail", t[0]["akce"]["text"])
        self.assertTrue(t[0]["titulek"].startswith("Gmail"))

    def test_druhy_ucet_tez_sluzby_se_nevycita(self):
        stare = {"clockify-osobni": TED - 30 * 86400, "canva-druhy": TED - 30 * 86400}
        f = fakta(napojena=["clockify-osobni", "canva-druhy"], napojeni_pouziti={"clockify-firma": 2})
        t = T.pravidla(f, stav(napojeni_videno=stare))
        self.assertEqual(ids(t), ["napojeni:canva-druhy"])
        # Otevřená věta se v textu ukáže s výpustkou, do pole jde s mezerou na dopsání.
        self.assertIn("Instagram o…“", t[0]["text"])
        self.assertTrue(t[0]["akce"]["text"].endswith("o "))

    def test_napojeni_prvni_beh_se_bere_jako_stare(self):
        s = stav()
        f = fakta(napojena=["notion"])
        self.assertTrue(T._zapamatuj_napojeni(s, f))
        self.assertEqual(ids(T.pravidla(f, s)), ["napojeni:notion"])
        # Napojení přidané později má zkušební dobu.
        f2 = fakta(napojena=["notion", "slack"], ted=TED + 60)
        T._zapamatuj_napojeni(s, f2)
        self.assertEqual(ids(T.pravidla(f2, s)), ["napojeni:notion"])

    def test_projekty_a_briefing(self):
        p = {"/home/x": 150, "/home/x/web": 40}
        seznam = [{"path": "/home/x/web", "name": "web", "brief": False}]
        t = T.pravidla(fakta(zprav=190, projekty=p, projekty_seznam=seznam), stav())
        self.assertEqual(ids(t), ["projekty", "briefing:/home/x/web"])
        self.assertEqual(t[1]["akce"], {"typ": "projekt", "path": "/home/x/web"})
        seznam[0]["brief"] = True
        self.assertEqual(ids(T.pravidla(fakta(zprav=190, projekty=p, projekty_seznam=seznam), stav())), ["projekty"])

    def test_auto_model_jen_kdyz_je_vypnuty(self):
        f = fakta(zprav=200, modely={"opus": 0.9, "sonnet": 0.1}, kratke_podil=0.5)
        self.assertEqual(ids(T.pravidla(f, stav(), {"auto_model": False})), ["auto-model"])
        self.assertEqual(T.pravidla(f, stav(), {"auto_model": True}), [])
        self.assertEqual(T.pravidla(f, stav(), {}), [])

    def test_hlas_mikrofon_telefon_hledani(self):
        self.assertEqual(ids(T.pravidla(fakta(hlas=False, dni_aktivni=6), stav())), ["hlas"])
        s = stav(pouzito={})
        self.assertEqual(ids(T.pravidla(fakta(dni_aktivni=8, chatu=40), s)), ["mikrofon", "telefon", "hledani"])

    def test_pamet_jen_na_pocitaci(self):
        self.assertEqual(ids(T.pravidla(fakta(pamet=False, zprav=30), stav())), ["pamet"])
        self.assertEqual(T.pravidla(fakta(pamet=False, zprav=30, server=True), stav()), [])

    def test_prohlizec_a_skilly(self):
        f = fakta(zprav=60, prohlizec=True, skilly=5)
        self.assertEqual(ids(T.pravidla(f, stav())), ["prohlizec", "skilly"])
        f = fakta(zprav=60, prohlizec=True, skilly=5, napojeni_pouziti={"playwright": 3}, nastroje={"Skill": 1})
        self.assertEqual(T.pravidla(f, stav()), [])

    def test_skryte_a_odlozene(self):
        f = fakta(dlouhe_chaty=3, hlas=False, dni_aktivni=6)
        self.assertEqual(ids(T.pravidla(f, stav())), ["dlouhe-chaty", "hlas"])
        self.assertEqual(ids(T.pravidla(f, stav(skryte={"dlouhe-chaty": 0}))), ["hlas"])
        # Odložené do budoucna mlčí, prošlé odložení se vrací.
        self.assertEqual(ids(T.pravidla(f, stav(skryte={"hlas": TED + 100}))), ["dlouhe-chaty"])
        self.assertEqual(ids(T.pravidla(f, stav(skryte={"hlas": TED - 100}))), ["dlouhe-chaty", "hlas"])

    def test_poradi_podle_vahy_a_strop(self):
        f = fakta(zprav=200, dlouhe_chaty=3, hlas=False, dni_aktivni=10, pamet=False, chatu=50,
                  prohlizec=True, skilly=4, velka_vlozeni=10)
        t = T.pravidla(f, stav(pouzito={}))
        vahy = [x["vaha"] for x in t]
        self.assertEqual(vahy, sorted(vahy, reverse=True))
        self.assertLessEqual(len(t), T.MAX_TIPU)
        for x in t:
            self.assertTrue(x["titulek"] and x["text"] and x["tlacitko"] and x["akce"].get("typ"))


class Klic(unittest.TestCase):
    def test_klic_zpravy(self):
        self.assertEqual(T.klic_zpravy("Commitni a PUSHNI!"), "commitni a pushni")
        self.assertEqual(T.klic_zpravy("Připrav přehled e-mailů 2026"), "priprav prehled e mailu")
        for nic in ("ok", "/push", "jak to vypadá?", "nech to tak", "[hub] Hub se mezitím restartoval a přerušil",
                    "Příloha: /home/x/obr.png", ""):
            self.assertEqual(T.klic_zpravy(nic), "", nic)

    def test_cas_planu(self):
        self.assertEqual(T._cas_planu(8 * 60), "07:45")
        self.assertEqual(T._cas_planu(7 * 60 + 33), "07:15")
        self.assertEqual(T._cas_planu(5), "00:00")


class Sber(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._claude = core.CLAUDE_DIR
        core.CLAUDE_DIR = self.dir

    def tearDown(self):
        core.CLAUDE_DIR = self._claude
        shutil.rmtree(self.dir, ignore_errors=True)

    def historie(self, radky):
        with open(os.path.join(self.dir, "history.jsonl"), "w", encoding="utf-8") as fh:
            for r in radky:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            fh.write("nejde parsovat\n")

    def test_historie_ranni_opakovani_vlozeni_zminky(self):
        radky = []
        for den in range(5):                       # 14.–18. 12. 2026, po–pá
            rano = time.mktime((2026, 12, 14 + den, 7, 50, 0, 0, 0, -1))
            radky.append({"display": "Shrň mi nové objednávky z e-shopu", "timestamp": rano * 1000,
                          "project": "/home/x"})
            radky.append({"display": "díky", "timestamp": (rano + 60) * 1000, "project": "/home/x/web"})
        velky = "x" * 5000
        for i in range(2):
            radky.append({"display": "[Pasted text #1 +80 lines]", "timestamp": (TED - 3600 * i) * 1000,
                          "project": "/home/x", "pastedContents": {"1": {"type": "text", "content": velky}}})
        radky.append({"display": "@Překladatel ahoj\n\n[Přivolaný agent „Překladatel“ — jen pro tuhle zprávu]",
                      "timestamp": TED * 1000, "project": "/home/x"})
        radky.append({"display": "stará zpráva mimo okno", "timestamp": (TED - 400 * 86400) * 1000})
        self.historie(radky)
        h = T._historie(TED)
        self.assertEqual(h["zprav"], 13)
        self.assertEqual(h["velka_vlozeni"], 2)
        self.assertEqual(h["opakovana_vlozeni"], 1)
        self.assertEqual(h["zminky"], 1)
        self.assertEqual(h["projekty"]["/home/x/web"], 5)
        o = h["opakovane"][0]
        self.assertEqual((o["pocet"], o["dni"], o["rano"], o["vsedni"]), (5, 5, True, True))
        self.assertEqual(o["median_min"], 7 * 60 + 50)
        # Zpráva, kterou už posílá plán, se znovu nenavrhuje.
        self.assertEqual(T._historie(TED, ["Shrň mi nové objednávky z e-shopu"])["opakovane"], [])

    def test_prepisy_prirustkove(self):
        d = os.path.join(self.dir, "projects", "-home-x")
        os.makedirs(d)
        cesta = os.path.join(d, "a.jsonl")

        def radek(nazev):
            return json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "toolu_1", "name": nazev, "input": {}}]}},
                separators=(",", ":")) + "\n"
        with open(cesta, "w", encoding="utf-8") as fh:
            fh.write(radek("Bash") + radek("mcp__claude_ai_Gmail__search") + '{"subtype":"compact_boundary"}\n')
        p = T._prepisy(time.time())
        self.assertEqual(p["nastroje"], {"Bash": 1, "mcp": 1})
        self.assertEqual(p["napojeni_pouziti"], {"claude_ai_Gmail": 1})
        self.assertEqual(p["compact"], 1)
        # Dopsaný řádek se přečte bez dvojího počítání; nedopsaný počká.
        with open(cesta, "a", encoding="utf-8") as fh:
            fh.write(radek("Skill") + radek("Bash")[:20])
        p = T._prepisy(time.time())
        self.assertEqual(p["nastroje"], {"Bash": 1, "mcp": 1, "Skill": 1})
        with open(cesta, "a", encoding="utf-8") as fh:
            fh.write(radek("Bash")[20:])
        p = T._prepisy(time.time())
        self.assertEqual(p["nastroje"]["Bash"], 2)
        # Přepsaný (kratší) soubor se čte znovu od začátku.
        with open(cesta, "w", encoding="utf-8") as fh:
            fh.write(radek("Read"))
        self.assertEqual(T._prepisy(time.time())["nastroje"], {"Read": 1})
        # Starý přepis se nepočítá.
        old = time.time() - 90 * 86400
        os.utime(cesta, (old, old))
        self.assertEqual(T._prepisy(time.time())["nastroje"], {})

    def test_skryj_obnov_pouzito(self):
        T.skryj("hlas")
        T.skryj("telefon", 3)
        if os.name == "posix":
            self.assertEqual(oct(os.stat(T.soubor_stavu()).st_mode & 0o777), "0o600")
        s = T.stav()
        self.assertEqual(s["skryte"]["hlas"], 0)
        self.assertGreater(s["skryte"]["telefon"], time.time() + 2 * 86400)
        T.pouzito("mic")
        self.assertIn("mic", T.stav()["pouzito"])
        with self.assertRaises(ValueError):
            T.pouzito("cokoli")
        with self.assertRaises(ValueError):
            T.skryj("")
        T.obnov_skryte()
        self.assertEqual(T.stav()["skryte"], {})


class Rozbor(unittest.TestCase):
    def test_souhrn_je_anonymni(self):
        o = {"klic": "tajny projekt", "text": "Pošli faktury do Tajné s.r.o.", "pocet": 5, "dni": 4,
             "rano": True, "median_min": 400, "vsedni": True}
        f = fakta(zprav=100, opakovane=[o], projekty={"/home/x/tajne-klient": 50, "/home/x": 50},
                  projekty_seznam=[{"path": "/home/x/tajne-klient", "name": "tajne-klient", "brief": False}],
                  agenti=[{"id": "a", "nazev": "Tajný agent", "pouzito": 2, "chatu": 1}],
                  napojena=["claude_ai_Gmail"], napojeni_pouziti={"playwright": 3})
        s = T.anonymni_souhrn(f, {"auto_model": True})
        text = json.dumps(s, ensure_ascii=False)
        for tajne in ("Tajn", "tajne", "/home", "faktury"):
            self.assertNotIn(tajne, text)
        self.assertEqual(s["podil_zprav_mimo_projekty"], 0.5)
        self.assertEqual(s["napojeni"], ["Gmail"])
        self.assertEqual(s["napojeni_pouzivana"], [])        # playwright je appky, ne služba
        self.assertEqual(s["opakovane_zpravy"], [{"pocet": 5, "dni": 4, "rano": True}])

    def test_parse_rozbor(self):
        r = T._parse_rozbor('Tady je:\n{"shrnuti": "Píšeš hodně.", "navrhy": ['
                            '{"titulek": "Agent", "proc": "5× totéž", "jak": "Vytvoř agenta", "akce": "agenti"},'
                            '{"titulek": "Neznámá akce", "akce": "rm -rf"}, {"bez": "titulku"}]}')
        self.assertEqual(r["shrnuti"], "Píšeš hodně.")
        self.assertEqual([n["titulek"] for n in r["navrhy"]], ["Agent", "Neznámá akce"])
        self.assertEqual(r["navrhy"][0]["akce"], {"typ": "agenti"})
        self.assertIsNone(r["navrhy"][1]["akce"])
        for spatne in ("", "nic", '{"navrhy": []}', "{rozbité"):
            with self.assertRaises(ValueError):
                T._parse_rozbor(spatne)


if __name__ == "__main__":
    unittest.main()
