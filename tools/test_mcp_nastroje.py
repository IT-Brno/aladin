#!/usr/bin/env python3
"""Oprávnění napojení a obsah pluginů (hub/mcp_nastroje.py) + průvodce vlastním
napojením (hub/connect.py). Bez sítě, v dočasné složce místo ~/.claude.

    python3 tools/test_mcp_nastroje.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-nastroje-test-")
os.environ["CLAUDE_CONFIG_DIR"] = TMP

from hub import connect, mcp_nastroje as N  # noqa: E402


def settings():
    with open(os.path.join(TMP, "settings.json"), encoding="utf-8") as fh:
        return json.load(fh)


class Pravidla(unittest.TestCase):
    def setUp(self):
        try:
            os.remove(os.path.join(TMP, "settings.json"))
        except OSError:
            pass

    def test_jmeno_pravidla(self):
        self.assertEqual(N.pravidlo("claude.ai Gmail"), "mcp__claude_ai_Gmail")
        self.assertEqual(N.pravidlo("blender", "look"), "mcp__blender__look")

    def test_povol_a_zakaz_zachova_ostatni_klice(self):
        with open(os.path.join(TMP, "settings.json"), "w", encoding="utf-8") as fh:
            json.dump({"theme": "dark", "permissions": {"allow": ["Bash(ls)"], "defaultMode": "plan"}}, fh)
        self.assertTrue(N.nastav("srv", "a", "allow")["ok"])
        self.assertTrue(N.nastav("srv", "b", "deny")["ok"])
        d = settings()
        self.assertEqual(d["theme"], "dark")
        self.assertEqual(d["permissions"]["defaultMode"], "plan")
        self.assertIn("Bash(ls)", d["permissions"]["allow"])
        self.assertIn("mcp__srv__a", d["permissions"]["allow"])
        self.assertIn("mcp__srv__b", d["permissions"]["deny"])
        p = N.povoleni("srv")
        self.assertEqual(p["nastroje"], {"a": "allow", "b": "deny"})
        # přepnutí a návrat k „ptát se“ pravidlo odstraní
        N.nastav("srv", "a", "deny")
        self.assertNotIn("mcp__srv__a", settings()["permissions"]["allow"])
        N.nastav("srv", "a", "ask")
        self.assertNotIn("mcp__srv__a", settings()["permissions"]["deny"])
        self.assertEqual(N.povoleni("srv")["nastroje"], {"b": "deny"})

    def test_cele_napojeni(self):
        N.nastav("srv", "", "deny")
        self.assertEqual(N.povoleni("srv")["server"], "deny")
        N.nastav("srv", "", "ask")
        self.assertEqual(N.povoleni("srv")["server"], "ask")

    def test_spatny_vstup(self):
        self.assertFalse(N.nastav("srv", "a b", "allow")["ok"])
        self.assertFalse(N.nastav("srv", "a", "nikdy")["ok"])
        self.assertFalse(N.nastav('x"y', "a", "allow")["ok"])

    def test_necitelny_settings_se_nemeni(self):
        cesta = os.path.join(TMP, "settings.json")
        with open(cesta, "w", encoding="utf-8") as fh:
            fh.write("{ // komentář\n}")
        self.assertFalse(N.nastav("srv", "a", "allow")["ok"])
        with open(cesta, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "{ // komentář\n}")

    def test_zapis_drzi_prava_odkaz_a_soubeh(self):
        import threading
        cesta = os.path.join(TMP, "settings.json")
        # New file: 0600 (settings.json may carry env secrets); existing keeps its mode.
        N.nastav("srv", "a", "deny")
        self.assertEqual(os.stat(cesta).st_mode & 0o777, 0o600)
        os.chmod(cesta, 0o640)
        N.nastav("srv", "b", "deny")
        self.assertEqual(os.stat(cesta).st_mode & 0o777, 0o640)
        # A symlinked settings.json (dotfiles repo) stays a link; the target changes.
        cil = os.path.join(TMP, "dotfiles-settings.json")
        os.replace(cesta, cil)
        os.symlink(cil, cesta)
        N.nastav("srv", "c", "deny")
        self.assertTrue(os.path.islink(cesta))
        self.assertIn("mcp__srv__c", settings()["permissions"]["deny"])
        os.remove(cesta)
        os.replace(cil, cesta)
        # Concurrent toggles: valid JSON afterwards, every rule present, no temp files left.
        vlakna = [threading.Thread(target=N.nastav, args=("srv", f"t{i}", "deny")) for i in range(20)]
        for v in vlakna:
            v.start()
        for v in vlakna:
            v.join()
        deny = settings()["permissions"]["deny"]
        self.assertTrue(all(f"mcp__srv__t{i}" in deny for i in range(20)))
        self.assertEqual([f for f in os.listdir(TMP) if f.endswith(".tmp")], [])


class Nastroje(unittest.TestCase):
    def test_z_cache(self):
        os.makedirs(os.path.join(TMP, "hub-mcp-lazy"), exist_ok=True)
        with open(os.path.join(TMP, "hub-mcp-lazy", "demo.json"), "w", encoding="utf-8") as fh:
            json.dump({"tools/list": {"tools": [
                {"name": "cti", "description": "Čte.\n\nDelší.", "annotations": {"readOnlyHint": True}},
                {"name": "pis", "description": "Píše."}, {"name": "špatné jméno"}]}}, fh)
        r = N.nastroje("demo")
        self.assertEqual([t["name"] for t in r["nastroje"]], ["cti", "pis"])
        self.assertTrue(r["nastroje"][0]["cteni"])
        self.assertEqual(r["nastroje"][0]["popis"], "Čte.")

    def test_bez_serveru_poznamka(self):
        with mock.patch.object(N, "_definice", return_value=None):
            r = N.nastroje("Neznamy")
        self.assertEqual(r["nastroje"], [])
        self.assertIn("není zapsané", r["poznamka"])

    def test_claudeai_probe(self):
        init = {"type": "system", "subtype": "init",
                "tools": ["Bash", "mcp__claude_ai_Docs_X__read", "mcp__claude_ai_Docs_X__create", "mcp__jiny__a"],
                "mcp_servers": [{"name": "claude.ai Docs X", "status": "connected"},
                                {"name": "claude.ai Pomaly", "status": "pending"}, {"name": "jiny", "status": "connected"}]}
        run = mock.Mock(stdout="radek bez json\n" + json.dumps(init) + "\n", returncode=0)
        with mock.patch.object(N.shutil, "which", return_value="/bin/claude"), mock.patch.object(N.subprocess, "run", return_value=run) as r:
            self.assertEqual(N._probe_claudeai(), {"claude.ai Docs X": ["read", "create"]})
            self.assertIn("--max-turns", r.call_args[0][0])
        try:
            os.remove(N._cache_cesta())
        except OSError:
            pass
        with mock.patch.object(N, "_probe_claudeai", return_value={"claude.ai Docs X": ["read", "create"]}) as pr:
            r1 = N.nastroje("claude.ai Docs X")
            r2 = N.nastroje("claude.ai Docs X")        # podruhé z mezipaměti, bez dotazu
        self.assertEqual([t["name"] for t in r1["nastroje"]], ["read", "create"])
        self.assertEqual(len(r2["nastroje"]), 2)
        self.assertEqual(pr.call_count, 1)
        with mock.patch.object(N, "_probe_claudeai", return_value={}):
            r3 = N.nastroje("claude.ai Pomaly")
        self.assertIn("nestihlo", r3["poznamka"])


class Vypnuti(unittest.TestCase):
    def setUp(self):
        try:
            os.remove(os.path.join(TMP, "settings.json"))
        except OSError:
            pass

    def test_vypni_zapni_zachova_ostatni(self):
        with open(os.path.join(TMP, "settings.json"), "w", encoding="utf-8") as fh:
            json.dump({"theme": "dark", "deniedMcpServers": [{"serverName": "jiny"}]}, fh)
        r = N.vypni("claude.ai Gmail", True)
        self.assertEqual(r["servery"], ["jiny", "claude.ai Gmail"])
        self.assertEqual(settings()["theme"], "dark")
        N.vypni("claude.ai Gmail", True)                       # podruhé nepřidá duplicitu
        self.assertEqual(N.vypnuta()["servery"], ["jiny", "claude.ai Gmail"])
        N.vypni("jiny", False)
        N.vypni("claude.ai Gmail", False)
        self.assertNotIn("deniedMcpServers", settings())
        self.assertEqual(settings()["theme"], "dark")

    def test_vsechny_konektory(self):
        self.assertTrue(N.claudeai_vse(True)["claudeai_vse"])
        self.assertIs(settings()["disableClaudeAiConnectors"], True)
        N.claudeai_vse(False)
        self.assertNotIn("disableClaudeAiConnectors", settings())

    def test_vypnuti_se_odmitne_pri_necitelnem_settings(self):
        with open(os.path.join(TMP, "settings.json"), "w", encoding="utf-8") as fh:
            fh.write("{ // komentář\n}")
        self.assertFalse(N.vypni("x", True)["ok"])
        self.assertFalse(N.vypni('x"y', True)["ok"])


class Obsah(unittest.TestCase):
    def test_obsah_pluginu(self):
        slozka = os.path.join(TMP, "pl")
        os.makedirs(os.path.join(slozka, "skills", "s1"))
        os.makedirs(os.path.join(slozka, "commands"))
        os.makedirs(os.path.join(slozka, "agents"))
        with open(os.path.join(slozka, "skills", "s1", "SKILL.md"), "w") as fh:
            fh.write("---\nname: s1\ndescription: Dělá věci\n---\n")
        open(os.path.join(slozka, "commands", "c1.md"), "w").close()
        open(os.path.join(slozka, "agents", "a1.md"), "w").close()
        with open(os.path.join(slozka, ".mcp.json"), "w") as fh:
            json.dump({"mcpServers": {"x": {"url": "https://x.example/mcp"}}}, fh)
        os.makedirs(os.path.join(TMP, "plugins"), exist_ok=True)
        with open(os.path.join(TMP, "plugins", "installed_plugins.json"), "w") as fh:
            json.dump({"plugins": {"pl@trh": [{"scope": "user", "installPath": slozka}]}}, fh)
        o = N.obsah_pluginu("pl@trh")
        self.assertEqual(o["skilly"][0]["popis"], "Dělá věci")
        self.assertEqual([x["name"] for x in o["prikazy"]], ["c1"])
        self.assertEqual([x["name"] for x in o["agenti"]], ["a1"])
        self.assertEqual(o["mcp"][0]["cil"], "https://x.example/mcp")
        self.assertFalse(N.obsah_pluginu("../../etc")["ok"])


class Prikaz(unittest.TestCase):
    def test_prikaz_a_hlavicka_se_overuji(self):
        with mock.patch.object(connect, "_claude", return_value="/bin/claude"), \
                mock.patch.object(connect, "_user_servers", return_value={}), \
                mock.patch.object(connect, "_run") as run, \
                mock.patch.object(connect, "write_claude_md"), mock.patch.object(connect, "_recheck"):
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            self.assertFalse(connect.add_prikaz("", "npx x")["ok"])
            self.assertFalse(connect.add_prikaz("a", "")["ok"])
            self.assertFalse(connect.add_prikaz("a", "--evil")["ok"])
            self.assertTrue(connect.add_prikaz("Moje A", "npx -y 'balicek x'")["ok"])
            argv = run.call_args[0][0]
            self.assertEqual(argv[-3:], ["npx", "-y", "balicek x"])
            self.assertIn("moje-a", argv)
            bad = connect.add_custom("x", "https://x.example/mcp", header="bez dvojtecky")
            self.assertFalse(bad["ok"])

    def test_zjisti_spatnou_adresu(self):
        self.assertFalse(connect.zjisti_napojeni("ftp://x")["ok"])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
