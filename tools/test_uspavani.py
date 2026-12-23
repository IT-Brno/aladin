#!/usr/bin/env python3
"""Uspávání nečinných tabů (hub/uspavani.py): výchozí doby a procesy tabu
i bez /proc (Mac, Windows). Spuštění: python3 tools/test_uspavani.py"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ["HUB_TEST"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import uspavani as U  # noqa: E402


class Vychozi(unittest.TestCase):
    def test_pocitac_45_minut(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {}), \
                mock.patch.object(U.core, "on_gateway", return_value=False):
            self.assertEqual(U.limit(), 45 * 60)

    def test_server_5_minut(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {}), \
                mock.patch.object(U.core, "on_gateway", return_value=True):
            self.assertEqual(U.limit(), 5 * 60)

    def test_nastaveni_vypnuto(self):
        with mock.patch.dict(os.environ, {"HUB_USPAT_TABY_MIN": ""}), \
                mock.patch.object(U.core, "CONFIG", {"uspat_taby_min": 0}):
            self.assertEqual(U.limit(), 0)


class Procesy(unittest.TestCase):
    TABULKA = {
        100: (1, "bash.exe", 5000),
        101: (100, "claude.exe", 400000),
        102: (101, "node.exe", 110000),
        103: (102, "node.exe", 90000),
        200: (1, "explorer.exe", 80000),
    }

    def test_jmeno(self):
        self.assertEqual(U._jmeno("claude.exe"), "claude")
        self.assertEqual(U._jmeno("/Users/x/.local/bin/claude"), "claude")
        self.assertEqual(U._jmeno("CLAUDE.EXE"), "claude")

    def test_strom_bez_proc(self):
        with mock.patch.object(U, "_PROC", False), \
                mock.patch.object(U, "_tabulka", return_value=self.TABULKA):
            procesy = U._procesy_relace(100)
        self.assertEqual(sorted(p for p, _, _ in procesy), [100, 101, 102, 103])
        self.assertIn("claude", [c for _, c, _ in procesy])

    def test_tabulka_se_drzi(self):
        U._TABULKA.update(t=time.time(), data={1: (0, "x", 1)})
        self.assertEqual(U._tabulka(), {1: (0, "x", 1)})

    def test_zije_pywinpty(self):
        class Win:
            def isalive(self):
                return True
        self.assertTrue(U._zije(Win()))
        self.assertFalse(U._zije(None))


class Klid(unittest.TestCase):
    """Co se počítá jako „v chatu se něco děje“."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "aaaa.jsonl")
        self.zapis({"type": "user", "message": {"role": "user", "content": "ahoj"}},
                   {"type": "assistant", "message": {"role": "assistant", "stop_reason": "end_turn",
                                                     "content": [{"type": "text", "text": "hotovo"}]}})
        ted = time.time()
        self.s = mock.Mock(spec=["exited", "uspany", "kind", "agent", "ukol", "pty", "started", "posledni", "_clovek_at"],
                           exited=False, uspany=False, kind="project", agent="claude", ukol=None,
                           started=ted - 9000, posledni=ted - 5, _clovek_at=ted - 8000)

    def zapis(self, *radky, stari=7000):
        with open(self.path, "a", encoding="utf-8") as fh:
            for i, r in enumerate(radky):
                r["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 7200 + i))
                fh.write(json.dumps(r) + "\n")
        t = time.time() - stari
        os.utime(self.path, (t, t))

    def muze(self):
        with mock.patch.object(U, "bezi_claude", return_value=True), \
                mock.patch.object(U.core, "transcript_for", return_value=self.path), \
                mock.patch.object(U, "ma_konverzaci", return_value=True):
            return U.muze_spat(self.s, 45 * 60)[0]

    def test_prekresleni_obrazovky_nebrani(self):
        self.assertTrue(self.muze())            # obrazovka se hnula před 5 s

    def test_clovek_a_konverzace_brani(self):
        self.s._clovek_at = time.time() - 60
        self.assertFalse(self.muze())
        self.s._clovek_at = 0
        self.zapis(stari=60)
        self.assertFalse(self.muze())

    def test_opakovana_uloha_brani(self):
        self.zapis({"type": "assistant", "message": {"role": "assistant", "stop_reason": "end_turn", "content": [
            {"type": "tool_use", "id": "t1", "name": "CronCreate", "input": {"cron": "7 * * * *"}}]}},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}},
            {"type": "assistant", "message": {"role": "assistant", "stop_reason": "end_turn",
                                              "content": [{"type": "text", "text": "běží"}]}})
        self.assertFalse(self.muze())

    def test_odpoved_terminalu_neni_clovek(self):
        from hub.server import _ODPOVED_TERMINALU as O
        for d in (b"\x1b[I", b"\x1b[O", b"\x1b[12;40R", b"\x1b[?1;2c", b"\x1b[>0;276;0c", b"\x1b[?2026;2$y",
                  b"\x1b]11;rgb:1e1e/1e1e/1e1e\x1b\\", b"\x1bP>|xterm.js(5.5)\x1b\\", b"\x1b[I\x1b[?1;2c"):
            self.assertTrue(O.fullmatch(d), d)
        for d in (b"a", b"\r", b"\x1b", b"\x1b[A", b"\x1b[Iahoj", b"\x1b[200~text\x1b[201~", b"\x03", b"\x1b[Z"):
            self.assertFalse(O.fullmatch(d), d)


if __name__ == "__main__":
    unittest.main()
