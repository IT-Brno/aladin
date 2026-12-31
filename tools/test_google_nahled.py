#!/usr/bin/env python3
"""The spreadsheet preview is built from Google's own HTML export (hub/googlenahled.py)."""
import io
import os
import sys
import unittest
import unittest.mock
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import googlenahled as G  # noqa: E402


def export(*sheets):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("resources/sheet.css", ".ritz .waffle td{border:0}")
        for name, colour in sheets:
            z.writestr(name + ".html", '<link type="text/css" rel="stylesheet" href="resources/sheet.css" >'
                       f"<style>.ritz .waffle .s0{{background:{colour}}}</style><table class=waffle></table>")
    return out.getvalue()


class Sheets(unittest.TestCase):
    def test_every_sheet_keeps_its_own_colours(self):
        page = G._listy_z_exportu(export(("Cash", "#0f0"), ("A & B", "#f00")))
        self.assertIn("#p0 .ritz .waffle .s0{background:#0f0}", page)
        self.assertIn("#p1 .ritz .waffle .s0{background:#f00}", page)
        self.assertIn("A &amp; B</label>", page)
        self.assertNotIn("resources/sheet.css", page)
        self.assertNotIn("<script", page)
        self.assertLess(page.index("class=zalozky"), page.index("class=plochy"))   # tabs show while it loads

    def test_a_huge_sheet_is_left_out_and_said(self):
        with unittest.mock.patch.object(G, "MAX_STRANKA", 200):
            page = G._listy_z_exportu(export(("Malý", "#000"), ("Velký", "#" + "1" * 300)))
        self.assertIn("další listy (1) otevři v Google", page)
        self.assertNotIn("Velký</label>", page)


if __name__ == "__main__":
    unittest.main()
