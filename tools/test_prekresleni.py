"""A window attaching to a quiet tab asks Claude Code to redraw (hub/server.py
Session.attach -> prekresli): a short resize sends SIGWINCH, so the page gets
a fresh screen with the input prompt instead of the tail of an old answer.

    python3 tools/test_prekresleni.py
"""
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HUB_TEST", "1")

from hub import server  # noqa: E402

# Prints a line on every SIGWINCH — stands in for Claude Code redrawing.
# The tab's shell holds the pty as its controlling terminal; a bare child of
# Session does not, so it takes it itself (otherwise no SIGWINCH arrives).
PROG = ("import fcntl,signal,sys,termios,time\n"
        "fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n"
        "signal.signal(signal.SIGWINCH, lambda *a: (print('REDRAW', flush=True)))\n"
        "print('READY', flush=True)\n"
        "while True: time.sleep(0.05)\n")


class Okno:
    def __init__(self):
        self.closed, self.lost, self.msgs = False, False, []

    def send_json(self, m):
        self.msgs.append(m)

    def backlog(self):
        return 0


@unittest.skipIf(sys.platform.startswith("win"), "pty test")
class Prekresleni(unittest.TestCase):
    def setUp(self):
        self.s = server.Session("t1", "test", "shell", "/tmp", [sys.executable, "-c", PROG],
                                "/tmp", 80, 24)
        self.addCleanup(self.s.close if hasattr(self.s, "close") else self.s.pty.close)
        self._cekej(lambda: b"READY" in self.s.buffer)

    def _cekej(self, cond, sekund=5.0):
        konec = time.time() + sekund
        while time.time() < konec:
            if cond():
                return True
            time.sleep(0.05)
        return False

    def test_tichy_tab_se_po_pripojeni_prekresli(self):
        time.sleep(server.PREKRESLI_TICHO + 0.2)
        self.s.attach(Okno())
        self.assertTrue(self._cekej(lambda: b"REDRAW" in self.s.buffer), "no redraw after attach")
        self.assertEqual(self.s.size, (80, 24))            # the size is back where it was

    def test_bezici_tab_se_neprekresluje(self):
        self.s.attach(Okno())                              # output just now
        time.sleep(0.6)
        self.assertNotIn(b"REDRAW", self.s.buffer)


if __name__ == "__main__":
    unittest.main()
