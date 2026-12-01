#!/usr/bin/env python3
"""Záloha a přenos: export do zipu, import jinam, bez tajných klíčů a bez přepsání existujících chatů."""
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CID = "11111111-2222-3333-4444-555555555555"


class Zaloha(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.cl = os.path.join(self.home, ".claude")
        os.makedirs(os.path.join(self.home, "Downloads"))
        os.makedirs(os.path.join(self.cl, "skills", "audit"))
        open(os.path.join(self.cl, "skills", "audit", "SKILL.md"), "w").write("# audit")
        pdir = os.path.join(self.cl, "projects", "-home-a-proj")
        os.makedirs(pdir)
        open(os.path.join(pdir, CID + ".jsonl"), "w").write('{"cwd":"/home/a/proj"}\n')
        open(os.path.join(self.cl, "settings.json"), "w").write('{"model":"opus"}')
        json.dump({"mcpServers": {"figma": {"type": "http", "url": "https://x",
                                            "headers": {"X-Figma-Token": "figd_secret"}}}},
                  open(self.cl + ".json", "w"))
        os.environ["HOME"] = self.home
        from hub import core, zaloha
        core.CLAUDE_DIR = self.cl
        core.CONFIG_PATH = os.path.join(self.cl, "hub-config.json")
        json.dump({"theme": "dark", "gw_token": "TAJNE"}, open(core.CONFIG_PATH, "w"))
        self.z = zaloha
        self.saved = {}
        core.save_config = lambda u: self.saved.update(u)
        zaloha._vrat_mcp = lambda m, k: (len(m), [])

    def test_export_bez_klicu(self):
        r = self.z.exportuj(["nastaveni", "skilly", "napojeni", "konverzace"], {"hub-zoom-levy": "1.2", "x": "y"})
        z = zipfile.ZipFile(r["cesta"])
        txt = b"".join(z.read(n) for n in z.namelist())
        self.assertNotIn(b"figd_secret", txt)
        self.assertNotIn(b"TAJNE", txt)
        self.assertIn("konverzace/-home-a-proj/" + CID + ".jsonl", z.namelist())
        self.assertEqual(json.loads(z.read("nastaveni/ui.json")), {"hub-zoom-levy": "1.2"})

    def test_export_s_klici(self):
        r = self.z.exportuj(["napojeni"], None, True)
        self.assertIn(b"figd_secret", zipfile.ZipFile(r["cesta"]).read("napojeni/mcp.json"))

    def test_import_a_preskoceni_existujiciho(self):
        r = self.z.exportuj(["nastaveni", "skilly", "konverzace"], {"hub-theme": "dark"})
        for rel in ("skills/audit/SKILL.md", "projects/-home-a-proj/" + CID + ".jsonl"):
            os.unlink(os.path.join(self.cl, rel))
        open(os.path.join(self.cl, "settings.json"), "w").write('{"model":"jiny"}')
        i = self.z.importuj(r["cesta"])
        self.assertEqual(i["vraceno"]["skilly"], 1)
        self.assertEqual(i["vraceno"]["konverzace"], 1)
        self.assertEqual(json.load(open(os.path.join(self.cl, "settings.json")))["model"], "opus")
        self.assertEqual(i["ui"], {"hub-theme": "dark"})
        self.assertEqual(self.saved, {"theme": "dark"})
        self.assertTrue(os.path.isdir(os.path.join(self.cl, "backups")))
        self.assertEqual(self.z.importuj(r["cesta"])["vraceno"]["konverzace"], 0)  # chat tu už je

    def test_cizi_zip(self):
        p = os.path.join(self.tmp, "x.zip")
        zipfile.ZipFile(p, "w").writestr("a.txt", "a")
        with self.assertRaises(ValueError):
            self.z.importuj(p)
        with self.assertRaises(ValueError):
            self.z.exportuj([])


if __name__ == "__main__":
    unittest.main()
