"""Testy hub/rozsireni.py — nabídka „Možnosti“ v panelu rozšíření: volby, režim
podle obrazovky, potvrzení bypassu a otevřený dialog. Claude Code hraje atrapa
terminálu, nic se nespouští.

    python3 tools/test_rozsireni.py
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["HOME"] = tempfile.mkdtemp(prefix="hub-rozsireni-test-")

from hub import core, rozsireni as R  # noqa: E402

# Spodní řádek, jak ho Claude Code píše v jednotlivých režimech.
PATICKY = {"normal": "⏸ manual mode on · ? for shortcuts", "accept": "⏵⏵ accept edits on (shift+tab to cycle)",
           "plan": "⏸ plan mode on (shift+tab to cycle)", "bypass": "⏵⏵ bypass permissions on (shift+tab to cycle)",
           "auto": "⏵⏵ auto mode on (shift+tab to cycle)"}
CHAT = "11111111-1111-1111-1111-111111111111"


class Tab:
    """Terminál, který na Shift+Tab přejde na další režim."""

    def __init__(self, rezimy=("normal", "accept", "plan", "bypass", "auto")):
        self.rezimy, self.i, self.psano = list(rezimy), 0, []
        self.buffer = bytearray()
        self.pty = self
        self.kresli()

    def kresli(self):
        self.buffer += ("\x1b[2K\r❯ \r\n  " + PATICKY[self.rezimy[self.i]] + "\r\n").encode()

    def write(self, data):
        self.psano.append(data)
        if data == b"\x1b[Z":
            self.i = (self.i + 1) % len(self.rezimy)
            self.kresli()


@mock.patch("time.sleep", lambda s: None)
class Nastaveni(unittest.TestCase):
    def test_precte_a_prepne_kazdy_rezim(self):
        tab = Tab()
        for cil in ("plan", "bypass", "normal", "auto", "accept"):
            R._prepni_rezim(tab, cil)
            self.assertEqual(R.rezim_tabu(tab), cil)

    def test_neznamy_rezim_neni_ptani(self):
        tab = Tab()
        tab.buffer = bytearray(b"dlouhy vypis bez paticky\r\n" * 200)
        self.assertEqual(R.rezim_tabu(tab), "")
        R._prepni_rezim(tab, "normal")          # must really switch, not just report success
        self.assertTrue(tab.psano)
        self.assertEqual(R.rezim_tabu(tab), "normal")

    def test_uspany_tab_se_nejdriv_probudi(self):
        tab = Tab()
        tab.uspany, tab.probud = True, mock.Mock(side_effect=lambda: setattr(tab, "uspany", False))
        with mock.patch.object(R, "_tab", return_value=tab), mock.patch("hub.fronta._rozjeto", return_value=True), \
                mock.patch.object(core, "tab_model", return_value={}):
            R.nastaveni({"chat": CHAT, "rezim": "plan"})
        tab.probud.assert_called_once()
        self.assertEqual(R.rezim_tabu(tab), "plan")

    def test_rezim_ktery_chat_nema(self):
        tab = Tab(("normal", "accept", "plan"))
        with self.assertRaisesRegex(R.ChybaRozsireni, "Založ nový chat"):
            R._prepni_rezim(tab, "bypass")

    def test_dialog_nedostane_klavesy(self):
        tab = Tab()
        tab.buffer += "Do you want to proceed?\r\n❯ 1. Yes\r\n  Esc to cancel\r\n".encode()
        with self.assertRaisesRegex(R.ChybaRozsireni, "na něco ptá"):
            R._prepni_rezim(tab, "plan")
        self.assertEqual(tab.psano, [])

    def test_bypass_nejdriv_potvrdit(self):
        self.assertFalse(core.bypass_accepted())
        self.assertEqual(R.nastaveni({"rezim": "bypass"}), {"potvrdit": True})
        self.assertFalse(core.bypass_accepted())
        with self.assertRaisesRegex(R.ChybaRozsireni, "potvrď"):
            R.poslat({"text": "ahoj", "rezim": "bypass"})
        self.assertTrue(R.nastaveni({"rezim": "bypass", "potvrzeno": True})["bypass"])
        self.assertTrue(core.bypass_accepted())

    def test_neznama_volba(self):
        for spatne in ({"model": "gpt"}, {"effort": "x; rm"}, {"rezim": "root"}):
            with self.assertRaises(R.ChybaRozsireni):
                R.nastaveni(spatne)

    def test_model_se_napise_do_chatu_a_stop_posle_esc(self):
        tab = Tab()
        with mock.patch.object(R, "_tab", return_value=tab), \
                mock.patch("hub.automodel.keep_default"), mock.patch.object(core, "tab_model", return_value={}):
            out = R.nastaveni({"chat": CHAT, "model": "sonnet", "stop": True})
        self.assertEqual(tab.psano, [b"\x1b", b"/model sonnet", b"\r"])
        self.assertEqual((out["bezi"], out["rezim"]), (True, "normal"))


if __name__ == "__main__":
    unittest.main()
