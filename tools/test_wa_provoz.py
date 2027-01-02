"""Testy gateway/wa_provoz.py — co se stane s událostí z bridge: příkazy,
ověření čísla, skupiny, odmítnutí cizích a stav spojení. Claude hraje atrapa,
takže test nepotřebuje přihlášení ani síť.

    python3 tools/test_wa_provoz.py
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
TMP = tempfile.mkdtemp(prefix="hub-wa-provoz-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ["HUB_GW_ULOZISTE_DIR"] = os.path.join(TMP, "uloziste")

import test_whatsapp as base  # noqa: E402
from gateway import wa_provoz as wp, whatsapp as wa  # noqa: E402

KAPITAN, CLEN, CIZI, BOT_A = base.KAPITAN, base.CLEN, base.CIZI, base.BOT_A
TEL_K, TEL_C, TEL_CIZI = "420777000001", "420777000002", "420777000003"
GRP = "120363@g.us"


def dm(od, text, chat=None):
    return {"typ": "dm", "od": od, "chat": chat or od + "@s.whatsapp.net", "text": text}


def sk(od, text, oznacen=True, jmeno="Eva"):
    return {"typ": "skupina", "od": od, "chat": GRP, "skupina": GRP, "text": text,
            "oznacen": oznacen, "odpoved_botovi": False, "jmeno": jmeno}


class ProvozZaklad(base.Zaklad):
    def setUp(self):
        super().setUp()
        self._zeptat, self._nazev = wp._zeptat_se, wp._nazev_firmy
        self._povolene, wp.wa_poznamky.povolene = wp.wa_poznamky.povolene, lambda user: {}
        self.dotazy = []
        self.odpoved = "Odpověď."
        wp._zeptat_se = lambda slug, system, hist, text, soubory=None, napojeni=None, uid=None, **kw: (self.dotazy.append((system, hist, text)) or self.odpoved)
        wp._nazev_firmy = lambda slug: "Firma A"
        shutil.rmtree(os.path.dirname(wp._soukrome_cesta("a")), ignore_errors=True)
        wp._STAV.clear()
        wp._LIMIT_OZNAMENO.clear()
        self.overit(KAPITAN, TEL_K)
        self.overit(CLEN, TEL_C)

    def tearDown(self):
        wp._zeptat_se, wp._nazev_firmy = self._zeptat, self._nazev
        wp.wa_poznamky.povolene = self._povolene
        super().tearDown()

    def texty(self, out):
        return [o["text"] for o in out["odpovedi"]]


class Provoz(ProvozZaklad):
    def test_cizi_cislo_jen_zadost_a_claude_se_nevola(self):
        out = wp.udalost("a", dict(dm(TEL_CIZI, "ahoj"), jmeno="Petr"))
        self.assertEqual([o["komu"] for o in out["odpovedi"]], [TEL_CIZI + "@s.whatsapp.net", TEL_K + "@s.whatsapp.net"])
        self.assertIn("ano 1", self.texty(out)[1])
        # druhá zpráva už správce neotravuje
        self.assertEqual(wp.udalost("a", dm(TEL_CIZI, "halo"))["odpovedi"], [])
        self.assertEqual(self.dotazy, [])

    def test_spravce_potvrdi_a_clovek_muze_psat(self):
        wp.udalost("a", dm(TEL_CIZI, "ahoj"))
        self.assertEqual(wp.udalost("a", dm(TEL_C, "ano"))["odpovedi"][0]["komu"], TEL_C + "@s.whatsapp.net")
        self.assertFalse(wp.whatsapp.povoleny_host(TEL_CIZI, "a"))   # člen nerozhoduje
        out = wp.udalost("a", dm(TEL_K, "Ano"))
        self.assertIn("může psát", self.texty(out)[0])
        self.assertEqual(out["odpovedi"][1]["komu"], TEL_CIZI + "@s.whatsapp.net")
        self.assertEqual(self.texty(wp.udalost("a", dm(TEL_CIZI, "díky"))), ["Odpověď."])
        self.assertEqual(self.texty(wp.udalost("a", sk(TEL_CIZI, "a tady?"))), ["Odpověď."])

    def test_spravce_zamitne(self):
        wp.udalost("a", dm(TEL_CIZI, "ahoj"))
        wp.udalost("a", dm(TEL_K, "ne 1"))
        self.assertEqual(wp.udalost("a", dm(TEL_CIZI, "prosím"))["odpovedi"], [])

    def test_dalsi_spravce_potvrzuje_a_jeho_skupina_je_hned_povolena(self):
        wp.udalost("a", dm(TEL_K, "/spravce +420 777 555 555 Tomáš Novák"))
        self.assertEqual(wa.dalsi_spravci("a"), {"420777555555": "Tomáš Novák"})
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": "420777555555"})
        self.assertTrue(wa.skupina_povolena("a", GRP))
        wp.udalost("a", dm(TEL_CIZI, "ahoj"))
        wp.udalost("a", dm("420777555555", "ano"))
        self.assertTrue(wa.povoleny_host(TEL_CIZI, "a"))
        wp.udalost("a", dm("420777555555", "/spravce +420777666666"))  # only the general adds admins
        self.assertNotIn("420777666666", wa.dalsi_spravci("a"))

    def test_cislo_v_uctu_bez_kodu_a_jedno_cislo_jeden_ucet(self):
        self.assertEqual(wa.ulozit_cislo(base.CLEN, "+420 777 000 010"), "420777000010")
        self.assertEqual(wa.ucet_podle_cisla("420777000010", "a")["id"], base.CLEN["id"])
        with self.assertRaises(ValueError):
            wa.ulozit_cislo(KAPITAN, "420777000010")
        wa.ulozit_cislo(base.CLEN, "")
        self.assertIsNone(wa.ucet_podle_cisla("420777000010", "a"))

    def test_poznamky_podle_toho_kdo_se_pta(self):
        wp.udalost("a", dm(TEL_C, "co víme o klientovi?"))
        self.assertIn("Obsidianu", self.dotazy[-1][0])
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        wp.udalost("a", sk(TEL_C, "co víme?"))                     # člen s účtem: jeho Obsidian i ve skupině
        self.assertIn("Obsidianu", self.dotazy[-1][0])
        wp.udalost("a", sk(TEL_CIZI, "co víme?"))                  # cizí bez účtu: nic
        self.assertIn("Nemáš žádné nástroje", self.dotazy[-1][0])
        self.assertNotIn("Obsidianu", self.dotazy[-1][0])

    def test_clovek_z_firmy_dostane_odpoved_a_pamet(self):
        self.assertEqual(self.texty(wp.udalost("a", dm(TEL_C, "ahoj"))), ["Odpověď."])
        wp.udalost("a", dm(TEL_C, "a ještě"))
        self.assertEqual(self.dotazy[1][1], [("Ty", "ahoj"), ("Asistent", "Odpověď.")])
        self.assertIn("soukromě", self.dotazy[0][0])
        self.assertIn("Do poznámek nezapisuješ", self.dotazy[0][0])

    def test_napojeni_ve_skupine_jen_ke_cteni(self):
        puvodni = wp.wa_poznamky.napojeni
        wp.wa_poznamky.napojeni = lambda user: ({"todoist": {"type": "http", "url": "https://x"}}, "/tmp")
        predane = []
        wp._zeptat_se = lambda slug, system, hist, text, soubory=None, napojeni=None, uid=None, **kw: (
            predane.append((system, napojeni)) or "Odpověď.")
        try:
            wp.udalost("a", dm(TEL_C, "co mám v úkolech?"))
            self.assertEqual(predane[-1][1][0], {"todoist": {"type": "http", "url": "https://x"}})
            self.assertIn("výslovně žádá", predane[-1][0])
            wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
            wp.udalost("a", sk(TEL_C, "co mám v úkolech?"))
            self.assertEqual(predane[-1][1][0], {"todoist": {"type": "http", "url": "https://x"}})
            self.assertIn("jen ke čtení", predane[-1][0])
            self.assertNotIn("mcp__pocitac", predane[-1][0])
            wp.udalost("a", sk(TEL_CIZI, "co mám v úkolech?"))       # cizí nedostane napojení nikoho
            self.assertIsNone(predane[-1][1])
        finally:
            wp.wa_poznamky.napojeni = puvodni

    def test_zeton_na_pocitac_vyprsi(self):
        z = wp.wa_poznamky.pocitac_zeton(7)
        self.assertEqual(wp.wa_poznamky.pocitac_uid(z), 7)
        self.assertIsNone(wp.wa_poznamky.pocitac_uid(z + "x"))
        self.assertIsNone(wp.wa_poznamky.pocitac_uid(""))
        wp.wa_poznamky._ZETONY[z] = (7, 0)
        self.assertIsNone(wp.wa_poznamky.pocitac_uid(z))

    def test_skupina_vidi_citovanou_zpravu_a_celou_konverzaci(self):
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        self.odpoved = "[[ticho]]"      # unaddressed chat after his answer: he stays silent
        for i in range(120):
            wp.udalost("a", sk(TEL_C, f"zpráva {i}") | {"oznacen": False, "odpoved_botovi": False})
        self.odpoved = "Odpověď."
        wp.udalost("a", sk(TEL_C, "co jsme řešili?") | {"citovano": {"od": "Adam", "text": "máme nehotové tasky?"}})
        system, hist, text = self.dotazy[-1]
        self.assertIn("[odpověď na Adam: „máme nehotové tasky?“]", text)
        self.assertGreater(len(hist), 100)                       # dřív jen 40 zpráv
        self.assertIn("celou dosavadní konverzaci", system)

    def test_anketa_z_odpovedi_se_posle_jako_hlasovani(self):
        text, ankety = wp._ankety("Hlasujte:\n[[anketa: Kdy sraz? | Pondělí | Úterý | Středa]]")
        self.assertEqual(text, "Hlasujte:")
        self.assertEqual(ankety, [{"otazka": "Kdy sraz?", "moznosti": ["Pondělí", "Úterý", "Středa"], "vice": False}])
        self.assertEqual(wp._ankety("[[anketa: jen | jedna]]"), ("", []))   # aspoň 2 možnosti

    def test_smaz_jako_odpoved_na_zpravu_bota(self):
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        n = len(self.dotazy)
        out = wp.udalost("a", sk(TEL_C, "smaž to") | {"odpoved_botovi": True, "citovano_id": "ABC123", "citovano_botovo": True})
        self.assertEqual(out["smazat"], [{"komu": GRP, "id": "ABC123"}])
        self.assertEqual(len(self.dotazy), n)                    # Claude se neptal
        out = wp.udalost("a", sk(TEL_C, "smaž to") | {"odpoved_botovi": True})
        self.assertEqual(out["smazat"], [])                       # bez citované zprávy bota nic

    def test_soukrome_prezije_restart_a_pauzu(self):
        wp._zapamatuj("a", "u1", "Ty", "kup Shelly", "m1")
        data = wp._soukrome_nacist("a")
        data["u1"]["cas"] -= 3 * 86400                      # tři dny ticha
        wp._soukrome_ulozit("a", data)
        self.assertEqual(wp._historie("a", "u1"), [("Ty", "kup Shelly", "m1")])   # čte se z disku
        self.assertEqual(os.stat(wp._soukrome_cesta("a")).st_mode & 0o777, 0o600)
        data["u1"]["cas"] = time.time() - wp.HISTORIE_PLATI - 1
        wp._soukrome_ulozit("a", data)
        self.assertEqual(wp._historie("a", "u1"), [])

    def test_soukrome_meze_a_smazani(self):
        for i in range(wp.HISTORIE_ZPRAV + 5):
            wp._zapamatuj("a", "u1", "Ty", f"{i} " + "x" * 2000)
        h = wp._historie("a", "u1")
        self.assertTrue(h[-1][1].startswith(f"{wp.HISTORIE_ZPRAV + 4} "))
        self.assertLessEqual(sum(len(t) for _, t in h), wp.HISTORIE_ZNAKU)
        wp.zapomen_soukrome(uid="1")
        self.assertEqual(wp._historie("a", "u1"), [])
        wp._zapamatuj("a", "u2", "Ty", "ahoj")
        wp.zapomen_soukrome(slug="a")
        self.assertEqual(wp._historie("a", "u2"), [])

    def test_formatovani_pro_whatsapp(self):
        self.assertEqual(wp._whatsapp_format("## Kup **toto**\n**Shelly 2PM** a *tlačítko*\n```\n**kód**\n```"),
                         "*Kup toto*\n*Shelly 2PM* a *tlačítko*\n```\n**kód**\n```")

    def test_nova_zapomene_historii(self):
        wp.udalost("a", dm(TEL_C, "ahoj"))
        wp.udalost("a", dm(TEL_C, "/nova"))
        wp.udalost("a", dm(TEL_C, "znovu"))
        self.assertEqual(self.dotazy[-1][1], [])

    def test_kod_overi_cislo_cizinec_nic_nedostane(self):
        kod = wa.zacit_overeni(base.OBEMA, "420777000009")
        out = wp.udalost("a", dm("420777000009", "/kod " + kod))
        self.assertIn("propojené", self.texty(out)[0])
        wp.udalost("a", dm(TEL_CIZI, "/kod 123456"))
        self.assertFalse(wa.ucet_podle_cisla(TEL_CIZI, "a"))

    def test_kapitan_blokuje_a_odblokuje_cislo(self):
        out = wp.udalost("a", dm(TEL_K, "/zakaz +" + TEL_C))
        self.assertIn("zablokované", self.texty(out)[0])
        self.assertEqual(wp.udalost("a", dm(TEL_C, "ahoj"))["odpovedi"], [])
        out = wp.udalost("a", dm(TEL_K, "/povol +" + TEL_C))
        self.assertIn("odblokované", self.texty(out)[0])
        self.assertEqual(self.texty(wp.udalost("a", dm(TEL_C, "ahoj"))), ["Odpověď."])

    def test_clen_nesmi_blokovat(self):
        out = wp.udalost("a", dm(TEL_C, "/zakaz +" + TEL_CIZI))
        self.assertIn("generál", self.texty(out)[0])
        self.assertFalse(wa.zablokovano("a", TEL_CIZI))

    def test_skupina_pridal_clen_povolena_a_odpovi_jen_na_oznaceni(self):
        r = wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        self.assertEqual(r["opustit"], "")
        self.assertEqual(self.texty(wp.udalost("a", sk(TEL_CIZI, "co je nového?"))), ["Odpověď."])
        self.odpoved = "[[ticho]]"      # right after his answer he judges it himself and stays silent
        self.assertEqual(wp.udalost("a", sk(TEL_CIZI, "jen si povídáme", oznacen=False))["odpovedi"], [])
        system, hist, text = self.dotazy[0]
        self.assertIn("skupinového chatu", system)
        self.assertEqual(text, "Dotaz od Eva (odpovídej jemu): co je nového?")

    def test_oznaceni_clenem_povoli_skupinu(self):
        ev = {"typ": "skupina", "od": TEL_C, "chat": GRP, "skupina": GRP, "text": "ahoj", "oznacen": True}
        self.assertTrue(wp.udalost("a", ev)["odpovedi"])
        self.assertTrue(wp.whatsapp.skupina_povolena("a", GRP))

    def test_general_se_ptá_na_skupiny(self):
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        wp.udalost("a", {"typ": "skupina", "od": TEL_CIZI, "chat": GRP, "skupina": GRP,
                         "skupina_nazev": "Akce", "text": "sraz v pátek", "jmeno": "Petr"})
        self.assertIn("sraz v pátek", wp._prehled_skupin("a"))
        self.assertIn("Akce", wp._prehled_skupin("a"))

    def test_skupina_od_ciziho_se_zepta_spravce(self):
        r = wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_CIZI, "skupina_nazev": "Akce"})
        self.assertEqual(r["opustit"], "")
        self.assertEqual([o["komu"] for o in r["odpovedi"]], [GRP, TEL_K + "@s.whatsapp.net"])
        self.assertEqual(wp.udalost("a", sk(TEL_CIZI, "halo"))["odpovedi"], [])
        r = wp.udalost("a", dm(TEL_K, "ano"))
        self.assertEqual(r["odpovedi"][1]["komu"], GRP)
        self.assertEqual(self.texty(wp.udalost("a", sk(TEL_CIZI, "halo"))), ["Odpověď."])

    def test_skupina_zamitnuta_bot_odejde(self):
        wp.udalost("a", sk(TEL_CIZI, "halo"))
        r = wp.udalost("a", dm(TEL_K, "ne"))
        self.assertEqual(r["opustit"], GRP)
        r = wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_CIZI})
        self.assertEqual(r["opustit"], GRP)

    def test_skupina_od_neznameho_staci_oznaceni_clenem(self):
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": ""})
        self.assertEqual(wp.udalost("a", sk(TEL_C, "ahoj", oznacen=False))["odpovedi"], [])
        self.assertEqual(self.texty(wp.udalost("a", sk(TEL_C, "ahoj"))), ["Odpověď."])

    def test_povol_a_zakaz_ve_skupine(self):
        out = wp.udalost("a", sk(TEL_K, "/povol", oznacen=False))
        self.assertIn("povolená", self.texty(out)[0])
        out = wp.udalost("a", sk(TEL_K, "/zakaz", oznacen=False))
        self.assertIn("vypnul", self.texty(out)[0])
        self.assertEqual(wp.udalost("a", sk(TEL_C, "ahoj"))["odpovedi"], [])
        # člen /povol nesmí
        out = wp.udalost("a", sk(TEL_C, "/povol", oznacen=False))
        self.assertIn("generál", self.texty(out)[0])

    def test_limit_upozorni_jednou(self):
        e = wa._load()
        wa.nastaveni(KAPITAN, "a", limit_hodina=1)
        self.assertEqual(len(wp.udalost("a", dm(TEL_C, "1"))["odpovedi"]), 1)
        druha = wp.udalost("a", dm(TEL_C, "2"))
        self.assertIn("později", self.texty(druha)[0])
        self.assertEqual(wp.udalost("a", dm(TEL_C, "3"))["odpovedi"], [])

    def test_chyba_clauda_neni_ticho(self):
        wp._zeptat_se = lambda *a, **kw: ""
        self.assertIn("nedaří", self.texty(wp.udalost("a", dm(TEL_C, "ahoj")))[0])

    def test_firma_bez_cisla_nic(self):
        self.assertEqual(wp.udalost("b", dm(TEL_C, "ahoj"))["odpovedi"], [])

    def test_stav_bridge_a_token(self):
        self.assertFalse(wp.stav("a")["bridge"])
        wp.zapsat_stav("a", {"pripojeno": False, "qr": "data:image/png;base64,AAA"})
        s = wp.stav("a")
        self.assertTrue(s["bridge"] and not s["pripojeno"])
        self.assertEqual(s["qr"], "data:image/png;base64,AAA")
        wp.zapsat_stav("neexistuje", {"pripojeno": True})
        self.assertNotIn("neexistuje", wp._STAV)
        t = wp.token()
        self.assertEqual(len(t), 64)
        self.assertTrue(wp.token_ok(t))
        self.assertFalse(wp.token_ok("špatný"))
        self.assertFalse(wp.token_ok(""))
        self.assertEqual(oct(os.stat(wp._token_cesta()).st_mode & 0o777), "0o600")

    def test_prehled_jen_pro_generala_a_bez_otisku_kodu(self):
        with self.assertRaises(PermissionError):
            wp.prehled(CLEN, "a")
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        p = wp.prehled(KAPITAN, "a")
        self.assertEqual(p["cislo"]["telefon"], BOT_A)
        self.assertEqual(p["skupiny"][0]["jid"], GRP)
        self.assertNotIn("kod", repr(wp.moje(CLEN)))

    def test_seznam_pro_bridge(self):
        self.assertEqual(wp.seznam_pro_bridge(), [{"firma": "a", "telefon": BOT_A}])

    def test_zaznam_bez_textu_zprav(self):
        wp.udalost("a", dm(TEL_C, "tajný obsah zprávy"))
        with open(wa._zaznam(), encoding="utf-8") as fh:
            self.assertNotIn("tajný obsah", fh.read())



G2 = "777888@g.us"


class Podklady(ProvozZaklad):
    """Kdo se ptá, z toho jdou práva: jeho skupiny volně, cizí podklady až po „ano“ majitele."""

    def setUp(self):
        super().setUp()
        cesta = wp._skupiny_cesta("a")
        if os.path.exists(cesta):
            os.remove(cesta)
        wp._CEKA.clear()
        self.volani = []

        def zeptat(slug, system, hist, text, soubory=None, napojeni=None, uid=None, cizi=None):
            self.volani.append({"system": system, "text": text, "soubory": soubory or {}, "cizi": cizi or []})
            return self.odpoved
        wp._zeptat_se = zeptat
        # dvě povolené skupiny: GRP (Kapitán, Člen, cizí) a G2 (Kapitán, Člen) s tajnou zprávou
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        wp.udalost("a", {"druh": "pridan", "skupina": G2, "pridavatel": TEL_C})
        self.psat(G2, TEL_K, "rozpočet je 120 tisíc", [TEL_K, TEL_C], jmeno="Jura")
        self.psat(GRP, TEL_CIZI, "ahoj", [TEL_K, TEL_C, TEL_CIZI], jmeno="Petr")

    def psat(self, jid, od, text, clenove, oznacen=False, zminen=False, jmeno="Eva", **extra):
        return wp.udalost("a", {"typ": "skupina", "od": od, "chat": jid, "skupina": jid, "text": text,
                                "oznacen": oznacen, "zminen": zminen, "odpoved_botovi": False,
                                "jmeno": jmeno, "skupina_nazev": "Vedení" if jid == G2 else "Akce",
                                "clenove": clenove, **extra})

    def test_clenove_se_pamatuji_s_casem_prichodu(self):
        cl = wp._clenove("a", G2)
        self.assertEqual(cl, {TEL_K: 0, TEL_C: 0})               # kdo tu byl od začátku, viděl vše
        self.psat(G2, TEL_K, "vítej", [TEL_K, TEL_C, TEL_CIZI])
        self.assertGreater(wp._clenove("a", G2)[TEL_CIZI], 0)    # nový člen až od teď

    def test_jmeno_v_textu_probudi_a_umi_mlcet(self):
        self.odpoved = "[[ticho]]"
        out = self.psat(GRP, TEL_C, "Aladin je fakt dobrej", [TEL_K, TEL_C, TEL_CIZI], zminen=True)
        self.assertEqual(out["odpovedi"], [])
        self.assertIn("[[ticho]]", self.volani[-1]["system"])
        self.assertIn("Aladin je fakt dobrej", wp._prepis(wp._skupiny_nacist("a")[GRP]))
        self.odpoved = "Porada je ve středu."
        out = self.psat(GRP, TEL_C, "Aladine, kdy je porada?", [TEL_K, TEL_C, TEL_CIZI], zminen=True)
        self.assertEqual(self.texty(out), ["Porada je ve středu."])
        # Right after his answer he judges an unaddressed message himself (here: not for him).
        self.odpoved = "[[ticho]]"
        n = len(self.volani)
        self.assertEqual(self.psat(GRP, TEL_C, "jen tak", [TEL_K, TEL_C, TEL_CIZI])["odpovedi"], [])
        self.assertEqual(len(self.volani), n + 1)
        # Another message in between: plain context again, Claude is not asked.
        self.assertEqual(self.psat(GRP, TEL_CIZI, "a co ty", [TEL_K, TEL_C, TEL_CIZI])["odpovedi"], [])
        self.assertEqual(len(self.volani), n + 1)

    def test_reakce_hned_po_odpovedi_a_zapamatovany_styl(self):
        self.odpoved = "Tady je dlouhý přehled všech priorit…"
        self.psat(GRP, TEL_C, "Aladine, shrň priority", [TEL_K, TEL_C, TEL_CIZI], zminen=True)
        self.odpoved = "Jasně, budu stručnější. [[styl: krátce, v odrážkách]]"
        out = self.psat(GRP, TEL_C, "moc mluvíš bro - zkracuj na bulletpoints", [TEL_K, TEL_C, TEL_CIZI])
        self.assertEqual(self.texty(out), ["Jasně, budu stručnější."])
        self.assertIn("hned po tvé odpovědi", self.volani[-1]["system"])
        self.assertEqual(wp._skupina_styl("a", GRP), "krátce, v odrážkách")
        # Next time the saved style is in the instructions.
        self.odpoved = "• středa"
        self.psat(GRP, TEL_K, "Aladine, kdy je porada?", [TEL_K, TEL_C, TEL_CIZI], zminen=True)
        self.assertIn("krátce, v odrážkách", self.volani[-1]["system"])

    def test_po_odpovedi_jen_chvili(self):
        self.odpoved = "Ve středu."
        self.psat(GRP, TEL_C, "Aladine, kdy?", [TEL_K, TEL_C, TEL_CIZI], zminen=True)
        data = wp._skupiny_nacist("a")
        data[GRP]["zpravy"][-1][0] -= wp.NAVAZUJE_S + 5
        wp._skupiny_ulozit("a", data)
        n = len(self.volani)
        self.psat(GRP, TEL_C, "díky", [TEL_K, TEL_C, TEL_CIZI])
        self.assertEqual(len(self.volani), n)

    def test_styl_skupiny(self):
        self.psat(GRP, TEL_C, "Aladine?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        self.assertIn("Piš jako lidé v téhle skupině", self.volani[-1]["system"])

    def test_vlastni_skupina_volne_cizi_jen_s_majitelem(self):
        # Člen je ve Vedení: přepis je jeho podklad (smí ho použít, ptá se sám).
        self.psat(GRP, TEL_C, "Aladine, kolik je rozpočet?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        v = self.volani[-1]
        self.assertIn("skupina Vedení.md", v["soubory"])
        self.assertIn("120 tisíc", v["soubory"]["skupina Vedení.md"]["text"])
        # Cizí ve Vedení není: Vedení je podklad Kapitána a Člena, ne jeho.
        self.psat(GRP, TEL_CIZI, "Aladine, kolik je rozpočet?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        v = self.volani[-1]
        self.assertNotIn("skupina Vedení.md", v["soubory"])
        self.assertEqual(len(v["cizi"]), 2)
        self.assertTrue(all("skupina Vedení.md" in m for m in v["cizi"]))
        self.assertIn("cizi1 = ", v["system"])
        self.assertIn("[[povoleni:", v["system"])

    def test_sam_jen_spolecne_podklady(self):
        """Neoslovená otázka: do chatu nesmí nic, co nevidí úplně každý ve skupině."""
        vsichni = [TEL_K, TEL_C, TEL_CIZI]
        napojeni = wp.wa_poznamky.napojeni
        wp.wa_poznamky.napojeni = lambda user: self.fail("napojení se nesmí použít")
        wp.wa_poznamky.povolene = lambda user: {"Osobní/plat.md": "/p/plat.md", "Firma/postup.md": "/f/postup.md"}
        try:
            self.odpoved = "Rozpočet je…"
            out = self.psat(GRP, TEL_C, "Kolik je rozpočet?", vsichni)
            v = self.volani[-1]
            self.assertEqual((v["soubory"], v["cizi"]), ({}, []))        # cizí účet nemá → společné není nic
            self.assertIn("Nikdo tě neoslovil: je to otázka", v["system"])
            self.assertNotIn("[[povoleni:", v["system"])
            self.assertTrue(v["text"].startswith("Zpráva do skupiny od"))
            self.assertEqual(self.texty(out), ["Rozpočet je…"])
        finally:
            wp.wa_poznamky.napojeni = napojeni

    def test_sam_prunik_obsidianu_a_neznamy_ctenar(self):
        cizi_tel = "420777000011"
        self.overit(base.OBEMA, cizi_tel)
        ma = {KAPITAN["id"]: {"F/spolecne.md": "/f/s.md", "O/plat.md": "/k/plat.md"},
              CLEN["id"]: {"F/spolecne.md": "/f/s.md", "O/plat.md": "/c/plat.md", "O/muj.md": "/c/muj.md"},
              base.OBEMA["id"]: {"F/spolecne.md": "/f/s.md"}}
        wp.wa_poznamky.povolene = lambda user: ma[user["id"]]
        ti = [TEL_K, TEL_C, cizi_tel]
        self.psat(GRP, TEL_C, "Kde máme postup?", ti)
        self.assertEqual(list(self.volani[-1]["soubory"]), ["F/spolecne.md"])
        # Hned další otázka „navazuje“ na odpověď, o kterou nikdo nestál: pořád jen společné podklady.
        self.psat(GRP, TEL_C, "A kde je plat?", ti)
        self.assertIn("hned po tvé odpovědi", self.volani[-1]["system"])
        self.assertEqual(list(self.volani[-1]["soubory"]), ["F/spolecne.md"])
        self.psat(GRP, TEL_C, "A kde je plat?", ti, neznami=True)         # někoho WhatsApp neukázal
        self.assertEqual(self.volani[-1]["soubory"], {})
        # Kdo ho osloví, dostane své podklady jako vždycky, i v navazující zprávě.
        self.psat(GRP, TEL_C, "Kde je plat?", ti, oznacen=True)
        self.assertIn("O/plat.md", self.volani[-1]["soubory"])
        self.psat(GRP, TEL_C, "a kde to mám?", ti)
        self.assertIn("O/plat.md", self.volani[-1]["soubory"])

    def test_sam_mlci_a_ticho(self):
        ti = [TEL_K, TEL_C, TEL_CIZI]
        self.odpoved = "[[ticho]]"
        self.assertEqual(self.psat(GRP, TEL_C, "Kdy přijdeš domů?", ti)["odpovedi"], [])
        n = len(self.volani)
        self.assertEqual(self.psat(GRP, TEL_C, "jdu na oběd", ti)["odpovedi"], [])
        self.assertEqual(len(self.volani), n)                            # Claude se vůbec nevolá
        self.assertIn("/mluv", self.texty(self.psat(GRP, TEL_C, "/ticho", ti))[0])
        self.psat(GRP, TEL_C, "Kdy je schůzka?", ti)
        self.assertEqual(len(self.volani), n)
        self.odpoved = "Zítra v 9."
        self.assertEqual(self.texty(self.psat(GRP, TEL_C, "Kdy je schůzka?", ti, oznacen=True)), ["Zítra v 9."])
        self.psat(GRP, TEL_C, "/mluv", ti)
        self.assertEqual(self.texty(self.psat(GRP, TEL_K, "Kdy je další schůzka?", ti)), ["Zítra v 9."])

    def test_soukrome_jen_vlastni_skupiny(self):
        wp.udalost("a", dm(TEL_C, "kolik je rozpočet?"))
        self.assertIn("skupina Vedení.md", self.volani[-1]["soubory"])
        self.assertEqual(self.volani[-1]["cizi"], [])             # soukromě jen vlastní podklady

    def test_novy_clen_nevidi_starsi_zpravy(self):
        data = wp._skupiny_nacist("a")
        data[G2]["zpravy"][0][0] -= 600                          # tajná zpráva padla před jeho příchodem
        wp._skupiny_ulozit("a", data)
        self.psat(G2, TEL_K, "vítej", [TEL_K, TEL_C, TEL_CIZI])
        self.psat(G2, TEL_K, "nové info", [TEL_K, TEL_C, TEL_CIZI])
        self.psat(GRP, TEL_CIZI, "Aladine?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        v = self.volani[-1]
        self.assertIn("skupina Vedení.md", v["soubory"])
        self.assertIn("nové info", v["soubory"]["skupina Vedení.md"]["text"])
        self.assertNotIn("120 tisíc", v["soubory"]["skupina Vedení.md"]["text"])

    def test_svoleni_majitele(self):
        self.odpoved = "Klidně řeknu: [[povoleni: cizi2 | Rozpočet je 120 tisíc.]]"
        out = self.psat(GRP, TEL_CIZI, "Aladine, kolik je rozpočet?", [TEL_K, TEL_C, TEL_CIZI],
                        oznacen=True, jmeno="Petr")
        self.assertEqual(len(out["odpovedi"]), 1)
        o = out["odpovedi"][0]
        majitel = sorted([TEL_K, TEL_C])[1]
        self.assertEqual(o["oznacit"], [majitel])
        self.assertIn(f"@{{{majitel}}}", o["text"])
        self.assertNotIn("120", o["text"])                        # obsah ani zbytek odpovědi neprosákne
        self.assertNotIn("Klidně", o["text"])
        self.assertNotIn("120 tisíc.", wp._prepis(wp._skupiny_nacist("a")[GRP]))
        # odpoví někdo jiný než majitel: nic se nepošle
        n = len(self.volani)
        self.assertNotIn("Rozpočet je 120 tisíc.", repr(self.psat(GRP, TEL_CIZI, "ano", [TEL_K, TEL_C, TEL_CIZI])))
        # majitel řekne ano: pošle se, s označením toho, kdo se ptal, a Claude se znovu neptá
        out = self.psat(GRP, majitel, "jo pošli", [TEL_K, TEL_C, TEL_CIZI])
        self.assertEqual(self.texty(out), [f"@{{{TEL_CIZI}}} Rozpočet je 120 tisíc."])
        self.assertEqual(out["odpovedi"][0]["oznacit"], [TEL_CIZI])
        self.assertEqual(len(self.volani), n)
        # podruhé už nic nečeká (Claude ho posoudí jako reakci na odpověď a mlčí)
        self.odpoved = "[[ticho]]"
        self.assertEqual(self.psat(GRP, majitel, "ano", [TEL_K, TEL_C, TEL_CIZI])["odpovedi"], [])

    def test_svoleni_odmitnuto(self):
        self.odpoved = "[[povoleni: cizi1 | Tajné číslo 42.]]"
        self.psat(GRP, TEL_CIZI, "Aladine?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        majitel = sorted([TEL_K, TEL_C])[0]
        out = self.psat(GRP, majitel, "ne", [TEL_K, TEL_C, TEL_CIZI])
        self.assertEqual(self.texty(out), ["Dobře, nepošlu to."])
        self.assertNotIn("42", repr(out))

    def test_neplatna_znacka_nic_neprozradi(self):
        self.odpoved = "[[povoleni: cizi9 | Tajné číslo 42.]]"
        out = self.psat(GRP, TEL_CIZI, "Aladine?", [TEL_K, TEL_C, TEL_CIZI], oznacen=True)
        self.assertNotIn("42", repr(out))
        self.assertIn("nedaří", self.texty(out)[0])

    def test_claude_dostane_kazdy_podklad_zvlast(self):
        """Skutečné volání: poznámky tazatele a každý cizí podklad jako samostatný MCP server."""
        import json as _json
        import subprocess as _sp
        wp._zeptat_se = self._zeptat
        puvodni = (wp.rozbor._claude, wp.rozbor._prihlaseni, wp.rozbor.VYPNUTO, wp.subprocess.run)
        domov = tempfile.mkdtemp(prefix="hub-wa-domov-")
        videno = {}

        def run(args, **kw):
            with open(args[args.index("--mcp-config") + 1], encoding="utf-8") as fh:
                konfig = _json.load(fh)
            videno["servery"] = konfig["mcpServers"]
            videno["povolit"] = args[args.index("--allowedTools") + 1]
            with open(konfig["mcpServers"]["cizi1"]["args"][1], encoding="utf-8") as fh:
                videno["manifest"] = _json.load(fh)
            return _sp.CompletedProcess(args, 0, "Hotovo.", "")
        wp.rozbor._claude, wp.rozbor._prihlaseni = (lambda: "/bin/true"), (lambda platce: ({}, domov))
        wp.rozbor.VYPNUTO, wp.subprocess.run = False, run
        try:
            odpoved = wp._zeptat_se("a", "S", [], "dotaz", {"osobní/a.md": "/x/a.md"}, None, None,
                                    cizi=[{"skupina Vedení.md": {"text": "tajné"}}])
        finally:
            wp.rozbor._claude, wp.rozbor._prihlaseni, wp.rozbor.VYPNUTO, wp.subprocess.run = puvodni
        self.assertEqual(odpoved, "Hotovo.")
        self.assertEqual(sorted(videno["servery"]), ["cizi1", "poznamky"])
        self.assertIn("mcp__cizi1__hledat", videno["povolit"])
        self.assertEqual(videno["manifest"], {"skupina Vedení.md": {"text": "tajné"}})
        self.assertEqual([f for f in os.listdir(domov) if f.endswith(".json")], [])   # nic nezůstane

    def _claude_vraci(self, *vysledky):
        """Opravdové `_zeptat_se` s podstrčenými výsledky `claude -p`; vrátí (odpověď, počet volání, důvody v záznamu)."""
        import json as _json
        import subprocess as _sp
        wp._zeptat_se = self._zeptat
        puvodni = (wp.rozbor._claude, wp.rozbor._prihlaseni, wp.rozbor.VYPNUTO, wp.subprocess.run, wp.OPAKOVAT_PO)
        domov, volani, fronta = tempfile.mkdtemp(prefix="hub-wa-domov-"), [], list(vysledky)
        if os.path.exists(wa._zaznam()):
            os.unlink(wa._zaznam())

        def run(args, **kw):
            volani.append(args)
            v = fronta.pop(0)
            if isinstance(v, Exception):
                raise v
            return _sp.CompletedProcess(args, v[0], v[1], "")
        wp.rozbor._claude, wp.rozbor._prihlaseni = (lambda: "/bin/true"), (lambda platce: ({}, domov))
        wp.rozbor.VYPNUTO, wp.subprocess.run, wp.OPAKOVAT_PO = False, run, 0
        try:
            odpoved = wp._zeptat_se("a", "S", [], "tajný dotaz")
        finally:
            wp.rozbor._claude, wp.rozbor._prihlaseni, wp.rozbor.VYPNUTO, wp.subprocess.run, wp.OPAKOVAT_PO = puvodni
        zaznam = ""
        if os.path.exists(wa._zaznam()):
            with open(wa._zaznam(), encoding="utf-8") as fh:
                zaznam = fh.read()
        self.assertNotIn("tajný", zaznam)
        radky = [_json.loads(r) for r in zaznam.splitlines()]
        return odpoved, len(volani), [r["duvod"] for r in radky if r["akce"] == "claude-chyba"]

    def test_kratky_vypadek_se_zkusi_znovu(self):
        self.assertEqual(self._claude_vraci((1, "API Error: 529 overloaded"), (0, "Tady jsem.")),
                         ("Tady jsem.", 2, ["pretizeni"]))

    def test_dosly_kredit_se_zapise_a_neopakuje(self):
        self.assertEqual(self._claude_vraci((1, "Credit balance is too low")), ("", 1, ["kredit"]))

    def test_vyprseni_casu_se_zapise(self):
        import subprocess as _sp
        self.assertEqual(self._claude_vraci(_sp.TimeoutExpired("claude", 1)), ("", 1, ["cas"]))

    def test_poznamky_ctou_i_prepis_skupiny(self):
        soubory = {"skupina Vedení.md": {"text": "rozpočet je 120 tisíc"}}
        self.assertIn("120 tisíc", wp.wa_poznamky.nastroj(soubory, "hledat", {"dotaz": "rozpocet"}))
        self.assertEqual(wp.wa_poznamky.nastroj(soubory, "cti", {"cesta": "skupina Vedení.md"}), "rozpočet je 120 tisíc")

    def test_reakce_se_zapise_do_kontextu_a_nic_nespusti(self):
        ev = {"druh": "reakce", "typ": "skupina", "skupina": GRP, "chat": GRP, "od": TEL_CIZI, "jmeno": "Petr",
              "emoji": "👍", "na": {"od": "Eva", "text": "sraz v pátek"}, "clenove": [TEL_K, TEL_C, TEL_CIZI]}
        n = len(self.volani)
        self.assertEqual(wp.udalost("a", ev)["odpovedi"], [])
        self.assertEqual(len(self.volani), n)
        self.assertIn("Petr: [reaguje 👍 na Eva: „sraz v pátek“]", wp._prepis(wp._skupiny_nacist("a")[GRP]))
        wp.udalost("a", dict(ev, skupina="cizi@g.us", chat="cizi@g.us"))         # nepovolená skupina: nic
        self.assertNotIn("cizi@g.us", wp._skupiny_nacist("a"))
        wp.udalost("a", dict(ev, emoji="", od=TEL_C))
        self.assertEqual(wp._prepis(wp._skupiny_nacist("a")[GRP]).count("reaguje"), 1)

    def test_reakce_palcem_je_souhlas_majitele(self):
        wp._cekat("a", GRP, TEL_K, "Rozpočet je 120 tisíc.", TEL_C)
        ev = {"druh": "reakce", "typ": "skupina", "skupina": GRP, "chat": GRP, "od": TEL_K, "jmeno": "Jura",
              "emoji": "👍", "na_id": "B9", "na_botovo": True, "na": {"od": "Asistent", "text": "Můžu to sem poslat?"}}
        out = wp.udalost("a", ev)
        self.assertEqual(out["odpovedi"][0]["text"], f"@{{{TEL_C}}} Rozpočet je 120 tisíc.")
        self.assertIsNone(wp._ceka("a", GRP, TEL_K))
        prepis = wp._prepis(wp._skupiny_nacist("a")[GRP])
        self.assertIn("Jura: [reaguje 👍 na zprávu Asistenta", prepis)
        self.assertEqual(prepis.count("[reaguje 👍"), 1)          # reakce se nezapíše dvakrát
        # 👎 = ne, odpověď cituje Aladinovu otázku
        wp._cekat("a", GRP, TEL_K, "tajné", TEL_C)
        out = wp.udalost("a", dict(ev, emoji="👎"))
        self.assertEqual(out["odpovedi"], [{"komu": GRP, "text": "Dobře, nepošlu to.", "citovat": True, "citovat_id": "B9"}])

    def test_odpoved_na_svoleni(self):
        for t in ("ano", "Jo, pošli to", "klidně", "👍", "OK"):
            self.assertTrue(wp._odpoved_na_svoleni(t), t)
        for t in ("ne", "Radši ne", "nee díky"):
            self.assertFalse(wp._odpoved_na_svoleni(t), t)
        for t in ("co?", "ano, ale nejdřív mi napiš, jaký je přesně důvod, proč to potřebuješ vědět"):
            self.assertIsNone(wp._odpoved_na_svoleni(t), t)


class ReakceACitace(ProvozZaklad):
    """Reakce emoji a odpovědi s citací — jak je umí WhatsApp, oběma směry."""

    def setUp(self):
        super().setUp()
        cesta = wp._skupiny_cesta("a")
        if os.path.exists(cesta):
            os.remove(cesta)
        wp._CEKA.clear()
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})

    def reakce(self, od, emoji, **kw):
        ev = {"druh": "reakce", "typ": "dm", "chat": od + "@s.whatsapp.net", "od": od, "jmeno": "Jan",
              "emoji": emoji, "na_id": "B1", "na_botovo": True, "na": {"od": "Asistent", "text": "Porada je v 10."}}
        ev.update(kw)
        if ev["typ"] == "skupina":
            ev.update(chat=GRP, skupina=GRP)
        return wp.udalost("a", ev)

    # ── formát akcí v odpovědi Clauda ──
    def test_akce_parsovani(self):
        refs = {1: "M1", 2: "M2"}
        self.assertEqual(wp._akce("Ahoj.", refs, "IN"), ("Ahoj.", [], None))
        self.assertEqual(wp._akce("[[reakce: 👍]]", refs, "IN"), ("", [{"id": "IN", "emoji": "👍"}], None))
        self.assertEqual(wp._akce("Díky!\n[[reakce: ❤️]]", refs, "IN"), ("Díky!", [{"id": "IN", "emoji": "❤️"}], None))
        self.assertEqual(wp._akce("[[reakce: 😂 | 2]]", refs, "IN")[1], [{"id": "M2", "emoji": "😂"}])
        self.assertEqual(wp._akce("[[reakce: 😂 | #1]] ok", refs, "IN")[1], [{"id": "M1", "emoji": "😂"}])
        self.assertEqual(wp._akce("[[citovat: 1]]\nTo platí.", refs, "IN"), ("To platí.", [], "M1"))
        self.assertEqual(wp._akce("[[citovat: #2]] To platí.", refs, "IN")[2], "M2")
        self.assertEqual(wp._akce("[[citovat]] To platí.", refs, "IN")[2], "IN")
        # neznámé číslo: obyčejná odpověď, reakce na zprávu, na kterou odpovídá
        self.assertEqual(wp._akce("[[citovat: 99]] To platí.", refs, "IN"), ("To platí.", [], None))
        self.assertEqual(wp._akce("[[reakce: 👍 | 99]]", refs, "IN")[1], [{"id": "IN", "emoji": "👍"}])
        # nejvýš tři reakce a na jednu zprávu jen jedna
        r = wp._akce("[[reakce: 👍]][[reakce: ❤️]][[reakce: 😂|1]][[reakce: 🎉|2]][[reakce: 🙏|1]]", refs, "IN")[1]
        self.assertEqual([x["id"] for x in r], ["IN", "M1", "M2"])

    def test_vadna_akce_spadne_do_textu(self):
        self.assertEqual(wp._akce("[[reakce: super]]", {}, "IN"), ("super", [], None))
        self.assertEqual(wp._akce("Jasně. [[reakce: ok]]", {}, "IN"), ("Jasně.", [], None))
        self.assertEqual(wp._akce("[[reakce: 👍]]", {}, ""), ("👍", [], None))      # není na co reagovat
        self.assertEqual(wp._akce("[[reakce: <script>]]", {}, "IN")[1], [])
        for e in ("👍", "❤️", "🙏🏻", "👨‍👩‍👧", "🇨🇿", "✅"):
            self.assertTrue(wp._emoji_ok(e), e)
        for e in ("", "ok", ":)", "👍 díky", "1", "x" * 20, "\u202e👍"):
            self.assertFalse(wp._emoji_ok(e), e)

    def test_ocislovani_historie(self):
        hist, refs = wp._ocislovat([("Eva", "a", "M1"), ("Asistent", "b"), ("Petr", "c", ""), ("Eva", "d", "M4")])
        self.assertEqual(hist, [("#1 Eva", "a"), ("Asistent", "b"), ("Petr", "c"), ("#2 Eva", "d")])
        self.assertEqual(refs, {1: "M1", 2: "M4"})

    # ── Aladin reaguje / cituje ──
    def test_na_diky_jen_palec(self):
        wp.udalost("a", dm(TEL_C, "kdy je porada?") | {"id": "Q1"})
        self.odpoved = "[[reakce: 👍]]"
        out = wp.udalost("a", dm(TEL_C, "díky") | {"id": "Q2"})
        self.assertEqual(out["odpovedi"], [])
        self.assertEqual(out["reakce"], [{"komu": TEL_C + "@s.whatsapp.net", "id": "Q2", "emoji": "👍"}])
        wp.udalost("a", dm(TEL_C, "ještě něco"))
        hist = self.dotazy[-1][1]
        self.assertIn(("Asistent", "[reaguje 👍]"), hist)
        self.assertIn("[[reakce:", self.dotazy[-1][0])               # pokyny o reakcích jsou v system promptu
        # naostro 21. 12.: Aladin svou 👍 připsal člověku a psal mu „mám ji jako #1“
        self.assertIn("„Asistent: [reaguje 👍]“ jsi dal ty", self.dotazy[-1][0])
        self.assertIn("do textu odpovědi je nepiš", self.dotazy[-1][0])

    def test_odpoved_s_reakci_i_textem(self):
        self.odpoved = "Rádo se stalo, kdyžtak napiš. [[reakce: ❤️]]"
        out = wp.udalost("a", dm(TEL_C, "jsi super") | {"id": "Q3"})
        self.assertEqual(out["odpovedi"], [{"komu": TEL_C + "@s.whatsapp.net", "text": "Rádo se stalo, kdyžtak napiš.", "citovat": False}])
        self.assertEqual(out["reakce"][0]["emoji"], "❤️")

    def test_citace_starsi_zpravy_ve_skupine(self):
        wp.udalost("a", sk(TEL_C, "jdeme v pátek na oběd?", oznacen=False) | {"id": "G1", "clenove": [TEL_K, TEL_C, TEL_CIZI]})
        wp.udalost("a", sk(TEL_K, "a kdo platí?", oznacen=False, jmeno="Jura") | {"id": "G2", "clenove": [TEL_K, TEL_C, TEL_CIZI]})
        self.odpoved = "[[citovat: 1]]\nV pátek to vychází, stůl je volný."
        out = wp.udalost("a", sk(TEL_C, "Aladine, co myslíš?") | {"id": "G3", "clenove": [TEL_K, TEL_C, TEL_CIZI]})
        _, hist, _ = self.dotazy[-1]
        self.assertTrue(any(k.startswith("#1 ") and t == "jdeme v pátek na oběd?" for k, t in hist), hist)
        self.assertTrue(any(k.startswith("#2 ") for k, _ in hist))
        self.assertEqual(out["odpovedi"], [{"komu": GRP, "text": "V pátek to vychází, stůl je volný.", "citovat": True, "citovat_id": "G1"}])
        # id zpráv se drží i v přepisu skupiny na disku (4. položka) a přepis je dál čitelný
        zpravy = wp._skupiny_nacist("a")[GRP]["zpravy"]
        self.assertIn("G1", [z[3] for z in zpravy if len(z) > 3])
        self.assertIn("Eva: jdeme v pátek na oběd?", wp._prepis(wp._skupiny_nacist("a")[GRP]))

    def test_bez_akci_skupina_cituje_dotaz_soukrome_ne(self):
        out = wp.udalost("a", sk(TEL_C, "Aladine?") | {"id": "G5"})
        self.assertEqual(out["odpovedi"][0], {"komu": GRP, "text": "Odpověď.", "citovat": True})
        out = wp.udalost("a", dm(TEL_C, "ahoj") | {"id": "D5"})
        self.assertEqual(out["odpovedi"][0]["citovat"], False)
        self.odpoved = "[[citovat]] Tohle myslíš?"
        out = wp.udalost("a", dm(TEL_C, "a tohle") | {"id": "D6"})
        self.assertEqual(out["odpovedi"][0], {"komu": TEL_C + "@s.whatsapp.net", "text": "Tohle myslíš?", "citovat": True, "citovat_id": "D6"})

    # ── lidé citují Aladina ──
    def test_swipe_odpoved_na_aladina(self):
        ev = dm(TEL_C, "a v kolik?") | {"citovano": {"od": "", "text": "Porada je zítra.", "id": "B1", "botovo": True},
                                        "citovano_id": "B1", "citovano_botovo": True}
        wp.udalost("a", ev)
        self.assertEqual(self.dotazy[-1][2], "[odpověď na tvou zprávu: „Porada je zítra.“] a v kolik?")
        # ve skupině je citace Aladinovy zprávy oslovení (odpoved_botovi) a v přepisu je čitelná pro všechny
        n = len(self.dotazy)
        out = wp.udalost("a", sk(TEL_C, "fakt?", oznacen=False) | {
            "odpoved_botovi": True, "citovano": {"od": "", "text": "Porada je zítra.", "id": "B1", "botovo": True}})
        self.assertEqual(len(self.dotazy), n + 1)
        self.assertEqual(self.texty(out), ["Odpověď."])
        self.assertIn("[odpověď na zprávu Asistenta: „Porada je zítra.“] fakt?", self.dotazy[-1][2])

    def test_citace_fotky_bez_textu_dohleda_prepis(self):
        wp.udalost("a", sk(TEL_K, "[obrázek] účtenka", oznacen=False, jmeno="Jura") | {"id": "F1"})
        wp.udalost("a", sk(TEL_C, "kolik to dělá?") | {"citovano": {"od": "", "text": "", "id": "F1"}})
        self.assertIn("[odpověď na Jura: „[obrázek] účtenka“] kolik to dělá?", self.dotazy[-1][2])

    # ── lidé reagují ──
    def test_reakce_na_aladina_soukrome_je_kontext(self):
        out = self.reakce(TEL_C, "👍")
        self.assertEqual(out["odpovedi"], [])
        self.assertEqual(self.dotazy, [])                         # žádná odpověď, žádný spam
        wp.udalost("a", dm(TEL_C, "a zítra?"))
        self.assertIn(("Ty", "[reaguje 👍 na tvou zprávu: „Porada je v 10.“]"), self.dotazy[-1][1])

    def test_zrusena_reakce(self):
        self.reakce(TEL_C, "❤️")
        out = self.reakce(TEL_C, "", zruseno=True, puvodni="❤️")
        self.assertEqual(out["odpovedi"], [])
        wp.udalost("a", dm(TEL_C, "ok"))
        hist = [t for _, t in self.dotazy[-1][1]]
        self.assertIn("[ruší reakci ❤️ na tvou zprávu: „Porada je v 10.“]", hist)
        # ve skupině taky jen poznámka
        out = self.reakce(TEL_C, "", typ="skupina", zruseno=True, na_botovo=False, na={"od": "Petr", "text": "pizza?"})
        self.assertEqual(out["odpovedi"], [])
        self.assertIn("[ruší reakci na Petr: „pizza?“]", wp._prepis(wp._skupiny_nacist("a")[GRP]))

    def test_reakce_na_cizi_zpravu_mlci(self):
        n = len(self.dotazy)
        for e in ("👎", "❓", "😂"):
            out = self.reakce(TEL_C, e, typ="skupina", na_botovo=False, na={"od": "Petr", "text": "pizza?"})
            self.assertEqual(out["odpovedi"], [])
            self.assertNotIn("reakce", out)
        self.assertEqual(len(self.dotazy), n)
        self.assertIn("[reaguje 👎 na Petr: „pizza?“]", wp._prepis(wp._skupiny_nacist("a")[GRP]))

    def test_reakce_ciziho_cisla_nic(self):
        out = self.reakce(TEL_CIZI, "👎")
        self.assertEqual(out, {"odpovedi": [], "opustit": "", "smazat": []})
        self.assertEqual(self.dotazy, [])
        self.assertEqual(wp._historie("a", "h" + TEL_CIZI), [])

    def test_palec_dolu_na_aladina_ho_vyzve(self):
        self.odpoved = "[[ticho]]"
        out = self.reakce(TEL_C, "👎")
        self.assertEqual(out["odpovedi"], [])
        system, _, text = self.dotazy[-1]
        self.assertIn("nesouhlas nebo nejasnost", system)
        self.assertEqual(text, "[reaguje 👎 na tvou zprávu: „Porada je v 10.“]")
        wp.udalost("a", dm(TEL_C, "?"))
        self.assertIn(("Ty", "[reaguje 👎 na tvou zprávu: „Porada je v 10.“]"), self.dotazy[-1][1])
        # když má co opravit, odpoví citací své zprávy; reakce reakcí neodpovídá
        self.odpoved = "Pardon, porada je v 11. [[reakce: 🙏]]"
        out = self.reakce(TEL_C, "🤔", typ="skupina")
        self.assertEqual(out["odpovedi"], [{"komu": GRP, "text": "Pardon, porada je v 11.", "citovat": True, "citovat_id": "B1"}])
        self.assertNotIn("reakce", out)
        prepis = wp._prepis(wp._skupiny_nacist("a")[GRP])
        self.assertIn("Jan: [reaguje 🤔 na zprávu Asistenta: „Porada je v 10.“]", prepis)
        self.assertIn("Asistent: Pardon, porada je v 11.", prepis)
        # prázdná odpověď Clauda u reakce = ticho, ne „nedaří se odpovědět“
        wp._zeptat_se = lambda *a, **kw: ""
        self.assertEqual(self.reakce(TEL_C, "❓")["odpovedi"], [])

    def test_reakce_probudi_pravidla(self):
        self.assertTrue(wa.reakce_probudi({"emoji": "👎", "na_botovo": True}))
        self.assertTrue(wa.reakce_probudi({"emoji": "⁉️", "na_botovo": True}))
        self.assertFalse(wa.reakce_probudi({"emoji": "👍", "na_botovo": True}))
        self.assertFalse(wa.reakce_probudi({"emoji": "👎", "na_botovo": False}))
        self.assertFalse(wa.reakce_probudi({"emoji": "", "na_botovo": True, "zruseno": True}))

    def test_palec_v_reakci_neprobouzi_kdyz_je_navazuje(self):
        # 👍 na Aladinovu odpověď nezruší „navazuje“: další zprávu dál posoudí sám
        self.odpoved = "Ve středu."
        wp.udalost("a", sk(TEL_C, "Aladine, kdy je porada?"))
        self.reakce(TEL_K, "👍", typ="skupina")
        self.assertTrue(wp._navazuje("a", GRP))


if __name__ == "__main__":
    unittest.main(verbosity=1)
