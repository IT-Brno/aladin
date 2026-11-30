#!/usr/bin/env python3
"""Vypršelé přihlášení Claude: paměť se po prvním selhání pár hodin nezkouší
(dřív `claude -p` pokaždé znovu). Spuštění: python3 tools/test_autosave_login.py"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def nacti():
    tmp = tempfile.mkdtemp()
    os.environ["CLAUDE_CONFIG_DIR"] = tmp
    spec = importlib.util.spec_from_file_location("autosave", os.path.join(ROOT, "hooks", "memory-autosave.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    os.makedirs(m.STATE_DIR, exist_ok=True)
    return m


class Login(unittest.TestCase):
    def setUp(self):
        self.m = nacti()

    def behy(self, stdout):
        proc = subprocess.CompletedProcess([], 1, stdout=stdout, stderr="")
        with mock.patch.object(self.m, "find_claude", return_value="/bin/claude"), \
                mock.patch.object(self.m.subprocess, "run", return_value=proc):
            return self.m.ask_claude("x", tempfile.mkdtemp(), {})

    def test_vyprsele_prihlaseni_zapne_pauzu(self):
        self.assertFalse(self.m.login_pauza())
        ok, detail, _, _ = self.behy('{"is_error": true, "result": "Failed to authenticate: this login reached its time limit"}')
        self.assertFalse(ok)
        self.assertTrue(detail.startswith("login: "))
        self.assertTrue(self.m.login_pauza())

    def test_jina_chyba_pauzu_nezapne(self):
        self.behy('{"is_error": true, "result": "něco jiného"}')
        self.assertFalse(self.m.login_pauza())

    def test_pauza_po_case_konci_a_uspech_ji_zrusi(self):
        self.behy('{"is_error": true, "result": "Failed to authenticate"}')
        f = os.path.join(self.m.STATE_DIR, "login-chyba")
        os.utime(f, (time.time() - 4 * 3600,) * 2)
        self.assertFalse(self.m.login_pauza())
        self.behy('{"is_error": true, "result": "Failed to authenticate"}')
        ok, *_ = self.behy('{"is_error": false, "result": "HUB-AUTOSAVE: nic", "total_cost_usd": 0.01}')
        self.assertTrue(ok)
        self.assertFalse(os.path.exists(f))


if __name__ == "__main__":
    unittest.main()
