#!/usr/bin/env python3
"""Prostor v sandboxu vidí svůj vlastní strop paměti (a jen ten): podle něj hub uspává nečinné chaty.

    python3 tools/test_strop_v_sandboxu.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gateway import isolation  # noqa: E402


def _umi_scope():
    if not (shutil.which("bwrap") and shutil.which("systemd-run")):
        return False
    try:
        return subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=200M", "bwrap", "--ro-bind", "/", "/", "true"],
                              capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Strop(unittest.TestCase):
    def test_vaze_se_jen_vlastni_scope(self):
        argv = isolation.wrap("bwrap", ["true"], "/home/x", unit="claude-hub-a", limits={})
        cgroupy = [a for a in argv if a.startswith("/sys")]
        self.assertEqual(len(set(cgroupy)), 1)
        self.assertTrue(cgroupy[0].endswith("/claude-hub-a.scope"), cgroupy)
        self.assertEqual(argv[argv.index(cgroupy[0]) - 1], "--ro-bind-try")

    def test_bez_jmena_scope_nic_navic(self):
        self.assertFalse([a for a in isolation.wrap("bwrap", ["true"], "/home/x", limits={}) if a.startswith("/sys")])

    @unittest.skipUnless(_umi_scope(), "bez systemd --user nebo bwrap")
    def test_naostro(self):
        home = tempfile.mkdtemp(prefix="hub-strop-", dir=os.path.expanduser("~/.cache") if os.path.isdir(os.path.expanduser("~/.cache")) else None)
        self.addCleanup(shutil.rmtree, home, True)
        kod = ("import json,sys; sys.path.insert(0,%r)\n"
               "from hub import core, uspavani\n"
               "print(json.dumps({'pamet': core.pamet_prostoru(), 'anon': core.pamet_anon(), 'tlak': uspavani.tlak()}))" % ROOT)
        argv = isolation.wrap("bwrap", [sys.executable, "-c", kod], home, extra_ro=(ROOT,),
                              limits={"memory": "300M"}, unit=f"hub-test-strop-{os.getpid()}")
        r = subprocess.run(argv, capture_output=True, text=True, timeout=40)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(d["pamet"][1], 300 * 2**20)
        self.assertGreater(d["anon"], 0)
        self.assertTrue(0 < d["tlak"] < 1, d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
