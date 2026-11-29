#!/usr/bin/env python3
"""Líné MCP (tools/mcp_lazy.py): server se pustí až při volání nástroje,
seznamy jdou z mezipaměti. Spuštění: python3 tools/test_mcp_lazy.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAZY = os.path.join(ROOT, "tools", "mcp_lazy.py")

FAKE = textwrap.dedent('''
    import json, os, sys
    with open(os.environ["ZNACKA"], "a") as fh:
        fh.write("start\\n")
    for line in sys.stdin:
        m = json.loads(line)
        mid, met = m.get("id"), m.get("method")
        if met == "initialize":
            r = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {"listChanged": True}},
                 "serverInfo": {"name": "fake", "version": "1"}}
        elif met == "tools/list":
            r = {"tools": [{"name": "secti", "description": "a+b",
                            "inputSchema": {"type": "object"}}]}
        elif met == "tools/call":
            a = m["params"]["arguments"]
            r = {"content": [{"type": "text", "text": str(a["a"] + a["b"])}]}
        else:
            continue
        if mid is not None:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": r}) + "\\n")
            sys.stdout.flush()
''')


class Lina(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.fake = os.path.join(self.dir, "fake.py")
        with open(self.fake, "w") as fh:
            fh.write(FAKE)
        self.znacka = os.path.join(self.dir, "starty")
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.dir, ZNACKA=self.znacka)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def startu(self):
        try:
            with open(self.znacka) as fh:
                return len(fh.read().split())
        except OSError:
            return 0

    def chat(self, zpravy):
        """Jeden „chat“: pošle zprávy zástupci a vrátí odpovědi s id."""
        vstup = "".join(json.dumps(m) + "\n" for m in zpravy)
        r = subprocess.run([sys.executable, LAZY, "--name", "fake", "--", sys.executable, self.fake],
                           input=vstup, capture_output=True, text=True, env=self.env, timeout=30)
        out = {}
        for line in r.stdout.splitlines():
            m = json.loads(line)
            if "id" in m:
                out[m["id"]] = m
        return out

    INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "1"}}}
    INITED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    CALL = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "secti", "arguments": {"a": 2, "b": 3}}}

    def test_prvni_chat_server_pusti_a_ulozi(self):
        out = self.chat([self.INIT, self.INITED, self.LIST])
        self.assertEqual(out[1]["result"]["serverInfo"]["name"], "fake")
        self.assertEqual(out[2]["result"]["tools"][0]["name"], "secti")
        self.assertEqual(self.startu(), 1)

    def test_dalsi_chat_bez_serveru(self):
        self.chat([self.INIT, self.INITED, self.LIST])          # naplní mezipaměť
        out = self.chat([self.INIT, self.INITED, self.LIST])
        self.assertEqual(out[2]["result"]["tools"][0]["name"], "secti")
        self.assertEqual(self.startu(), 1, "seznam má jít z mezipaměti")

    def test_neohlaseny_seznam_bez_serveru(self):
        """prompts/list, které server neohlásil (Roblox, Playwright…), nesmí v každém
        chatu pouštět celý server — dřív jich pak běžely kopie v každém chatu."""
        self.chat([self.INIT, self.INITED, self.LIST])
        prompts = {"jsonrpc": "2.0", "id": 4, "method": "prompts/list"}
        sablony = {"jsonrpc": "2.0", "id": 5, "method": "resources/templates/list"}
        out = self.chat([self.INIT, self.INITED, self.LIST, prompts, sablony])
        self.assertEqual(out[4]["result"], {"prompts": []})
        self.assertEqual(out[5]["result"], {"resourceTemplates": []})
        self.assertEqual(self.startu(), 1, "seznam, který server neumí, server pouštět nemá")

    def test_volani_server_pusti(self):
        self.chat([self.INIT, self.INITED, self.LIST])
        out = self.chat([self.INIT, self.INITED, self.LIST, self.CALL])
        self.assertEqual(out[3]["result"]["content"][0]["text"], "5")
        self.assertEqual(self.startu(), 2)

    def test_spatny_prikaz_chyba(self):
        r = subprocess.run([sys.executable, LAZY, "--name", "nic", "--", "/neexistuje/server"],
                           input=json.dumps(self.INIT) + "\n", capture_output=True, text=True,
                           env=self.env, timeout=15)
        m = json.loads(r.stdout.splitlines()[0])
        self.assertIn("error", m)


class Obal(unittest.TestCase):
    """hub/mcp_lina.py: co se balí a že se dá vrátit."""
    def setUp(self):
        sys.path.insert(0, ROOT)
        from hub import mcp_lina
        self.M = mcp_lina

    def test_co_se_bali(self):
        M = self.M
        self.assertTrue(M.ma_zabalit("roblox", {"command": "npx", "args": ["-y", "x@latest"], "env": {"K": "v"}}))
        self.assertFalse(M.ma_zabalit("figma", {"type": "http", "url": "https://x"}))
        self.assertFalse(M.ma_zabalit("server", {"command": "/usr/bin/python3",
                                                 "args": ["/h/.claude/tools/server_mcp.py"]}))
        self.assertTrue(M.ma_zabalit("playwright", {"command": "/usr/bin/python3",
                                                    "args": ["/h/.claude/tools/playwright_bridge.py"]}))

    def test_tam_a_zpet(self):
        M = self.M
        puv = {"type": "stdio", "command": "npx", "args": ["-y", "x@latest", "--a"], "env": {"K": "v"}}
        z = M.zabalit("roblox", puv, "/usr/bin/python3", "/h/.claude/tools/mcp_lazy.py")
        self.assertTrue(M.je_zabalene(z))
        self.assertFalse(M.ma_zabalit("roblox", z))
        self.assertEqual(z["env"], {"K": "v"})
        self.assertEqual(M.puvodni(z), {**puv})
        self.assertIs(M.puvodni(puv), puv)


if __name__ == "__main__":
    unittest.main()
