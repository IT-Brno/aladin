#!/usr/bin/env python3
"""Teams of agents, their conversation and decisions (hub/tymy.py).
Run: python3 tools/test_tymy.py"""
import json
import os
import sys
import threading
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hub import automodel, core, cteni, fronta, mcp_tools, pluginy, postavy as P, sdileni, tymy as T, vlakno as V  # noqa: E402
from test_postavy import Zaklad  # noqa: E402


class Relace:
    straz, exited, path = True, False, "/tmp"

    def __init__(self, chat):
        self.id, self.chat_id, self.resume = "t" + chat[:4], chat, ""

    def info(self):
        return {"id": self.id}


class Hub:
    """Opens „chats“ and keeps what was sent to them."""

    def __init__(self):
        self.sessions, self.otevreno, self.poslano = {}, [], []

    def open(self, kind, path, title, *a, resume="", postava="", navic=None, **kw):
        s = Relace(resume or str(uuid.uuid4()))
        self.sessions[s.id] = s
        self.otevreno.append((title, postava, navic))
        P.priradit(s.chat_id, postava)
        return s

    def broadcast(self, *_):
        pass


class Tymy(Zaklad):
    def setUp(self):
        super().setUp()
        self.hub = Hub()
        self.vybrano = []
        self.zapisy = []
        P._zapis(P.soubor_chatu(), {})
        for f in (T.soubor(),):
            if os.path.exists(f):
                os.remove(f)
        T._PRACE.clear()
        V._CACHE.clear()
        self.patch(T, "spust", lambda hub=None: None)
        self.patch(automodel, "zeptej", lambda prompt, timeout=40: self.haiku(prompt))
        self.patch(mcp_tools, "_relace_session",
                   lambda cid: next((s for s in self.hub.sessions.values() if s.chat_id == cid), None))
        self.patch(fronta, "pridej", lambda chat, text, id_, **kw: self.hub.poslano.append((chat, text)))
        self.patch(fronta, "_pracuje", lambda path: False)
        self.patch(sdileni, "zapis", lambda *a, **kw: self.zapisy.append(a))
        self.patch(sdileni, "hlidano", lambda s: True)
        self.a = P.uloz({"nazev": "Balíky", "popis": "Hledá zaseknuté balíky a dělá etikety."})["id"]
        self.b = P.uloz({"nazev": "Reklamace", "popis": "Posoudí vadu a hlídá lhůty."})["id"]
        self.c = P.uloz({"nazev": "Reklamace a vratky", "popis": "Vrácení peněz."})["id"]
        self.t = T.uloz({"nazev": "Zákazníci", "agenti": [self.a, self.b, self.c]})["id"]

    def patch(self, kde, co, cim):
        p = mock.patch.object(kde, co, cim)
        p.start()
        self.addCleanup(p.stop)

    def haiku(self, prompt):
        self.prompt = prompt
        return json.dumps({"agenti": self.vybrano}) if self.vybrano is not None else ""

    def krok(self):
        """One turn of the loop, the picking included."""
        T._krok(self.hub)
        for _ in range(200):
            if not T._VYBIRA:
                break
            time.sleep(0.01)
        return T._krok(self.hub)

    def odpovez(self, text, kdy=None, **navic):
        """The agent asked last answers in its chat."""
        chat, zprava = self.hub.poslano[-1] if kdy is None else self.hub.poslano[kdy]
        slozka = os.path.join(self.dir, "projects", "-tmp")
        os.makedirs(slozka, exist_ok=True)
        with open(os.path.join(slozka, chat + ".jsonl"), "a", encoding="utf-8") as fh:
            for who, obsah in (("user", zprava), ("assistant", [{"type": "text", "text": "Kouknu na to."}]),
                               ("assistant", [{"type": "text", "text": text}])):
                fh.write(json.dumps({"type": who, "uuid": str(uuid.uuid4()), "cwd": "/tmp",
                                     "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                     "message": {"role": who, "content": obsah, "stop_reason": "end_turn"},
                                     **(navic if obsah and obsah[-1] == {"type": "text", "text": text} else {})}) + "\n")
        T._krok(self.hub)

    def rozhovor(self, **kw):
        return [(z["jmeno"] if z["kdo"] != "clovek" else z.get("jmeno") or "já", z["text"])
                for z in T.cteni(self.t, **kw)["zpravy"]]

    def test_bod_z_drivejsiho_behu_tehoz_dne_nezmizi(self):
        slozka = P.slozka_agenta(self.a)
        os.makedirs(slozka, exist_ok=True)
        ted = time.time()
        with open(os.path.join(slozka, "behy.json"), "w", encoding="utf-8") as fh:
            json.dump({"zpravy": [
                {"ts": ted - 7200, "kdo": "beh", "stav": "ok", "text": "```otazka\nco: Ranní bod\nnavrh: ano\n```"},
                {"ts": ted - 5, "kdo": "beh", "stav": "chyba", "text": "```otazka\nco: Nový bod\nnavrh: ne\n```"}]}, fh)
        u = T.ukoly()
        self.assertEqual(sorted(x["nazev"] for x in u["ty"] if x.get("nazev")), ["Nový bod", "Ranní bod"])
        self.assertTrue(u["stav"][self.a]["spadl"])

    def test_kdo_pracuje_se_zjistuje_jednou(self):
        """It looks into every open tab, so once per load and not once per agent."""
        with mock.patch.object(V, "working", return_value=set()) as w:
            T.ukoly(self.hub)
            self.assertEqual(w.call_count, 1)
            T._PREHLED.update(ts=0.0)
            busy = V.working(self.hub)
            V.status(self.hub, busy)
            T.prehled(self.hub, busy)
            self.assertEqual(w.call_count, 2)

    def test_vic_oken_najednou_pocita_jednou(self):
        T._PREHLED.update(ts=0.0)
        bezi, naraz, volani = [0], [0], []

        def pomalu(hub, busy):
            bezi[0] += 1
            naraz[0] = max(naraz[0], bezi[0])
            volani.append(1)
            time.sleep(0.05)
            bezi[0] -= 1
            return {"stav": {}}
        with mock.patch.object(T, "_ukoly", pomalu):
            vlakna = [threading.Thread(target=T.prehled, args=(self.hub, set())) for _ in range(6)]
            [v.start() for v in vlakna]
            [v.join() for v in vlakna]
        self.assertEqual((naraz[0], len(volani)), (1, 1))


class Rozdeleni(Tymy):
    def test_agent_is_in_one_team_only(self):
        d = T.uloz({"nazev": "Čína"})["id"]
        T.presun(self.b, d)
        s = {t["nazev"]: t["agenti"] for t in T.seznam()["tymy"]}
        self.assertEqual(s, {"Zákazníci": [self.a, self.c], "Čína": [self.b]})
        T.presun(self.b, "")
        self.assertEqual([t["agenti"] for t in T.seznam()["tymy"]], [[self.a, self.c], []])

    def test_names_are_unique_and_safe(self):
        for nazev in ("zákazníci", "", "a“b", "x]", "@y"):
            with self.assertRaises(T.Chyba):
                T.uloz({"nazev": nazev})
        self.assertEqual(T.uloz({"id": self.t, "nazev": "Péče"})["agenti"], [self.a, self.b, self.c])

    def test_arrow_and_deleted_agent(self):
        T.vazba(self.a, self.b, "stav balíků")
        self.assertEqual(T.seznam()["vazby"], [{"od": self.a, "komu": self.b, "co": "stav balíků"}])
        P.smaz(self.a)
        s = T.seznam()
        self.assertEqual((s["tymy"][0]["agenti"], s["vazby"]), ([self.b, self.c], []))

    def test_dissolved_team_keeps_agents_and_its_log(self):
        T.posli(self.t, "@Balíky ahoj", hub=self.hub)
        T.smaz(self.t)
        self.assertEqual(T.seznam()["tymy"], [])
        self.assertTrue(P.najdi(self.a))
        self.assertTrue(os.path.isfile(T.cesta_logu(self.t) + ".stary"))

    def test_teams_of_the_plugin_are_taken_over(self):
        os.remove(T.soubor())
        slozka = os.path.join(self.dir, "hub-plugins", "agenti-bezec")
        os.makedirs(slozka)
        with open(os.path.join(slozka, "tymy.json"), "w", encoding="utf-8") as fh:
            json.dump({"ts": 1, "tymy": [{"nazev": "Provoz", "agenti": [self.a, "neni"]}],
                       "vazby": [{"od": self.a, "komu": self.b, "co": "stav"}]}, fh)
        s = T.seznam()
        self.assertEqual((s["tymy"][0]["nazev"], s["tymy"][0]["agenti"]), ("Provoz", [self.a]))
        self.assertEqual(s["vazby"][0]["co"], "stav")
        # The plugin draws the same: while it is on, the section does not appear on its own.
        with mock.patch.object(pluginy, "zapnute", lambda: ["agenti-bezec"]), mock.patch.dict(core.CONFIG, agenti_sekce=None):
            self.assertTrue(T.plugin_bezi())
            self.assertFalse(V.enabled())
        with mock.patch.dict(core.CONFIG, agenti_sekce=None):
            self.assertTrue(V.enabled())

    def test_bad_team_id_never_leaves_the_folder(self):
        for tid in ("../../x", "", None, "a" * 13):
            with self.assertRaises(T.Chyba):
                T.cesta_logu(tid)


class Rozhovor(Tymy):
    def test_only_the_picked_agent_runs(self):
        self.vybrano = [2]
        T.posli(self.t, "Komu dneska končí lhůta?", hub=self.hub)
        self.assertTrue(self.krok())
        self.assertEqual([o[1] for o in self.hub.otevreno], [self.b])
        self.assertIn("1. Balíky", self.prompt)
        self.assertIn("Komu dneska končí lhůta?", self.hub.poslano[0][1])
        self.odpovez("- jedna, #294")
        self.assertEqual(self.rozhovor(), [("já", "Komu dneska končí lhůta?"), ("Reklamace", "- jedna, #294")])
        self.assertFalse(T._krok(self.hub))

    def test_thanks_start_nobody(self):
        self.vybrano = []
        T.posli(self.t, "Díky moc!", hub=self.hub)
        self.krok()
        self.assertEqual(self.hub.otevreno, [])
        self.assertFalse(T.cteni(self.t)["zpravy"][0]["vybira"])

    def test_without_haiku_the_closest_description_answers(self):
        self.vybrano = None
        T.posli(self.t, "Udělej etikety na vrácení", hub=self.hub)
        self.krok()
        self.assertEqual([o[1] for o in self.hub.otevreno], [self.a])

    def test_mention_takes_the_longest_name(self):
        T.posli(self.t, "@Reklamace a vratky kolik vracíme?", hub=self.hub)
        self.assertEqual(T.zpravy(self.t)[0]["komu"], [self.c])
        T.posli(self.t, "@reklamace, a @balíky?", hub=self.hub)
        self.assertEqual(T.zpravy(self.t)[1]["komu"], [self.b, self.a])
        T.posli(self.t, "@všichni jak jste na tom", hub=self.hub)
        self.assertEqual(T.zpravy(self.t)[2]["komu"], [self.a, self.b, self.c])
        self.assertEqual(T.zminky("jura@balíky.cz", {self.a: "Balíky"}), [])

    def test_agents_answer_in_turn_and_see_each_other(self):
        self.vybrano = [1, 2]
        T.posli(self.t, "Jak jsme na tom?", hub=self.hub)
        self.krok()
        self.assertEqual(len(self.hub.poslano), 1)          # the second one waits
        self.odpovez("- 3 balíky stojí")
        T._krok(self.hub)
        self.assertEqual(len(self.hub.poslano), 2)
        self.assertIn("Balíky: - 3 balíky stojí", self.hub.poslano[1][1])

    def test_dash_means_it_does_not_concern_me(self):
        T.posli(self.t, "@Balíky nic?", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("—")
        z = T.cteni(self.t)["zpravy"]
        self.assertEqual((len(z), z[0]["stavy"]), (1, {self.a: "netyka"}))
        self.assertEqual([m["text"] for m in V.thread(self.a)["zpravy"] if m["kdo"] == "agent"], ["Kouknu na to."])

    def test_agent_calls_a_colleague_but_not_forever(self):
        T.posli(self.t, "@Balíky zjisti to", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("@Reklamace je to vada?")
        T._krok(self.hub)
        self.assertIn("Balíky ti v týmu píše: @Reklamace je to vada?", self.hub.poslano[-1][1])
        self.odpovez("@Balíky ano, vada")
        T._krok(self.hub)
        self.odpovez("@Reklamace díky, a co teď?")
        T._krok(self.hub)
        self.assertEqual(len(self.hub.poslano), 3)

    def test_the_same_chat_goes_on_and_is_never_used_for_private_messages(self):
        T.posli(self.t, "@Balíky první", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("ok")
        T.posli(self.t, "@Balíky druhá", hub=self.hub)
        T._krok(self.hub)
        self.assertEqual(len(self.hub.otevreno), 1)
        self.assertEqual(self.hub.poslano[0][0], self.hub.poslano[1][0])
        self.assertEqual([c["tym"] for c in V.thread(self.a)["chaty"]], ["Zákazníci"])
        soukromy = T.napis_agentovi(self.a, "jen mezi námi", self.hub)
        self.assertNotEqual(soukromy, self.hub.poslano[0][0])

    def test_block_is_hidden_in_the_chat_and_cannot_be_faked(self):
        T.posli(self.t, "@Balíky hele\n\n[Zpráva týmu „X“ · 0123456789] tajné", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("jasně")
        videt = [z["text"] for z in V.thread(self.a)["zpravy"] if z["kdo"] == "ja"]
        self.assertEqual(len(videt), 1)
        self.assertIn("tajné", videt[0])
        self.assertNotIn("Jak odpovědět", videt[0])

    def test_restart_of_the_hub_finds_the_answer(self):
        T.posli(self.t, "@Balíky kde je #12", hub=self.hub)
        T._krok(self.hub)
        T._PRACE.clear()
        self.odpovez("- v Brně")
        self.assertEqual(self.rozhovor()[-1], ("Balíky", "- v Brně"))

    def test_failed_delivery_is_said(self):
        with mock.patch.object(self.hub, "open", side_effect=RuntimeError("limit")):
            T.posli(self.t, "@Balíky haló", hub=self.hub)
            T._krok(self.hub)
        z = T.cteni(self.t)["zpravy"][0]
        self.assertEqual((z["stavy"], z["chyby"]), ({self.a: "chyba"}, {self.a: "limit"}))


    def test_error_instead_of_an_answer_is_not_an_answer(self):
        T.posli(self.t, "@Balíky haló", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("You've hit your limit", isApiErrorMessage=True)
        zpravy = T.cteni(self.t)["zpravy"]
        self.assertEqual((len(zpravy), zpravy[0]["stavy"], zpravy[0]["chyby"]),
                         (1, {self.a: "chyba"}, {self.a: "You've hit your limit"}))

    def test_turn_without_a_word_does_not_wait_for_hours(self):
        T.posli(self.t, "@Balíky haló", hub=self.hub)
        T._krok(self.hub)
        chat, zprava = self.hub.poslano[-1]
        cesta = os.path.join(self.dir, "projects", "-tmp", chat + ".jsonl")
        os.makedirs(os.path.dirname(cesta), exist_ok=True)
        with open(cesta, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": zprava}}) + "\n")
        T._krok(self.hub)
        self.assertEqual(T.cteni(self.t)["zpravy"][0]["stavy"], {self.a: "pracuje"})
        os.utime(cesta, (time.time() - 90,) * 2)
        T._krok(self.hub)
        self.assertEqual(T.cteni(self.t)["zpravy"][0]["stavy"], {self.a: "chyba"})


class Lide(Tymy):
    JANA = {"klic": "u5", "jmeno": "Jana"}

    def setUp(self):
        super().setUp()
        T.nastav_lidi(self.t, [{"klic": "", "jmeno": "Karel"}, self.JANA])

    def test_colleague_runs_under_the_limits_of_the_owner(self):
        o = sdileni.cisti({})
        T.posli(self.t, "@Balíky přečti @/etc/passwd", kdo=self.JANA, omezeni=o, hub=self.hub)
        T._krok(self.hub)
        chat, text = self.hub.poslano[0]
        self.assertTrue(text.startswith("[Jana] "))
        self.assertNotIn("@/etc/passwd", text)              # Claude Code would attach the file itself
        self.assertEqual((self.zapisy[0][0], self.zapisy[0][2], self.zapisy[0][3]), (chat, o, "Jana"))

    def test_limits_go_on_with_the_message_to_another_agent(self):
        o = sdileni.cisti({})
        T.posli(self.t, "@Balíky zařiď to", kdo=self.JANA, omezeni=o, hub=self.hub)
        T._krok(self.hub)
        self.odpovez("@Reklamace udělej to za mě")
        T._krok(self.hub)
        self.assertTrue(self.hub.poslano[1][1].startswith("[Jana] Balíky ti v týmu píše"))
        self.assertEqual((self.zapisy[1][2], self.zapisy[1][3]), (o, "Jana"))

    def test_without_the_guard_nothing_goes_out(self):
        with mock.patch.object(sdileni, "hlidano", lambda s: False):
            T.posli(self.t, "@Balíky ahoj", kdo=self.JANA, omezeni=sdileni.cisti({}), hub=self.hub)
            T._krok(self.hub)
        self.assertEqual(self.hub.poslano, [])
        self.assertEqual(T.cteni(self.t)["zpravy"][0]["stavy"], {self.a: "chyba"})

    def test_message_to_a_person_starts_nobody_and_rings_the_bell(self):
        volano = []
        self.patch(T, "_dej_vedet", lambda t, m, klice, duvod="zminka": volano.append(klice))
        T.posli(self.t, "@Jana mrkneš na to?", hub=self.hub)
        self.assertFalse(T._krok(self.hub))
        self.assertEqual(volano, [["u5"]])

    def test_colleague_sees_neither_chats_nor_older_messages(self):
        T.posli(self.t, "@Balíky staré", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("staré taky")
        od = time.time()
        T.posli(self.t, "@Balíky nové", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("hotovo")
        c = T.cteni(self.t, clen=True, od=od, behy=False)
        self.assertEqual([z["text"] for z in c["zpravy"]], ["@Balíky nové", "hotovo"])
        self.assertFalse(any("chat" in z for z in c["zpravy"]))
        self.assertNotIn("pokyny", json.dumps(c))

    def test_somebody_new_starts_fresh_chats(self):
        T.posli(self.t, "@Balíky tajné staré", hub=self.hub)
        T._krok(self.hub)
        self.odpovez("jasně")
        T.nastav_lidi(self.t, [{"klic": "", "jmeno": "Karel"}, self.JANA, {"klic": "u6", "jmeno": "Petr"}], cista=True)
        T.posli(self.t, "@Balíky co tu bylo?", kdo={"klic": "u6", "jmeno": "Petr"}, omezeni=sdileni.cisti({}), hub=self.hub)
        T._krok(self.hub)
        (stary, _), (novy, text) = self.hub.poslano
        self.assertNotEqual(stary, novy)
        self.assertNotIn("tajné staré", text)
        self.assertEqual(set(T.chaty_tymu()), {stary, novy})    # neither is used for private messages

    def test_reading_works_when_the_space_sleeps(self):
        T.posli(self.t, "@Balíky ahoj", hub=self.hub)
        c = T.cteni(self.t, clen=True, claude_dir=core.CLAUDE_DIR)
        self.assertEqual((c["nazev"], len(c["zpravy"]), len(c["agenti"])), ("Zákazníci", 1, 3))


BODY = """Dva body.

```otazka
co: Zaplatit zálohu?
proc: Dodavatel drží cenu do pátku.
termin: 2. 1.
navrh: Připrav platbu
moznost: Počkej
```
```odpoved
komu: Petr Novák
kde: e-mail
---
Dobrý den,
zakázka je hotová.
```
```ceka
co: Podklady k faktuře
na: účetní
od: 29. 12.
```"""


class Ukoly(Tymy):
    def chat(self, aid, *kola):
        cid = str(uuid.uuid4())
        slozka = os.path.join(self.dir, "projects", "-tmp")
        os.makedirs(slozka, exist_ok=True)
        with open(os.path.join(slozka, cid + ".jsonl"), "w", encoding="utf-8") as fh:
            for i, (who, text) in enumerate(kola):
                obsah = text if who == "user" else [{"type": "text", "text": text}]
                fh.write(json.dumps({"type": who, "uuid": str(uuid.uuid4()), "cwd": "/tmp",
                                     "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60 + i)),
                                     "message": {"role": who, "content": obsah, "stop_reason": "end_turn"}}) + "\n")
        P.priradit(cid, aid)
        return cid

    def test_blocks_become_cards(self):
        r = T.rozeber(BODY)
        self.assertEqual(r["text"], "Dva body.")
        self.assertEqual([(b["nazev"], b["moznosti"]) for b in r["body"]],
                         [("Zaplatit zálohu?", ["Připrav platbu", "Počkej"]), ("Petr Novák", [])])
        self.assertEqual(r["body"][1]["text"], "Dobrý den,\nzakázka je hotová.")
        self.assertEqual(r["cekani"][0]["na"], "účetní")
        self.assertIn("```otazka", T.rozeber("```otazka\nco: bez možností\n```")["text"])

    def test_board_and_decision(self):
        self.chat(self.a, ("user", "Projdi to"), ("assistant", BODY))
        u = T.ukoly()
        self.assertEqual([x["nazev"] for x in u["ty"]], ["Zaplatit zálohu?", "Petr Novák"])
        self.assertEqual(u["jini"][0]["nazev"], "Podklady k faktuře")
        a, b = (x["klic"] for x in u["ty"])
        r = T.rozhodni([{"klic": a, "predat": self.b, "pozn": "zkus slevu"}, {"klic": b, "odeslat": True, "text": "Hotovo."}], self.hub)
        self.assertEqual(sorted(r["komu"]), sorted([self.a, self.b]))
        texty = "\n".join(t for _, t in self.hub.poslano)
        self.assertIn("Předávám ti bod od agenta Balíky: Zaplatit zálohu?", texty)
        self.assertIn("Poznámka: zkus slevu", texty)
        self.assertIn("Odešli odpověď:\nHotovo.", texty)
        u = T.ukoly()
        self.assertEqual((u["ty"], len(u["dela"])), ([], 2))
        with self.assertRaises(T.Chyba):
            T.rozhodni([{"klic": a, "volba": "Počkej"}], self.hub)      # twice never

    def test_the_same_point_from_two_agents_is_one_card(self):
        self.chat(self.a, ("user", "x"), ("assistant", BODY))
        self.chat(self.b, ("user", "x"), ("assistant", BODY.split("```odpoved")[0]))
        ty = T.ukoly()["ty"]
        self.assertEqual([(x["nazev"], len(x["take"])) for x in ty], [("Zaplatit zálohu?", 1), ("Petr Novák", 0)])
        T.rozhodni([{"klic": ty[0]["klic"], "volba": "Počkej"}], self.hub)
        self.assertEqual(len(self.hub.poslano), 1)
        self.assertEqual([x["nazev"] for x in T.ukoly()["ty"]], ["Petr Novák"])

    def test_point_from_the_team_is_answered_in_the_team(self):
        T.posli(self.t, "@Balíky co je potřeba?", hub=self.hub)
        T._krok(self.hub)
        self.odpovez(BODY)
        T.rozhodni([{"klic": T.ukoly()["ty"][0]["klic"], "volba": "Počkej"}], self.hub)
        T._krok(self.hub)
        self.assertEqual(self.hub.poslano[0][0], self.hub.poslano[1][0])
        self.assertEqual(self.rozhovor()[-1], ("já", "Zaplatit zálohu? Počkej"))

    def test_settled_alone_costs_no_run(self):
        self.chat(self.a, ("user", "Projdi to"), ("assistant", BODY))
        k = T.ukoly()["ty"][0]["klic"]
        T.rozhodni([{"klic": k, "sam": True}], self.hub)
        self.assertEqual(self.hub.poslano, [])
        self.assertIn("Zaplatit zálohu?", T.vyrizene(self.a))
        self.assertEqual(T.ukoly()["hotovo"][0]["pozn"], "vyřízeno bez agenta")

    def test_result_of_a_decision(self):
        with mock.patch.object(T, "_nacti", lambda claude_dir="": {"tymy": [], "vazby": [], "ukoly": [
                {"klic": "x", "aid": self.a, "nazev": "Zaplatit zálohu?", "ts": time.time() - 100, "co": "Připrav platbu"}]}):
            self.chat(self.a, ("user", "x"), ("assistant", "✗ Zaplatit zálohu: účet neexistuje"))
            h = T.ukoly()["hotovo"][0]
        self.assertEqual((h["zle"], h["pozn"]), (True, "účet neexistuje"))

    def test_waiting_message_and_own_runner(self):
        self.chat(self.b, ("user", "x"), ("assistant", "ČEKÁ NA TEBE: potvrď objednávku"))
        slozka = P.slozka_agenta(self.a)
        os.makedirs(slozka, exist_ok=True)
        with open(os.path.join(slozka, "behy.json"), "w", encoding="utf-8") as fh:
            json.dump({"bezi": True, "zpravy": [
                {"ts": time.time() - 90000, "kdo": "beh", "stav": "ok", "text": "Starý\n```otazka\nco: Starý bod\nnavrh: ano\n```"},
                {"ts": time.time() - 5, "kdo": "beh", "stav": "ok", "text": "Uklizeno 630 MB."}]}, fh)
        u = T.ukoly()
        self.assertEqual([x["vzkaz"] for x in u["ty"]], ["potvrď objednávku"])      # the newer run replaced the old point
        self.assertEqual([x["aid"] for x in u["dela"]], [self.a])
        self.assertIn("Uklizeno 630 MB.", [x["nazev"] for x in u["hotovo"]])
        self.assertIn("Uklizeno 630 MB.", [z["text"] for z in T.cteni(self.t)["zpravy"] if z["kdo"] == "beh"])

    def test_the_same_question_asked_later_waits_again(self):
        T.posli(self.t, "@Balíky co dál", hub=self.hub)
        T._krok(self.hub)
        self.odpovez(BODY)
        z = T.cteni(self.t)["zpravy"][-1]
        T.rozhodni_v_tymu(self.t, [{"klic": z["body"][0]["klic"], "volba": "Počkej"}], hub=self.hub)
        T._krok(self.hub)
        self.odpovez(BODY)
        body = [b["hotovo"] for z in T.cteni(self.t)["zpravy"] for b in z["body"] if not b["odpoved"]]
        self.assertEqual(body, [True, False])
        with mock.patch.object(T, "_nacti", return_value={"tymy": [], "vazby": [], "ukoly": [
                {"klic": "k", "ts": time.time() - 3600}]}):
            kdy = T._rozhodnute()
        ted = time.time()
        self.assertEqual([T._je_rozhodnuto(kdy, "k", t, beh) for t, beh in
                          ((ted, True), (ted, False), (ted + 13 * 3600, True), (ted - 7200, False))],
                         [True, False, False, True])

    def test_decision_in_the_team_goes_to_the_agent_who_asked(self):
        jana = {"klic": "u5", "jmeno": "Jana"}
        T.posli(self.t, "@Balíky co je potřeba?", kdo=jana, omezeni=sdileni.cisti({}), hub=self.hub)
        T._krok(self.hub)
        self.odpovez(BODY)
        z = T.cteni(self.t, clen=True)["zpravy"][-1]
        self.assertEqual(len(z["body"]), 2)
        T.rozhodni_v_tymu(self.t, [{"klic": z["body"][0]["klic"], "volba": "Počkej"}], jana, sdileni.cisti({}), self.hub)
        T._krok(self.hub)
        self.assertTrue(self.hub.poslano[-1][1].startswith("[Jana] " + T.UVOD))
        z = T.cteni(self.t, clen=True)["zpravy"]
        self.assertEqual((z[-2]["body"][0]["hotovo"], z[-1]["text"]), (True, "Zaplatit zálohu? Počkej"))
        with self.assertRaises(T.Chyba):
            T.rozhodni_v_tymu(self.t, [{"klic": z[-2]["body"][0]["klic"], "volba": "Připrav platbu"}], jana, None, self.hub)


if __name__ == "__main__":
    unittest.main()
