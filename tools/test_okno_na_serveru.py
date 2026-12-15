"""
Hub na počítači nesmí skončit, když okno odešlo na server (wait_for_page).

Okno appky se často nedá hlídat přes proces (druhé spuštění ho předá běžící
appce a skončí, nebo hub pustila appka sama). Dřív hub 10 s po odchodu okna
na server skončil a návrat na počítač hlásil „Failed to fetch“ (Ema, 15. 12. 2026).
"""
import importlib.util
import os
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _nacti():
    spec = importlib.util.spec_from_file_location("claude_hub_main", os.path.join(ROOT, "claude-hub.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Proc:
    def __init__(self, code):
        self.code = code

    def poll(self):
        return self.code


class OknoNaServeru(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _nacti()

    def setUp(self):
        self.hub = self.m.server.HUB = type("H", (), {})()
        self.hub.clients = 0
        self.hub.last_empty_at = time.time() - 100
        self.hub.na_serveru = False
        self.config = dict(self.m.core.CONFIG)
        self.m.core.CONFIG.update(server_mode=False, na_pozadi=False, remote_enabled=False)
        self.sleep = self.m.time.sleep
        self.m.time.sleep = lambda s: None

    def tearDown(self):
        self.m.core.CONFIG.clear()
        self.m.core.CONFIG.update(self.config)
        self.m.time.sleep = self.sleep

    def skonci(self, proc):
        """True = wait_for_page skončila (hub by se ukončil)."""
        t = threading.Thread(target=self.m.wait_for_page, args=(proc,), daemon=True)
        t.start()
        t.join(0.3)
        return not t.is_alive()

    def test_zavrene_okno_na_pocitaci_konci(self):
        self.assertTrue(self.skonci(None))

    def test_okno_na_serveru_bez_procesu_zustava(self):
        self.hub.na_serveru = True
        self.assertFalse(self.skonci(None))

    def test_serverovy_rezim_okno_predane_appce_zustava(self):
        self.m.core.CONFIG["server_mode"] = True
        self.assertFalse(self.skonci(Proc(0)))

    def test_serverovy_rezim_okno_spadlo_konci(self):
        self.m.core.CONFIG["server_mode"] = True
        self.assertTrue(self.skonci(Proc(1)))


if __name__ == "__main__":
    unittest.main()
