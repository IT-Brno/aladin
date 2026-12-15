"""Testy gateway/wa_provoz.py — co se stane s událostí z bridge: příkazy,
ověření čísla, skupiny, odmítnutí cizích a stav spojení. Claude hraje atrapa,
takže test nepotřebuje přihlášení ani síť.

    python3 tools/test_wa_provoz.py
"""
import os
import sys
import tempfile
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


class Provoz(base.Zaklad):
    def setUp(self):
        super().setUp()
        self._zeptat, self._nazev = wp._zeptat_se, wp._nazev_firmy
        self._povolene, wp.wa_poznamky.povolene = wp.wa_poznamky.povolene, lambda user: {}
        self.dotazy = []
        wp._zeptat_se = lambda slug, system, hist, text, soubory=None, napojeni=None, uid=None: (self.dotazy.append((system, hist, text)) or "Odpověď.")
        wp._nazev_firmy = lambda slug: "Firma A"
        wp._HISTORIE.clear()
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

    def test_poznamky_jen_pro_soukromy_chat_s_uctem(self):
        wp.udalost("a", dm(TEL_C, "co víme o klientovi?"))
        self.assertIn("Obsidianu", self.dotazy[-1][0])
        wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
        wp.udalost("a", sk(TEL_C, "co víme?"))
        self.assertNotIn("Obsidianu", self.dotazy[-1][0].split("bez přístupu")[0].split("Pravidla")[0])

    def test_clovek_z_firmy_dostane_odpoved_a_pamet(self):
        self.assertEqual(self.texty(wp.udalost("a", dm(TEL_C, "ahoj"))), ["Odpověď."])
        wp.udalost("a", dm(TEL_C, "a ještě"))
        self.assertEqual(self.dotazy[1][1], [("Ty", "ahoj"), ("Asistent", "Odpověď.")])
        self.assertIn("soukromě", self.dotazy[0][0])
        self.assertIn("Do poznámek nezapisuješ", self.dotazy[0][0])

    def test_napojeni_jen_v_soukromem_chatu_s_uctem(self):
        puvodni = wp.wa_poznamky.napojeni
        wp.wa_poznamky.napojeni = lambda user: ({"todoist": {"type": "http", "url": "https://x"}}, "/tmp")
        predane = []
        wp._zeptat_se = lambda slug, system, hist, text, soubory=None, napojeni=None, uid=None: (
            predane.append((system, napojeni)) or "Odpověď.")
        try:
            wp.udalost("a", dm(TEL_C, "co mám v úkolech?"))
            self.assertEqual(predane[-1][1][0], {"todoist": {"type": "http", "url": "https://x"}})
            self.assertIn("výslovně žádá", predane[-1][0])
            wp.udalost("a", {"druh": "pridan", "skupina": GRP, "pridavatel": TEL_C})
            wp.udalost("a", sk(TEL_C, "co mám v úkolech?"))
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
        for i in range(120):
            wp.udalost("a", sk(TEL_C, f"zpráva {i}") | {"oznacen": False, "odpoved_botovi": False})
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
        self.assertEqual(wp.udalost("a", sk(TEL_CIZI, "jen si povídáme", oznacen=False))["odpovedi"], [])
        system, hist, text = self.dotazy[0]
        self.assertIn("skupinového chatu", system)
        self.assertEqual(text, "Eva: co je nového?")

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
        wp._zeptat_se = lambda *a: ""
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


if __name__ == "__main__":
    unittest.main(verbosity=1)
