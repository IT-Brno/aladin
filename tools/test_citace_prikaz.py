#!/usr/bin/env python3
"""Odpověď na konkrétní zprávu (hub/citace.py) a `! příkaz` pro terminál ve čtení,
v seznamu chatů a ve frontě. Spuštění: python3 tools/test_citace_prikaz.py"""
import json
import os
import shutil
import subprocess
import sys
import unittest

KOREN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, KOREN)
from hub import chats, citace, cteni, fronta  # noqa: E402

BLOK = "\n\n[Odpověď na zprávu — Aladin]\nAutor: Aladin\n> Hotovo, přidal jsem **tlačítko**.\n> Druhý řádek\n"


def zprava(text):
    return {"type": "user", "timestamp": "2026-12-22T20:00:00Z", "message": {"role": "user", "content": text}}


class Citace(unittest.TestCase):
    def test_rozebrani(self):
        text, c = citace.rozeber("Udělej to znovu" + BLOK)
        self.assertEqual(text, "Udělej to znovu")
        self.assertEqual(c, {"autor": "Aladin", "text": "Hotovo, přidal jsem **tlačítko**.\nDruhý řádek"})

    def test_bez_citace_beze_zmeny(self):
        for t in ("ahoj", "> citace psaná ručně", "[Odpověď na zprávu — Aladin] jen tak", "", None):
            self.assertEqual(citace.rozeber(t), (t, None))

    def test_psani_do_claude(self):
        # Vlastní slova psaná, vložená jen citace (jinak je Claude Code obalí <pasted_content>).
        self.assertEqual(citace.napis("a\nb" + BLOK), "a\x1b\rb\x1b[200~" + BLOK + "\x1b[201~")
        self.assertIsNone(citace.napis("a\nb"))
        self.assertIsNone(citace.napis("?" + BLOK))
        s = Session("")
        fronta._napis(s, "ahoj" + BLOK)
        self.assertEqual(s.pty.data.decode(), "ahoj\x1b[200~" + BLOK + "\x1b[201~\r")

    def test_prepis_z_claude(self):
        # Přesně tak to Claude Code 2.1.356 zapíše.
        b, = cteni._bloky_zpravy(zprava('Ano, nasaď\n\n<pasted_content id="1491">' + BLOK + '</pasted_content id="1491">\n'))
        self.assertEqual((b["text"], b["citace"]["autor"]), ("Ano, nasaď", "Aladin"))

    def test_bublina(self):
        b, = cteni._bloky_zpravy(zprava("Udělej to znovu" + BLOK))
        self.assertEqual((b["kind"], b["text"], b["citace"]["autor"]), ("me", "Udělej to znovu", "Aladin"))

    def test_s_kontextem_a_agentem(self):
        kontext = "\n\n[Soubory v kontextu — Aladin]\n- /tmp/a.txt (soubor)\nObsah ti nikdo neposlal, přečti si ho."
        agent = "\n\n[Přivolaný agent „Korektor“ — jen pro tuhle zprávu]\npokyny"
        b, = cteni._bloky_zpravy(zprava("Oprav to" + BLOK + kontext + agent))
        self.assertEqual(b["text"], "Oprav to")
        self.assertEqual(b["agent"], "Korektor")
        self.assertIn("citace", b)

    def test_dlouha_zprava_citaci_neztrati(self):
        b, = cteni._bloky_zpravy(zprava("x" * (cteni.MAX_TEXT + 500) + BLOK))
        self.assertEqual(b["citace"]["autor"], "Aladin")

    def test_nazev_chatu(self):
        self.assertEqual(chats.prompt_text(zprava("Udělej to znovu" + BLOK)), "Udělej to znovu")

    @unittest.skipUnless(shutil.which("node"), "bez node")
    def test_okno_a_server_maji_stejny_tvar(self):
        js = ("global.document={createElement:()=>({})};require(process.argv[1]);const C=globalThis.HubCitace;"
              "const c={autor:'Aladin',text:'Prvni\\n\\nDruhy *radek*\\n'+'z'.repeat(900)};"
              "const t='Text zpravy'+C.blok(c);process.stdout.write(JSON.stringify({t,r:C.rozeber(t),n:C.napis(t)}))")
        r = json.loads(subprocess.run(["node", "-e", js, os.path.join(KOREN, "hub/static/citace.js")],
                                      capture_output=True, text=True, check=True).stdout)
        text, c = citace.rozeber(r["t"])
        self.assertEqual({"text": text, "citace": c}, r["r"])
        self.assertEqual(citace.napis(r["t"]), r["n"])
        self.assertEqual(text, "Text zpravy")
        self.assertTrue(c["text"].endswith("…"))
        self.assertLess(len(c["text"]), 620)


class Prikaz(unittest.TestCase):
    def test_vstup(self):
        b, = cteni._bloky_zpravy(zprava("<bash-input> sudo usermod -aG render x</bash-input>"))
        self.assertEqual((b["kind"], b["text"], b["prikaz"]), ("me", "! sudo usermod -aG render x", "sudo usermod -aG render x"))
        self.assertTrue(b["ts"])

    def test_vystup(self):
        b, = cteni._bloky_zpravy(zprava("<bash-stdout>a\n\x1b[31mb\x1b[0m</bash-stdout><bash-stderr></bash-stderr>"))
        self.assertEqual((b["kind"], b["text"], b["err"], b["prikaz"]), ("out", "a\nb", False, True))

    def test_vystup_prazdny(self):
        b, = cteni._bloky_zpravy(zprava("<bash-stdout></bash-stdout><bash-stderr></bash-stderr>"))
        self.assertEqual((b["kind"], b["text"]), ("out", ""))
        b, = cteni._bloky_zpravy(zprava("<bash-stdout>(Bash completed with no output)</bash-stdout><bash-stderr></bash-stderr>"))
        self.assertEqual((b["kind"], b["text"]), ("out", ""))

    def test_z_fronty_ma_stejny_klic(self):
        # Za práce se příkaz zařadí do fronty bez vykřičníku; po spuštění musí bublina zmizet.
        q, = cteni._bloky_zpravy({"type": "queue-operation", "operation": "enqueue", "content": "sleep 11"})
        b, = cteni._bloky_zpravy(zprava("<bash-input>sleep 11</bash-input>"))
        self.assertEqual(q["key"], b["key"])

    def test_chce_heslo(self):
        b, = cteni._bloky_zpravy(zprava("<bash-stdout></bash-stdout><bash-stderr>sudo: a terminal is required to "
                                        "read the password; either use the -S option</bash-stderr>"))
        self.assertTrue(b["err"] and b["heslo"])
        # Claude Code 2.1.356 píše chybový výstup do stdout.
        b, = cteni._bloky_zpravy(zprava("<bash-stdout>sudo: a password is required</bash-stdout><bash-stderr></bash-stderr>"))
        self.assertTrue(b["heslo"])

    def test_nazev_chatu_ne(self):
        self.assertEqual(chats.prompt_text(zprava("<bash-input> ls</bash-input>")), "")
        self.assertEqual(chats.prompt_text(zprava("<bash-stdout>x</bash-stdout><bash-stderr></bash-stderr>")), "")

    def test_text_o_znackach_zustane_zpravou(self):
        b, = cteni._bloky_zpravy(zprava("co znamená <bash-input>ls</bash-input>?"))
        self.assertNotIn("prikaz", b)


class Pty:
    def __init__(self):
        self.data = b""

    def write(self, d):
        self.data += d


class Session:
    def __init__(self, obraz):
        self.buffer, self.pty = bytearray(obraz.encode()), Pty()


class Fronta(unittest.TestCase):
    """Zpráva se nesmí přilepit za rozepsaný `! příkaz` — spustila by se."""
    def test_rozepsany_prikaz_se_smaze(self):
        s = Session("⏵⏵ auto mode on (shift+tab to cycle)\r\n! echo x\r\n  ! for shell mode")
        fronta._napis(s, "ahoj")
        self.assertTrue(s.pty.data.startswith(b"\x15\x7f"))
        self.assertTrue(s.pty.data.endswith(b"ahoj\r"))

    def test_bezne_pole(self):
        for obraz in ("❯ \r\n⏵⏵ auto mode on (shift+tab to cycle)", "! for shell mode\r\n❯ \r\n(shift+tab to cycle)", ""):
            s = Session(obraz)
            fronta._napis(s, "ahoj")
            self.assertEqual(s.pty.data, b"ahoj\r")


if __name__ == "__main__":
    unittest.main()
