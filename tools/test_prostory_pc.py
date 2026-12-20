#!/usr/bin/env python3
"""The PC app lists the same spaces as the server window: everyone who shared
access, including "Správa předplatného" (marked pracovat=False, opened on the
server); Claude on the PC can't work in those."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hub import account, core  # noqa: E402

KAM = [{"id": 3, "name": "Adam", "label": "Plný přístup", "pracovat": True},
       {"id": 5, "name": "Lumír", "label": "Správa předplatného", "pracovat": False}]


class ProstoryPc(unittest.TestCase):
    def setUp(self):
        self.old = (account._base, account.normalize, account._call, dict(core.CONFIG), core.save_config)
        core.CONFIG.update(gw_server="https://x.cz", gw_token="t", gw_user={"name": "Já"}, gw_space=0)
        account._base = lambda: "https://x.cz"
        account.normalize = lambda s: s
        account._call = lambda *a, **k: ({"ok": True, "kam": KAM, "firmy": []}, None, None)
        self.saved = {}
        core.save_config = lambda d: self.saved.update(d)

    def tearDown(self):
        account._base, account.normalize, account._call = self.old[:3]
        core.CONFIG.clear()
        core.CONFIG.update(self.old[3])
        core.save_config = self.old[4]

    def test_vsichni_jako_na_serveru(self):
        names = [s["name"] for s in account.spaces()["spaces"]]
        self.assertEqual(names, ["Já", "Adam", "Lumír"])

    def test_sprava_predplatneho_nejde_pracovat(self):
        r = account.set_space(5)
        self.assertIn("error", r)
        self.assertEqual(self.saved, {})
        self.assertNotIn("error", account.set_space(3))
        self.assertEqual(self.saved.get("gw_space"), 3)


if __name__ == "__main__":
    unittest.main()
