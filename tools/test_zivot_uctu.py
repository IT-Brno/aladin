#!/usr/bin/env python3
"""Account lifecycle in Settings → Členové: deactivate, archive (+ restore), cancel."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp()
os.environ["HUB_GW_DIR"] = TMP

from gateway import archiv, config, tym  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402


class Zivot(unittest.TestCase):
    def setUp(self):
        self.a = Accounts(os.path.join(TMP, "u-%s.db" % self.id().split(".")[-1]))
        self.a.add("admin@x.cz", "heslo-heslo-1", "Admin", "admin")
        archiv.SOUBOR = os.path.join(TMP, "archiv-%s.json" % self.id().split(".")[-1])

    def _lide(self):
        return {r["email"]: r for r in self.a.list()}

    def test_archiv_a_navrat(self):
        self.a.add("tom@x.cz", "heslo-heslo-2", "Tom", "user")
        admin = self._lide()["admin@x.cz"]
        tom = self._lide()["tom@x.cz"]
        tym.act(self.a, admin, {"akce": "archivovat", "id": tom["id"], "zapnout": True})
        self.assertTrue(archiv.je("tom@x.cz"))
        self.assertTrue(self._lide()["tom@x.cz"]["disabled"])
        self.assertEqual([r["email"] for r in archiv.bez_archivu(self.a.list())], ["admin@x.cz"])
        lide = {p["email"]: p for p in tym.people(self.a)}
        self.assertTrue(lide["tom@x.cz"]["archivovany"])
        tym.act(self.a, admin, {"akce": "archivovat", "id": tom["id"], "zapnout": False})
        self.assertFalse(archiv.je("tom@x.cz"))
        self.assertFalse(self._lide()["tom@x.cz"]["disabled"])

    def test_sam_sebe_ne(self):
        admin = self._lide()["admin@x.cz"]
        for akce in ("archivovat", "zrusit"):
            with self.assertRaises(ValueError):
                tym.act(self.a, admin, {"akce": akce, "id": admin["id"], "zapnout": True,
                                        "potvrzeni": "admin@x.cz"})

    def test_zruseni_chce_email(self):
        self.a.add("tom@x.cz", "heslo-heslo-2", "Tom", "user")
        admin = self._lide()["admin@x.cz"]
        tom = self._lide()["tom@x.cz"]
        with self.assertRaises(ValueError):
            tym.act(self.a, admin, {"akce": "zrusit", "id": tom["id"], "potvrzeni": "jiny@x.cz"})
        self.assertIn("tom@x.cz", self._lide())

    def test_zruseni_zavola_odstraneni(self):
        from gateway import admin as spravce
        self.a.add("tom@x.cz", "heslo-heslo-2", "Tom", "user")
        admin = self._lide()["admin@x.cz"]
        tom = self._lide()["tom@x.cz"]
        volano = []
        orig = spravce.cmd_remove
        spravce.cmd_remove = lambda acc, args: (volano.append(args.email), print("smazán"))
        self.addCleanup(setattr, spravce, "cmd_remove", orig)
        out = tym.act(self.a, admin, {"akce": "zrusit", "id": tom["id"], "potvrzeni": "TOM@x.cz "})
        self.assertEqual(volano, ["tom@x.cz"])
        self.assertEqual(out["zprava"], "smazán")


if __name__ == "__main__":
    unittest.main()
