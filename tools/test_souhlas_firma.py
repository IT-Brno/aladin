"""Zápis do firemního Obsidianu bez karty smí jen chat, kterému to dal hub."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from hub import core  # noqa: E402


class Souhlas(unittest.TestCase):
    def pending(self, **data):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "20261215-010203-abcdef.json"), "w", encoding="utf-8") as fh:
                json.dump({"cil": "a.md", "text": "x", **data}, fh)
            with mock.patch.object(core, "FIRMA_PENDING", d), \
                    mock.patch.object(core, "company_vault", lambda: d), \
                    mock.patch.object(core, "vault_path", lambda *a, **k: ""):
                return core.firma_pending()[0]["auto"]

    def test_priznak_bez_tokenu_neplati(self):
        self.assertFalse(self.pending(auto=True))
        self.assertFalse(self.pending(auto=True, token="vymysleny"))

    def test_token_plati_jen_pro_svou_firmu(self):
        token = core.firma_token("firma")
        self.assertTrue(self.pending(auto=True, token=token))
        self.assertFalse(self.pending(auto=True, token=token, firma="jina"))


if __name__ == "__main__":
    unittest.main()
