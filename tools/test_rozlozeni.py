#!/usr/bin/env python3
"""Rozložení okna (hub/rozlozeni.py) a profilovka (hub/profilovka.py,
gateway/profilovky.py): očištění vstupu, uložení, pořadí zdrojů, brána.
Spuštění: python3 tools/test_rozlozeni.py"""
import base64
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gateway import nastaveni_sync, profilovky  # noqa: E402
from hub import core, profilovka as F, rozlozeni as R  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"a" * 40
JPG = b"\xff\xd8\xff" + b"b" * 40
b64 = lambda d: base64.b64encode(d).decode()  # noqa: E731


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._stare = (core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh, core.HOME, core.TEST_MODE,
                       nastaveni_sync.DIR, F._brana, F._uzivatel)
        core.CLAUDE_DIR = os.path.join(self.dir, "claude")
        core.HOME = os.path.join(self.dir, "home")
        os.makedirs(core.CLAUDE_DIR)
        os.makedirs(core.HOME)
        core.CONFIG_PATH = os.path.join(core.CLAUDE_DIR, "hub-config.json")
        core.CONFIG = dict(core.DEFAULTS)
        core.refresh = lambda: setattr(core, "CONFIG", core.load_config())   # jako opravdové, bez cest
        core.TEST_MODE = True
        nastaveni_sync.DIR = os.path.join(self.dir, "nastaveni")
        F._uzivatel = lambda: "nikdo-takovy"
        F._system_cache.update(cas=0.0, data=None)
        F._server.update(cas=0.0)

    def tearDown(self):
        (core.CLAUDE_DIR, core.CONFIG_PATH, core.CONFIG, core.refresh, core.HOME, core.TEST_MODE,
         nastaveni_sync.DIR, F._brana, F._uzivatel) = self._stare
        shutil.rmtree(self.dir, ignore_errors=True)

    def face(self, data):
        with open(os.path.join(core.HOME, ".face"), "wb") as fh:
            fh.write(data)
        F._system_cache.update(cas=0.0)


class Rozlozeni(Zaklad):
    def test_vychozi_a_ulozeni(self):
        self.assertIsNone(R.nacti())
        R.uloz({"lista": "dole", "sloupce": ["hlavni", "pravy", "levy"], "zony": {"levy_pod": ["soubory"]},
                "rozmery": {"soubory": {"v": 240}}, "skryte": ["prenos"]})
        n = R.nacti()
        self.assertEqual((n["lista"], n["sloupce"], n["zony"]["levy_pod"], n["rozmery"], n["skryte"]),
                         ("dole", ["hlavni", "pravy", "levy"], ["soubory"], {"soubory": {"v": 240}}, ["prenos"]))
        R.uloz(None)
        self.assertIsNone(R.nacti())

    def test_neplatne_veci_ven(self):
        n = R.normalizuj({"lista": "vlevo", "sloupce": ["levy", "levy", "pravy"],
                          "zony": {"pravy": ["ukol", "ukol", "<script>", 5, "plugin:pocasi"], "levy_nad": ["ukol", "akce"]},
                          "rozmery": {"ukol": {"v": 5, "s": 1e9}, "akce": {"v": "x"}, "../x": {"v": 200}, "postup": {"v": True}}})
        self.assertEqual((n["lista"], n["sloupce"]), ("nahore", ["levy", "hlavni", "pravy"]))
        # Každý blok jen jednou (první zóna v pořadí ZONY vyhrává).
        self.assertEqual((n["zony"]["levy_nad"], n["zony"]["pravy"]), (["ukol", "akce"], ["plugin:pocasi"]))
        self.assertEqual(n["rozmery"], {"ukol": {"v": R.VYSKA[0]}})

    def test_tlacitka(self):
        t = R.normalizuj({"tlacitka": {"lista": ["nastaveni", "agenti", "agenti", "<x>", 5], "menu": ["statistiky", "nastaveni", "novy"],
                                       "skryte": ["motiv", "nastaveni", "nic"]}})["tlacitka"]
        # Každé jen jednou, neznámé ven a Nastavení schovat nejde.
        self.assertEqual(t, {"lista": ["nastaveni", "agenti"], "menu": ["statistiky", "novy"], "skryte": ["motiv"]})
        self.assertEqual(R.normalizuj({})["tlacitka"], {"lista": [], "menu": [], "skryte": []})   # starší uložené

    def test_tlacitka_sedi_se_strankou(self):
        """Stejný seznam v hub/rozlozeni.py i v rozlozeni.js, a prvky na stránce jsou."""
        koren = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hub", "static")
        cti = lambda f: open(os.path.join(koren, f), encoding="utf-8").read()  # noqa: E731
        js = cti("rozlozeni.js")
        kus = js[js.index("const TLAC = {"):js.index("const KAMY")]
        nalez = re.findall(r"(\w+): \['([\w-]+)'", kus)
        self.assertEqual(sorted(x for x, _ in nalez), sorted(R.TLACITKA))
        stranka = cti("index.html") + cti("tabule.js").replace("b.id = 'btn-tabule'", 'id="btn-tabule"')
        for _, prvek in nalez:
            self.assertIn(f'id="{prvek}"', stranka)

    def test_spatny_tvar(self):
        for d in ({"tlacitka": [1]}, {"tlacitka": {"lista": "x"}}, "x", [1], {"zony": [1]}, {"zony": {"pravy": "ukol"}}, {"rozmery": [1]}, {"skryte": "x"}):
            with self.assertRaises(ValueError, msg=d):
                R.normalizuj(d)


@unittest.skipIf(core.IS_WINDOWS or core.IS_MAC, "obrázek ze systému se tu čte jinak")
class Profilovka(Zaklad):
    def test_zaklad_je_ze_systemu(self):
        self.assertEqual(F.obrazek(), (None, ""))
        self.face(PNG)
        self.assertEqual(F.obrazek(), (PNG, "system"))
        F.nastav(JPG)
        self.assertEqual(F.obrazek(), (JPG, "vlastni"))
        F.smaz()
        self.assertEqual(F.obrazek(), (PNG, "system"))

    def test_co_neni_obrazek_se_nebere(self):
        self.face(b"<svg onload=alert(1)>")
        self.assertEqual(F.obrazek(), (None, ""))
        for spatne in ("", None, 5, "###", b64(b"<svg/>"), b64(PNG + b"x" * F.MAX)):
            with self.assertRaises(ValueError, msg=str(spatne)[:20]):
                F.z_base64(spatne)
        self.assertEqual(F.z_base64("data:image/png;base64," + b64(PNG)), PNG)

    def test_do_systemu_zazalohuje_puvodni(self):
        self.face(PNG)
        with self.assertRaises(ValueError):
            F.do_systemu()
        F.nastav(JPG)
        F.do_systemu()
        self.assertEqual(F.systemova(), JPG)
        with open(os.path.join(core.CLAUDE_DIR, "hub-profilovka-puvodni"), "rb") as fh:
            self.assertEqual(fh.read(), PNG)


class Brana(Zaklad):
    U = {"id": 7}

    def volej(self, payload=None, od=""):
        out, kod = profilovky.obsluha(self.U, "POST" if payload is not None else "GET", payload or {}, {"od": [od]})
        return (out, "", kod) if kod == 200 else (None, out["error"], kod)

    def test_brana_jen_svuj_obrazek(self):
        self.assertEqual(profilovky.obsluha(self.U, "GET", {}, {})[0], {"ok": True, "verze": ""})
        self.assertEqual(profilovky.obsluha(self.U, "POST", {"obr": b64(PNG)}, {})[1], 200)
        out = profilovky.obsluha(self.U, "GET", {}, {})[0]
        self.assertEqual(base64.b64decode(out["obr"]), PNG)
        self.assertNotIn("obr", profilovky.obsluha(self.U, "GET", {}, {"od": [out["verze"]]})[0])
        self.assertEqual(profilovky.obsluha({"id": 8}, "GET", {}, {})[0]["verze"], "")
        self.assertEqual(profilovky.obsluha(self.U, "POST", {"obr": b64(b"<svg/>")}, {})[1], 400)
        self.assertEqual(profilovky.obsluha(self.U, "DELETE", {}, {})[1], 405)
        self.assertEqual(os.stat(profilovky._cesta(self.U)).st_mode & 0o777, 0o600)

    def test_z_pocitace_do_prostoru_a_zpet(self):
        F._brana = self.volej
        self.assertEqual(F.na_server(PNG), "")              # počítač: „Použít i na serveru“
        core.CONFIG["gateway_user"] = {"id": 7}             # odteď jsme prostor
        st = F.stav()
        self.assertEqual((st["zdroj"], st["prostor"], st["system"]), ("vlastni", True, False))
        self.assertEqual(F.obrazek()[0], PNG)
        F.nastav(JPG)                                       # změna v prostoru jde na bránu
        self.assertEqual(profilovky.nacti(self.U), JPG)
        F.smaz()
        self.assertIsNone(profilovky.nacti(self.U))
        self.assertEqual(F.stav()["zdroj"], "")

    def test_brana_neodpovida(self):
        F._brana = lambda payload=None, od="": (None, "Server teď neodpovídá.", 0)
        self.assertEqual(F.na_server(PNG), "Server teď neodpovídá.")
        core.CONFIG["gateway_user"] = {"id": 7}
        F.nastav(PNG)
        self.assertEqual(F.stav()["zdroj"], "vlastni")      # zůstane, co tu je


if __name__ == "__main__":
    unittest.main()
