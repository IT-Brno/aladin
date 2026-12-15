"""Zapomenuté heslo e-mailem (gateway/obnova.py) a přihlášení přes Google (gateway/google_login.py)."""
import base64
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gateway import google_login, obnova  # noqa: E402


class Ucty:
    def __init__(self):
        self.ttl = None

    def get(self, email):
        return {"id": 5, "email": email, "disabled": 0} if email == "a@x.cz" else None

    def invite_new(self, uid, by, ttl):
        self.ttl = ttl
        return "TOK"


class Obnova(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self._n, self._p = obnova.posta.nastaveni, obnova.posta.poslat
        obnova.posta.nastaveni = lambda: {"host": "x"}
        obnova.posta.poslat = lambda *a: self.sent.append(a)
        obnova._pokusy.clear()

    def tearDown(self):
        obnova.posta.nastaveni, obnova.posta.poslat = self._n, self._p

    def test_odkaz_plati_hodinu_a_vede_na_pozvanku(self):
        u = Ucty()
        self.assertTrue(obnova.poslat(u, "A@x.cz", "https://h.cz", "1.1.1.1"))
        self.assertEqual(u.ttl, 3600)
        self.assertIn("https://h.cz/pozvanka?t=TOK", self.sent[0][2])

    def test_neznamy_email_nic_neposle_a_nic_neprozradi(self):
        self.assertFalse(obnova.poslat(Ucty(), "b@x.cz", "https://h.cz", "1.1.1.1"))
        self.assertEqual(self.sent, [])

    def test_brzda_na_email(self):
        for _ in range(3):
            obnova.poslat(Ucty(), "a@x.cz", "https://h.cz", "1.1.1.1")
        with self.assertRaises(ValueError):
            obnova.poslat(Ucty(), "a@x.cz", "https://h.cz", "9.9.9.9")

    def test_bez_posty_srozumitelna_hlaska(self):
        obnova.posta.nastaveni = lambda: None
        with self.assertRaises(ValueError):
            obnova.poslat(Ucty(), "a@x.cz", "https://h.cz", "1.1.1.1")


class Google(unittest.TestCase):
    def setUp(self):
        self._k = google_login.klient

    def tearDown(self):
        google_login.klient = self._k

    def test_state_je_jednorazovy_a_musi_sedet_s_cookie(self):
        google_login.klient = lambda: {"client_id": "cid", "client_secret": "s"}
        url, state = google_login.start("https://h.cz/login/google/callback")
        self.assertIn("code_challenge_method=S256", url)
        with self.assertRaises(ValueError):
            google_login.dokoncit("c", state, "jiny", "https://h.cz/login/google/callback")
        with self.assertRaises(ValueError):           # už spotřebovaný
            google_login.dokoncit("c", state, state, "https://h.cz/login/google/callback")

    def test_claims(self):
        pl = base64.urlsafe_b64encode(json.dumps({"email": "a@x.cz", "exp": time.time() + 9}).encode()).decode().rstrip("=")
        self.assertEqual(google_login._claims("h." + pl + ".s")["email"], "a@x.cz")
        self.assertEqual(google_login._claims("nesmysl"), {})


if __name__ == "__main__":
    unittest.main()


class Dvojity(unittest.TestCase):
    def test_stejny_clovek_jinym_zapisem_uz_ucet_ma(self):
        from gateway.accounts import Accounts, kanon
        import tempfile, os
        d = tempfile.mkdtemp()
        a = Accounts(os.path.join(d, "a.db"))
        a.add("jan.novak@gmail.com", "heslo-heslo-1")
        self.assertEqual(kanon("Jan.Novak+test@googlemail.com"), kanon("jannovak@gmail.com"))
        self.assertTrue(a.get("jannovak+x@gmail.com"))
        with self.assertRaises(ValueError):
            a.add("j.a.n.novak+2@gmail.com", "heslo-heslo-1")
        a.add("jiny@gmail.com", "heslo-heslo-1")
