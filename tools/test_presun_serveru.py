#!/usr/bin/env python3
"""Server na nové adrese (hub/account.presun): stará odpoví 410 s `presun`,
appka přepíše účet, token i místa chatů a volání zopakuje na nové.
Spuštění: python3 tools/test_presun_serveru.py"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hub import account, core, misto  # noqa: E402

STARY, NOVY = "https://test.alba-rosa.cz", "https://aladin.brnenskaburzoazie.cz"


class Odpoved(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Presun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = dict(core.CONFIG)
        core.CONFIG.clear()
        core.CONFIG.update({"gw_server": STARY, "gw_token": "tok-a",
                            "gw_servers": [{"server": "https://jiny.cz", "token": "tok-b"}]})
        self.saved = mock.patch.object(core, "save_config", lambda d: core.CONFIG.update(d))
        self.saved.start()
        self.p = [mock.patch.object(misto, "CHATY", os.path.join(self.dir, "chaty.json")),
                  mock.patch.object(misto, "DIR", os.path.join(self.dir, "mista"))]
        for p in self.p:
            p.start()
        os.makedirs(misto.DIR)
        misto.uloz_chat("11111111-1111-4111-8111-111111111111", {"kde": "server", "server": STARY})
        with open(os.path.join(misto.DIR, "t-1.json"), "w") as fh:
            json.dump({"kde": "server", "server": STARY}, fh)
        self.volano = []

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.saved.stop()
        core.CONFIG.clear()
        core.CONFIG.update(self.cfg)
        shutil.rmtree(self.dir, ignore_errors=True)

    def urlopen(self, req, timeout=None, context=None):
        self.volano.append((req.full_url, req.get_header("Authorization")))
        if req.full_url.startswith(STARY):
            body = json.dumps({"error": "Přestěhováno.", "presun": NOVY}).encode()
            raise urllib.error.HTTPError(req.full_url, 410, "Gone", {}, io.BytesIO(body))
        return Odpoved(b'{"ok": true}')

    def test_prestehovany_server_se_prepise_a_volani_projde(self):
        with mock.patch.object(account.urllib.request, "urlopen", self.urlopen):
            data, err, _k = account._call("/gw/zrcadlo/seznam", token="tok-a")
        self.assertEqual((data, err), ({"ok": True}, ""))
        self.assertEqual(self.volano, [(STARY + "/gw/zrcadlo/seznam", "Bearer tok-a"),
                                       (NOVY + "/gw/zrcadlo/seznam", "Bearer tok-a")])
        self.assertEqual(core.CONFIG["gw_server"], NOVY)
        self.assertEqual(core.CONFIG["gw_token"], "tok-a")
        self.assertEqual(misto.pro_chat("11111111-1111-4111-8111-111111111111")["server"], NOVY)
        with open(os.path.join(misto.DIR, "t-1.json")) as fh:
            self.assertEqual(json.load(fh)["server"], NOVY)

    def test_ulozeny_server_se_prepise_taky(self):
        core.CONFIG.update({"gw_server": "https://jiny.cz", "gw_token": "tok-b",
                            "gw_servers": [{"server": STARY, "token": "tok-a"}]})
        self.assertEqual(account.presun(STARY, NOVY), NOVY)
        self.assertEqual(core.CONFIG["gw_server"], "https://jiny.cz")
        self.assertEqual(core.CONFIG["gw_servers"], [{"server": NOVY, "token": "tok-a"}])

    def test_mista_chatu_po_prejmenovani_se_opravi_pri_startu(self):
        core.CONFIG.update({"gw_server": NOVY})              # účet už je na nové, chaty ne
        with mock.patch.object(account.urllib.request, "urlopen", self.urlopen):
            account.oprav_mista()
        self.assertEqual(self.volano, [(STARY + "/gw/prostor/volani", None)])   # token se neposílá
        self.assertEqual(misto.pro_chat("11111111-1111-4111-8111-111111111111")["server"], NOVY)
        with open(os.path.join(misto.DIR, "t-1.json")) as fh:
            self.assertEqual(json.load(fh)["server"], NOVY)

    def test_na_neznamy_server_se_nepresouva(self):
        core.CONFIG.update({"gw_server": "https://jiny.cz", "gw_servers": []})
        with mock.patch.object(account.urllib.request, "urlopen", self.urlopen):
            account.oprav_mista()
        self.assertEqual(misto.pro_chat("11111111-1111-4111-8111-111111111111")["server"], STARY)

    def test_jen_na_https_a_jen_jednou(self):
        self.assertEqual(account.presun(STARY, "http://zly.cz"), "")
        self.assertEqual(core.CONFIG["gw_server"], STARY)
        # Nová adresa taky říká „přestěhováno“: žádné kolečko, jen chyba.
        def vzdy_410(req, timeout=None, context=None):
            self.volano.append(req.full_url)
            jinam = NOVY if req.full_url.startswith(STARY) else STARY
            body = json.dumps({"error": "x", "presun": jinam}).encode()
            raise urllib.error.HTTPError(req.full_url, 410, "Gone", {}, io.BytesIO(body))
        with mock.patch.object(account.urllib.request, "urlopen", vzdy_410):
            data, err, _k = account._call("/gw/x", token="tok-a")
        self.assertIsNone(data)
        self.assertEqual(len(self.volano), 2)


if __name__ == "__main__":
    unittest.main()
