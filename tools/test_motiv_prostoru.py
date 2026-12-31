"""The default theme in a server space updates itself; the choice of theme, a
theme from git and the theme on a computer are left alone.

    python3 tools/test_motiv_prostoru.py
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp(prefix="hub-motiv-")

from hub import core, market, motivy  # noqa: E402

MID = motivy.VYCHOZI_MOTIV


def katalog(version="3.2.0"):
    return {"ok": True, "repo": "x/y", "pluginy": [],
            "motivy": [{"id": MID, "name": "Claude", "version": version, "path": "motivy/" + MID}]}


def zapis(path, version):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "motiv.json"), "w", encoding="utf-8") as fh:
        json.dump({"name": "Claude", "version": version}, fh)


class Motiv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hub-motiv-")
        self.kde = os.path.join(self.tmp, "hub-motivy", MID)
        self.config = {"motiv": MID}
        self.stazeno = []
        for p in (mock.patch.object(core, "CLAUDE_DIR", self.tmp), mock.patch.object(core, "CONFIG", self.config),
                  mock.patch.object(core, "on_gateway", lambda: True), mock.patch.object(core, "log"),
                  mock.patch.object(market, "katalog", lambda obnovit=False: katalog()),
                  mock.patch.object(market, "_stahni_tarball", lambda r: self.stazeno.append(r) or b""),
                  mock.patch.object(market, "_rozbal", lambda data, path, cil: zapis(cil, "3.2.0"))):
            p.start()
            self.addCleanup(p.stop)

    def verze(self):
        return motivy._manifest(self.kde)["version"]

    def test_old_one_in_a_space_is_updated(self):
        for motiv in (MID, "les", ""):
            zapis(self.kde, "1.0.2")
            self.config["motiv"] = motiv
            market.vychozi_motiv()
            self.assertEqual((self.verze(), self.config["motiv"]), ("3.2.0", motiv))
        self.assertEqual(os.listdir(os.path.dirname(self.kde)), [MID])      # nothing left behind

    def test_current_or_newer_is_not_downloaded(self):
        for version in ("3.2.0", "3.10.0"):
            zapis(self.kde, version)
            market.vychozi_motiv()
            self.assertEqual(self.verze(), version)
        self.assertEqual(self.stazeno, [])

    def test_computer_and_git_are_left_alone(self):
        zapis(self.kde, "1.0.2")
        with mock.patch.object(core, "on_gateway", lambda: False):
            market.vychozi_motiv()
        self.assertEqual(self.verze(), "1.0.2")
        os.mkdir(os.path.join(self.kde, ".git"))
        market.vychozi_motiv()
        self.assertEqual(self.verze(), "1.0.2")

    def test_failed_download_keeps_the_old_one(self):
        zapis(self.kde, "1.0.2")
        with mock.patch.object(market, "_stahni_tarball", side_effect=OSError("offline")):
            market.vychozi_motiv()
        self.assertEqual(self.verze(), "1.0.2")

    def test_removed_theme_does_not_come_back(self):
        self.config["motiv"] = ""
        market.vychozi_motiv()
        self.assertEqual(self.stazeno, [])
        self.config.clear()
        market.vychozi_motiv()
        self.assertEqual(self.verze(), "3.2.0")


if __name__ == "__main__":
    unittest.main()
