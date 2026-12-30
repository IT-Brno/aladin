"""Sdílený chat: k čemu se ostatní dostanou (hub/sdileni.py, tools/sdileni_hook.py),
heslo a platnost odkazu (gateway/relace.py) a veřejná stránka proti běžící bráně.

Brána běží v tomhle procesu na náhodném portu na loopbacku, s dočasnou složkou.

    python3 tools/test_sdileni.py
"""
import atexit
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = os.path.realpath(tempfile.mkdtemp(prefix="hub-sdileni-"))
atexit.register(shutil.rmtree, TMP, True)
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(TMP, "claude")
os.environ.pop("HUB_TAB", None)
for d in ("gateway", "claude", "projekt", "Trezor", "Druhy"):
    os.makedirs(os.path.join(TMP, d), exist_ok=True)

from gateway import relace, server, shared, workspace, zrcadlo  # noqa: E402
from gateway.accounts import Accounts  # noqa: E402
from gateway import mcp  # noqa: E402
from hub import cteni, fronta as fronta_zprav, kontext_soubory, mcp_tools, sdileni  # noqa: E402

CHAT = "11111111-2222-4333-8444-555555555555"
P, T, D = (os.path.join(TMP, x) for x in ("projekt", "Trezor", "Druhy"))
HOST = "Petr · odkaz"


def omez(**k):
    return sdileni.cisti({"slozka": P, "zamcene": [T], **k})


def clovek(text, **k):
    return {"type": "user", "message": {"role": "user", "content": text}, "origin": {"kind": "human"}, **k}


def fronta(text):
    return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": "human"}}}


NASTROJ = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/x"}}]}}
VYSLEDEK = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x"}]}}


def prepis(*radky, cesta=None):
    cesta = cesta or os.path.join(TMP, "p.jsonl")
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    with open(cesta, "w", encoding="utf-8") as fh:
        for r in radky:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    return cesta


class Pravidla(unittest.TestCase):
    def ne(self, o, nastroj, vstup=None, **k):
        return sdileni.proc_ne(o, nastroj, vstup or {}, P, **k)

    def test_prazdne_nepusti_nic_nez_rozhovor(self):
        o = sdileni.cisti({})
        for n in ("Read", "Write", "Bash", "Grep", "Glob", "Skill", "mcp__figma__x", "CronCreate", "SendMessage",
                  "Workflow", "RemoteTrigger", "Neznamy", "ListMcpResourcesTool"):
            self.assertTrue(self.ne(o, n, {"file_path": P + "/a", "command": "ls"}), n)
        for n in ("TodoWrite", "WebSearch", "Agent", "AskUserQuestion", "ToolSearch"):
            self.assertEqual(self.ne(o, n), "", n)
        self.assertTrue(self.ne(o, "Agent", {"isolation": "remote"}))

    def test_mcp_a_skilly(self):
        o = omez(mcp=["figma", "claude_ai_BB"], skilly=["deploy", "figma:figma-use"])
        self.assertEqual(self.ne(o, "mcp__figma__get"), "")
        self.assertEqual(self.ne(o, "mcp__claude_ai_BB__x"), "")
        self.assertTrue(self.ne(o, "mcp__figma-druha__get"))
        self.assertTrue(self.ne(o, "mcp__figmax__get"))
        self.assertEqual(self.ne(o, "ReadMcpResourceTool", {"server": "claude.ai BB"}), "")
        self.assertEqual(self.ne(o, "Skill", {"skill": "figma:figma-use"}), "")
        self.assertTrue(self.ne(o, "Skill", {"skill": "faktury"}))

    def test_soubory(self):
        cist, psat = omez(soubory="cist"), omez(soubory="psat")
        self.assertEqual(self.ne(cist, "Read", {"file_path": P + "/a.txt"}), "")
        self.assertEqual(self.ne(cist, "Read", {"file_path": "a.txt"}), "")
        self.assertTrue(self.ne(cist, "Write", {"file_path": P + "/a.txt"}))
        self.assertEqual(self.ne(psat, "Edit", {"file_path": P + "/a.txt"}), "")
        for c in (P + "/../Trezor/a.md", T + "/a.md", P + "x/a", "/etc/passwd", P + "/.claude/x", P + "/sub/.ssh/id"):
            self.assertTrue(self.ne(psat, "Read", {"file_path": c}), c)
        self.assertEqual(self.ne(cist, "Glob", {"pattern": "**/*.md"}), "")
        for v in ("/etc/*", "~/x/*", "../Trezor/*"):
            self.assertTrue(self.ne(cist, "Glob", {"pattern": v}), v)

    def test_odkaz_ven_ze_slozky(self):
        most = os.path.join(P, "most")
        if not os.path.islink(most):
            os.symlink(T, most)
        self.assertTrue(self.ne(omez(soubory="cist"), "Read", {"file_path": most + "/a.md"}))

    def test_domovska_slozka_neotevre_trezor(self):
        o = omez(slozka=TMP, soubory="cist")
        self.assertTrue(self.ne(o, "Read", {"file_path": T + "/a.md"}))
        self.assertTrue(self.ne(o, "Grep", {"pattern": "heslo", "path": TMP}), "hledání shora by trezor prošlo")
        self.assertEqual(self.ne(o, "Read", {"file_path": D + "/a.md"}), "")
        self.assertTrue(self.ne(o, "Read", {"file_path": D + "/a.md"}, navic=[D]))

    def test_obsidian_jen_cteni(self):
        o = omez(obsidian=[T], soubory="psat")
        self.assertEqual(self.ne(o, "Read", {"file_path": T + "/a.md"}), "")
        self.assertTrue(self.ne(o, "Write", {"file_path": T + "/a.md"}))
        self.assertTrue(self.ne(o, "Read", {"file_path": D + "/a.md"}))

    def test_vlastni_priloha_projde(self):
        obr = "/home/x/.claude/hub-images/a.png"
        self.assertTrue(self.ne(sdileni.cisti({}), "Read", {"file_path": obr}))
        self.assertEqual(self.ne(sdileni.cisti({}), "Read", {"file_path": obr}, prilohy=[obr]), "")

    def test_zminka_souboru(self):
        t = sdileni.text_od_ciziho("@~/a.md a (@/etc/x) petr@firma.cz")
        self.assertEqual(t, "@\u2060~/a.md a (@\u2060/etc/x) petr@firma.cz")


class KdoPise(unittest.TestCase):
    def tah(self, *radky):
        return sdileni.cizi_tah(prepis(*radky), [HOST])

    def test_tah(self):
        host, ja = clovek("[" + HOST + "] udělej to"), clovek("díky")
        self.assertTrue(self.tah(ja, host, NASTROJ, VYSLEDEK))
        self.assertFalse(self.tah(host, NASTROJ, VYSLEDEK, ja, NASTROJ, VYSLEDEK))
        self.assertTrue(self.tah(ja, NASTROJ, fronta("[" + HOST + "] a ještě"), VYSLEDEK), "připsal do mého tahu")
        self.assertTrue(self.tah(host, NASTROJ, fronta("díky"), VYSLEDEK), "moje poznámka cizí tah neodemkne")
        self.assertTrue(self.tah(clovek("první\n[" + HOST + "] druhá")), "spojené zprávy z fronty")
        self.assertFalse(self.tah(clovek("[Tabule] nakresli")))

    def test_co_tah_nezacina(self):
        host = clovek("[" + HOST + "] udělej to")
        for e in (clovek("<task-notification>x</task-notification>", origin={"kind": "task-notification"}),
                  clovek("shrnutí", isCompactSummary=True), clovek("meta", isMeta=True), clovek("ag", isSidechain=True),
                  clovek("[Request interrupted by user]")):
            self.assertTrue(self.tah(host, NASTROJ, e, VYSLEDEK), e)
        self.assertTrue(self.tah(host, clovek("<command-name>/model</command-name>", origin=None),
                                 clovek("<local-command-stdout>Set</local-command-stdout>", origin=None), VYSLEDEK))
        self.assertFalse(self.tah(host, clovek("<command-name>/push</command-name>", origin=None), NASTROJ))

    def test_neznamo_je_cizi(self):
        self.assertTrue(sdileni.cizi_tah(os.path.join(TMP, "neni.jsonl"), [HOST]))
        self.assertTrue(self.tah(NASTROJ))

    def test_dlouhy_prepis(self):
        vypln = {"type": "assistant", "message": {"content": "x" * 5000}}
        self.assertTrue(self.tah(clovek("[" + HOST + "] a"), *[vypln] * 200))


class Hook(unittest.TestCase):
    def setUp(self):
        self.d = os.path.join(TMP, "claude", "hub-sdileni")
        for f in os.listdir(self.d) if os.path.isdir(self.d) else ():
            os.remove(os.path.join(self.d, f))

    def pust(self, vstup, *args, tag=""):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "sdileni_hook.py"), *args], text=True,
                           input=json.dumps({"session_id": CHAT, "cwd": P, **vstup}), capture_output=True,
                           env={**os.environ, "HUB_TAB": tag})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None

    def test_nastroj(self):
        p = prepis(clovek("[" + HOST + "] čti"))
        bash = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "transcript_path": p}
        self.assertIsNone(self.pust(bash), "chat bez omezení")
        sdileni.zapis(CHAT, "1:7", omez(), HOST, P)
        self.assertEqual(self.pust(bash)["permissionDecision"], "deny")
        # Claude Code umí číslo chatu změnit — pak se pozná podle tabu.
        self.assertEqual(self.pust({**bash, "session_id": "jine-cislo"}, tag="1:7")["permissionDecision"], "deny")
        self.assertIsNone(self.pust({**bash, "transcript_path": prepis(clovek("moje"))}))

    def test_chyba_neodemkne(self):
        sdileni.zapis(CHAT, "", omez(prikazy=True), HOST, P)
        with open(os.path.join(self.d, CHAT + ".json"), "w") as fh:
            fh.write("{rozbité")
        self.assertEqual(self.pust({"tool_name": "Bash", "transcript_path": prepis(clovek("moje"))})["permissionDecision"], "deny")

    def test_pomocny_agent_drzi_sveho_zadavatele(self):
        sdileni.zapis(CHAT, "", omez(), HOST, P)
        hl = prepis(clovek("[" + HOST + "] čti"), cesta=os.path.join(TMP, "s", CHAT + ".jsonl"))
        v = {"tool_name": "Bash", "agent_id": "a1", "transcript_path": os.path.join(TMP, "s", CHAT, "subagents", "agent-a1.jsonl")}
        self.assertEqual(self.pust(v)["permissionDecision"], "deny")
        prepis(clovek("moje"), cesta=hl)
        self.assertEqual(self.pust(v)["permissionDecision"], "deny", "agent hosta neodemkne moje další zpráva")
        self.assertIsNone(self.pust({**v, "agent_id": "a2"}))
        prepis(clovek("[" + HOST + "] čti"), cesta=hl)
        self.assertIsNone(self.pust({**v, "agent_id": "a2"}), "můj agent dodělá i když mezitím píše host")

    def test_pokyn(self):
        sdileni.zapis(CHAT, "", omez(mcp=["figma"]), HOST, P)
        self.assertIn("figma", self.pust({"prompt": "[" + HOST + "] ahoj"}, "--zprava")["additionalContext"])
        self.assertEqual(self.pust({"prompt": "ahoj"}, "--zprava")["additionalContext"], sdileni.POKYN_MAJITEL)

    def test_bez_omezeni_uvolni_jen_jeho(self):
        sdileni.zapis(CHAT, "", omez(), HOST, P)
        sdileni.zapis(CHAT, "", omez(), "Eva", P)
        sdileni.zapis(CHAT, "", None, HOST, P)
        self.assertEqual(sdileni.nacti(CHAT)["kdo"], ["Eva"])

    def test_prepinace_tabu(self):
        nast = json.loads(kontext_soubory.s_hookem([], P)[-1][len("--settings="):])["hooks"]
        self.assertTrue(any(h["matcher"] == "*" and "sdileni_hook.py" in h["hooks"][0]["command"] for h in nast["PreToolUse"]))
        self.assertTrue(any("--zprava" in h["hooks"][0]["command"] for h in nast["UserPromptSubmit"]))


class Doruceni(unittest.TestCase):
    def test_poslat(self):
        s = mock.Mock(exited=False, chat_id=CHAT, path=P, straz=True)
        s.id = 3
        with mock.patch.object(mcp_tools, "_relace_session", return_value=s), mock.patch("threading.Timer"):
            mcp_tools.sdilet_poslat_omezene({"chat": CHAT, "text": "co je v @/etc/x", "kdo": HOST, "omezeni": omez()})
            self.assertEqual(s.write.call_args[0][0].decode(), "[" + HOST + "] co je v @\u2060/etc/x")
            self.assertEqual(sdileni.nacti(CHAT)["omezeni"]["slozka"], P)
            s.straz, s.write = False, mock.Mock()
            with self.assertRaises(mcp_tools.ToolError):
                mcp_tools.sdilet_poslat_omezene({"chat": CHAT, "text": "x", "kdo": HOST, "omezeni": omez()})
            with self.assertRaises(mcp_tools.ToolError):
                mcp_tools.sdilet_poslat_omezene({"chat": CHAT, "text": "x", "kdo": HOST})
            s.write.assert_not_called()


class SpiciChat(unittest.TestCase):
    def test_souhrn_po_zhusteni_neni_prace(self):
        """Zhuštění v nečinnosti nesmí zdržet frontu zpráv ani hlásit „Claude pracuje“."""
        p = prepis(clovek("ahoj"), {"type": "user", "isCompactSummary": True, "message": {"content": "Souhrn."}})
        os.utime(p, (time.time() - 60,) * 2)
        self.assertFalse(fronta_zprav._pracuje(p))
        self.assertFalse(mcp_tools._pracuje(p))

    def test_prave_otevreny_chat_jde_pres_frontu(self):
        s = mock.Mock(exited=False, chat_id=CHAT, path=P, uspany=False, started=time.time(), _pripraven_at=0.0)
        s.id = 3
        with mock.patch.object(mcp_tools, "_relace_session", return_value=s), mock.patch.object(fronta_zprav, "pridej") as pridej:
            self.assertTrue(mcp_tools.sdilet_poslat({"chat": CHAT, "text": "ahoj", "kdo": "Petr"})["ve_fronte"])
        pridej.assert_called_once_with(CHAT, "[Petr] ahoj", "")
        s.write.assert_not_called()

    def test_zavreny_chat_se_pred_zapisem_otevre(self):
        volani = []

        def hub(_h, _u, nastroj, _args, timeout=0):
            volani.append(nastroj)
            if volani == ["sdilet_poslat"]:
                raise mcp.ToolError("Majitel má chat zavřený — zpráva by nikam nedošla.")
            return {"odeslano": True}
        with mock.patch.object(mcp, "_hub_call", hub), mock.patch("time.sleep"):
            server.Handler._volat_sdileny(None, {}, {"chat": CHAT}, "sdilet_poslat", {})
        self.assertEqual(volani, ["sdilet_poslat", "sdilet_otevrit", "sdilet_poslat"])


class Skryte(unittest.TestCase):
    def test_kroky(self):
        def nastroj(i, name, **v):
            return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": v}]}}

        def vysl(i):
            return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "OBSAH-" + i}]}}
        p = prepis(nastroj("a", "Read", file_path=T + "/t.md"), vysl("a"), nastroj("b", "Read", file_path=P + "/i.txt"), vysl("b"),
                   nastroj("c", "mcp__figma__get", x="TAJNE"), vysl("c"), nastroj("d", "Bash", command="cat TAJNE"), vysl("d"), vysl("z"))
        bloky = cteni.read(p)["blocks"]
        self.assertIs(sdileni.skryj(bloky, None, {}), bloky)
        ven = json.dumps(sdileni.skryj(bloky, omez(soubory="cist"), {}), ensure_ascii=False)
        self.assertIn("OBSAH-b", ven)
        self.assertNotIn("zdroj", ven)
        for x in ("OBSAH-a", "OBSAH-c", "OBSAH-d", "OBSAH-z", "TAJNE", "t.md", "figma"):
            self.assertNotIn(x, ven)
        pamet = {}
        sdileni.skryj(bloky[:1], omez(), pamet)
        self.assertEqual(sdileni.skryj(bloky[1:2], omez(), pamet)[0]["detail"], "", "výsledek v dalším čtení")


class Brana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.acc = Accounts(os.path.join(TMP, "gateway", "a.db"))
        cls.acc.add("maja@x.cz", "heslo-heslo-123", "Mája", role="admin")
        cls.maja = cls.acc.get("maja@x.cz")
        shared.ACCOUNTS = cls.acc
        cls.srv = server.Gateway(("127.0.0.1", 0), cls.acc, None)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        prepis(clovek("ahoj"), {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "q", "name": "Bash", "input": {"command": "cat TAJNE"}}, {"type": "text", "text": "Hotovo."}]}},
            cesta=os.path.join(workspace.home_for(cls.maja), ".claude", "projects", "-x", CHAT + ".jsonl"))

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        relace._save({})
        relace._HESLO_POKUSY.clear()
        relace._NOVI_HOSTE.clear()
        relace._HOSTE_TED.clear()
        relace._HOST_POSLAL.clear()

    def dotaz(self, cesta, telo=None, host="a" * 32, **hlavicky):
        """`host` = číslo prohlížeče v cookie; "" = přišel poprvé."""
        t = (telo or {}).get("t") or cesta.rsplit("t=", 1)[-1]
        if host:
            hlavicky["Cookie"] = "; ".join(x for x in (hlavicky.get("Cookie"), f"aladin_h_{t[:8]}={host}") if x)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("POST" if telo is not None else "GET", cesta, json.dumps(telo) if telo is not None else None,
                  {"Content-Type": "application/json", "X-Aladin-Odkaz": "1", **{k.replace("_", "-"): v for k, v in hlavicky.items()}})
        r = c.getresponse()
        data = r.read()
        c.close()
        try:
            return r.status, json.loads(data), r.getheader("Set-Cookie")
        except ValueError:
            return r.status, data.decode(), r.getheader("Set-Cookie")

    def test_heslo(self):
        t = relace.odkaz(self.maja, CHAT, "Tajný název", heslo="jahoda7")["token"]
        with open(relace.REGISTRY, encoding="utf-8") as fh:
            self.assertNotIn("jahoda7", fh.read())
        for cesta, telo in (("/gw/verejne/cteni?t=" + t, None), ("/gw/verejne/soubor?path=/x&t=" + t, None),
                            ("/gw/verejne/poslat", {"t": t, "jmeno": "P", "text": "x"}), ("/gw/verejne/priloha", {"t": t})):
            kod, d, _ = self.dotaz(cesta, telo)
            self.assertEqual((kod, d.get("heslo")), (401, True), cesta)
            self.assertNotIn("Tajný", json.dumps(d, ensure_ascii=False))
            self.assertNotIn("Mája", json.dumps(d, ensure_ascii=False))
        self.assertEqual(self.dotaz("/gw/verejne/heslo", {"t": t, "heslo": "spatne"})[0], 403)
        kod, _, cookie = self.dotaz("/gw/verejne/heslo", {"t": t, "heslo": " jahoda7 "})
        self.assertEqual(kod, 200)
        self.assertIn("HttpOnly", cookie)
        c = cookie.split(";")[0]
        kod, d, _ = self.dotaz("/gw/verejne/cteni?t=" + t, Cookie=c)
        self.assertEqual((kod, d["titulek"]), (200, "Tajný název"))
        # Změna hesla odhlásí všechny, zrušení pustí každého.
        relace.odkaz(self.maja, CHAT, "", heslo="malina9")
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t, Cookie=c)[0], 401)
        relace.odkaz(self.maja, CHAT, "", psat=False)
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t)[0], 401, "jiná změna heslo nesmaže")
        relace.odkaz(self.maja, CHAT, "", heslo="")
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t)[0], 200)

    def test_zkouseni_hesel(self):
        t = relace.odkaz(self.maja, CHAT, "x", heslo="jahoda7")["token"]
        kody = [self.dotaz("/gw/verejne/heslo", {"t": t, "heslo": str(i)})[0] for i in range(9)]
        self.assertEqual(kody, [403] * 8 + [429])
        self.assertEqual(self.dotaz("/gw/verejne/heslo", {"t": t, "heslo": "jahoda7"})[0], 429)
        with self.assertRaises(ValueError):
            relace.odkaz(self.maja, CHAT, "x", heslo="abc")

    def test_platnost_a_novy_odkaz(self):
        t = relace.odkaz(self.maja, CHAT, "x", platnost=60)["token"]
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t)[0], 200)
        rel = relace._load()
        next(iter(rel.values()))["odkaz"]["do"] = time.time() - 1
        relace._save(rel)
        kod, d, _ = self.dotaz("/gw/verejne/cteni?t=" + t)
        self.assertEqual((kod, d["neplati"]), (410, True))
        n = relace.odkaz(self.maja, CHAT, "x", novy=True, platnost=0)["token"]
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t)[0], 404)
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + n)[0], 200)

    def test_omezeni_v_cteni_a_souborech(self):
        t = relace.odkaz(self.maja, CHAT, "x", omezeni={"soubory": "nic"})["token"]
        d = self.dotaz("/gw/verejne/cteni?t=" + t)[1]
        self.assertNotIn("TAJNE", json.dumps(d))
        self.assertIn("Skrytý krok", json.dumps(d, ensure_ascii=False))
        self.assertIn("Hotovo.", json.dumps(d))
        self.assertEqual(self.dotaz("/gw/verejne/soubor?path=/home/x/a.md&t=" + t)[0], 403)
        relace.odkaz(self.maja, CHAT, "x")
        self.assertIsNotNone(next(iter(relace._load().values()))["omezeni"], "změna odkazu omezení nesmaže")
        relace.odkaz(self.maja, CHAT, "x", omezeni=None)
        self.assertIn("TAJNE", json.dumps(self.dotaz("/gw/verejne/cteni?t=" + t)[1]))

    def test_starsi_appka_na_pocitaci(self):
        """Počítač, který omezení neumí, zprávu nedostane; novější ji dostane i s omezením."""
        t = relace.odkaz(self.maja, CHAT, "x", omezeni={})["token"]
        with mock.patch.object(zrcadlo, "drzi_pocitac", return_value=True):
            for umi, ceka in (((), 409), (("omezeni",), 200)):
                zrcadlo.sync(self.maja, "pc", "PC", [], umi=umi)
                data = zrcadlo._nacti(self.maja)
                data["chaty"][CHAT] = {"drzi": "pc", "pocitac": "pc", "radky": 1}
                with mock.patch.object(zrcadlo, "_nacti", return_value=data):
                    kod = self.dotaz("/gw/verejne/poslat", {"t": t, "jmeno": "Petr", "text": "ahoj"})[0]
                self.assertEqual(kod, ceka)
        z = zrcadlo._ZPRAVY[int(self.maja["id"])][-1]
        self.assertEqual((z["kdo"], z["omezeni"]["prikazy"]), (HOST, False))

    def test_lide_a_odkaz_nezavisle(self):
        if not self.acc.get("eva@x.cz"):
            self.acc.add("eva@x.cz", "heslo-heslo-123", "Eva")
        relace.zalozit(self.maja, CHAT, "x", ["eva@x.cz"], omezeni={"mcp": ["figma"]})
        relace.odkaz(self.maja, CHAT, "x")
        eva = self.acc.get("eva@x.cz")
        moje = relace.seznam(self.maja)
        self.assertIn("omezeni", moje["umi"])
        self.assertEqual(moje["moje"][0]["omezeni"]["mcp"], ["figma"])
        videt = relace.seznam(eva)["semnou"][0]
        self.assertFalse({"omezeni", "odkaz"} & set(videt))
        self.assertFalse(videt["kopie"])
        relace.odejit(eva, videt["id"])
        self.assertTrue(relace._load(), "odkaz zůstal")
        relace.odkaz_zrusit(self.maja, videt["id"])
        self.assertFalse(relace._load())

    def hoste(self):
        return relace.seznam(self.maja)["moje"][0]["hoste"]

    def test_kdo_odkaz_otevrel(self):
        t = relace.odkaz(self.maja, CHAT, "Tajný název")["token"]
        cti = "/gw/verejne/cteni?t=" + t
        # Bez čísla prohlížeče se chat neukáže a nic jiného nejde; samo číslo ještě nikoho nezapíše.
        kod, d, cookie = self.dotaz(cti, host="")
        self.assertEqual((kod, d), (200, {"host": True}))
        self.assertIn("HttpOnly", cookie)
        self.assertEqual(self.dotaz("/gw/verejne/poslat", {"t": t, "jmeno": "P", "text": "x"}, host="")[0], 403)
        self.assertEqual(self.dotaz("/gw/verejne/soubor?path=/x&t=" + t, host="")[0], 403)
        self.assertEqual(self.hoste(), [])
        cislo = cookie.split(";")[0].split("=")[1]
        ua = "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"
        self.dotaz(cti, host=cislo, User_Agent=ua)
        self.assertEqual([(h["jmeno"], h["zarizeni"], h["ted"], h["smi"]) for h in self.hoste()], [("", "Chrome, Windows", True, "pise")])
        self.dotaz(cti, host=cislo, User_Agent=ua, X_Aladin_Jmeno="Pe%C5%A5a%20%5BX%5D")
        self.dotaz(cti, host="b" * 32, X_Aladin_Jmeno="Eva")
        self.assertEqual(sorted(h["jmeno"] for h in self.hoste()), ["Eva", "Peťa  X"])
        with open(relace.REGISTRY, encoding="utf-8") as fh:
            obsah = fh.read()
        self.assertNotIn(cislo, obsah)
        self.assertNotIn("127.0.0.1", obsah)
        # Kolega, který chat vidí taky, seznam nedostane.
        if not self.acc.get("eva@x.cz"):
            self.acc.add("eva@x.cz", "heslo-heslo-123", "Eva")
        relace.zalozit(self.maja, CHAT, "", ["eva@x.cz"])
        eva = self.acc.get("eva@x.cz")
        self.assertNotIn("hoste", relace.seznam(eva)["semnou"][0])
        rid = relace.seznam(self.maja)["moje"][0]["id"]
        with self.assertRaises(ValueError):
            relace.host_nastav(eva, rid, self.hoste()[0]["id"], "blok")
        # Nový odkaz začíná s prázdným seznamem.
        relace.odkaz(self.maja, CHAT, "", novy=True)
        self.assertEqual(self.hoste(), [])

    def test_zakaz_jednomu(self):
        t = relace.odkaz(self.maja, CHAT, "x", omezeni={})["token"]
        cti, a, b = "/gw/verejne/cteni?t=" + t, "a" * 32, "b" * 32
        self.dotaz(cti, host=a, X_Aladin_Jmeno="Petr", User_Agent="A")
        self.dotaz(cti, host=b, X_Aladin_Jmeno="Eva", User_Agent="B")
        rid = relace.seznam(self.maja)["moje"][0]["id"]
        kdo = {h["jmeno"]: h["id"] for h in self.hoste()}
        napis = lambda h, ua: self.dotaz("/gw/verejne/poslat", {"t": t, "jmeno": "Petr", "text": "x"}, host=h, User_Agent=ua)[0]
        with mock.patch.object(zrcadlo, "drzi_pocitac", return_value=True), mock.patch.object(zrcadlo, "pocitac_umi", return_value=True):
            self.assertEqual(napis(a, "A"), 200)
            relace.host_nastav(self.maja, rid, kdo["Petr"], "cte")
            kod, d, _ = self.dotaz(cti, host=a, User_Agent="A")
            self.assertEqual((kod, d["psat"]), (200, False))
            self.assertEqual(napis(a, "A"), 403)
            self.assertEqual(self.dotaz("/gw/verejne/priloha", {"t": t, "name": "a", "data": ""}, host=a, User_Agent="A")[0], 403)
            self.assertTrue(self.dotaz(cti, host=b, User_Agent="B")[1]["psat"], "Evy se to netýká")
            # Odkaz jen ke čtení, ale Eva smí psát dál.
            relace.host_nastav(self.maja, rid, kdo["Eva"], "pise")
            relace.odkaz(self.maja, CHAT, "", psat=False)
            self.assertTrue(self.dotaz(cti, host=b, User_Agent="B")[1]["psat"])
            self.assertFalse(self.dotaz(cti, host="c" * 32, User_Agent="C")[1]["psat"])
        relace.host_nastav(self.maja, rid, kdo["Petr"], "blok")
        kod, d, _ = self.dotaz(cti, host=a, User_Agent="A")
        self.assertEqual((kod, d["neplati"], "blocks" in d), (403, True, False))
        self.assertEqual(self.dotaz("/gw/verejne/soubor?path=/x&t=" + t, host=a, User_Agent="A")[0], 403)
        # Anonymní okno téhož prohlížeče zákaz neobejde, jiný prohlížeč ano (je to nový člověk).
        self.assertEqual(self.dotaz(cti, host="d" * 32, User_Agent="A")[0], 403)
        self.assertEqual([h["jako"] for h in self.hoste() if h["jako"]], ["Petr"])
        self.assertEqual(self.dotaz(cti, host="e" * 32, User_Agent="E")[0], 200)
        relace.host_nastav(self.maja, rid, kdo["Petr"], "cte")
        self.assertEqual(self.dotaz(cti, host=a, User_Agent="A")[0], 200)
        self.assertEqual([h["zprav"] for h in self.hoste() if h["jmeno"] == "Petr"], [1])

    def test_moc_novych_lidi(self):
        t = relace.odkaz(self.maja, CHAT, "x")["token"]
        kody = [self.dotaz("/gw/verejne/cteni?t=" + t, host=f"{i:032x}")[0] for i in range(relace.HOSTU_Z_ADRESY + 1)]
        self.assertEqual(kody, [200] * relace.HOSTU_Z_ADRESY + [429])
        self.assertEqual(self.dotaz("/gw/verejne/cteni?t=" + t, host=f"{3:032x}")[0], 200, "kdo už tu byl, čte dál")
        self.assertEqual(len(self.hoste()), relace.HOSTU_Z_ADRESY)

    def test_stranka(self):
        t = relace.odkaz(self.maja, CHAT, "Tajný název", heslo="jahoda7")["token"]
        kod, html, _ = self.dotaz("/s/" + t)
        self.assertEqual(kod, 200)
        self.assertNotIn("Tajný", html)


if __name__ == "__main__":
    unittest.main(verbosity=1)
