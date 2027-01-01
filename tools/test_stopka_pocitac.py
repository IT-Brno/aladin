"""A weekly limit from the server must not stop a computer that runs on
something else: gateway/server.py `_spotreba_pocitac`, gateway/spotreba.py
`pocitac_stejny`, hub/spotreba_pc.py `_ucet`.

    python3 tools/test_stopka_pocitac.py
"""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-stopka-pc-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import registrace, server, shared, spotreba, workspace  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402
from hub import core, predplatne, spotreba_pc  # noqa: E402

PID = "ab" * 8
UUID = "11111111-2222-3333-4444-555555555555"
TOKEN = "sk-ant-oat01-" + "a" * 60
JINY = "sk-ant-oat01-" + "b" * 60
STOP = {"radek": {"tyden": 22}, "stopka": {"do": 1, "kdy": "v pátek", "text": "Administrátor ti nastavil limit."}}


class StopkaNaPocitaci(unittest.TestCase):
    def setUp(self):
        self.a = Accounts(os.path.join(TMP, f"acc-{self.id().rsplit('.', 1)[-1]}.db"))
        shared.ACCOUNTS = self.a
        self.a.add("clen@firma.cz", "heslo-heslo-2", name="Člen")
        registrace.uloz(zapnuto=True, usd=3, tokeny=200000, max=50)
        mock.patch.object(registrace.posta, "poslat").start()
        mock.patch.object(spotreba, "stopka_pro", side_effect=lambda *_: dict(STOP)).start()
        self.addCleanup(mock.patch.stopall)

    def posli(self, user, mode, zdroj, ucet, token=TOKEN):
        """What the gateway answers to the computer."""
        form = {"pocitac": {"id": PID, "nazev": "doma"}, "ucet": ucet, "relace": {}}
        odpoved = {}
        h = types.SimpleNamespace(
            headers={"Content-Length": "10"}, _read_form=lambda: form, _bearer=lambda: user,
            accounts=self.a, _kredit_pro=lambda _u: {},
            _json=lambda data, code=200: odpoved.update(data, code=code))
        with mock.patch.object(workspace, "claude_state", return_value={"mode": mode, "zdroj": zdroj}), \
                mock.patch.object(workspace, "zdroj_predplatneho", return_value=zdroj), \
                mock.patch.object(workspace, "predplatne", return_value={"id": "x", "token": token}):
            server.Handler._spotreba_pocitac(h, "POST")
        self.assertEqual(odpoved["code"], 200)
        return odpoved

    def test_registrace_s_vlastnim_predplatnym_pise_dal(self):
        u = registrace.z_googlu(self.a, "novy@seznam.cz", "Nový", "1.2.3.4")
        out = self.posli(u, "predplatne", "vlastni", {"uuid": UUID})
        self.assertFalse(out["plati_zde"])
        self.assertIsNone(out["stopka"])

    def test_clen_s_limitem_na_svem_predplatnem_stoji(self):
        u = self.a.get("clen@firma.cz")
        self.assertTrue(self.posli(u, "predplatne", "vlastni", {"uuid": UUID})["plati_zde"])
        otisk = spotreba.otisk_tokenu(TOKEN)
        self.assertTrue(self.posli(u, "predplatne", "vlastni", {"otisk": otisk})["plati_zde"])

    def test_pocitac_na_jinem_predplatnem_nestoji(self):
        u = self.a.get("clen@firma.cz")
        otisk = spotreba.otisk_tokenu(JINY)
        self.assertFalse(self.posli(u, "predplatne", "vlastni", {"otisk": otisk})["plati_zde"])
        self.assertFalse(self.posli(u, "api", "vlastni", {"uuid": UUID})["plati_zde"])

    def test_prostor_na_predplatnem_serveru_pocitac_na_svem(self):
        u = self.a.get("clen@firma.cz")
        self.assertFalse(self.posli(u, "predplatne", "server", {"uuid": UUID})["plati_zde"])
        # The very same token on both sides is the same subscription.
        otisk = spotreba.otisk_tokenu(TOKEN)
        self.assertTrue(self.posli(u, "predplatne", "server", {"otisk": otisk})["plati_zde"])

    def test_pocitac_posila_otisk_ne_token(self):
        with mock.patch.object(predplatne, "lokal_token", return_value=TOKEN):
            ucet = spotreba_pc._ucet()
        self.assertEqual(ucet, {"otisk": spotreba.otisk_tokenu(TOKEN)})
        self.assertNotIn(TOKEN, str(ucet))
        with mock.patch.object(predplatne, "lokal_token", return_value=""), \
                mock.patch.object(core, "_claude_json", return_value={"oauthAccount": {"accountUuid": UUID}}):
            self.assertEqual(spotreba_pc._ucet(), {"uuid": UUID})


if __name__ == "__main__":
    unittest.main()
