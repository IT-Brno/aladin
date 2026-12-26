"""Chyba nebo nápad z WhatsAppu → ticket v Pendulu (gateway/tikety.py): kdo smí, potvrzení, založení,
zprávy zpátky a odpověď. Místo Pendula běží místní atrapa se stejnými pravidly (hlavičky, klíč, tajné k ticketu).

    python3 tools/test_tikety.py
"""
import http.server
import io
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.parse
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import test_wa_provoz as tp  # noqa: E402  (nastaví složky brány a atrapy účtů)
from gateway import config, tikety as T, wa_provoz as wp, workspace, zdravi  # noqa: E402

ZNACKA = "[[ticket: aladin | chyba | Nejde export PDF | Po kliknutí na Export se nic nestane.]]"


class Pendulum(http.server.BaseHTTPRequestHandler):
    tikety, hlavicky, vypadek = {}, [], 0

    def odpoved(self, kod, telo):
        self.send_response(kod)
        self.end_headers()
        self.wfile.write(json.dumps(telo).encode())

    def do_POST(self):
        self.zpracuj(dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode())))

    def do_GET(self):
        self.zpracuj({})

    def zpracuj(self, form):
        a = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)["a"][0]
        self.hlavicky.append(dict(self.headers))
        if self.vypadek:
            return self.odpoved(self.vypadek, {"ok": False, "chyba": "Tickety jsou vypnuté."})
        if self.headers["X-Verxee-Chyby"] != "1" or self.headers["X-Debug-Klic"] != workspace.VERXEE_VYCHOZI:
            return self.odpoved(403, {"ok": False, "chyba": "Neznámý klíč."})
        moje = json.loads(self.headers.get("X-Debug-Moje") or "{}")
        drzi = [t for t in self.tikety.values() if moje.get(str(t["id"])) == t["tajne"]]
        if a == "nahlasit":
            i = 200 + len(self.tikety)
            self.tikety[i] = {"id": i, "tajne": "tajne%d" % i, "stav": "nova", "historie": [], "data": json.loads(form["data"])}
            return self.odpoved(200, {"ok": True, "id": i, "tajne": "tajne%d" % i})
        if a == "seznam":
            return self.odpoved(200, {"ok": True, "chyby": [{k: t[k] for k in ("id", "stav", "historie")} for t in drzi]})
        t = next(t for t in drzi if t["id"] == int(form["id"]))
        t["historie"].append({"zprava": form["zprava"], "reporter": True})
        self.odpoved(200, {"ok": True})

    def log_message(self, *a):
        pass


class Tikety(tp.ProvozZaklad):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pendulum)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        for f in ("tikety.json", "tikety-stav.json"):
            if os.path.exists(T._cesta(f)):
                os.unlink(T._cesta(f))
        T._CEKA.clear()
        Pendulum.tikety, Pendulum.vypadek = {}, 0
        Pendulum.hlavicky.clear()
        for p in (mock.patch.object(T, "API", f"http://127.0.0.1:{self.srv.server_port}/tickets.php"),
                  mock.patch.object(T, "PTAT_SE_PO", 1e12)):       # na pozadí se neptá, test volá zkontroluj() sám
            p.start()
            self.addCleanup(p.stop)

    def zaloz(self):
        self.odpoved = ZNACKA
        wp.udalost("a", tp.dm(tp.TEL_C, "nejde mi export"))
        return self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "Zapiš!")))[0]

    def test_od_zpravy_k_ticketu(self):
        self.odpoved = ZNACKA
        t = self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "nejde mi export do PDF")))[0]
        self.assertIn("aladin (", self.dotazy[-1][0])
        self.assertIn("Chyba: *Nejde export PDF*", t)
        self.assertNotIn("[[", t)
        self.assertEqual(Pendulum.tikety, {})                        # bez potvrzení nic
        n = len(self.dotazy)
        self.assertIn("ticket #200", self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "zapiš")))[0])
        self.assertEqual(len(self.dotazy), n)                        # potvrzení nejde přes Clauda
        d = Pendulum.tikety[200]["data"]
        self.assertEqual((d["druh"], d["typ"], d["priorita"]), ("chyba", "funkcnost", "vadi"))
        self.assertIn("nic nestane", d["popis"])
        self.assertTrue(d["uzivatel"]["jmeno"])
        self.assertNotIn(tp.TEL_C[-9:], json.dumps(d))               # telefon do Pendula nejde
        self.assertEqual(Pendulum.hlavicky[0]["Origin"], T._adresa())
        self.assertEqual(os.stat(T._cesta("tikety-stav.json")).st_mode & 0o777, 0o600)
        wp.udalost("a", tp.dm(tp.TEL_C, "zapiš"))
        self.assertEqual(len(Pendulum.tikety), 1)                    # podruhé už ne

    def test_navrh_ma_typ_ktery_pendulum_zna(self):
        T.navrhnout("a", "c", tp.TEL_C, "Jana", "aladin", "návrh", "n", "p")
        T.potvrdit("a", "c", tp.TEL_C, "ano")
        d = Pendulum.tikety[200]["data"]
        self.assertEqual((d["druh"], d["typ"], d["priorita"]), ("navrh", "zlepseni", "pomohlo"))

    def test_kdo_nesmi(self):
        self.assertEqual(T.projekty_pro("a", tp.TEL_CIZI), {})
        self.assertEqual(T.projekty_pro("a", ""), {})
        self.assertIsNone(T.navrhnout("a", "c", tp.TEL_CIZI, "X", "aladin", "chyba", "n", "p"))
        T.pridat_cloveka("+" + tp.TEL_CIZI, "Petr")
        self.assertIn("aladin", T.projekty_pro("a", tp.TEL_CIZI))
        T.odebrat("+" + tp.TEL_CIZI)
        self.assertEqual(T.projekty_pro("a", tp.TEL_CIZI), {})

    def test_zruseni_a_vyprseni(self):
        T.navrhnout("a", "c", tp.TEL_C, "Jana", "aladin", "chyba", "n", "p")
        self.assertIsNone(T.potvrdit("a", "c", tp.TEL_C, "a co ta barva?"))
        self.assertIn("nechám", T.potvrdit("a", "c", tp.TEL_C, "nech to"))
        self.assertIsNone(T.potvrdit("a", "c", tp.TEL_C, "zapiš"))
        T.navrhnout("a", "c", tp.TEL_C, "Jana", "aladin", "chyba", "n", "p")
        with mock.patch.object(T, "CEKA_PLATI", -1):
            self.assertIsNone(T.potvrdit("a", "c", tp.TEL_C, "zapiš"))

    def test_ve_skupine_potvrdi_jen_ten_kdo_hlasil(self):
        wp.udalost("a", {"druh": "pridan", "skupina": tp.GRP, "pridavatel": tp.TEL_K})
        self.odpoved = ZNACKA
        wp.udalost("a", tp.sk(tp.TEL_K, "Aladine, nejde export", jmeno="Jura"))
        self.odpoved = "[[ticho]]"
        wp.udalost("a", tp.sk(tp.TEL_C, "zapiš", oznacen=False))
        self.assertEqual(Pendulum.tikety, {})
        wp.udalost("a", tp.sk(tp.TEL_K, "zapiš", oznacen=False, jmeno="Jura"))
        self.assertEqual(len(Pendulum.tikety), 1)
        self.assertEqual(T._stav()["tikety"][0]["chat"], tp.GRP)

    def test_zpravy_zpatky(self):
        self.zaloz()
        T.zkontroluj()
        self.assertEqual(T.zpravy(), [])                             # nic nového, nic nepíše
        p = Pendulum.tikety[200]
        p["stav"] = "dotaz"
        p["historie"].append({"stav": "dotaz", "zprava": "Ve kterém chatu?"})
        T.zkontroluj()
        T.zkontroluj()
        z, = T.zpravy()                                              # podruhé se neopakuje
        self.assertIn("Ve kterém chatu?", z["text"])
        self.assertIn("/ticket 200", z["text"])
        T.odeslano(z["id"])
        self.assertIn("Připsáno", self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "/ticket 200 V tom s výkresy")))[0])
        self.assertEqual(p["historie"][-1]["zprava"], "V tom s výkresy")
        T.zkontroluj()
        self.assertEqual(T.zpravy(), [])                             # vlastní odpověď mu nevrací
        p["stav"] = "hotovo"
        p["historie"].append({"stav": "hotovo", "zprava": "Opraveno."})
        T.zkontroluj()
        self.assertIn("hotovo.\n\nOpraveno.", T.zpravy()[0]["text"])
        n = len(Pendulum.hlavicky)
        T.zkontroluj()
        self.assertEqual(len(Pendulum.hlavicky), n)                  # na hotové se už neptá

    def test_cizi_ticket_a_prehled(self):
        self.zaloz()
        self.assertIn("nemám", self.texty(wp.udalost("a", tp.dm(tp.TEL_K, "/ticket 200 ahoj")))[0])
        self.assertIn("#200 Nejde export PDF: nový", self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "/tickety")))[0])
        self.assertNotIn("#200", self.texty(wp.udalost("a", tp.dm(tp.TEL_K, "/tickety")))[0])

    def test_vypadek_ticket_nezahodi(self):
        Pendulum.vypadek = 403
        t = self.zaloz()
        self.assertIn("Tickety jsou vypnuté.", t)
        Pendulum.vypadek = 0
        self.assertIn("ticket #200", self.texty(wp.udalost("a", tp.dm(tp.TEL_C, "zapiš")))[0])

    def test_denni_strop(self):
        with mock.patch.object(T, "NA_DEN", 1):
            self.zaloz()
            self.assertIn("zítra", self.zaloz())
        self.assertEqual(len(Pendulum.tikety), 1)

    def test_nastaveni(self):
        for args in (("X Y", workspace.VERXEE_VYCHOZI), ("x", "vxd_" + "a" * 24), ("x", "heslo")):
            with self.assertRaises(ValueError, msg=args):
                T.pridat_projekt(*args)
        T.pridat_projekt("stavba", "ptk_" + "a" * 24, "stavební appka")
        self.assertEqual(T.projekty_pro("a", tp.TEL_C)["stavba"], "stavební appka")

    def test_stary_klic_prejde_na_pendulum(self):
        from hub import core
        with open(config.VERXEE_KLIC_FILE, "w") as fh:
            fh.write(workspace.VERXEE_STARY + "\n")
        self.addCleanup(os.unlink, config.VERXEE_KLIC_FILE)
        self.assertEqual(workspace.verxee_klic(), workspace.VERXEE_VYCHOZI)
        self.assertEqual(core.VERXEE_KLIC_VYCHOZI, workspace.VERXEE_VYCHOZI)
        p = os.path.join(config.GATEWAY_DIR, "hub-config-test.json")
        with open(p, "w") as fh:
            json.dump({"verxee_debug_klic": core.VERXEE_KLIC_STARY}, fh)
        with mock.patch.object(core, "CONFIG_PATH", p):
            self.assertEqual(core.load_config()["verxee_debug_klic"], workspace.VERXEE_VYCHOZI)
            with open(p, "w") as fh:
                json.dump({"verxee_debug_klic": ""}, fh)
            self.assertEqual(core.load_config()["verxee_debug_klic"], "")       # vypnuté zůstane vypnuté

    def test_most_pres_skutecny_server(self):
        """Celá cesta mostu přes HTTP: samotné funkce prošly, i když v server.py chyběl import."""
        import http.client
        from gateway import server
        gw = server.Gateway(("127.0.0.1", 0), mock.Mock(), None)
        threading.Thread(target=gw.serve_forever, daemon=True).start()
        self.addCleanup(gw.server_close)
        self.addCleanup(gw.shutdown)

        def most(**form):
            c = http.client.HTTPConnection("127.0.0.1", gw.server_address[1], timeout=10)
            c.request("POST", "/gw/whatsapp/bridge", urllib.parse.urlencode(form),
                      {"X-WA-Token": wp.token(), "Content-Type": "application/x-www-form-urlencoded"})
            r = c.getresponse()
            telo = r.read()
            c.close()
            return r.status, telo
        with mock.patch.object(T, "zpravy", return_value=[{"id": "z1"}]), \
                mock.patch.object(T, "odeslano") as odeslano:
            stav, telo = most(op="seznam")
            self.assertEqual(stav, 200, telo)
            self.assertEqual(json.loads(telo)["zpravy"], [{"id": "z1"}])
            self.assertEqual(most(op="odeslano", id="z1")[0], 200)
            odeslano.assert_called_once_with("z1")

    def test_hlidac_pise_do_vlastni_kategorie(self):
        self.assertEqual(zdravi.KLIC_VYCHOZI, workspace.VERXEE_VYCHOZI)
        self.assertIn("/tickets.php?a=nahlasit", zdravi.API)
        p = os.path.join(config.GATEWAY_DIR, "klic-hlidace")
        for obsah, ceka in ((workspace.VERXEE_VYCHOZI, workspace.VERXEE_VYCHOZI),
                            ("ptk_12." + "a" * 24, "ptk_12." + "a" * 24),
                            ("vxd_" + "a" * 24, workspace.VERXEE_VYCHOZI)):     # klíč starého portálu už neplatí
            with open(p, "w", encoding="ascii") as fh:
                fh.write(obsah)
            with mock.patch.object(zdravi, "KLIC_FILE", p):
                self.assertEqual(zdravi._klic(), ceka)

        poslano = []

        def pendulum(kategorie):
            def otevri(req, timeout=0):
                data = json.loads(urllib.parse.parse_qs(req.data.decode())["data"][0])
                poslano.append(data)
                if data["typ"] not in ("jine", kategorie):
                    raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO('{"ok":false,"chyba":"Vyber typ chyby."}'.encode()))
                return io.BytesIO(b'{"ok":true,"id":1,"tajne":"x"}')
            return otevri
        problemy = [("disk", "Na disku zbývá 6 GB"), ("zaloha", "Záloha je stará")]
        with mock.patch.object(zdravi.urllib.request, "urlopen", pendulum("Hlídač serveru")):
            self.assertEqual(zdravi.nahlas(problemy, ["disk"], "aladin.example.cz"), (True, ""))
        self.assertEqual([d["typ"] for d in poslano], ["Hlídač serveru"])
        self.assertIn("Trvá dál", poslano[0]["popis"])
        self.assertEqual(poslano[0]["priorita"], "blokuje")
        poslano.clear()
        with mock.patch.object(zdravi.urllib.request, "urlopen", pendulum("něco jiného")):   # projekt bez kategorie: hlášení se neztratí
            self.assertTrue(zdravi.nahlas(problemy, ["zaloha"], "aladin.example.cz")[0])
        self.assertEqual([d["typ"] for d in poslano], ["Hlídač serveru", "jine"])


if __name__ == "__main__":
    unittest.main()
