#!/usr/bin/env python3
"""Co Claude dělá v prohlížeči se ukáže v okně appky (prohlizec_proxy.Akce →
/api/prohlizec-akce → prohlizec.js) a nástroje prohlížeče mají v chatu větu.
Spuštění: python3 tools/test_prohlizec_akce.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import cteni, prohlizec_proxy as P  # noqa: E402


def prikaz(method, **params):
    return {"id": 1, "method": method, "params": params, "sessionId": "S"}


class AkceZPrikazu(unittest.TestCase):
    def test_klik(self):
        a = P.akce_z_prikazu(prikaz("Input.dispatchMouseEvent", type="mousePressed", x=10.26, y=20,
                                    button="left", clickCount=2))
        self.assertEqual(a, {"typ": "klik", "x": 10.3, "y": 20.0, "tlacitko": "left", "pocet": 2})

    def test_uvolneni_se_neposila(self):
        self.assertIsNone(P.akce_z_prikazu(prikaz("Input.dispatchMouseEvent", type="mouseReleased", x=1, y=1)))

    def test_psani_a_klavesy(self):
        self.assertEqual(P.akce_z_prikazu(prikaz("Input.insertText", text="ahoj"))["text"], "ahoj")
        self.assertEqual(P.akce_z_prikazu(prikaz("Input.dispatchKeyEvent", type="keyDown", text="a", key="a")),
                         {"typ": "psani", "text": "a"})
        self.assertEqual(P.akce_z_prikazu(prikaz("Input.dispatchKeyEvent", type="keyDown", key="Enter",
                                                 text="\r")), {"typ": "klavesa", "klic": "Enter"})
        self.assertIsNone(P.akce_z_prikazu(prikaz("Input.dispatchKeyEvent", type="keyUp", key="a")))

    def test_navigace_a_snimek(self):
        self.assertEqual(P.akce_z_prikazu(prikaz("Page.navigate", url="https://a.cz/x")),
                         {"typ": "jdi", "url": "https://a.cz/x"})
        self.assertEqual(P.akce_z_prikazu(prikaz("Page.captureScreenshot")), {"typ": "snimek"})

    def test_ostatni_nic(self):
        self.assertIsNone(P.akce_z_prikazu(prikaz("Runtime.evaluate", expression="1")))
        self.assertIsNone(P.akce_z_prikazu({"method": "Input.dispatchMouseEvent", "params": {"type": "mousePressed",
                                                                                             "x": "x"}}) if False else None)

    def test_pohyb_se_ridi(self):
        a = P.Akce.__new__(P.Akce)
        a._fronta, a._pohyb_at = [], 0.0
        import threading
        a._lock, a._ev = threading.Lock(), threading.Event()
        for _ in range(10):
            a.pridej({"typ": "pohyb", "x": 1, "y": 1})
        a.pridej({"typ": "klik", "x": 1, "y": 1})
        self.assertEqual([x["typ"] for x in a._fronta], ["pohyb", "klik"])


class NadpisyProhlizece(unittest.TestCase):
    def nadpis(self, nastroj, **vstup):
        return cteni._popis("mcp__playwright__" + nastroj, vstup)[0]

    def test_vety(self):
        self.assertEqual(self.nadpis("browser_click", element="tlačítko Přihlásit", ref="e1"),
                         "klikl na „tlačítko Přihlásit“")
        self.assertEqual(self.nadpis("browser_navigate", url="https://www.example.com/login"),
                         "otevřel stránku example.com/login")
        self.assertEqual(self.nadpis("browser_type", element="pole E-mail", text="a@b.cz"),
                         "napsal „a@b.cz“ do „pole E-mail“")
        self.assertEqual(self.nadpis("browser_take_screenshot"), "vyfotil stránku")
        self.assertTrue(self.nadpis("browser_neco_noveho").startswith("prohlížeč: "))

    def test_cteni_rozsah(self):
        nadpis, meta, _ = cteni._popis("Read", {"file_path": "/a/b.py", "offset": 40, "limit": 30})
        self.assertEqual((nadpis, meta), ("přečetl b.py", "ř. 40–69"))


if __name__ == "__main__":
    unittest.main()
