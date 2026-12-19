"""Veřejná registrace (gateway/registrace.py): účet vznikne jen se zapnutou
registrací, dostane limit se stopkou, e-mail s odkazem, a žije oddělený od
týmu — firemní Obsidian nikdy, nikoho nevidí a tým nevidí jeho, „všichni na
serveru“ na něj neplatí. Nepotvrzené účty se po čase smažou.

    python3 tools/test_registrace.py
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-registrace-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.makedirs(os.environ["HUB_GW_DIR"], exist_ok=True)

from gateway import pristup, registrace, shared, spotreba  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402

BASE = "https://aladin.example.cz"


class Registrace(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(TMP, f"acc-{self.id().rsplit('.', 1)[-1]}.db")
        self.a = Accounts(self.db)
        shared.ACCOUNTS = self.a
        self.a.add("sef@firma.cz", "heslo-heslo-1", name="Šéf", role="admin")
        self.a.add("clen@firma.cz", "heslo-heslo-2", name="Člen")
        registrace._pokusy.clear()
        registrace.uloz(zapnuto=True, usd=5, tokeny=300000, max=50)
        self.posta = mock.patch.object(registrace.posta, "poslat").start()
        self.addCleanup(mock.patch.stopall)

    def reg(self, email="novy@seznam.cz", jmeno="Nový Člověk", ip="1.2.3.4", **extra):
        form = {"jmeno": jmeno, "email": email, "souhlas": "1", **extra}
        return registrace.registrovat(self.a, form, BASE, ip)

    def test_vypnuta_registrace_nic_nezalozi(self):
        registrace.uloz(zapnuto=False)
        with self.assertRaises(ValueError):
            self.reg()
        self.assertIsNone(self.a.get("novy@seznam.cz"))

    def test_registrace_pres_google_zalozi_ucet_bez_emailu(self):
        u = registrace.z_googlu(self.a, "google@seznam.cz", "Gita Google", "1.2.3.4")
        self.assertTrue(u["verejny"])
        self.assertEqual(u["name"], "Gita Google")
        self.assertEqual(spotreba.limity()["google@seznam.cz"]["stopka"], True)
        self.posta.assert_not_called()
        registrace.uloz(zapnuto=False)
        with self.assertRaises(ValueError):
            registrace.z_googlu(self.a, "jiny@seznam.cz", "Jiný", "1.2.3.5")
        self.assertIsNone(self.a.get("jiny@seznam.cz"))

    def test_novy_ucet_limit_a_email(self):
        self.reg()
        u = self.a.get("novy@seznam.cz")
        self.assertTrue(u["verejny"])
        self.assertEqual(u["claude_auth"], "central")
        self.assertEqual(u["role"], "user")
        lim = spotreba.limity()["novy@seznam.cz"]
        self.assertEqual((lim["usd"], lim["tokeny"], lim["stopka"]), (5.0, 300000, True))
        komu, predmet, text = self.posta.call_args[0][:3]
        self.assertEqual(komu, "novy@seznam.cz")
        self.assertIn(BASE + "/pozvanka?t=", text)
        self.assertIn(u["id"], self.a.invites_pending())
        # heslo z registrace nikdo nezná — přihlásit jde až po odkazu
        self.assertIsNone(self.a.verify("novy@seznam.cz", ""))

    def test_oddeleni_od_tymu(self):
        self.reg()
        u = self.a.get("novy@seznam.cz")
        clen = self.a.get("clen@firma.cz")
        self.assertEqual(self.a.company_level(u), "none")
        # i se slovníkem bez sloupce verejny (jen id) rozhodne databáze
        self.assertEqual(self.a.company_level({"id": u["id"], "role": "user"}), "none")
        self.assertEqual(self.a.company_level(clen), "write")
        with self.assertRaises(ValueError):
            self.a.set_company_level({"role": "admin", "email": "x"}, u["id"], "read")
        self.assertEqual(shared.people(u), [])
        self.assertNotIn("novy@seznam.cz", [p["email"] for p in shared.people(clen)])
        self.assertNotIn("novy@seznam.cz", [p["email"] for p in shared.people()])
        self.assertNotIn("novy@seznam.cz", [r["email"] for r in self.a.company_list()])
        # Všichni na serveru: člen ano, veřejný ne
        sef = self.a.get("sef@firma.cz")
        self.a.db.execute("INSERT INTO space_access_all (owner_id, role, created, created_by)"
                          " VALUES (?, ?, ?, ?)", (sef["id"], pristup.ROLES[0], time.time(), sef["id"]))
        self.a.db.commit()
        self.assertEqual(self.a.access_detail(sef["id"], clen["id"])[1], "vsem")
        self.assertEqual(self.a.access_detail(sef["id"], u["id"]), (None, None))

    def test_existujici_email_neprozradi_ucet(self):
        self.assertEqual(self.reg(email="clen@firma.cz"), {"ok": True})
        predmet = self.posta.call_args[0][1]
        self.assertIn("už máš", predmet)
        self.assertFalse(self.a.get("clen@firma.cz")["verejny"])

    def test_znovu_registrace_posle_novy_odkaz(self):
        self.reg()
        self.reg(ip="5.6.7.8")
        self.assertIn("/pozvanka?t=", self.posta.call_args[0][2])
        self.assertEqual(len(registrace.verejni(self.a)), 1)

    def test_robot_a_brzda(self):
        self.reg(email="bot@x.cz", web="http://spam")
        self.assertIsNone(self.a.get("bot@x.cz"))
        for i in range(3):
            self.reg(email=f"a{i}@seznam.cz", ip="9.9.9.9")
        with self.assertRaises(ValueError):
            self.reg(email="a9@seznam.cz", ip="9.9.9.9")

    def test_strop_poctu(self):
        registrace.uloz(max=1)
        self.reg()
        with self.assertRaises(ValueError):
            self.reg(email="druhy@seznam.cz", ip="2.2.2.2")

    def test_spatny_formular(self):
        for form in ({"jmeno": "", "email": "a@b.cz"}, {"jmeno": "Ok Jo", "email": "neni-email"},
                     {"jmeno": "Ok Jo", "email": "a@b.cz", "souhlas": ""}):
            with self.assertRaises(ValueError):
                registrace.registrovat(self.a, {"souhlas": "1", **form}, BASE, "3.3.3.3")

    def test_email_neodesel_ucet_nezustane(self):
        self.posta.side_effect = RuntimeError("smtp nejede")
        with self.assertRaises(ValueError):
            self.reg()
        self.assertIsNone(self.a.get("novy@seznam.cz"))

    def test_uklid_nepotvrzenych(self):
        self.reg()
        u = self.a.get("novy@seznam.cz")
        self.assertEqual(registrace.uklid(self.a, now=time.time() + 3600), [])
        self.assertEqual(registrace.uklid(self.a, now=time.time() + 9 * 86400), ["novy@seznam.cz"])
        self.assertIsNone(self.a.get("novy@seznam.cz"))
        self.assertNotIn(u["id"], self.a.invites_pending())

    def test_potvrzeny_se_neuklidi(self):
        self.reg()
        token = self.a.invite_new(self.a.get("novy@seznam.cz")["id"], "x")
        self.a.invite_take(token, "nove-heslo-12345")
        self.assertEqual(registrace.uklid(self.a, now=time.time() + 30 * 86400), [])
        self.assertTrue(self.a.verify("novy@seznam.cz", "nove-heslo-12345"))

    def test_stopka_zkusebni_limit_a_vlastni_predplatne(self):
        from gateway import workspace
        self.reg()
        u = self.a.get("novy@seznam.cz")
        clen = self.a.get("clen@firma.cz")
        out = {"radek": {"x": 1}, "stopka": {"do": 1, "kdy": "v pondělí", "text": "Správce ti nastavil…"}}
        with mock.patch.object(workspace, "claude_state", return_value={"mode": "api"}):
            st = registrace.stopka(out, u)["stopka"]
            self.assertTrue(st["pripojit"])
            self.assertIn("předplatné Claude", st["text"])
            self.assertIn("v pondělí", st["text"])
            self.assertEqual(registrace.stopka(out, clen), out)        # tým beze změny
            self.assertEqual(registrace.stopka({"stopka": None}, u), {"stopka": None})
        with mock.patch.object(workspace, "claude_state", return_value={"mode": "predplatne"}):
            vlastni = registrace.stopka(out, u)
            self.assertIsNone(vlastni["stopka"])
            self.assertTrue(vlastni["vlastni_predplatne"])
            self.assertEqual(registrace.stopka(out, clen)["stopka"], out["stopka"])
        # Kontakt na technika: přidá se do hlášky všem (registrace i tým), jen jednou.
        registrace.uloz(technik="Jan Technik · jan@example.cz · +420 600 000 000")
        with mock.patch.object(workspace, "claude_state", return_value={"mode": "api"}):
            for kdo in (u, clen):
                st = registrace.stopka(out, kdo)["stopka"]
                self.assertIn("technikovi Aladina: Jan Technik · jan@example.cz", st["text"])
                self.assertEqual(st["technik"], "Jan Technik · jan@example.cz · +420 600 000 000")
                self.assertEqual(registrace.stopka({"stopka": st}, kdo)["stopka"]["text"].count("Jan Technik"), 1)
            self.assertEqual(registrace.stopka({"stopka": None}, clen), {"stopka": None})
        registrace.uloz(technik="")
        with mock.patch.object(workspace, "claude_state", return_value={"mode": "api"}):
            self.assertEqual(registrace.stopka(out, clen), out)

    def test_klic_jen_pro_registraci(self):
        from gateway import config, workspace
        self.reg()
        for path, key in ((config.API_KEY_FILE, "spolecny"), (config.REG_API_KEY_FILE, "registracni")):
            with open(path, "w") as fh:
                fh.write(key)
        self.assertEqual(workspace.api_key(self.a.get("novy@seznam.cz")), "registracni")
        self.assertEqual(workspace.api_key(self.a.get("clen@firma.cz")), "spolecny")

    def test_stranka(self):
        self.assertIn('action="/registrace"', registrace.page())
        registrace.uloz(zapnuto=False)
        self.assertIn("vypnutá", registrace.page())


if __name__ == "__main__":
    unittest.main()
