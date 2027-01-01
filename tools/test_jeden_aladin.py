#!/usr/bin/env python3
"""Jeden Aladin: stejné jméno všude, místo chatu se vybírá jen čipem u pole na psaní
a Nastavení i Statistiky se dělí na Server a Počítač. Spuštění: python3 tools/test_jeden_aladin.py"""
import glob
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "hub", "static")


def cti(*cesta):
    with open(os.path.join(ROOT, *cesta), encoding="utf-8") as f:
        return f.read()


HUB, CSS, HTML, COMPOSER = (cti("hub", "static", f) for f in ("hub.js", "hub.css", "index.html", "composer.js"))
NASTAVENI, STATISTIKY = (cti("hub", "static", f) for f in ("settings.js", "stats.js"))


def funkce(zdroj, nazev):
    i = re.search(r"^(?:  )?(?:async )?function " + nazev + r"\(", zdroj, re.M).start()
    odsazeni = zdroj[i:i + 2] if zdroj[i] == " " else ""
    return zdroj[i:zdroj.index("\n" + odsazeni + "}\n", i)]


class Jmeno(unittest.TestCase):
    def test_zadne_dve_aplikace(self):
        """Počítač a server jsou místa, ne dvě aplikace. (Předplatné má vlastní soubor.)"""
        spatne = re.compile(r"[\"'`>„][^\"'`<\n]*Aladin(?:|a|u|em|ovi) (?:na|v) (?:tomhle |tomto |tvém )?(?:počítači|serveru)"
                            r"(?! (?:potřebuje|není))|Claude Code (?:PC|server)\b")
        soubory = [f for v in ("hub/static/*.js", "hub/static/*.html", "desktop/*.js", "gateway/tym.py", "README.md")
                   for f in glob.glob(os.path.join(ROOT, v)) if not os.path.basename(f).startswith("predplatne")]
        self.assertGreater(len(soubory), 20)
        for f in soubory:
            with open(f, encoding="utf-8") as fh:
                for n, radek in enumerate(fh, 1):
                    if not radek.lstrip().startswith(("//", "*", "/*", "<!--")):
                        self.assertIsNone(spatne.search(radek), f"{os.path.basename(f)}:{n} {radek.strip()[:120]}")

    def test_titulek_okna_bez_mista(self):
        self.assertIn("document.title = titulekOkna(name);", funkce(HUB, "renderBranding"))


class Misto(unittest.TestCase):
    def test_horni_prepinace_jsou_pryc(self):
        for zbytek in ("btn-place", "btn-prostor", "welcome-place", "topbar-prostor", "topbar-badge", "prostorMenu", "placeMenu"):
            for jmeno, zdroj in (("hub.js", HUB), ("hub.css", CSS), ("index.html", HTML)):
                self.assertNotIn(zbytek, zdroj, jmeno)
        self.assertNotIn("Kde chat běží',", COMPOSER)              # Možnosti místo nenabízí
        ucet = NASTAVENI[NASTAVENI.index("  function ucet("):]
        for zbytek in ("btn', 'Přepnout'", "btn ghost', 'Přepnout'", "Otevřít prostor", "'Na tomto počítači'"):
            self.assertNotIn(zbytek, ucet)

    def test_cip_je_v_chatu_i_na_uvodu(self):
        cip = 'data-act="misto"'
        nastroje = COMPOSER[COMPOSER.index('<div class="composer-tools">'):COMPOSER.index('<div class="composer-under">')]
        self.assertEqual((nastroje.count(cip), COMPOSER.count(cip)), (1, 1))
        self.assertEqual(HTML.count(cip), 2)                       # v poli na úvodu a pod uvítáním
        self.assertIn('html[data-misto-dole="1"] .welcome-misto { display: none; }', CSS)

    def test_cip_umi_vse_co_umely_prepinace(self):
        menu = funkce(HUB, "mistoMenu")
        for umi in ("setProstor(slug)", "prostorJdi(0)", "prostorJdi(k.id)", "HubServer.backTo('local')", "naServer(sv, sp)",
                    "prihlasitZnovu(sv.server)", "Přidat další server", "prenosPoslat(chat",
                    "Začatý chat přesunout nejde"):
            self.assertIn(umi, menu)

    def test_nabidka_ma_dve_skupiny(self):
        menu = funkce(HUB, "mistoMenu")
        for skupina in ("'Na počítači'", "'Na serveru'", "Běží dál i s vypnutým počítačem", "HubSheet.replace("):
            self.assertIn(skupina, menu)
        self.assertIn("'Prostory kolegů'", HUB)                    # kolegové pod jedním řádkem
        for zbytek in ("Celé okno", "Otevřít server", "Počítá počítač"):
            self.assertNotIn(zbytek, HUB)

    def test_na_telefonu_je_videt(self):
        for blok in re.findall(r"@media \(max-width: \d+px\) \{(.*?)\n\}", CSS, re.S):
            self.assertIsNone(re.search(r"\.composer-misto(?:\[[^\]]*\])? \{[^}]*display: none", blok))


class ServerPocitac(unittest.TestCase):
    def test_stejne_nazvy_v_obojim(self):
        self.assertIn("const KDE = {server: ['Server', 'i-hub'], pc: ['Počítač', 'i-laptop']};", NASTAVENI)
        self.assertIn("co === 'pc' ? 'Počítač' : 'Server'", STATISTIKY)
        self.assertIn("co === 'pc' ? 'i-laptop' : 'i-hub'", STATISTIKY)

    @unittest.skipUnless(shutil.which("node"), "bez Node")
    def test_rozdeleni_stranek(self):
        """Každá stránka patří do jedné skupiny; na serveru jde na počítač jen jedna."""
        usek = lambda od, do: NASTAVENI[NASTAVENI.index(od):NASTAVENI.index(do, NASTAVENI.index(od))]  # noqa: E731
        ids = re.findall(r"^    \['(\w+)',", usek("const SECTIONS = [", "\n  ];"), re.M)
        js = ("let srv; const naServeru = () => srv;" + usek("  const STARE = {", "  function cil(") +
              usek("  function cil(", "  function jdiNa(") + usek("  const kde = (id)", "  const KDE") +
              "const ids = %s; const out = {};" % json.dumps(ids) +
              "for (srv of [false, true]) out[srv] = [ids.filter((i) => kde(i) === 'server'), ids.filter((i) => kde(i) === 'pc'),"
              " cil('zaloha'), cil('data/zaloha'), cil('predplatne')]; console.log(JSON.stringify(out));")
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out["false"][0], ["ucet", "data"])
        self.assertEqual(out["true"][1], ["pocitac"])
        self.assertEqual(sorted(out["false"][0] + out["false"][1]), sorted(ids))
        self.assertEqual(out["false"][2:], ["pocitac/zaloha"] * 2 + ["predplatne"])
        self.assertEqual(out["true"][2:], ["data/zaloha"] * 2 + ["predplatne"])

    def test_co_je_v_pocitaci_neni_u_serveru(self):
        ucet = NASTAVENI[NASTAVENI.index("  function ucet("):]
        # Předplatné má jednu stránku na počítači i na serveru, jinde není.
        self.assertEqual(NASTAVENI.count("HubPredplatne.stranka("), 1)
        self.assertIn("HubPredplatne.stranka(", funkce(NASTAVENI, "predplatne"))
        for zbytek in ("lokalBlock(", "HubPredplatne.serverBlock(", "HubPredplatne.panel(", "server-stav"):
            self.assertNotIn(zbytek, NASTAVENI)
        self.assertNotIn("mojeJmeno()", ucet)
        self.assertIn("mojeJmeno()", funkce(NASTAVENI, "pocitac"))

    def test_prazdna_cast_se_neukaze(self):
        self.assertIn("!HubPocitac.jePocitac()) continue;", funkce(NASTAVENI, "menu"))
        self.assertIn("if (!tokenu && !zar.length) return;", funkce(STATISTIKY, "zPocitace"))


class Prihlaseni(unittest.TestCase):
    def test_jen_adresa_a_tlacitko(self):
        s = cti("hub", "static", "server.js")
        for zbytek in ("Ověřit'", "je správná adresa", "Radši heslem", "Založit účet", "type = 'password'"):
            self.assertNotIn(zbytek, s)
        self.assertIn("Dokonči přihlášení v prohlížeči", s)
        self.assertIn("zkopíruj adresu z horního řádku", s)

    def test_vsude_stejna_cesta(self):
        for jmeno, zdroj in (("hub.js", HUB), ("settings.js", NASTAVENI), ("onboarding.js", cti("hub", "static", "onboarding.js"))):
            self.assertNotIn("browser-start", zdroj, jmeno)


class NedostupnyServer(unittest.TestCase):
    def test_filtr_chatu_se_nenacita_dokola(self):
        """Server neodpovídá: seznam prostorů se zkusí jednou, ne hned znovu po každém neúspěchu."""
        import subprocess
        js = """
let n = 0; const uzel = () => ({style: {}, classList: {toggle() {}}, querySelector: uzel});
const $ = uzel, onServer = () => false, chatsFiltr = () => '', chatsFiltrVolby = () => [{f: '', label: 'Vše'}];
const STATE = {config: {}};
let filtrProstoryUplne = false, filtrProstoryNacitam = false, filtrProstoryPristi = 0;
async function nactiFiltrProstory() { n++; if (n > 50) { console.log(n); process.exit(1); } }
""" + funkce(HUB, "renderChatsFiltr") + "\n}" + """
renderChatsFiltr(); setTimeout(() => { console.log(n); }, 100);
"""
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20)
        self.assertEqual((r.stdout.strip(), r.stderr), ("1", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
