#!/usr/bin/env python3
"""Vlastní agenti (hub/postavy.py): uložení, verze, chaty, pokyn pro Clauda,
plány přes hub/naplanovane.py, převod starých úloh, export a import.
Spuštění: python3 tools/test_postavy.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import core, naplanovane as N, postavy as P  # noqa: E402


class FalesnaSession:
    def __init__(self, sid, title):
        self.id, self.title, self.exited, self.vlastni_nazev = sid, title, False, False

    def info(self):
        return {"id": self.id, "title": self.title}


class FalesnyHub:
    def __init__(self):
        self.sessions, self.otevreno, self.zpravy = {}, [], []

    def open(self, kind, path, title, cols, rows, **kw):
        s = FalesnaSession(len(self.sessions) + 1, title)
        self.sessions[s.id] = s
        self.otevreno.append({"path": path, "title": title, **kw})
        return s

    def broadcast(self, msg):
        self.zpravy.append(msg)


class Zaklad(unittest.TestCase):
    def setUp(self):
        prihlasen = mock.patch("hub.account.zamceno", return_value=False)      # přihlášený k serveru
        prihlasen.start()
        self.addCleanup(prihlasen.stop)
        self.dir = tempfile.mkdtemp()
        self._claude = core.CLAUDE_DIR
        core.CLAUDE_DIR = self.dir
        self._cj = core._claude_json
        core._claude_json = lambda: {"mcpServers": {"gmail": {}, "figma": {}, "beeper": {}}}

    def tearDown(self):
        core.CLAUDE_DIR = self._claude
        core._claude_json = self._cj
        shutil.rmtree(self.dir, ignore_errors=True)

    def novy(self, **kw):
        return P.uloz({"nazev": "Překladatel", "pokyny": "Překládej do angličtiny.", **kw})


class Ukladani(Zaklad):
    def test_novy_a_seznam(self):
        a = self.novy(startery=["Přelož", "", "Ahoj"] + ["x"] * 10)
        self.assertRegex(a["id"], r"^[a-f0-9]{12}$")
        self.assertEqual(a["startery"][:2], ["Přelož", "Ahoj"])
        self.assertLessEqual(len(a["startery"]), P.MAX_STARTERU)
        self.assertRegex(a["barva"], r"^#[0-9a-f]{6}$")
        self.assertEqual([x["id"] for x in P.seznam()], [a["id"]])
        self.assertEqual(oct(os.stat(P.soubor()).st_mode & 0o777), "0o600")

    def test_bez_jmena_ne(self):
        with self.assertRaises(P.Chyba):
            P.uloz({"nazev": "  "})

    def test_spatne_hodnoty(self):
        with self.assertRaises(P.Chyba):
            self.novy(model="opus; rm -rf /")
        with self.assertRaises(P.Chyba):
            self.novy(rezim="vsechno")
        with self.assertRaises(P.Chyba):
            self.novy(slozka=os.path.join(self.dir, "neni"))
        self.assertEqual(self.novy(styl="neznamy")["styl"], "")

    def test_uprava_drzi_verze(self):
        a = self.novy()
        for i in range(P.MAX_VERZI + 3):
            a = P.uloz({**a, "pokyny": f"verze {i}"})
        self.assertEqual(len(a["verze"]), P.MAX_VERZI)
        self.assertEqual(a["verze"][-1]["pokyny"], f"verze {P.MAX_VERZI + 1}")
        zpet = P.obnov_verzi(a["id"], len(a["verze"]) - 1)
        self.assertEqual(zpet["pokyny"], f"verze {P.MAX_VERZI + 1}")

    def test_duplikat(self):
        a = self.novy()
        P.pridat_podklad(a["id"], "cenik.txt", b"cena 100")
        b = P.duplikuj(a["id"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertIn("kopie", b["nazev"])
        self.assertEqual(P._podklady(b["id"]), ["cenik.txt"])

    def test_smazani_i_chatu_planu_a_slozky(self):
        a = self.novy()
        chat = str(uuid.uuid4())
        P.priradit(chat, a["id"])
        N.uloz({"zadani": "x", "postava": a["id"], "kdy": {"typ": "denne", "cas": "07:00"}})
        P.uloz_pamet(a["id"], "uživatel má rád čaj")
        P.smaz(a["id"])
        self.assertEqual(P.seznam(), [])
        self.assertEqual(P.pro_chat(chat), "")
        self.assertEqual(N.seznam(), [])
        self.assertFalse(os.path.exists(P.slozka_agenta(a["id"])))


class Chaty(Zaklad):
    def test_prirazeni(self):
        a = self.novy()
        chat = str(uuid.uuid4())
        P.priradit(chat, a["id"])
        self.assertEqual(P.pro_chat(chat), a["id"])
        self.assertEqual(P.seznam()[0]["chatu"], 0)        # přepis zatím není
        d = os.path.join(self.dir, "projects", "-tmp")
        os.makedirs(d)
        open(os.path.join(d, chat + ".jsonl"), "w").close()
        self.assertEqual(P.seznam()[0]["chatu"], 1)
        P.priradit("neni-uuid", a["id"])
        self.assertNotIn("neni-uuid", P.vsechny_chaty())

    def test_pokyn(self):
        a = self.novy(popis="Překládá", styl="strucny")
        t = P.pokyn(a["id"])
        self.assertIn("Překladatel", t)
        self.assertIn("Překládej do angličtiny.", t)
        self.assertIn(P.STYLY["strucny"], t)
        self.assertIn("pamet.md", t)
        self.assertNotIn("Podklady", t)
        P.pridat_podklad(a["id"], "../../etc/passwd", b"x")
        self.assertEqual(P._podklady(a["id"]), ["passwd"])        # jen jméno, žádná cesta ven
        # The agent id from the API never leads out of hub-agenti (delete, memory read).
        venku = os.path.join(core.CLAUDE_DIR, "venku", "podklady")
        os.makedirs(venku, exist_ok=True)
        with open(os.path.join(venku, "x.txt"), "w") as fh:
            fh.write("x")
        with open(os.path.join(core.CLAUDE_DIR, "venku", "pamet.md"), "w") as fh:
            fh.write("tajne")
        with self.assertRaises(P.Chyba):
            P.smazat_podklad("../venku", "x.txt")
        self.assertTrue(os.path.exists(os.path.join(venku, "x.txt")))
        self.assertEqual(P.pamet("../venku"), "")
        self.assertTrue(P.slozka_agenta("../../x").startswith(os.path.join(core.CLAUDE_DIR, "hub-agenti") + os.sep))
        self.assertIn("passwd", P.pokyn(a["id"]))
        self.assertNotIn("pamet.md", P.pokyn(a["id"], prenosny=True))
        self.assertEqual(P.pokyn("000000000000"), "")

    def test_samostatnost(self):
        a = self.novy(samostatnost="pta")
        self.assertIn("--permission-mode=default", P.spusteni(a["id"])[2])
        b = P.uloz({**a, "samostatnost": "sam"})
        self.assertIn("--permission-mode=auto", P.spusteni(b["id"])[2])
        self.assertIn("ČEKÁ NA TEBE:", P.pokyn(a["id"]))
        for uroven in P.SAMOSTATNOST:                      # peníze a hesla nikdy sám
            self.assertIn("platby, hesla", P.pokyn(P.uloz({**a, "samostatnost": uroven})["id"]))
        self.assertEqual(P.rezim({**b, "rezim": "acceptEdits"}), "acceptEdits")      # výslovný režim má přednost
        with self.assertRaises(P.Chyba):
            self.novy(samostatnost="vsechno")

    def test_starsi_agent_beze_zmeny(self):
        a = self.novy()
        self.assertNotIn("Co smíš sám", P.pokyn(a["id"]))
        self.assertFalse([x for x in P.spusteni(a["id"])[2] if x.startswith("--permission-mode")])

    def test_pozastaveni(self):
        a, b = self.novy(), self.novy(nazev="Jiný")
        for x in (a, a, b):
            N.uloz({"zadani": "Práce", "postava": x["id"], "kdy": {"typ": "denne", "cas": "08:00"}})
        P.pozastav(a["id"], False)
        self.assertEqual({u["zapnuto"] for u in N.seznam() if u["postava"] == a["id"]}, {False})
        self.assertEqual({u["zapnuto"] for u in N.seznam() if u["postava"] == b["id"]}, {True})
        P.pozastav(a["id"], True)
        self.assertTrue(all(u["zapnuto"] for u in N.seznam()))

    def test_pauza_nezapne_co_vypnul_clovek(self):
        a = self.novy()
        plany = [N.uloz({"zadani": "Práce", "postava": a["id"], "kdy": {"typ": "denne", "cas": "08:00"}}) for _ in range(2)]
        N.prepni(plany[0]["id"], False)
        P.pozastav(a["id"], False)
        P.pozastav(a["id"], True)
        stav = {u["id"]: u["zapnuto"] for u in N.seznam()}
        self.assertEqual((stav[plany[0]["id"]], stav[plany[1]["id"]]), (False, True))

    def test_import_nevypne_ptani(self):
        e = P.export(self.novy()["id"])
        for rezim in ("bypassPermissions", "auto", "acceptEdits"):
            self.assertEqual(P.importuj({**e, "rezim": rezim})["rezim"], "")

    def test_cizi_agent_bez_volnosti(self):
        e = P.export(self.novy(samostatnost="sam", tvar=3)["id"])
        a = P.importuj(e)
        self.assertEqual((a["samostatnost"], a["tvar"]), ("bezne", 3))

    def test_kurzor_se_jmenem_agenta(self):
        a = self.novy(barva="#0891b2")
        self.assertEqual(P.prostredi(a["id"]), {"ALADIN_KURZOR_JMENO": "Překladatel", "ALADIN_KURZOR_BARVA": "#0891b2"})
        self.assertEqual(P.prostredi(""), {})

    def test_bez_pameti(self):
        a = self.novy(pamet=False)
        self.assertNotIn("pamet.md", P.pokyn(a["id"]))

    def test_zminka(self):
        a = self.novy()
        t = P.zminka(a["id"], "Ahoj světe")
        self.assertTrue(t.startswith("Ahoj světe\n"))
        self.assertIn("Překládej do angličtiny.", t)
        self.assertEqual(P.najdi(a["id"])["pouzito"], 1)
        # Čtení (hub/cteni.py) ukáže jen text člověka a štítek agenta.
        from hub import cteni
        blok = cteni._zprava_cloveka(t)
        self.assertEqual(blok["text"], "Ahoj světe")
        self.assertEqual(blok["agent"], "Překladatel")

    def test_spusteni_napojeni(self):
        a = self.novy(rezim="acceptEdits", effort="high", model="sonnet", napojeni=["gmail"], slozka=self.dir)
        slozka, model, navic = P.spusteni(a["id"])
        self.assertEqual((slozka, model), (self.dir, "sonnet"))
        self.assertIn("--permission-mode=acceptEdits", navic)
        self.assertIn("--effort=high", navic)
        self.assertIn("--disallowedTools=mcp__beeper,mcp__figma", navic)
        b = self.novy()                     # napojeni None = všechna
        self.assertEqual(P.spusteni(b["id"])[2], ["--add-dir=" + P.slozka_agenta(b["id"])])
        c = self.novy(pamet=False)          # bez paměti a podkladů žádná složka navíc
        self.assertEqual(P.spusteni(c["id"])[2], [])

    def test_pocet_chatu_bez_smazanych(self):
        # Chat přesunutý do koše se u agenta dál počítal („1 chat“, i když v seznamu nebyl).
        a = self.novy()
        zivy, smazany = str(uuid.uuid4()), str(uuid.uuid4())
        P.priradit(zivy, a["id"])
        P.priradit(smazany, a["id"])
        d = os.path.join(self.dir, "projects", "-tmp-projekt")
        os.makedirs(d)
        open(os.path.join(d, zivy + ".jsonl"), "w").close()
        self.assertEqual(P.seznam()[0]["chatu"], 1)

    def test_navrh_zna_dny_v_tydnu(self):
        # „Každé pondělí“ se z návrhu ukládalo jako úterý: model bral 0 = neděle.
        self.assertIn("0 = pondělí", P.NAVRH_PROMPT)
        n = P._parse_navrh('ok {"nazev": "Týden", "plan": {"zadani": "x", "kdy": {"typ": "tydne", "cas": "09:00", "dny": [0]}}}')
        self.assertEqual(n["plan"]["kdy"]["dny"], [0])

    def test_pamet_necte_neexistujici_soubor(self):
        # Čtení chybějící paměti svítilo v chatu jako chybný krok.
        a = self.novy()
        self.assertIn("nečti ho", P.pokyn(a["id"]))
        P.uloz_pamet(a["id"], "Uživatel má rád stručnost.")
        self.assertIn("Na začátku chatu si ho přečti", P.pokyn(a["id"]))

    def test_pokracovani_dostane_prepinace_agenta(self):
        # Po pokračování (probuzení, restart) platí model, úsilí, napojení i složka s pamětí.
        a = self.novy(effort="high", model="sonnet", napojeni=["gmail"])
        chat = str(uuid.uuid4())
        P.priradit(chat, a["id"])
        script, _env = core.cmd_agent(self.dir, "claude", resume=chat)
        self.assertIn("--effort=high", script)
        self.assertIn("--disallowedTools=mcp__beeper,mcp__figma", script)
        self.assertIn("--add-dir=" + P.slozka_agenta(a["id"]), script)
        self.assertIn("sonnet", script)
        script, _env = core.cmd_agent(self.dir, "claude", resume=str(uuid.uuid4()))
        self.assertNotIn("--effort=high", script)

    def test_cmd_agent_dostane_pokyn(self):
        a = self.novy()
        chat = str(uuid.uuid4())
        P.priradit(chat, a["id"])
        script, _env = core.cmd_agent(self.dir, "claude", resume=chat)
        self.assertIn("Překládej do angličtiny.", script)
        script, _env = core.cmd_agent(self.dir, "claude", postava=a["id"])
        self.assertIn("Překládej do angličtiny.", script)
        script, _env = core.cmd_agent(self.dir, "claude")
        self.assertNotIn("Překládej do angličtiny.", script)


class Plany(Zaklad):
    def test_plan_spusti_agenta(self):
        a = self.novy(slozka=self.dir, model="sonnet", effort="low", rezim="acceptEdits", napojeni=["gmail"])
        u = N.uloz({"nazev": "Ráno", "zadani": "Přelož noviny", "postava": a["id"],
                    "kdy": {"typ": "denne", "cas": "07:00"}})
        self.assertEqual(u["postava"], a["id"])
        hub = FalesnyHub()
        N.spust(u["id"], hub=hub)
        o = hub.otevreno[0]
        self.assertEqual(o["path"], self.dir)
        self.assertEqual(o["model"], "sonnet")
        self.assertEqual(o["postava"], a["id"])
        self.assertIn("--effort=low", o["navic"])
        self.assertIn("--permission-mode=acceptEdits", o["navic"])
        self.assertTrue(any(x.startswith("--disallowedTools=") for x in o["navic"]))

    def test_plan_vlastni_hodnoty_maji_prednost(self):
        a = self.novy(model="sonnet", effort="low")
        u = N.uloz({"zadani": "x", "postava": a["id"], "model": "haiku", "effort": "max",
                    "kdy": {"typ": "denne", "cas": "07:00"}})
        hub = FalesnyHub()
        N.spust(u["id"], hub=hub)
        o = hub.otevreno[0]
        self.assertEqual(o["model"], "haiku")
        self.assertEqual([x for x in o["navic"] if x.startswith("--effort")], ["--effort=max"])

    def test_plan_neznameho_agenta_ne(self):
        with self.assertRaises(N.Chyba):
            N.uloz({"zadani": "x", "postava": "abcdefabcdef"})

    def test_prevod_starych_uloh(self):
        stara = N.uloz({"nazev": "Kontrola", "zadani": "Projdi", "slozka": self.dir,
                        "model": "opus", "kdy": {"typ": "denne", "cas": "07:00"}})
        P.seznam()
        P.seznam()                          # podruhé už nic
        agenti = P.seznam()
        self.assertEqual(len(agenti), 1)
        self.assertEqual(agenti[0]["nazev"], "Kontrola")
        self.assertEqual(agenti[0]["model"], "opus")
        self.assertEqual(N.seznam()[0]["postava"], agenti[0]["id"])
        self.assertEqual(N.seznam()[0]["id"], stara["id"])


class Sdileni(Zaklad):
    def test_export_import(self):
        a = self.novy(slozka=self.dir, startery=["Ahoj"])
        P.uloz_pamet(a["id"], "tajné")
        N.uloz({"nazev": "Ráno", "zadani": "Přelož", "postava": a["id"], "pocitac": "notebook",
                "kdy": {"typ": "pracovni", "cas": "07:00"}})
        soubor = json.loads(json.dumps(P.export(a["id"])))
        self.assertNotIn("slozka", soubor)
        self.assertNotIn("tajné", json.dumps(soubor, ensure_ascii=False))
        self.assertNotIn("notebook", json.dumps(soubor))
        b = P.importuj(soubor)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(b["startery"], ["Ahoj"])
        plany = [u for u in N.seznam() if u.get("postava") == b["id"]]
        self.assertEqual(len(plany), 1)
        self.assertFalse(plany[0]["zapnuto"])           # cizí plán nezačne běžet sám

    def test_import_nesmysl(self):
        with self.assertRaises(P.Chyba):
            P.importuj({"nazev": "x"})

    def test_sablony(self):
        for s in P.SABLONY:
            a = P.ze_sablony(s["sablona"])
            self.assertEqual(a["nazev"], s["nazev"])
        plany = N.seznam()
        self.assertEqual(len(plany), sum(1 for s in P.SABLONY if s.get("plan")))
        self.assertTrue(all(not u["zapnuto"] for u in plany))

    def test_navrh_parse(self):
        d = P._parse_navrh('Tady:\n{"nazev":"Kuchař","ikona":"🍳","popis":"Vaří","pokyny":"Navrhuj recepty",'
                           '"styl":"divny","startery":["Co uvařit?"],"plan":{"zadani":"Navrhni jídelníček",'
                           '"kdy":{"typ":"tydne","cas":"18:00","dny":[6]}}}\nhotovo')
        self.assertEqual(d["nazev"], "Kuchař")
        self.assertEqual(d["styl"], "")
        self.assertEqual(d["plan"]["kdy"]["typ"], "tydne")
        with self.assertRaises(P.Chyba):
            P._parse_navrh("nic")


class Firma(Zaklad):
    """Chat ve firemním prostoru: agent jen s přenosnými pokyny, bez cest k osobní paměti."""

    def test_zminka_ve_firme_bez_cest(self):
        a = self.novy()
        P.pridat_podklad(a["id"], "cenik.txt", b"x")
        osobni = P.zminka(a["id"], "Ahoj")
        self.assertIn("pamet.md", osobni)
        self.assertIn("cenik.txt", osobni)
        firemni = P.zminka(a["id"], "Ahoj", prenosny=True)
        self.assertIn("Překládej do angličtiny.", firemni)
        self.assertNotIn("pamet.md", firemni)
        self.assertNotIn(P.slozka_agenta(a["id"]), firemni)

    def test_spusteni_ve_firme_bez_add_dir(self):
        a = self.novy(effort="high")
        navic = P.spusteni(a["id"], prenosny=True)[2]
        self.assertEqual(navic, ["--effort=high"])

    def test_cmd_agent_ve_firme(self):
        a = self.novy()
        chat = str(uuid.uuid4())
        P.priradit(chat, a["id"])
        for kw in ({"postava": a["id"]}, {"resume": chat}):
            script, _env = core.cmd_agent(self.dir, "claude", vault="firma:abc", **kw)
            self.assertIn("Překládej do angličtiny.", script)
            self.assertNotIn(P.slozka_agenta(a["id"]), script)


class NazevChatu(unittest.TestCase):
    """Chat začatý zmínkou @Agent: název a náhled z textu člověka, ne ze skrytého bloku."""

    def test_nazev_bez_bloku_agenta(self):
        from hub import chats
        a_text = ("kolik je 3+3?\n\n" + P.ZMINKA_HLAVA.format("Kapitán") +
                  "\nNa zprávu výše odpověz jako tento agent…\n\n## Jsi agent „Kapitán“")
        d = tempfile.mkdtemp()
        try:
            cesta = os.path.join(d, str(uuid.uuid4()) + ".jsonl")
            radky = [{"type": "user", "message": {"role": "user", "content": a_text}, "cwd": d},
                     {"type": "assistant", "message": {"content": [{"type": "text", "text": "ARRR, 6."}]}},
                     {"type": "ai-title", "aiTitle": "Agent Kapitán"}]
            with open(cesta, "w", encoding="utf-8") as fh:
                fh.write("\n".join(json.dumps(r, ensure_ascii=False) for r in radky) + "\n")
            self.assertEqual(chats.title_for(cesta), "kolik je 3+3?")
            self.assertEqual(chats.prompt_text(radky[0]), "kolik je 3+3?")
            # Delší zprávu Claude Code obalí <pasted_content> (zmínka s pokyny agenta bývá dlouhá).
            obalena = {"type": "user", "message": {"content": '\n\n<pasted_content id="255e">\n' + a_text + "\n</pasted_content>"}}
            self.assertEqual(chats.prompt_text(obalena), "kolik je 3+3?")
            # Ruční přejmenování má přednost i tady.
            chats.write_custom_title(cesta, "Počty")
            self.assertEqual(chats.title_for(cesta), "Počty")
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
