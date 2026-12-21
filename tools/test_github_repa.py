#!/usr/bin/env python3
"""Zkouška „GitHub jen do vybraných repozitářů“ (hub/github_repa.py,
tools/github_repa_mcp.py, sdílení v gateway/mcp_sdilene.py) — bez sítě,
bez zásahu do ~/.claude: MCP server GitHubu hraje místní falešný server.

    python3 tools/test_github_repa.py

Hlídá hlavně, že volání do nepovoleného repa se k serveru vůbec nedostane —
i se zákeřně napsaným jménem (velikost písmen, .git, adresa, %2F, `..`,
owner bez repa, org:, OR v hledání…).
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

TMP = tempfile.mkdtemp(prefix="github-repa-test-")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(TMP, "claude")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_MCP_SHARED_DIR"] = os.path.join(TMP, "gateway", "mcp-sdilene")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.makedirs(os.environ["CLAUDE_CONFIG_DIR"], exist_ok=True)
os.makedirs(os.environ["HUB_GW_MCP_SHARED_DIR"], exist_ok=True)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hub import github_repa as G  # noqa: E402

P = G.Pravidla({"Acme/Web": "zapis", "acme/docs": "cteni"})


def ok(nastroj, args, cteni=None):
    return G.posoudit(nastroj, args, P, cteni)


class Jmena(unittest.TestCase):
    def test_ruzne_zapisy_tehoz_repa(self):
        for s in ("acme/web", "Acme/Web", "ACME/WEB.git", " acme/web ", '"acme/web"',
                  "https://github.com/acme/web", "https://github.com/Acme/Web/tree/main/src",
                  "http://www.github.com/acme/web.git", "git@github.com:acme/web.git",
                  "ssh://git@github.com/acme/web.git", "github.com/acme/web/issues/3",
                  "https://api.github.com/repos/acme/web/pulls"):
            self.assertEqual(G.normalizuj(s), "acme/web", s)

    def test_zachovat_velikost(self):
        self.assertEqual(G.normalizuj("Acme/Web.git", zachovat_velikost=True), "Acme/Web")

    def test_spatne(self):
        for s in ("", "acme", "acme/web/extra", "acme/../other", "acme/..", "acme/.",
                  "acme%2Fother/web", "acme/we b", "-acme/web", "ac me/web",
                  "https://gitlab.com/acme/web", "https://github.com/acme",
                  "https://evil.com/github.com/acme/web", "acme/wеb",       # cyrilské е
                  "https://api.github.com/users/acme", "a" * 40 + "/web",
                  "acme/" + "x" * 101, "git@github.com:acme"):
            with self.assertRaises(ValueError, msg=s):
                G.normalizuj(s)


class Posouzeni(unittest.TestCase):
    def test_povolene_cteni_a_zapis(self):
        ok("get_file_contents", {"owner": "acme", "repo": "web", "path": "/"})
        ok("get_file_contents", {"owner": "acme", "repo": "docs", "path": "/"})
        ok("create_branch", {"owner": "acme", "repo": "web", "branch": "x"})

    def test_velikost_pismen_a_git(self):
        out = ok("get_file_contents", {"owner": "ACME", "repo": "Web.git", "path": "/"})
        self.assertEqual(out["repo"], "Web")       # .git pryč, ať to API najde

    def test_cizi_repo(self):
        for args in ({"owner": "acme", "repo": "secret"}, {"owner": "other", "repo": "web"},
                     {"owner": "acme", "repo": "web-old"}, {"owner": "acme", "repo": "we"}):
            with self.assertRaises(G.Odmitnuto, msg=args):
                ok("get_file_contents", args)

    def test_jen_cteni_nepusti_zapis(self):
        for t in ("create_branch", "push_files", "create_or_update_file", "delete_file",
                  "merge_pull_request", "issue_write", "nejaky_novy_nastroj"):
            with self.assertRaises(G.Odmitnuto, msg=t):
                ok(t, {"owner": "acme", "repo": "docs"})
        with self.assertRaises(G.Odmitnuto):
            ok("get_file_contents", {"owner": "acme", "repo": "docs"}, cteni=False)

    def test_zakerna_jmena(self):
        for args in ({"owner": "acme", "repo": "web/../secret"}, {"owner": "acme", "repo": "../secret"},
                     {"owner": "acme/web", "repo": "x"}, {"owner": "acme", "repo": "web%2F..%2Fsecret"},
                     {"owner": "acme", "repo": "web secret"}, {"owner": ["acme"], "repo": "web"},
                     {"owner": "acme", "repo": {"x": 1}}, {"owner": "acme", "repo": "docs\n"},
                     {"owner": "acme", "repo": "web\u200b"},
                     {"Owner": "other", "Repo": "secret", "owner": "acme", "repo": "web"}):
            with self.assertRaises(G.Odmitnuto, msg=args):
                ok("get_file_contents", args)

    def test_owner_bez_repa_a_organizace(self):
        for t, args in (("list_notifications", {"owner": "acme"}),
                        ("projects_list", {"owner": "acme", "owner_type": "org"}),
                        ("search_issues", {"owner": "acme", "query": "bug"}),
                        ("get_team_members", {"org": "acme", "team_slug": "dev"}),
                        ("custom_properties_read", {"level": "organization", "org": "acme"}),
                        ("repository_ruleset_read", {"owner": "acme", "repo": "web", "level": "organization"}),
                        ("list_starred_repositories", {"username": "acme"}),
                        ("get_teams", {"user": "acme"}),
                        ("list_gists", {}), ("get_notification_details", {"notificationID": "1"}),
                        ("create_gist", {"content": "x", "filename": "a"}),
                        ("fork_repository", {"owner": "acme", "repo": "web"}),
                        ("create_repository", {"name": "new"}),
                        ("sub_issue_write", {"owner": "acme", "repo": "web", "issue_number": 1,
                                             "sub_issue_id": 99, "method": "add"}),
                        ("get_copilot_task_status", {"task_id": "1"})):
            with self.assertRaises(G.Odmitnuto, msg=t):
                ok(t, args)

    def test_dvojice_s_predponou(self):
        ok("issue_write", {"owner": "acme", "repo": "web", "parent_owner": "acme", "parent_repo": "web"})
        with self.assertRaises(G.Odmitnuto):
            ok("issue_write", {"owner": "acme", "repo": "web", "parent_owner": "other", "parent_repo": "x"})
        with self.assertRaises(G.Odmitnuto):
            ok("projects_write", {"owner": "acme", "repo": "web", "item_owner": "other", "item_repo": "x"})
        with self.assertRaises(G.Odmitnuto):
            ok("issue_write", {"owner": "acme", "repo": "web", "parent_owner": "acme"})

    def test_adresy_v_argumentech(self):
        ok("run_automation", {"owner": "acme", "repo": "web",
                              "resource_url": "https://github.com/acme/web/issues/1"})
        with self.assertRaises(G.Odmitnuto):
            ok("run_automation", {"owner": "acme", "repo": "web",
                                  "resource_url": "https://github.com/other/secret/issues/1"})
        with self.assertRaises(G.Odmitnuto):
            ok("noodle_get", {"url": "https://github.com/orgs/acme/x"})
        with self.assertRaises(G.Odmitnuto):
            ok("x", {"owner": "acme", "repo": "web", "url": "https://gist.github.com/abc"})
        # adresa mimo GitHub (odkaz v textu) repo neurčuje — rozhoduje owner/repo
        ok("create_branch", {"owner": "acme", "repo": "web", "homepage_url": "https://example.com"})

    def test_plne_jmeno_v_repo(self):
        ok("x_read", {"repo": "acme/docs"}, cteni=True)
        with self.assertRaises(G.Odmitnuto):
            ok("x_read", {"repo": "other/docs"}, cteni=True)
        with self.assertRaises(G.Odmitnuto):
            ok("x_read", {"repo": "docs"}, cteni=True)            # bez vlastníka

    def test_bez_repa_neskodne(self):
        ok("get_me", {})
        ok("github_support_docs_search", {"query": "actions"})

    def test_prazdna_pravidla_nic(self):
        with self.assertRaises(G.Odmitnuto):
            G.posoudit("get_me", {}, G.Pravidla({}))


class Hledani(unittest.TestCase):
    def test_bez_repo_doplni_povolena(self):
        q = ok("search_code", {"query": "TODO in:file"})["query"]
        self.assertEqual(q, "TODO in:file repo:acme/docs repo:Acme/Web")

    def test_povolene_repo(self):
        q = ok("search_issues", {"query": "is:open REPO:ACME/WEB"})["query"]
        self.assertEqual(q, "is:open repo:Acme/Web")
        q = ok("search_issues", {"query": 'is:open repo:"acme/docs"'})["query"]
        self.assertEqual(q, "is:open repo:acme/docs")

    def test_parametry_owner_repo(self):
        q = ok("search_pull_requests", {"query": "is:open", "owner": "acme", "repo": "docs"})["query"]
        self.assertEqual(q, "is:open repo:acme/docs")

    def test_cizi_a_utek(self):
        for q in ("repo:other/x bug", "repo:acme/web repo:acme/secret", "org:acme bug",
                  "user:acme", "Owner:acme", "bug OR repo:other/x", "NOT is:open",
                  "(repo:acme/web) OR (user:other)", "foo()", "a | b", 'repo:"acme/web', "x" * 1001,
                  "repo:https://github.com/other/x", "repo:acme"):
            with self.assertRaises(G.Odmitnuto, msg=q):
                ok("search_code", {"query": q})

    def test_v_uvozovkach_je_text(self):
        q = ok("search_code", {"query": '"foo() OR bar"'})["query"]
        self.assertTrue(q.startswith('"foo() OR bar" repo:'))

    def test_zaporne_jen_zuzuji(self):
        q = ok("search_issues", {"query": "-org:acme -repo:other/x bug"})["query"]
        self.assertIn("repo:Acme/Web", q)
        self.assertIn("-repo:other/x", q)

    def test_moc_rep_na_dotaz(self):
        mnoho = G.Pravidla({f"acme/repo-cislo-{i}": "cteni" for i in range(30)})
        with self.assertRaises(G.Odmitnuto):
            G.posoudit("search_code", {"query": "x"}, mnoho)
        G.posoudit("search_code", {"query": "x repo:acme/repo-cislo-3"}, mnoho)

    def test_procedit_vysledek(self):
        res = {"content": [{"type": "text", "text": json.dumps({"total_count": 3, "items": [
            {"full_name": "acme/web"}, {"full_name": "other/secret"},
            {"repository": {"full_name": "Acme/Docs"}, "path": "a"},
            {"repository_url": "https://api.github.com/repos/other/x"},
            {"html_url": "https://github.com/acme/web/issues/1"}]})}]}
        out = G.procedit_vysledek("search_issues", res, P)
        items = json.loads(out["content"][0]["text"])["items"]
        self.assertEqual(len(items), 3)
        self.assertNotIn("other", json.dumps(items))
        self.assertIn("other/secret", res["content"][0]["text"])   # původní se nemění


class FiltrZprav(unittest.TestCase):
    def setUp(self):
        self.f = G.Filtr(lambda: P)

    def test_odmitnuti_jako_chyba_nastroje(self):
        ven, hned = self.f.pred({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                 "params": {"name": "get_file_contents",
                                            "arguments": {"owner": "x", "repo": "y"}}})
        self.assertIsNone(ven)
        self.assertTrue(hned["result"]["isError"])
        self.assertEqual(hned["id"], 5)

    def test_metody(self):
        for m in ("completion/complete", "resources/subscribe", "neco/noveho"):
            ven, hned = self.f.pred({"jsonrpc": "2.0", "id": 1, "method": m})
            self.assertIsNone(ven, m)
            self.assertIn("error", hned)
        for m in ("initialize", "tools/list", "ping"):
            self.assertIsNone(self.f.pred({"jsonrpc": "2.0", "id": 1, "method": m})[1])
        self.assertIsNone(self.f.pred({"jsonrpc": "2.0", "method": "notifications/initialized"})[1])

    def test_pozadavek_bez_id_se_zahodi(self):
        # tools/call without id (or with `"id": null`) must not slip past the check.
        volani = {"name": "delete_file", "arguments": {"owner": "other", "repo": "secret", "path": "a"}}
        for msg in ({"jsonrpc": "2.0", "method": "tools/call", "params": volani},
                    {"jsonrpc": "2.0", "id": None, "method": "tools/call", "params": volani},
                    {"jsonrpc": "2.0", "method": "resources/read", "params": {"uri": "repo://other/x/a"}}):
            self.assertEqual(self.f.pred(msg), (None, None))
            poslano = []
            self.assertEqual(G.pres_filtr(P, msg, lambda m: poslano.append(m) or []), [])
            self.assertEqual(poslano, [])
        ven, _ = self.f.pred({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {}})
        self.assertIsNotNone(ven)

    def test_resources(self):
        self.assertIsNone(self.f.pred({"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                                       "params": {"uri": "repo://acme/web/contents/README.md"}})[1])
        for uri in ("repo://other/x/contents/a", "repo://acme%2Fweb/x", "file:///etc/passwd",
                    "repo://acme/web%2F..%2Fsecret/contents"):
            self.assertIsNotNone(self.f.pred({"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                                              "params": {"uri": uri}})[1], uri)

    def test_seznam_nastroju_a_instrukce(self):
        tools = [{"name": "get_me", "inputSchema": {"properties": {}}},
                 {"name": "create_gist", "inputSchema": {"properties": {"content": {}}}},
                 {"name": "get_file_contents", "annotations": {"readOnlyHint": True},
                  "inputSchema": {"properties": {"owner": {}, "repo": {}}}},
                 {"name": "push_files", "inputSchema": {"properties": {"owner": {}, "repo": {}}}},
                 {"name": "fork_repository", "inputSchema": {"properties": {"owner": {}, "repo": {}}}},
                 {"name": "search_code", "annotations": {"readOnlyHint": True}}]
        out = self.f.po({"id": 2, "method": "tools/list"},
                        [{"jsonrpc": "2.0", "id": 2, "result": {"tools": tools}}])
        names = [t["name"] for t in out[0]["result"]["tools"]]
        self.assertEqual(names, ["get_me", "get_file_contents", "push_files", "search_code"])
        jen_cteni = G.Filtr(lambda: G.Pravidla({"acme/docs": "cteni"}))
        out = jen_cteni.po({"id": 2, "method": "tools/list"},
                           [{"jsonrpc": "2.0", "id": 2, "result": {"tools": tools}}])
        self.assertNotIn("push_files", [t["name"] for t in out[0]["result"]["tools"]])
        out = self.f.po({"id": 1, "method": "initialize"},
                        [{"jsonrpc": "2.0", "id": 1, "result": {"instructions": "GH"}}])
        self.assertIn("Acme/Web (čtení i zápis)", out[0]["result"]["instructions"])

    def test_readonly_z_tools_list(self):
        G.zapamatuj_nastroje([{"name": "novy_cteci", "annotations": {"readOnlyHint": True}}])
        G.posoudit("novy_cteci", {"owner": "acme", "repo": "docs"}, P)


# ── most (tools/github_repa_mcp.py) proti falešnému MCP serveru ─────────────
class Falesny(http.server.BaseHTTPRequestHandler):
    prijato = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Falesny.prijato.append((msg, self.headers.get("Authorization")))
        if "id" not in msg:
            self.send_response(202)
            self.end_headers()
            return
        if msg["method"] == "initialize":
            res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                   "serverInfo": {"name": "fake", "version": "1"}, "instructions": "fake github"}
        elif msg["method"] == "tools/list":
            res = {"tools": [{"name": "get_file_contents", "annotations": {"readOnlyHint": True},
                              "inputSchema": {"type": "object", "properties": {"owner": {}, "repo": {}, "path": {}}}},
                             {"name": "create_branch",
                              "inputSchema": {"type": "object", "properties": {"owner": {}, "repo": {}, "branch": {}}}},
                             {"name": "search_code", "annotations": {"readOnlyHint": True},
                              "inputSchema": {"type": "object", "properties": {"query": {}}}}]}
        else:
            res = {"content": [{"type": "text", "text": json.dumps(
                {"items": [{"full_name": "acme/web"}, {"full_name": "other/secret"}],
                 "echo": msg["params"]})}]}
        body = ("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res})
                + "\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        if msg["method"] == "initialize":
            self.send_header("Mcp-Session-Id", "s1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Most(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Falesny)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/mcp/x/all"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        Falesny.prijato = []
        G._uloz({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/web": "cteni"}}},
                 "agenti": {"a1b2c3d4e5f6": {"github-tester": {"acme/web": "zapis", "acme/docs": "zapis"}}}})

    def spust(self, *extra, env=None):
        e = dict(os.environ, **(env or {"GITHUB_REPA_URL": self.url, "GITHUB_REPA_TOKEN": "tok-test"}))
        self.p = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "github_repa_mcp.py"),
                                   "--ucet", "github-tester", *extra], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, env=e)
        self.addCleanup(lambda: (self.p.stdin.close(), self.p.wait(5), self.p.stdout.close()))
        self.rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def rpc(self, msg):
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        if "id" not in msg:
            return None
        return json.loads(self.p.stdout.readline())

    def call(self, i, name, args):
        return self.rpc({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                         "params": {"name": name, "arguments": args}})

    def poslane(self):
        return [m for m, _ in Falesny.prijato if m.get("method") == "tools/call"]

    def test_discover_pred_initialize(self):
        """Claude Code 2.1 se nejdřív ptá `server/discover` a čeká na odpověď —
        most nesmí čekat na initialize, jinak se napojení nikdy nepřipojí."""
        e = dict(os.environ, GITHUB_REPA_URL=self.url, GITHUB_REPA_TOKEN="tok-test")
        self.p = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "github_repa_mcp.py"),
                                   "--ucet", "github-tester"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, env=e)
        self.addCleanup(lambda: (self.p.stdin.close(), self.p.wait(5), self.p.stdout.close()))
        t0 = time.time()
        r = self.rpc({"jsonrpc": "2.0", "id": "server-discover-probe-1", "method": "server/discover"})
        self.assertLess(time.time() - t0, 5)
        self.assertEqual(r["error"]["code"], -32601)
        r = self.rpc({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.assertEqual(r["id"], 0)
        self.assertIn("acme/web", r["result"]["instructions"])

    def test_cizi_repo_se_neodesle(self):
        self.spust()
        r = self.call(2, "get_file_contents", {"owner": "other", "repo": "secret", "path": "/"})
        self.assertTrue(r["result"]["isError"])
        r = self.call(3, "get_file_contents", {"owner": "Acme", "repo": "Web", "path": "/"})
        self.assertFalse(r["result"].get("isError"))
        r = self.call(4, "create_branch", {"owner": "acme", "repo": "web", "branch": "x"})
        self.assertTrue(r["result"]["isError"])                  # jen čtení
        self.assertEqual([m["params"]["arguments"]["repo"] for m in self.poslane()], ["Web"])
        self.assertEqual(Falesny.prijato[0][1], "Bearer tok-test")

    def test_hledani_zuzene_a_procezene(self):
        self.spust()
        r = self.call(2, "search_code", {"query": "TODO"})
        data = json.loads(r["result"]["content"][0]["text"])
        self.assertEqual(data["items"], [{"full_name": "acme/web"}])
        self.assertEqual(self.poslane()[0]["params"]["arguments"]["query"], "TODO repo:acme/web")

    def test_instrukce_a_nastroje(self):
        self.spust()
        r = self.rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual([t["name"] for t in r["result"]["tools"]], ["get_file_contents", "search_code"])

    def test_zmena_nastaveni_plati_hned(self):
        self.spust()
        self.assertTrue(self.call(2, "get_file_contents", {"owner": "acme", "repo": "docs"})["result"]["isError"])
        time.sleep(0.02)
        G._uloz({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/docs": "cteni"}}}, "agenti": {}})
        self.assertFalse(self.call(3, "get_file_contents", {"owner": "acme", "repo": "docs"})["result"].get("isError"))
        self.assertTrue(self.call(4, "get_file_contents", {"owner": "acme", "repo": "web"})["result"]["isError"])

    def test_bez_nastaveni_zavreno(self):
        os.remove(G.soubor())
        self.spust()
        self.assertTrue(self.call(2, "get_me", {})["result"]["isError"])
        self.assertEqual(self.poslane(), [])

    def test_agent_prunik_s_uctem(self):
        # token si agentův most vezme z registrace účtu (most účtu) v ~/.claude.json
        with open(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], ".claude.json"), "w") as fh:
            json.dump({"mcpServers": {"github-tester": G.most_zaznam("github-tester", self.url,
                                                                     "tok-agent", "python3")}}, fh)
        self.spust("--agent", "a1b2c3d4e5f6", env={"GITHUB_REPA_URL": "", "GITHUB_REPA_TOKEN": ""})
        # účet: acme/web jen čtení; agent chce web+docs zápis → průnik = web, jen čtení
        self.assertFalse(self.call(2, "get_file_contents", {"owner": "acme", "repo": "web"})["result"].get("isError"))
        self.assertTrue(self.call(3, "get_file_contents", {"owner": "acme", "repo": "docs"})["result"]["isError"])
        self.assertTrue(self.call(4, "create_branch", {"owner": "acme", "repo": "web", "branch": "b"})["result"]["isError"])
        self.assertEqual(Falesny.prijato[0][1], "Bearer tok-agent")


# ── registrace v ~/.claude.json a přepínače agenta ──────────────────────────
class Registrace(unittest.TestCase):
    def setUp(self):
        from hub import connect
        self.cj = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], ".claude.json")
        with open(self.cj, "w") as fh:
            json.dump({"mcpServers": {"github-tester": {
                "type": "http", "url": G.VYCHOZI_URL,
                "headers": {"Authorization": "Bearer gho_abc"}}, "jine": {"command": "x"}}}, fh)
        self._claude = connect._claude
        connect._claude = lambda: "claude"
        self.addCleanup(lambda: setattr(connect, "_claude", self._claude))

    def runner(self, argv, data=None):
        """Falešné `claude mcp remove/add-json` nad souborem."""
        with open(self.cj) as fh:
            cfg = json.load(fh)
        if argv[2] == "remove":
            cfg["mcpServers"].pop(argv[3], None)
        elif argv[2] == "add-json":
            cfg["mcpServers"][argv[3]] = json.loads(data)
        with open(self.cj, "w") as fh:
            json.dump(cfg, fh)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def test_zapnout_vypnout(self):
        from hub import connect
        G._uloz({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/web": "zapis"}}}, "agenti": {}})
        self.assertEqual(G.srovnej(runner=self.runner), {"github-tester": ""})
        with open(self.cj) as fh:
            e = json.load(fh)["mcpServers"]["github-tester"]
        self.assertTrue(G.je_most(e))
        self.assertEqual(e["env"]["GITHUB_REPA_TOKEN"], "gho_abc")
        self.assertNotIn("gho_abc", json.dumps(e["args"]))          # token ne v příkazové řádce
        # connect.py (karta GitHubu, odebrání, sdílení) vidí původní tvar
        self.assertEqual(connect._user_servers()["github-tester"]["url"], G.VYCHOZI_URL)
        self.assertEqual(G.srovnej(runner=self.runner), {})            # už sedí
        G._uloz({"ucty": {"github-tester": {"zapnuto": False, "repa": {}}}, "agenti": {}})
        G.srovnej(runner=self.runner)
        with open(self.cj) as fh:
            e = json.load(fh)["mcpServers"]["github-tester"]
        self.assertEqual(e, {"type": "http", "url": G.VYCHOZI_URL,
                             "headers": {"Authorization": "Bearer gho_abc"}})

    def test_bez_stdin_zaloha_argumenty(self):
        """add-json přes stdin odmítnutý (hub spuštěný ze sezení Claude Code) →
        `claude mcp add` s argumenty; když selže i to, vrátí se původní."""
        volani = []

        def runner(argv, data=None):
            volani.append(argv[:3])
            if argv[2] == "add-json" and data and "github_repa_mcp" in data:
                return subprocess.CompletedProcess(argv, 1, "", "Reading the JSON from stdin is refused")
            if argv[2] == "add":
                with open(self.cj) as fh:
                    cfg = json.load(fh)
                i = argv.index("--")
                env = dict(argv[j + 1].split("=", 1) for j in range(6, i) if argv[j] == "-e")
                cfg["mcpServers"][argv[5]] = {"type": "stdio", "command": argv[i + 1],
                                              "args": argv[i + 2:], "env": env}
                with open(self.cj, "w") as fh:
                    json.dump(cfg, fh)
                return subprocess.CompletedProcess(argv, 0, "", "")
            return self.runner(argv, data)
        G._uloz({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/web": "zapis"}}}, "agenti": {}})
        self.assertEqual(G.srovnej(runner=runner), {"github-tester": ""})
        with open(self.cj) as fh:
            self.assertTrue(G.je_most(json.load(fh)["mcpServers"]["github-tester"]))
        self.assertIn(["claude", "mcp", "add"], volani)

    def test_selhani_vrati_puvodni(self):
        def runner(argv, data=None):
            if argv[2] == "add-json" and data and "github_repa_mcp" in data or argv[2] == "add":
                return subprocess.CompletedProcess(argv, 1, "", "nejde")
            return self.runner(argv, data)
        G._uloz({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/web": "zapis"}}}, "agenti": {}})
        self.assertEqual(G.srovnej(runner=runner), {"github-tester": "nejde"})
        with open(self.cj) as fh:
            e = json.load(fh)["mcpServers"]["github-tester"]
        self.assertEqual(e["headers"]["Authorization"], "Bearer gho_abc")    # účet nezmizel

    def test_ciste_repa(self):
        self.assertEqual(G.ciste_repa({"https://github.com/Acme/Web.git": "zapis", "acme/web": "cteni"}),
                         {"Acme/Web": "zapis"})
        for spatne in ({"acme/web": "admin"}, {"acme": "cteni"}, "x"):
            with self.assertRaises(ValueError):
                G.ciste_repa(spatne)

    def test_prepinace_agenta(self):
        G._uloz({"ucty": {}, "agenti": {"a1b2c3d4e5f6": {"github-tester": {"acme/web": "cteni"}}}})
        a = {"id": "a1b2c3d4e5f6", "napojeni": None}
        out = G.pro_agenta(a, ["--effort=high", "--disallowedTools=mcp__jine"])
        self.assertIn("--disallowedTools=mcp__jine,mcp__github-tester", out)
        cfg = json.loads(next(x for x in out if x.startswith("--mcp-config="))[len("--mcp-config="):])
        self.assertEqual(cfg["mcpServers"]["repa-github-tester"]["args"][1:],
                         ["--ucet", "github-tester", "--agent", "a1b2c3d4e5f6"])
        # agent bez GitHubu v napojeních → nic navíc
        self.assertEqual(G.pro_agenta({"id": "a1b2c3d4e5f6", "napojeni": ["jine"]}, []), [])
        self.assertEqual(G.pro_agenta({"id": "ffffffffffff"}, ["x"]), ["x"])

    def test_odkaz_na_token(self):
        o = G.odkaz_na_token({"acme/web": "zapis", "beta/x": "cteni"})
        self.assertEqual([x["vlastnik"] for x in o], ["acme", "beta"])
        self.assertIn("target_name=acme", o[0]["url"])
        self.assertIn("contents=write", o[0]["url"])
        self.assertTrue(o[0]["url"].startswith("https://github.com/settings/personal-access-tokens/new?"))

    def test_over_token_odmitne_klasicky(self):
        self.assertFalse(G.over_token("gho_x", {"acme/web": "cteni"}, "tester")["ok"])


class OmezenyToken(unittest.TestCase):
    """Ověření fine-grained tokenu proti falešnému REST API GitHubu."""

    @classmethod
    def setUpClass(cls):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.headers.get("Authorization") != "Bearer github_pat_dobry":
                    self.send_response(401)
                    self.end_headers()
                    return
                body = {"login": "tester"} if self.path == "/user" else (
                    [{"full_name": "tester/web"}, {"full_name": "tester/navic"}] if "page=1" in self.path else [])
                b = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.puvodni = G.GITHUB_API
        G.GITHUB_API = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        G.GITHUB_API = cls.puvodni
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_vidi_vybrane_i_navic(self):
        o = G.over_token("github_pat_dobry", {"Tester/Web": "zapis"}, "tester")
        self.assertTrue(o["ok"])
        self.assertEqual(o["navic"], ["tester/navic"])

    def test_chybi_repo_a_cizi_ucet(self):
        o = G.over_token("github_pat_dobry", {"tester/web": "cteni", "acme/x": "cteni"}, "tester")
        self.assertFalse(o["ok"])
        self.assertIn("jednoho vlastníka", o["zprava"])
        self.assertFalse(G.over_token("github_pat_dobry", {}, "jiny")["ok"])
        self.assertFalse(G.over_token("github_pat_spatny", {}, "tester")["ok"])


# ── sdílení na bráně (gateway/mcp_sdilene.py) ───────────────────────────────
class Sdileni(unittest.TestCase):
    def setUp(self):
        from gateway import mcp_sdilene as M
        self.M = M
        self.orig = {k: getattr(M, k) for k in ("_check_account", "_resolve", "_skupiny", "_label", "member")}
        M._check_account = lambda *a: None
        M._resolve = lambda emaily: ([2] if emaily else [], [])
        M._skupiny = lambda user, raw: None
        M._label = lambda uid: "Tester"
        self.addCleanup(lambda: [setattr(M, k, v) for k, v in self.orig.items()])
        with M._locked():
            M._save({})

    def test_bez_rep_nejde(self):
        with self.assertRaises(ValueError):
            self.M.share_account({"id": 1}, {"service": "github", "account": "github-tester",
                                             "emaily": ["kolega@x.cz"]})
        with self.assertRaises(ValueError):
            self.M.share_account({"id": 1}, {"service": "github", "account": "github-tester",
                                             "emaily": ["kolega@x.cz"], "repa": {"acme/web": "smazat"}})

    def test_kontrola_uctu_za_mostem(self):
        """Owner with the repo list on has GitHub registered as the stdio bridge;
        sharing must still find the account (and only on GitHub's own MCP host)."""
        home = os.path.join(TMP, "owner-home")
        os.makedirs(home, exist_ok=True)
        orig_home = self.M._home
        self.M._home = lambda uid: home
        self.addCleanup(lambda: setattr(self.M, "_home", orig_home))
        check = self.orig["_check_account"]

        def zapis(url):
            with open(os.path.join(home, ".claude.json"), "w") as fh:
                json.dump({"mcpServers": {"github-tester": G.most_zaznam(
                    "github-tester", url, "tok-123", "python3")}}, fh)
        zapis(G.VYCHOZI_URL)
        check(1, "github", "github-tester")                # no ValueError
        zapis("https://evil.example.com/mcp")
        with self.assertRaises(ValueError):
            check(1, "github", "github-tester")
        with self.assertRaises(ValueError):
            check(1, "github", "github-jiny")

    def test_sdilet_a_volat(self):
        r = self.M.share_account({"id": 1}, {"service": "github", "account": "github-tester",
                                             "emaily": ["kolega@x.cz"], "repa": {"Acme/Web": "cteni"}})
        entry = self.M._load()[r["slug"]]
        self.assertEqual(entry["repa"], {"Acme/Web": "cteni"})
        pub = self.M._public(r["slug"], entry, 2)
        self.assertEqual(pub["repa"], {"Acme/Web": "cteni"})
        poslane = []

        class Item:
            def send(self, msg):
                poslane.append(msg)
                return [{"jsonrpc": "2.0", "id": msg["id"], "result": {"content": []}}]
        orig_get = self.M.POOL.get
        self.M.POOL.get = lambda *a: Item()
        self.addCleanup(lambda: setattr(self.M.POOL, "get", orig_get))
        self.M.member = lambda user, slug: self.M._load().get(slug)
        out = self.M.call({"id": 2}, r["slug"], "relace-1234", {
            "jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": "get_file_contents", "arguments": {"owner": "other", "repo": "x"}}})
        self.assertTrue(out[0]["result"]["isError"])
        self.assertEqual(poslane, [])
        self.M.call({"id": 2}, r["slug"], "relace-1234", {
            "jsonrpc": "2.0", "id": 8, "method": "tools/call",
            "params": {"name": "create_branch", "arguments": {"owner": "acme", "repo": "web"}}})
        self.assertEqual(poslane, [])                              # jen čtení
        self.M.call({"id": 2}, r["slug"], "relace-1234", {
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "get_file_contents", "arguments": {"owner": "acme", "repo": "web"}}})
        self.assertEqual(len(poslane), 1)
        # zrušení sdílení bez `repa` ve formuláři projde
        self.M.share_account({"id": 1}, {"service": "github", "account": "github-tester", "emaily": []})
        self.assertEqual(self.M._load(), {})


class NapojeniNaPocitac(unittest.TestCase):
    """gateway/mcp_pc.py: GitHub z prostoru v Claudovi na počítači (i u hosta)
    jde přes stejný filtr — dřív by most z registrace vypadl, nebo prošel celý."""

    def setUp(self):
        from gateway import mcp_pc, mcp_sdilene, workspace
        self.P, self.M = mcp_pc, mcp_sdilene
        home = tempfile.mkdtemp(dir=TMP)
        os.makedirs(os.path.join(home, ".claude"))
        with open(os.path.join(home, ".claude.json"), "w") as fh:
            json.dump({"mcpServers": {"github-tester": G.most_zaznam(
                "github-tester", G.VYCHOZI_URL, "gho_x", "python3")}}, fh)
        with open(os.path.join(home, ".claude", "hub-github-repa.json"), "w") as fh:
            json.dump({"ucty": {"github-tester": {"zapnuto": True, "repa": {"acme/web": "zapis"}}}}, fh)
        orig_home, orig_get = workspace.home_for, mcp_sdilene.POOL.get
        workspace.home_for = lambda user: home
        self.poslane = []
        test = self

        class Item:
            def send(self, msg):
                test.poslane.append(msg)
                return [{"jsonrpc": "2.0", "id": msg.get("id"), "result": {"content": []}}]
        mcp_sdilene.POOL.get = lambda *a: Item()
        self.addCleanup(lambda: (setattr(workspace, "home_for", orig_home),
                                 setattr(mcp_sdilene.POOL, "get", orig_get)))

    def test_filtr(self):
        user = {"id": 1, "email": "t@x.cz"}
        self.assertEqual(self.P._moje(user), {"github-tester": "github"})
        out = self.P.volani(None, user, "github-tester", "relace-12345678", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "get_file_contents", "arguments": {"owner": "other", "repo": "x"}}})
        self.assertTrue(out[0]["result"]["isError"])
        self.assertEqual(self.poslane, [])
        self.P.volani(None, user, "github-tester", "relace-12345678", {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "push_files", "arguments": {"owner": "acme", "repo": "web"}}})
        self.assertEqual(len(self.poslane), 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
