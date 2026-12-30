#!/usr/bin/env python3
"""Hlídač baterie (hub/baterie.py), spánek ve Xfce (hub/pozadi.py) a jejich napojení
na frontu. Spuštění: python3 tools/test_baterie.py"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import baterie as B, fronta, pozadi, restart, uspavani  # noqa: E402


def sit(p, vybiji=True):
    return {"procent": p, "vybiji": vybiji}


class Hub:
    def __init__(self, *taby):
        self.sessions = {t.id: t for t in taby}
        self.zpravy = []

    def broadcast(self, m, skip=None):
        self.zpravy.append(m)


class Tab:
    kind, path, title, exited, uspany, resume, started = "project", "/tmp", "Práce", False, False, "", 0

    def __init__(self, i, chat, skonci=False):
        self.id, self.chat_id, self.skonci = i, chat, skonci
        self.psano, self.uspan = [], None
        self.pty = mock.Mock(write=self.psano.append)

    def uspi(self, chat):
        self.uspan, self.uspany = chat, True
        return True


class Cteni(unittest.TestCase):
    def _sys(self, **zarizeni):
        d = tempfile.mkdtemp()
        for jmeno, hodnoty in zarizeni.items():
            os.makedirs(os.path.join(d, jmeno))
            for k, v in hodnoty.items():
                with open(os.path.join(d, jmeno, k), "w") as fh:
                    fh.write(str(v) + "\n")
        return d

    def test_dve_baterie_dohromady(self):
        d = self._sys(BAT0=dict(type="Battery", status="Discharging", energy_now=5, energy_full=20, capacity=25),
                      BAT1=dict(type="Battery", status="Unknown", energy_now=55, energy_full=60, capacity=92),
                      AC=dict(type="Mains", online=0))
        self.assertEqual(B._linux(d), sit(75))

    def test_mys_neni_baterie_pocitace(self):
        d = self._sys(hidpp=dict(type="Battery", scope="Device", status="Discharging", capacity=5))
        self.assertIsNone(B._linux(d))
        self.assertIsNone(B._linux(d + "/neni"))

    def test_jen_procenta(self):
        d = self._sys(BAT0=dict(type="Battery", status="Charging", capacity=40))
        self.assertEqual(B._linux(d), sit(40, False))

    def test_windows_a_mac(self):
        self.assertEqual(B._z_windows(0, 0, 33), sit(33))
        self.assertEqual(B._z_windows(1, 8, 80), sit(80, False))
        self.assertIsNone(B._z_windows(1, 128, 255))
        self.assertEqual(B._z_pmset("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t41%; discharging;"),
                         sit(41))
        self.assertIsNone(B._z_pmset("Now drawing from 'AC Power'\n"))


class Rozhodovani(unittest.TestCase):
    def test_prubeh(self):
        faze, udalosti = "ok", []
        for st in (sit(80), sit(20), sit(19), sit(10), sit(9), sit(9, False), sit(9), sit(50, False)):
            faze, u = B.dalsi(faze, st, 20, 10)
            udalosti.append(u)
        self.assertEqual(udalosti, ["", "varovat", "", "zastavit", "", "nabiji", "zastavit", "nabiji"])

    def test_nabijecka_po_varovani_mlci(self):
        self.assertEqual(B.dalsi("nizko", sit(18, False), 20, 10), ("ok", ""))

    def test_neznamy_stav_nic_nemeni(self):
        self.assertEqual(B.dalsi("stop", None, 20, 10), ("stop", ""))

    def test_meze(self):
        with mock.patch.object(B.core, "CONFIG", {"baterie_varovat": 5, "baterie_zastavit": 15}):
            self.assertEqual(B.meze(), (16, 15))
        with mock.patch.object(B.core, "CONFIG", {"baterie_varovat": "x", "baterie_zastavit": True}):
            self.assertEqual(B.meze(), (20, 10))


class Zastaveni(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.poslano = []
        for p in (mock.patch.object(B, "SOUBOR", os.path.join(self.d, "b.json")),
                  mock.patch.object(B.core, "CONFIG", {}), mock.patch.object(B.core, "TEST_MODE", True),
                  mock.patch.object(pozadi, "sync"), mock.patch.object(restart, "snapshot"),
                  mock.patch.object(fronta, "pridej", lambda c, t, i, baterie=False: self.poslano.append((c, t, baterie)))):
            p.start()
            self.addCleanup(p.stop)
        B._stav.update(faze="stop", chaty=[], od=time.time())
        self.addCleanup(lambda: B._stav.update(faze="ok", chaty=[], od=0.0))

    def test_ulozi_pocka_a_uspi(self):
        a, b = Tab(1, "a" * 8), Tab(2, "b" * 8)
        konec = time.time() + 0.3                  # a doběhne samo, b se musí přerušit
        with mock.patch.object(uspavani, "pracuje",
                               lambda s: not s.uspany and (s is b or time.time() < konec)):
            hub = Hub(a, b, )
            B._zastav(hub, 9, cekat=0.6)
        self.assertEqual([c for c, _, bat in self.poslano if bat], ["a" * 8, "b" * 8])
        self.assertIn("9 %", self.poslano[0][1])
        self.assertEqual((a.psano, b.psano), ([], [b"\x1b"]))
        self.assertEqual((a.uspan, b.uspan), ("a" * 8, "b" * 8))
        self.assertTrue(pozadi.sync.called)
        self.assertEqual(hub.zpravy[0]["druh"], "stop")
        B._stav["chaty"] = []
        B._nacti()                                 # přežije vypnutí počítače
        self.assertEqual([c["chat"] for c in B._stav["chaty"]], ["a" * 8, "b" * 8])

    def test_nabijecka_behem_cekani_nic_neprerusi(self):
        a = Tab(1, "a" * 8)
        with mock.patch.object(uspavani, "pracuje", lambda s: True):
            B._stav["faze"] = "ok"
            B._zastav(Hub(a), 9, cekat=0.5)
        self.assertEqual((a.psano, a.uspan), ([], None))

    def test_pokracuj(self):
        B._stav["chaty"] = [{"chat": "a" * 8, "nazev": "x", "cesta": "/tmp"}]
        with mock.patch.object(fronta, "_session", lambda c: object()), \
                mock.patch("hub.account.zamceno", return_value=False):       # přihlášený k serveru
            self.assertEqual(B.pokracuj(Hub()), 1)
            self.assertEqual(B.pokracuj(Hub()), 0)
        self.assertEqual(len(self.poslano), 1)

    def test_fronta(self):
        ted = time.time() * 1000
        self.assertFalse(B.smi_dorucit({"ts": ted - 60000}))
        self.assertTrue(B.smi_dorucit({"ts": ted - 60000, "baterie": True}))
        self.assertTrue(B.smi_dorucit({"ts": ted + 1000}))
        B._stav["faze"] = "ok"
        self.assertTrue(B.smi_dorucit({"ts": 0}))

    def test_vypnuty_hlidac(self):
        B.core.CONFIG["baterie_hlidat"] = False
        self.assertEqual(B.krok(Hub(), sit(3)), "")
        self.assertFalse(B.stoji())


class ZaBehu(unittest.TestCase):
    """Zpráva do pracujícího chatu: Claude Code 2.1.357 překresluje jen změny."""
    SPINNER = "\x1b[27H\x1b[38;2;215;119;87m✢ \x1b[3G\x1b[38;2;218;124;92mTomfoolering…\x1b[19G3\x1b[m\x1b[30;3H"
    DIALOG = "\x1b[20HDo you want to proceed?\x1b[21H❯ 1. Yes\x1b[24HEsc to cancel"

    def lze(self, text, pred=0.1):
        s = mock.Mock(buffer=bytearray(text.encode()), _vystup_at=time.time() - pred)
        return fronta._lze_za_behu(s, "", "ahoj")

    def test_spinner(self):
        self.assertTrue(self.lze("esc to interrupt" + self.SPINNER * 200))      # nápověda už dávno odjela
        self.assertFalse(self.lze(self.SPINNER * 200, pred=3))                  # ticho = už nepracuje

    def test_dialog_ma_prednost(self):
        self.assertFalse(self.lze(self.SPINNER * 50 + self.DIALOG))
        self.assertTrue(self.lze(self.DIALOG + self.SPINNER * 5))
        posun = self.DIALOG.replace("you want", "you\x1b[9Gwant").replace("to cancel", "to\x1b[8Gcancel")
        self.assertFalse(self.lze(self.SPINNER * 50 + posun))


class Xfce(unittest.TestCase):
    def _zkus(self, verze, hodnoty, cfg):
        """Zapne nespaní a vrátí (hodnoty se zapnutým, funkce na vypnutí)."""
        def xf(j, v=None):
            if v is not None:
                hodnoty[j] = v
            return hodnoty[j]
        for p in (mock.patch.object(pozadi, "_xfce", xf), mock.patch.object(pozadi.shutil, "which", lambda _: "/x"),
                  mock.patch.object(pozadi, "IS_WINDOWS", False), mock.patch.object(pozadi, "IS_MAC", False),
                  mock.patch.object(pozadi.core, "TEST_MODE", False), mock.patch.object(pozadi.core, "CONFIG", cfg),
                  mock.patch.object(pozadi.core, "save_config", cfg.update),
                  mock.patch.object(pozadi.subprocess, "run", return_value=mock.Mock(stdout=f"Xfce Power Manager {verze}\n"))):
            p.start()
            self.addCleanup(p.stop)
        pozadi.xfce_napajeni(True)
        pozadi.xfce_napajeni(True)

    def test_prepne_a_vrati(self):
        hodnoty = {"lid-action-on-ac": 3, "lid-action-on-battery": 1, "inactivity-on-ac": 14, "inactivity-on-battery": 15}
        puvodni, cfg = dict(hodnoty), {}
        self._zkus("4.18.4", hodnoty, cfg)
        self.assertEqual(hodnoty, {**puvodni, "lid-action-on-battery": 3, "inactivity-on-battery": 14})
        hodnoty["inactivity-on-battery"] = 30      # mezitím změnil člověk — nechat
        pozadi.xfce_napajeni(False)
        self.assertEqual(hodnoty, {**puvodni, "inactivity-on-battery": 30})
        self.assertEqual(cfg["xfce_napajeni"], {})

    def test_od_420_je_nikdy_nula(self):
        # 14 je pozůstatek po starším Aladinovi, 20 skutečné nastavení člověka.
        hodnoty = {"lid-action-on-ac": 3, "lid-action-on-battery": 3, "inactivity-on-ac": 14, "inactivity-on-battery": 14}
        cfg = {"xfce_napajeni": {"inactivity-on-battery": 20}}
        self._zkus("4.20.0", hodnoty, cfg)
        self.assertEqual((hodnoty["inactivity-on-ac"], hodnoty["inactivity-on-battery"]), (0, 0))
        pozadi.xfce_napajeni(False)
        self.assertEqual(hodnoty["inactivity-on-battery"], 20)


if __name__ == "__main__":
    unittest.main()
