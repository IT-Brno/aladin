"""Stav počítače ke každé zprávě (tools/stav_hook.py).

    python3 tools/test_stav_hook.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import stav_hook  # noqa: E402
from hub import core, kontext_soubory  # noqa: E402


class Stav(unittest.TestCase):
    def test_baterie_a_nabijecka(self):
        with tempfile.TemporaryDirectory() as k:
            for jmeno, soubory in {"AC": {"type": "Mains", "online": "0"},
                                   "BAT0": {"type": "Battery", "capacity": "80", "status": "Discharging"},
                                   "mys": {"type": "Battery", "scope": "Device", "capacity": "5"}}.items():
                os.mkdir(os.path.join(k, jmeno))
                for n, v in soubory.items():
                    with open(os.path.join(k, jmeno, n), "w") as fh:
                        fh.write(v + "\n")
            self.assertEqual(stav_hook.napajeni_linux(k), (["80 % (vybíjí se)"], False))

    def test_vystup_hooku(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "stav_hook.py")], input="{}",
                           capture_output=True, text=True, timeout=10, encoding="utf-8",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        self.assertIn("Čas: ", out["additionalContext"])

    def test_zapojeni_jen_na_pocitaci(self):
        puvodni = core.on_gateway
        try:
            for server, ceka in ((False, True), (True, False)):
                core.on_gateway = lambda: server
                self.assertEqual("stav_hook.py" in json.dumps(kontext_soubory._hook("")), ceka)
        finally:
            core.on_gateway = puvodni


if __name__ == "__main__":
    unittest.main()
