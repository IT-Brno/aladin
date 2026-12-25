#!/usr/bin/env python3
"""Rychlé nástroje napojení pro hovor (hub/telefon_nastroje.py): jen čtení, vypnutá a zakázaná napojení,
vypršelé přihlášení, HTTP (JSON i proud) a místní příkaz. Bez sítě ven, v dočasné složce místo ~/.claude.

    python3 tools/test_telefon_nastroje.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-telefon-test-")
os.environ["CLAUDE_CONFIG_DIR"] = TMP

from hub import core, mcp_nastroje, telefon, telefon_nastroje as T  # noqa: E402

TOOLS = [{"name": "get-task", "description": "Jeden  úkol", "annotations": {"readOnlyHint": True},
          "inputSchema": {"type": "object", "required": ["id"], "properties": {
              "detail": {"type": "string", "enum": ["a", "b"]}, "id": {"type": "string"}}}},
         {"name": "find-tasks", "description": "Najde úkoly", "annotations": {"readOnlyHint": True}, "inputSchema": {}},
         {"name": "delete-task", "description": "Smaže", "annotations": {"destructiveHint": True}, "inputSchema": {}},
         {"name": "bez-anotace", "description": "?", "inputSchema": {}}]
STDIO = '''
import json, sys
for l in sys.stdin:
    m = json.loads(l)
    if "id" not in m: continue
    r = {"tools": %s} if m["method"] == "tools/list" else {"content": [{"type": "text", "text": "mistni " + str(m["params"].get("arguments"))}]}
    print("balast mimo protokol"); print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''' % repr(TOOLS).replace("true", "True")


class Server(BaseHTTPRequestHandler):
    volani, proud = [], False

    def log_message(self, *a):
        pass

    def do_POST(self):
        m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Server.volani.append((m["method"], (m.get("params") or {}).get("name"), self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer dobry":
            self.send_response(401), self.end_headers()
            return
        if "id" not in m:
            self.send_response(202), self.end_headers()
            return
        r = {"tools": TOOLS} if m["method"] == "tools/list" else \
            {"content": [{"type": "text", "text": "tři úkoly"}]} if m["method"] == "tools/call" else {}
        body = json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if Server.proud else "application/json")
        self.send_header("Mcp-Session-Id", "s1")
        self.end_headers()
        self.wfile.write((f"event: message\ndata: {body}\n\n" if Server.proud else body).encode())
        self.wfile.flush()


class Rychle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"https://127.0.0.1:{cls.srv.server_port}/mcp"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        for n in os.listdir(TMP):
            os.remove(os.path.join(TMP, n))
        Server.volani, Server.proud = [], False
        with open(os.path.join(TMP, "..", os.path.basename(TMP) + ".py"), "w", encoding="utf-8") as fh:
            fh.write(STDIO)
        self.addCleanup(os.remove, fh.name)
        self.mcp = {"todoist": {"type": "http", "url": self.url},
                    "mistni": {"command": sys.executable, "args": [fh.name]},
                    "playwright": {"command": "neexistuje"}}
        self.prihlas("dobry", time.time() + 3600)
        puvodni = T.urllib.request.Request
        for p in (mock.patch.object(core, "_claude_json", lambda: {"mcpServers": self.mcp}),
                  # test nemá certifikát: adresa se ověří jako https, spojení jde na místní http
                  mock.patch.object(T.urllib.request, "Request", lambda u, *a: puvodni(u.replace("https:", "http:"), *a))):
            p.start()
            self.addCleanup(p.stop)

    def prihlas(self, token, konci):
        with open(os.path.join(TMP, ".credentials.json"), "w", encoding="utf-8") as fh:
            json.dump({"mcpOAuth": {"todoist|x": {"serverName": "todoist", "serverUrl": self.url,
                                                  "accessToken": token, "expiresAt": konci * 1000}}}, fh)

    def jmena(self, **a):
        return {n["nazev"]: [t["name"] for t in n["nastroje"]] for n in telefon.nastroje(a)["napojeni"]}

    def test_jen_cteni_a_popis_parametru(self):
        self.assertEqual(self.jmena(), {"mistni": ["find-tasks", "get-task"], "todoist": ["find-tasks", "get-task"]})
        t = telefon.nastroje({})["napojeni"][1]["nastroje"][1]
        self.assertEqual((t["popis"], t["parametry"]), ("Jeden úkol", "id*, detail=a|b"))

    def test_volani_http_json_i_proud_a_mistni(self):
        for proud in (False, True):
            Server.proud = proud
            self.assertEqual(telefon.nastroj({"napojeni": "todoist", "nastroj": "find-tasks"}), {"ok": True, "vysledek": "tři úkoly"})
        r = telefon.nastroj({"napojeni": "mistni", "nastroj": "get-task", "parametry": {"id": "7"}})
        self.assertEqual(r["vysledek"], "mistni {'id': '7'}")

    def test_co_meni_se_nezavola(self):
        for n in ("delete-task", "bez-anotace", "neznamy"):
            with self.assertRaises(telefon.Chyba):
                telefon.nastroj({"napojeni": "todoist", "nastroj": n})
        self.assertNotIn("tools/call", [v[0] for v in Server.volani])

    def test_vypnuta_a_zakazana(self):
        self.assertEqual(self.jmena(bez_napojeni=["todoist"]), {"mistni": ["find-tasks", "get-task"]})
        with self.assertRaises(telefon.Chyba):
            telefon.nastroj({"napojeni": "todoist", "nastroj": "find-tasks", "bez_napojeni": ["todoist"]})
        mcp_nastroje.nastav("todoist", "find-tasks", "deny")
        mcp_nastroje.nastav("mistni", "", "deny")
        self.assertEqual(self.jmena(), {"todoist": ["get-task"]})
        mcp_nastroje.vypni("todoist", True)
        self.assertEqual(self.jmena(), {})

    def test_vyprsele_nebo_odmitnute_prihlaseni(self):
        self.prihlas("dobry", time.time() - 5)
        self.assertEqual(list(self.jmena()), ["mistni"])
        self.assertEqual(Server.volani, [])
        self.prihlas("spatny", time.time() + 3600)
        self.assertEqual(list(self.jmena()), ["mistni"])

    def test_seznam_se_pamatuje(self):
        self.jmena()
        n = len(Server.volani)
        self.jmena()
        self.assertEqual(len(Server.volani), n)

    def test_zaseknuty_prikaz_nezdrzi(self):
        self.mcp = {"spi": {"command": sys.executable, "args": ["-c", "import time; time.sleep(30)"]}}
        with mock.patch.object(T, "SEZNAM_S", 0.5):
            t0 = time.time()
            self.assertEqual(self.jmena(), {})
        self.assertLess(time.time() - t0, 3)


class Otazka(unittest.TestCase):
    """telefon_zeptej: otázka z hovoru rychlému modelu, úkol modelu prostoru."""

    def otevri(self, **a):
        from hub import server
        s = mock.Mock(chat_id="c" * 8)
        s.info.return_value = {}
        with mock.patch.object(server, "HUB") as hub, mock.patch.object(core, "transcript_for", return_value=""), \
                mock.patch.object(telefon.time, "sleep"), mock.patch.object(telefon, "_nacti", return_value={"hovory": {}, "zive": {}}), \
                mock.patch.object(telefon, "_uloz"), mock.patch.object(telefon, "_napojeni_nazvy", return_value=["todoist"]), \
                mock.patch.object(telefon.time, "time", side_effect=[1, 1, 100, 100, 100, 100]):
            hub.open.return_value = s
            telefon.zeptej({"hovor": "12345678", "text": "Co mám dnes?", "cekat": 5, **a})
            return hub.open.call_args.kwargs

    def test_model(self):
        k = self.otevri(rychle=True, bez_napojeni=["todoist"])
        self.assertEqual((k["model"], k["navic"][0]), ("sonnet", "--effort=low"))
        self.assertIn("mcp__todoist", k["navic"][1])
        k = self.otevri()
        self.assertEqual((k["model"], k["navic"]), ("", None))


if __name__ == "__main__":
    unittest.main()
