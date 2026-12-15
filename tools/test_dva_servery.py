#!/usr/bin/env python3
"""Jeden počítač, dva servery naráz — nad dvěma skutečnými branami na loopbacku
(bez izolace prostorů, s TLS před nimi), bez spuštěného Claude.

Spuštění: python3 tools/test_dva_servery.py   (potřebuje openssl)
"""
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAT_A = "11111111-1111-4111-8111-111111111111"
CHAT_B = "22222222-2222-4222-8222-222222222222"
EMAIL, HESLO = "jura@example.com", "dlouhe-heslo-pro-test"

GATEWAY = textwrap.dedent('''
    import sys
    from gateway import accounts, config, server
    a = accounts.Accounts(config.DB_PATH)
    if not a.count():
        a.add(sys.argv[1], sys.argv[2], "Jura", role="admin")
    server.serve()
''')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TlsProxy(threading.Thread):
    """Stands where nginx stands on the server: TLS in front of the gateway."""

    def __init__(self, cert, key, target):
        super().__init__(daemon=True)
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(cert, key)
        self.target, self.open = target, True
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        try:
            tls = self.ctx.wrap_socket(conn, server_side=True)
            up = socket.create_connection(("127.0.0.1", self.target))
        except OSError:
            conn.close()
            return

        def pipe(src, dst):
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                for s in (src, dst):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    s.close()
        threading.Thread(target=pipe, args=(up, tls), daemon=True).start()
        pipe(tls, up)

    def stop(self):
        self.sock.close()


class Server:
    def __init__(self, tmp, name, cert, key, host):
        self.dir = os.path.join(tmp, name)
        os.makedirs(os.path.join(self.dir, "home", "users"))
        port = free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HUB_", "CLAUDE"))}
        env.update(HUB_GW_DIR=os.path.join(self.dir, "gw"), HUB_GW_HOME=os.path.join(self.dir, "home"),
                   HUB_GW_ISOLATION="none", HUB_GW_REQUIRE_2FA="0", HUB_GW_PORT=str(port),
                   HUB_GW_ROZBOR_CLAUDE="0", HUB_GW_ASSUME_HTTPS="1", PYTHONPATH=ROOT,
                   HOME=os.path.join(self.dir, "home"),
                   HUB_GW_COMPANY_DIR=os.path.join(self.dir, "firma"),
                   HUB_GW_FIRMY_DIR=os.path.join(self.dir, "firmy"))
        os.makedirs(env["HUB_GW_DIR"])
        self.log = open(os.path.join(self.dir, "log.txt"), "w+")
        self.proc = subprocess.Popen([sys.executable, "-c", GATEWAY, EMAIL, HESLO], env=env,
                                     cwd=ROOT, stdout=self.log, stderr=self.log)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.log.seek(0)
            raise RuntimeError("brána nenaběhla:\n" + self.log.read())
        self.proxy = TlsProxy(cert, key, port)
        self.proxy.start()
        self.url = f"https://{host}:{self.proxy.port}"

    def files(self, name):
        """Paths of every file called `name` under the server's user homes."""
        out = []
        for base, _dirs, files in os.walk(os.path.join(self.dir, "home", "users")):
            out += [os.path.join(base, f) for f in files if f == name]
        return out

    def stop(self):
        self.proxy.stop()
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self.log.close()


# Runs in a child process: the hub reads its configuration from HOME at import.
CLIENT = textwrap.dedent('''
    import json, os, sys
    from hub import account, core, mcp_pc, misto, zrcadlo
    A, B, EMAIL, HESLO = sys.argv[1:5]
    step = sys.argv[5]
    mosty = os.path.join(core.HOME, "mosty.json")

    def claude(*args):                      # instead of `claude mcp add/remove`
        try:
            data = json.load(open(mosty))
        except (OSError, ValueError):
            data = {}
        if args[0] == "add":
            data[args[1]] = {"command": args[5], "args": list(args[6:])}
        else:
            data.pop(args[1], None)
        json.dump(data, open(mosty, "w"))
        cfg = {"mcpServers": data}
        json.dump(cfg, open(os.path.join(core.HOME, ".claude.json"), "w"))
        return True, ""
    mcp_pc._claude = claude
    out = {}
    if step == "login":
        out["a"] = account.login(A, EMAIL, HESLO).get("error", "")
        out["b"] = account.login(B, EMAIL, HESLO).get("error", "")
        out["aktivni"] = core.CONFIG.get("gw_server")
    elif step == "kopie":
        for chat, base in (("%s", A), ("%s", B)):
            d = os.path.join(core.CLAUDE_DIR, "projects", "-tmp-x")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, chat + ".jsonl"), "a") as fh:
                fh.write(json.dumps({"type": "user", "cwd": "/tmp/x", "sessionId": chat,
                                     "message": {"role": "user", "content": "ahoj"}}) + "\\n")
            misto.uloz_chat(chat, {"kde": "server", "server": base, "prostor": 0})
        zrcadlo.kolo()
        p = zrcadlo.prehled(obnovit=True)
        out = {"chyba": p["chyba"], "chaty": {c["id"]: c["zserveru"] for c in p["chaty"]}}
    elif step == "misto":
        out["res"] = account.vychozi_misto(A, 0, "")
        out["vychozi"] = misto.vychozi()
        out["aktivni"] = core.CONFIG.get("gw_server")
        out["server_chatu_bez_zaznamu"] = zrcadlo.server_chatu("33333333-3333-4333-8333-333333333333")
    elif step == "napojeni":
        p = mcp_pc.sync()
        out = {"chyba": p["chyba"], "mosty": json.load(open(mosty)),
               "servery": {n["jmeno"]: n.get("servery") for n in p["napojeni"]}}
    elif step == "smazat":
        zrcadlo.smazano("%s")
        zrcadlo._posli_smazane()
        out = {"a": zrcadlo.prehled(obnovit=True)["chaty"]}
    print("@@" + json.dumps(out))
''') % (CHAT_A, CHAT_B, CHAT_B)


@unittest.skipUnless(shutil.which("openssl"), "bez openssl")
class DvaServery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="dva-")
        cert, key = os.path.join(cls.tmp, "cert.pem"), os.path.join(cls.tmp, "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                        "-keyout", key, "-out", cert, "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
                       check=True, capture_output=True)
        cls.A = Server(cls.tmp, "a", cert, key, "localhost")
        cls.B = Server(cls.tmp, "b", cert, key, "127.0.0.1")
        cls.home = os.path.join(cls.tmp, "pc")
        os.makedirs(os.path.join(cls.home, ".claude"))
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith(("HUB_", "CLAUDE"))}
        cls.env.update(HOME=cls.home, USERPROFILE=cls.home, SSL_CERT_FILE=cert, PYTHONPATH=ROOT)
        out = cls.pc("login")
        assert out == {"a": "", "b": "", "aktivni": cls.B.url}, out

    @classmethod
    def tearDownClass(cls):
        cls.A.stop()
        cls.B.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def pc(cls, step):
        r = subprocess.run([sys.executable, "-c", CLIENT, cls.A.url, cls.B.url, EMAIL, HESLO, step],
                           env=cls.env, cwd=ROOT, capture_output=True, text=True, timeout=90)
        line = next((x for x in r.stdout.splitlines() if x.startswith("@@")), None)
        if not line:
            raise AssertionError(r.stdout + r.stderr)
        return json.loads(line[2:])

    def bridge(self, args, tab, messages):
        """Run the real bridge of the computer in the tab `tab` and talk JSON-RPC to it."""
        env = {**self.env, "HUB_TAB": tab}
        p = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "server_napojeni_mcp.py"), *args],
                             env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        out = []
        try:
            for i, (method, params) in enumerate(messages, 1):
                p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
                p.stdin.flush()
                while True:
                    line = p.stdout.readline()
                    self.assertTrue(line, "most skončil")
                    msg = json.loads(line)
                    if msg.get("id") == i:
                        out.append(msg)
                        break
        finally:
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()
        return out

    def tab(self, name, server):
        d = os.path.join(self.home, ".claude", "hub-misto")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".json"), "w") as fh:
            json.dump({"kde": "server", "server": server, "prostor": 0} if server else {"kde": "pc"}, fh)

    INIT = ("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "t", "version": "1"}})

    def test_1_kazdy_chat_jde_na_svuj_server(self):
        out = self.pc("kopie")
        self.assertEqual(out["chyba"], "")
        self.assertEqual(out["chaty"], {CHAT_A: self.A.url, CHAT_B: self.B.url})
        self.assertTrue(self.A.files(CHAT_A + ".jsonl"))
        self.assertFalse(self.A.files(CHAT_B + ".jsonl"))
        self.assertTrue(self.B.files(CHAT_B + ".jsonl"))
        self.assertFalse(self.B.files(CHAT_A + ".jsonl"))

    def test_2_vychozi_misto_neprepne_aktivni_server(self):
        out = self.pc("misto")
        self.assertEqual(out["aktivni"], self.B.url)
        self.assertEqual(out["vychozi"]["server"], self.A.url)
        self.assertEqual(out["server_chatu_bez_zaznamu"], self.A.url)

    def test_3_napojeni_ze_vsech_serveru_a_poznamky_jen_ke_cteni(self):
        for server, jmeno in ((self.A, "canva"), (self.B, "pastel")):
            users = os.path.join(server.dir, "home", "users")
            home = os.path.join(users, os.listdir(users)[0])
            with open(os.path.join(home, ".claude.json"), "w") as fh:
                json.dump({"mcpServers": {jmeno: {"type": "http", "url": "https://example.invalid/mcp"}}}, fh)
        out = self.pc("napojeni")
        self.assertEqual(out["chyba"], "")
        self.assertIn("server-canva", out["mosty"])
        self.assertIn("server-pastel", out["mosty"])
        self.assertEqual(sum(1 for k in out["mosty"] if k.startswith("server-poznamky-")), 2)

        self.tab("chat-a", self.A.url)
        self.tab("chat-b", self.B.url)
        self.tab("chat-pc", "")
        druhy = ["aladin", "--poznamky=" + self.B.url]
        _i, seznam, zapis = self.bridge(druhy, "chat-a", [
            self.INIT, ("tools/list", {}),
            ("tools/call", {"name": "obsidian_zapis", "arguments": {"cesta": "x.md", "text": "x"}})])
        self.assertEqual({t["name"] for t in seznam["result"]["tools"]},
                         {"obsidian_seznam", "obsidian_hledat", "obsidian_cti"})
        self.assertTrue("error" in zapis or zapis["result"].get("isError"), zapis)
        self.assertFalse(self.B.files("x.md"))
        # The chat that lives on that server does not get a second copy of its notes.
        for tab in ("chat-b", "chat-pc"):
            _i, seznam = self.bridge(druhy, tab, [self.INIT, ("tools/list", {})])
            self.assertEqual(seznam["result"]["tools"], [], tab)
        # A connection the chat's server does not have = no tools, not a broken server.
        _i, seznam = self.bridge(["canva"], "chat-b", [self.INIT, ("tools/list", {})])
        self.assertEqual(seznam["result"]["tools"], [])

    def test_4_smazany_chat_zmizi_na_svem_serveru(self):
        out = self.pc("smazat")
        self.assertNotIn(CHAT_B, [c["id"] for c in out["a"]])
        self.assertIn(CHAT_A, [c["id"] for c in out["a"]])
        self.assertFalse(self.B.files(CHAT_B + ".jsonl"))

    def test_5_vypadek_jednoho_serveru_nezastavi_druhy(self):
        self.B.stop()
        out = self.pc("kopie")
        self.assertIn("127.0.0.1", out["chyba"])
        self.assertEqual(out["chaty"][CHAT_A], self.A.url)
        with open(self.A.files(CHAT_A + ".jsonl")[0]) as fh:
            self.assertGreaterEqual(len(fh.readlines()), 2)        # the new line arrived
        out = self.pc("napojeni")
        self.assertIn("server-pastel", out["mosty"])               # bridges of the dead server stay


if __name__ == "__main__":
    unittest.main()
