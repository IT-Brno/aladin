#!/usr/bin/env python3
"""AT-SPI UI tools: pure picking/formatting logic, wiring into the PC op table
and the permission sets, plus a live check on gnome-calculator when available."""
import os
import shutil
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub import atspi, pocitac  # noqa: E402
from gateway import pocitac as gw  # noqa: E402

ROWS = [{"app": "calc", "role": "push button", "name": "7", "box": None},
        {"app": "calc", "role": "push button", "name": "mod", "box": (10, 20, 30, 40)},
        {"app": "files", "role": "link", "name": "Domů", "box": None},
        {"app": "files", "role": "push button", "name": "Domů", "box": None},
        {"app": "files", "role": "entry", "name": "Hledat", "box": None}]


class Pure(unittest.TestCase):
    def test_pick_exact_and_index(self):
        self.assertEqual(atspi.pick(ROWS, "7")["name"], "7")
        self.assertEqual(atspi.pick(ROWS, index=1)["name"], "mod")
        self.assertEqual(atspi.pick(ROWS, "hled")["role"], "entry")      # substring, case-insensitive

    def test_pick_ambiguous_and_missing(self):
        with self.assertRaises(atspi.UiError) as c:
            atspi.pick(ROWS, "Domů")
        self.assertIn("víc prvkům", str(c.exception))
        self.assertEqual(atspi.pick(ROWS, "Domů", role="link")["role"], "link")
        with self.assertRaises(atspi.UiError):
            atspi.pick(ROWS, "nic takového")
        with self.assertRaises(atspi.UiError):
            atspi.pick(ROWS, index=99)

    def test_format(self):
        txt = atspi.format_rows(ROWS, limit=2)
        self.assertIn("0. [calc] push button: 7", txt)
        self.assertIn("@10,20 30×40", txt)
        self.assertIn("a dalších 3", txt)

    def test_wiring_and_permissions(self):
        for op in ("ui_list", "ui_click", "ui_type"):
            self.assertIn(op, pocitac.OPS)
            self.assertIn(op, pocitac.ASK_OPS)                # never without consent
            self.assertNotIn(op, pocitac.ALLOWED["cteni"])    # read-only level can't touch the UI
            self.assertIn(op, gw.ASK_OPS)
            self.assertNotIn(op, gw.ACCESS["cteni"])
            self.assertIn(op, pocitac._OP_TEXT)
        self.assertIn("klik", gw.summary("ui_click", {"name": "7"}))
        self.assertIn("7", pocitac._preview("ui_click", {"name": "7", "app": "calc"}))

    def test_mcp_tools_registered(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import pocitac_mcp
        names = {t["name"] for t in pocitac_mcp.TOOLS}
        self.assertTrue({"ui_prvky", "ui_klik", "ui_psat"} <= names)


@unittest.skipUnless(shutil.which("gnome-calculator") and os.environ.get("DISPLAY"), "needs a desktop + gnome-calculator")
class Live(unittest.TestCase):
    def test_calculator(self):
        try:
            atspi._atspi()
        except atspi.UiError:
            self.skipTest("python3-gi missing")
        atspi.enable_accessibility()
        proc = subprocess.Popen(["gnome-calculator"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(30):
                time.sleep(0.5)
                try:
                    if pocitac.OPS["ui_list"]({"app": "calculator"})["count"] > 10:
                        break
                except pocitac.TaskError:
                    pass
            for key in ("7", "×", "8", "="):
                pocitac.OPS["ui_click"]({"app": "calculator", "name": key, "role": "push button"})
            time.sleep(1)
            rows, _ = atspi.collect("calculator")
            self.assertTrue(any(r["role"] == "label" and r["name"] == "56" for r in rows),
                            "7×8 should show 56 in the result label")
            with self.assertRaises(pocitac.TaskError):
                pocitac.OPS["ui_click"]({"app": "calculator", "name": "nonexistent-button"})
        finally:
            proc.terminate()


if __name__ == "__main__":
    unittest.main()
