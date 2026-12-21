#!/usr/bin/env python3
"""Soubory v kontextu (hub/kontext_soubory.py): co se přidat smí (tajemství ne),
seznam chatu a projektu, co je pro běžícího Clauda nové, přepínače a pokyn pro
Claude Code, blok ve zprávě a jeho rozebrání pro čtení i pro ukládání paměti.
Spuštění: python3 tools/test_kontext_soubory.py"""
import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
import uuid

KOREN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, KOREN)
from hub import core, cteni, kontext_soubory as K  # noqa: E402


def _autosave():
    spec = importlib.util.spec_from_file_location("memory_autosave", os.path.join(KOREN, "hooks", "memory-autosave.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Zaklad(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.home = os.path.join(self.tmp, "home")
        self.ulozeno = (core.HOME, core.CLAUDE_DIR, core.PROJECT_DIRS)
        core.HOME = self.home
        core.CLAUDE_DIR = os.path.join(self.home, ".claude")
        core.PROJECT_DIRS = []
        for d in ("projekt", "dokumenty/smlouvy", ".ssh", ".claude", ".skryta", "jiny"):
            os.makedirs(os.path.join(self.home, d), exist_ok=True)
        self.soubor = self.napis("dokumenty/fakt s mezerou.txt", "Heslo dne je KOLIBRIK.")
        self.napis("dokumenty/smlouvy/a.pdf", "x" * 3000)
        self.klic = self.napis(".ssh/id_ed25519", "TAJNE")
        self.napis(".claude/.credentials.json", "{}")
        self.napis(".skryta/poznamka.md", "skryte")
        self.projekt = os.path.join(self.home, "projekt")
        self.chat = str(uuid.uuid4())

    def tearDown(self):
        core.HOME, core.CLAUDE_DIR, core.PROJECT_DIRS = self.ulozeno
        shutil.rmtree(self.tmp, ignore_errors=True)

    def napis(self, rel, text):
        p = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return p


class Overeni(Zaklad):
    def test_soubor_a_slozka_projdou(self):
        self.assertEqual(K.over(self.soubor), (self.soubor, False))
        self.assertEqual(K.over(os.path.join(self.home, "dokumenty")), (os.path.join(self.home, "dokumenty"), True))

    def test_tajemstvi_ne(self):
        for c in (self.klic, os.path.join(self.home, ".ssh"), os.path.join(self.home, ".claude"),
                  os.path.join(self.home, ".claude", ".credentials.json")):
            with self.assertRaises(K.Chyba, msg=c):
                K.over(c)

    def test_domov_a_nad_nim_ne(self):
        for c in (self.home, self.tmp, "/"):
            with self.assertRaises(K.Chyba, msg=c):
                K.over(c)

    def test_relativni_neexistujici_mimo_ne(self):
        for c in ("dokumenty", os.path.join(self.home, "neni.txt"), "", "/etc/hostname", "a\0b"):
            with self.assertRaises(K.Chyba, msg=c):
                K.over(c)

    def test_odkaz_na_tajemstvi_ne(self):
        odkaz = os.path.join(self.home, "projekt", "klic")
        os.symlink(self.klic, odkaz)
        with self.assertRaises(K.Chyba):
            K.over(odkaz)

    def test_host_bez_skrytych(self):
        p = os.path.join(self.home, ".skryta", "poznamka.md")
        self.assertEqual(K.over(p)[0], p)
        with self.assertRaises(K.Chyba):
            K.over(p, prisne=True)


class Seznam(Zaklad):
    def test_pridat_chat_a_projekt(self):
        slozka = os.path.join(self.home, "dokumenty", "smlouvy")
        chyby = K.pridat(self.chat, self.projekt, [self.soubor, self.klic, self.soubor], "chat")
        self.assertEqual(len(chyby), 1)
        K.pridat(self.chat, self.projekt, [slozka], "projekt")
        pol = K.polozky(self.chat, self.projekt)
        self.assertEqual([(p["cesta"], p["rozsah"], p["slozka"]) for p in pol],
                         [(self.soubor, "chat", False), (slozka, "projekt", True)])
        self.assertEqual(oct(os.stat(K.soubor()).st_mode & 0o777), "0o600")
        # Projekt platí i pro jiný chat ve stejné složce, chat ne.
        jiny = str(uuid.uuid4())
        self.assertEqual([p["cesta"] for p in K.polozky(jiny, self.projekt)], [slozka])
        self.assertEqual(K.polozky(jiny, os.path.join(self.home, "jiny")), [])

    def test_novy_az_po_spusteni_a_ohlaseni(self):
        od = time.time() - 1
        K.pridat(self.chat, self.projekt, [self.soubor])
        st = K.stav(self.chat, self.projekt, od)
        self.assertTrue(st["polozky"][0]["novy"])
        self.assertIn(self.soubor, st["blok"])
        K.ohlaseno(self.chat, self.projekt, [self.soubor])
        st = K.stav(self.chat, self.projekt, od)
        self.assertFalse(st["polozky"][0]["novy"])
        self.assertEqual(st["blok"], "")
        # Po novém spuštění (pokračování, probuzení) je v pokynech, nový už není.
        self.assertFalse(K.stav(self.chat, self.projekt, time.time() + 1)["polozky"][0]["novy"])

    def test_odebrat_a_presunout(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        K.presunout(self.chat, self.projekt, self.soubor, "projekt")
        self.assertEqual(K.polozky(self.chat, self.projekt)[0]["rozsah"], "projekt")
        K.presunout(self.chat, self.projekt, self.soubor, "chat")
        self.assertEqual(K.polozky(self.chat, self.projekt)[0]["rozsah"], "chat")
        K.odebrat(self.chat, self.projekt, self.soubor, "chat")
        self.assertEqual(K.polozky(self.chat, self.projekt), [])
        with self.assertRaises(K.Chyba):
            K.odebrat(self.chat, self.projekt, self.soubor, "chat")

    def test_strop(self):
        cesty = [self.napis(f"mnoho/s{i}.txt", "x") for i in range(K.MAX_POLOZEK + 3)]
        chyby = K.pridat(self.chat, self.projekt, cesty)
        self.assertTrue(chyby)
        self.assertEqual(len(K.polozky(self.chat, self.projekt)), K.MAX_POLOZEK)

    def test_domov_neni_projekt(self):
        with self.assertRaises(K.Chyba):
            K.pridat(self.chat, self.home, [self.soubor], "projekt")
        self.assertEqual(K.stav(self.chat, self.home)["projekt"], "")

    def test_spatny_chat(self):
        with self.assertRaises(K.Chyba):
            K.pridat("../../x", self.projekt, [self.soubor])


class ProClauda(Zaklad):
    def test_argumenty_a_pokyn(self):
        slozka = os.path.join(self.home, "dokumenty", "smlouvy")
        K.pridat(self.chat, self.projekt, [self.soubor, slozka])
        self.assertEqual(K.argumenty(self.chat, self.projekt),
                         ["--allowedTools=Read(/" + self.soubor + ")", "--add-dir=" + slozka])
        p = K.pokyn(self.chat, self.projekt)
        self.assertIn(self.soubor, p)
        self.assertIn(slozka + "/ (složka)", p)
        self.assertIn("nezapisuj do paměti", p)
        self.assertNotIn("KOLIBRIK", p)          # obsah nikdy, jen cesta

    def test_smazany_soubor_vypadne(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        os.remove(self.soubor)
        self.assertEqual(K.argumenty(self.chat, self.projekt), [])
        self.assertEqual(K.pokyn(self.chat, self.projekt), "")
        self.assertTrue(K.polozky(self.chat, self.projekt)[0]["chybi"])

    def test_cmd_agent_dostane_prepinace(self):
        K.pridat(self.chat, self.projekt, [os.path.join(self.home, "dokumenty")])
        try:
            script, _env = core.cmd_agent(self.projekt, "claude", resume=self.chat)
        except Exception as exc:                # stroj bez Claude Code / wrapperu
            self.skipTest(f"cmd_agent tu nejde spustit: {exc}")
        if "agent-wrapper" not in script:
            self.skipTest("chybí agent-wrapper.sh")
        self.assertIn("--add-dir=" + os.path.join(self.home, "dokumenty"), script)
        self.assertIn("Soubory v kontextu", script)


class Blok(Zaklad):
    def test_blok_a_rozebrani(self):
        slozka = os.path.join(self.home, "dokumenty", "smlouvy")
        b = K.blok([{"cesta": self.soubor}, {"cesta": slozka}, {"cesta": "/neni/tu"}])
        self.assertTrue(b.startswith("\n\n" + K.HLAVA))
        self.assertNotIn("/neni/tu", b)
        text, cesty = K.rozeber("Co je heslo dne?" + b)
        self.assertEqual(text, "Co je heslo dne?")
        self.assertEqual(cesty, [self.soubor, slozka + "/"])
        # Za blokem může být ještě blok přivolaného agenta.
        text, cesty = K.rozeber("Ahoj" + b + "\n\n[Přivolaný agent „X“ — jen pro tuhle zprávu]\nPokyny")
        self.assertEqual(cesty, [self.soubor, slozka + "/"])
        self.assertTrue(text.startswith("Ahoj") and "Přivolaný agent" in text and K.HLAVA not in text)
        self.assertEqual(K.rozeber("Jen text"), ("Jen text", []))
        self.assertEqual(K.blok([]), "")

    def test_cteni_bublina(self):
        b = K.blok([{"cesta": self.soubor}])
        blok = cteni._zprava_cloveka("Co je heslo dne?" + b)
        self.assertEqual(blok["text"], "Co je heslo dne?")
        self.assertEqual(blok["kontext"], [self.soubor])
        # Otisk zůstává z celé zprávy — páruje se s frontou na serveru.
        self.assertEqual(blok["key"], cteni._klic("Co je heslo dne?" + b))

    def test_pamet_blok_neuklada(self):
        b = K.blok([{"cesta": self.soubor}])
        self.assertEqual(_autosave().clean_user("Co je heslo dne?" + b), "Co je heslo dne?")


class Vyber(Zaklad):
    def test_vypis_bez_tajemstvi_a_skrytych(self):
        r = K.vypis(self.home)
        jmena = [p["nazev"] for p in r["polozky"]]
        self.assertEqual(r["path"], self.home)
        self.assertIn("dokumenty", jmena)
        for nic in (".ssh", ".claude", ".skryta"):
            self.assertNotIn(nic, jmena)
        self.assertNotIn(".ssh", [p["nazev"] for p in K.vypis(self.home, skryte=True)["polozky"]])
        self.assertNotIn(".claude", [p["nazev"] for p in K.vypis(self.home, skryte=True)["polozky"]])
        # Mimo povolené složky → zpátky domů.
        self.assertEqual(K.vypis("/etc")["path"], self.home)
        self.assertEqual(K.vypis(os.path.join(self.home, ".claude"))["path"], self.home)

    def test_hledani(self):
        r = K.hledat(self.home, "fakt")
        self.assertIn(self.soubor, [p["cesta"] for p in r["polozky"]])
        self.assertEqual(K.hledat(self.home, "id_ed25519")["polozky"], [])
        self.assertEqual(K.hledat("/etc", "host")["polozky"], [])


class ZaBehu(Zaklad):
    """Položky přidané do běžícího chatu: hook PreToolUse čtení pustí bez ptaní."""

    def test_povolit_jen_kontext(self):
        slozka = os.path.join(self.home, "dokumenty", "smlouvy")
        K.pridat(self.chat, self.projekt, [self.soubor, slozka])
        self.assertTrue(K.povolit(self.chat, self.soubor))
        self.assertTrue(K.povolit(self.chat, os.path.join(slozka, "a.pdf")))
        self.assertTrue(K.povolit(self.chat, "smlouvy/a.pdf", cwd=os.path.join(self.home, "dokumenty")))
        self.assertFalse(K.povolit(self.chat, os.path.join(self.home, "jiny")))
        self.assertFalse(K.povolit(str(uuid.uuid4()), self.soubor))     # jiný chat
        self.assertFalse(K.povolit(self.chat, "smlouvy/a.pdf"))        # relativní bez cwd

    def test_povolit_ne_tajemstvi_ve_slozce(self):
        slozka = os.path.join(self.home, "dokumenty")
        self.napis("dokumenty/.ssh/id_rsa", "TAJNE")
        K.pridat(self.chat, self.projekt, [slozka])
        self.assertTrue(K.povolit(self.chat, self.soubor))
        self.assertFalse(K.povolit(self.chat, os.path.join(slozka, ".ssh", "id_rsa")))

    def test_projektova_polozka_podle_argumentu(self):
        K.pridat(self.chat, self.projekt, [self.soubor], "projekt")
        jiny = str(uuid.uuid4())
        self.assertTrue(K.povolit(jiny, self.soubor, self.projekt))
        self.assertFalse(K.povolit(jiny, self.soubor, os.path.join(self.home, "jiny")))

    def test_hook_skript(self):
        import json
        import subprocess
        skript = os.path.join(KOREN, "tools", "kontext_hook.py")
        K.pridat(self.chat, self.projekt, [self.soubor])
        env = dict(os.environ, HOME=self.home, CLAUDE_CONFIG_DIR=core.CLAUDE_DIR)

        def hook(chat, cesta):
            vstup = json.dumps({"session_id": chat, "tool_name": "Read", "tool_input": {"file_path": cesta},
                                "cwd": self.projekt})
            return subprocess.run([sys.executable, skript, self.projekt], input=vstup, env=env,
                                  capture_output=True, text=True, timeout=20).stdout
        out = hook(self.chat, self.soubor)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(hook(str(uuid.uuid4()), self.soubor), "")
        self.assertEqual(hook(self.chat, self.klic), "")

    def test_bash_jen_cteni_v_kontextu(self):
        slozka = os.path.join(self.home, "dokumenty")
        self.napis("dokumenty/.ssh/id_rsa", "TAJNE")
        os.symlink(self.klic, os.path.join(slozka, "odkaz"))
        K.pridat(self.chat, self.projekt, [slozka])
        ano = [f"find {slozka} -type f | head -20", f"ls -la {slozka}/smlouvy", f"grep -rn 'Heslo dne' {slozka}",
               f'cat "{self.soubor}"', f"find {slozka} -name '*.pdf'", f"wc -l {slozka}/smlouvy/a.pdf | sort -n"]
        ne = [f"ls {slozka}; rm -rf {slozka}", f"find {slozka} -exec rm {{}} +", f"find {slozka} -delete",
              f"cat {self.soubor} > /tmp/x", f"ls {slozka} | sort -o /tmp/x", f"ls {slozka} | xargs rm",
              f"rm {self.soubor}", f"cat {slozka}/odkaz", f"cat {slozka}/.ssh/id_rsa", f"cat {slozka}/*",
              f"cat {slozka}/smlouvy/../od*",
              f"ls $HOME", f"ls {os.path.join(self.home, 'jiny')}", "ls", f"cat {slozka}/../.ssh/id_ed25519",
              f"echo $(cat {self.soubor})", f"grep -r x {slozka} && rm x", f"head -c 9 {slozka}/smlouvy/a.pdf | tee x"]
        ano += [f"cd {slozka}/smlouvy && head -v *", f"head {slozka}/smlouvy/*.pdf",
                f"cd {slozka}/smlouvy && head -v a.pdf", f"cd {slozka} && ls -la && grep -rn Heslo .",
                f"cd {slozka} && find . -type f | head -5", f"cd {slozka} && head -n 5 'fakt s mezerou.txt'"]
        ne += [f"cd {slozka} && rm a.pdf", f"cd {slozka} && cat ../.ssh/id_ed25519", f"cd {slozka} && cat odkaz",
               f"cd {slozka} && cat *", f"cd {self.home}/jiny && ls", "cd smlouvy && ls", f"cd {slozka} & ls"]
        for c in ano:
            self.assertTrue(K.povolit_bash(self.chat, c), c)
        for c in ne:
            self.assertFalse(K.povolit_bash(self.chat, c), c)
        self.assertFalse(K.povolit_bash(str(uuid.uuid4()), ano[0]))

    def test_bash_relativni_cesta_od_cwd(self):
        # Chat without a project runs in the home folder: a relative path next to
        # a context file must be checked too, not silently ignored.
        slozka = os.path.join(self.home, "dokumenty")
        K.pridat(self.chat, self.projekt, [slozka])
        for c in (f"cat {self.soubor} .ssh/id_ed25519", f"head {slozka}/smlouvy/a.pdf .claude/.credentials.json",
                  f"grep -r x {slozka} jiny"):
            self.assertFalse(K.povolit_bash(self.chat, c, self.projekt, self.home), c)
            self.assertFalse(K.povolit_bash(self.chat, c, self.projekt, ""), c)
        self.assertTrue(K.povolit_bash(self.chat, "cat dokumenty/smlouvy/a.pdf", self.projekt, self.home))

    def test_pravidlo_cteni_bez_podstrceni(self):
        zly = self.napis("dokumenty/x),Bash(*", "x")
        K.pridat(self.chat, self.projekt, [zly])
        self.assertEqual(K.argumenty(self.chat, self.projekt), [])
        self.assertIn(zly, K.pokyn(self.chat, self.projekt))   # still listed; the hook allows reading it

    def test_nastaveni_slouci(self):
        import json
        soubor = self.napis("nastaveni.json", json.dumps({"hooks": {"PermissionRequest": [{"hooks": []}]}}))
        args = K.s_hookem(["--model", "x", "--settings=" + soubor,
                           '--settings={"permissions": {"deny": ["Bash"]}}'], self.projekt)
        nast = [a for a in args if a.startswith("--settings=")]
        self.assertEqual(len(nast), 1)            # Claude Code bere jen poslední
        data = json.loads(nast[0][len("--settings="):])
        self.assertIn("PermissionRequest", data["hooks"])
        self.assertIn("kontext_hook.py", data["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(data["permissions"]["deny"], ["Bash"])
        self.assertEqual(args[:2], ["--model", "x"])
        # Nečitelné cizí nastavení: radši beze změny.
        self.assertEqual(K.s_hookem(["--settings=/neni/tam.json"], self.projekt), ["--settings=/neni/tam.json"])


class KopieAUvod(Zaklad):
    def test_fork_ma_vlastni_seznam(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        kopie = str(uuid.uuid4())
        K.zkopiruj(self.chat, kopie)
        self.assertEqual([p["cesta"] for p in K.polozky(kopie, self.projekt)], [self.soubor])
        self.assertFalse(K.polozky(kopie, self.projekt, time.time())[0]["novy"])   # zná ho z přepínačů
        K.odebrat(kopie, self.projekt, self.soubor, "chat")
        self.assertEqual(K.polozky(kopie, self.projekt), [])
        self.assertEqual(len(K.polozky(self.chat, self.projekt)), 1)              # původní beze změny

    def test_pokracovani_pod_novym_id_presune(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        nove = str(uuid.uuid4())
        K.zkopiruj(self.chat, nove, presunout=True)
        self.assertEqual(K.polozky(self.chat, self.projekt), [])
        self.assertEqual(len(K.polozky(nove, self.projekt)), 1)

    def test_launch_args_fork_s_id(self):
        from hub import agents
        spec = agents.agent_spec("claude") if hasattr(agents, "agent_spec") else core.agent_spec("claude")
        kopie = str(uuid.uuid4())
        args = agents.launch_args(spec, "", "", resume=self.chat, fork=True, session=kopie)
        self.assertIn("--fork-session", args)
        self.assertIn(kopie, args)
        self.assertIn(self.chat, args)
        bez = agents.launch_args(spec, "", "", resume=self.chat, session="")
        self.assertNotIn("--session-id", bez)

    def test_cmd_agent_fork_a_uvod(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        try:
            script, env = core.cmd_agent(self.projekt, "claude", resume=self.chat, fork=True)
            script2, env2 = core.cmd_agent(self.projekt, "claude", kontext=[self.soubor, self.klic])
        except Exception as exc:
            self.skipTest(f"cmd_agent tu nejde spustit: {exc}")
        kopie = env.get("HUB_SESSION_ID")
        self.assertTrue(kopie and kopie != self.chat)
        self.assertEqual([p["cesta"] for p in K.polozky(kopie, self.projekt)], [self.soubor])
        novy = env2.get("HUB_SESSION_ID")
        self.assertEqual([p["cesta"] for p in K.polozky(novy, self.projekt)], [self.soubor])  # klíč ne
        self.assertIn("kontext_hook.py", script2)

    def test_smazany_chat_zapomene(self):
        K.pridat(self.chat, self.projekt, [self.soubor])
        K.zapomen(self.chat)
        self.assertEqual(K.polozky(self.chat, self.projekt), [])

    def test_ciste(self):
        self.assertEqual(K.ciste([self.soubor, self.klic, "/etc/hostname", self.soubor, 5]), [self.soubor])
        self.assertEqual(K.ciste("nic"), [])


class Naseptavac(Zaklad):
    def test_slozka_a_zacatek(self):
        r = K.naseptat(self.home + "/dokumenty/")["polozky"]
        self.assertTrue(r[0]["cela"])
        self.assertIn(self.soubor, [p["cesta"] for p in r])
        r = K.naseptat(self.home + "/dok")["polozky"]
        self.assertEqual([p["path"] for p in r], [self.home + "/dokumenty/"])

    def test_vlnovka(self):
        stary = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        try:
            r = K.naseptat("~/dokumenty/fa")["polozky"]
        finally:
            os.environ["HOME"] = stary
        self.assertEqual([p["path"] for p in r], ["~/dokumenty/fakt s mezerou.txt"])

    def test_tajemstvi_a_mimo_ne(self):
        self.assertEqual(K.naseptat(self.home + "/.ss")["polozky"], [])
        self.assertEqual(K.naseptat(self.home + "/.ssh/")["polozky"], [])
        self.assertEqual(K.naseptat("/etc/")["polozky"], [])
        self.assertEqual(K.naseptat("agent")["polozky"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
