#!/usr/bin/env python3
"""Nahrát plugin (hub/pluginy_nahrani.py) a „Nová verze“ (hub/pluginy_aktualizace.py).
Bez sítě a bez `claude` — instalace se podstrčí. Archivy jsou zlé vstupy: zip-slip,
symlink, bomba, chybějící plugin.json, špatný název.

    python3 tools/test_pluginy_nahrani.py
"""
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-nahrani-test-")
os.environ["CLAUDE_CONFIG_DIR"] = TMP

from hub import pluginy, pluginy_aktualizace as A, pluginy_nahrani as N  # noqa: E402


def zip_z(soubory, dir_prefix="", symlink=None, mode=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for jm, obsah in soubory.items():
            zf.writestr(dir_prefix + jm, obsah)
        if symlink:
            zi = zipfile.ZipInfo(dir_prefix + symlink[0])
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, symlink[1])
    return buf.getvalue()


PJ = json.dumps({"name": "demo", "version": "1.2.0", "description": "Zkouška"})
DOBRY = {".claude-plugin/plugin.json": PJ, "skills/a/SKILL.md": "---\nname: a\ndescription: Dělá a\n---\n", "commands/c.md": "x"}


class Overeni(unittest.TestCase):
    def test_dobry_archiv_i_s_nadrazenou_slozkou(self):
        for pre in ("", "demo-1.2/"):
            r = N.priprav("demo.zip", zip_z(DOBRY, pre))
            self.assertTrue(r["ok"], r)
            self.assertEqual((r["nazev"], r["verze"], r["druh"]), ("demo", "1.2.0", "plugin"))
            self.assertEqual([x["name"] for x in r["obsah"]["skilly"]], ["a"])
            self.assertTrue(os.path.isfile(os.path.join(N._stage(), r["token"], "obsah", ".claude-plugin", "plugin.json")))
            N.zrus(r["token"])
            self.assertFalse(os.path.exists(os.path.join(N._stage(), r["token"])))

    def test_zip_slip_a_absolutni_cesty(self):
        for jm in ("../evil.txt", "a/../../evil.txt", "/etc/evil", "C:/evil", "a\\..\\evil"):
            r = N.priprav("x.zip", zip_z({**DOBRY, jm: "zlo"}))
            self.assertFalse(r["ok"], jm)
        self.assertFalse(os.path.exists(os.path.join(TMP, "evil.txt")))

    def test_symlink_se_odmitne(self):
        r = N.priprav("x.zip", zip_z(DOBRY, symlink=("odkaz", "/etc/passwd")))
        self.assertFalse(r["ok"])
        self.assertIn("symbolický odkaz", r["detail"])

    def test_bez_manifestu_a_spatne_jmeno(self):
        self.assertFalse(N.priprav("x.zip", zip_z({"README.md": "x"}))["ok"])
        r = N.priprav("x.zip", zip_z({".claude-plugin/plugin.json": json.dumps({"name": "Špatné Jméno"})}))
        self.assertFalse(r["ok"])
        r = N.priprav("x.zip", zip_z({".claude-plugin/plugin.json": "{nejson"}))
        self.assertFalse(r["ok"])

    def test_nezip_prazdny_a_velky(self):
        self.assertFalse(N.priprav("x.zip", b"neni zip")["ok"])
        self.assertFalse(N.priprav("x.zip", b"")["ok"])
        with mock.patch.object(N, "MAX_ARCHIV", 10):
            self.assertFalse(N.priprav("x.zip", zip_z(DOBRY))["ok"])

    def test_zip_bomba_a_pocet_souboru(self):
        with mock.patch.object(N, "MAX_ROZBALENO", 100):
            r = N.priprav("x.zip", zip_z({**DOBRY, "velky.txt": "0" * 5000}))
        self.assertFalse(r["ok"])
        with mock.patch.object(N, "MAX_SOUBORU", 2):
            self.assertFalse(N.priprav("x.zip", zip_z(DOBRY))["ok"])

    def test_marketplace_archiv(self):
        mj = json.dumps({"name": "cizi-trh", "plugins": []})
        r = N.priprav("t.zip", zip_z({".claude-plugin/marketplace.json": mj}))
        self.assertTrue(r["ok"])
        self.assertEqual((r["druh"], r["nazev"]), ("marketplace", "cizi-trh"))

    def test_hooks_a_mcp_se_ohlasi(self):
        r = N.priprav("x.zip", zip_z({**DOBRY, "hooks/hooks.json": "{}", ".mcp.json": json.dumps({"mcpServers": {"s": {"url": "https://x.example/mcp"}}})}))
        self.assertTrue(r["obsah"]["hooks"])
        self.assertEqual(r["obsah"]["mcp"][0]["name"], "s")


class Instalace(unittest.TestCase):
    def test_instalace_a_aktualizace(self):
        volano = []

        def akce(co, pid="", prikaz_sha="", zdroj=""):
            volano.append((co, pid or zdroj))
            return {"ok": True, "message": "ok"}
        trhy = [[], [{"name": "nahrane"}], [{"name": "nahrane"}]]
        kat = [{"installed": []}, {"installed": [{"id": "demo@nahrane"}]}]
        with mock.patch.object(pluginy, "akce", side_effect=akce), mock.patch.object(N, "_trhy", side_effect=lambda: trhy.pop(0)), \
                mock.patch.object(pluginy, "_cli", return_value=(0, "", "")), mock.patch.object(pluginy, "katalog", side_effect=lambda *_: kat.pop(0)):
            r1 = N.potvrd(N.priprav("demo.zip", zip_z(DOBRY))["token"])
            self.assertTrue(r1["ok"], r1)
            self.assertEqual(r1["id"], "demo@nahrane")
            self.assertEqual(volano, [("marketplace-add", N.slozka()), ("install", "demo@nahrane")])
            mj = json.load(open(os.path.join(N.slozka(), ".claude-plugin", "marketplace.json"), encoding="utf-8"))
            self.assertEqual(mj["name"], "nahrane")
            ver1 = mj["plugins"][0]["version"]
            self.assertTrue(ver1.startswith("1.2.0+"))
            # opravený archiv se stejnou verzí = jiný otisk = aktualizace
            r2 = N.potvrd(N.priprav("demo.zip", zip_z({**DOBRY, "commands/c.md": "jiný obsah"}))["token"])
            self.assertTrue(r2["ok"])
            self.assertEqual(volano[-1], ("update", "demo@nahrane"))
            mj = json.load(open(os.path.join(N.slozka(), ".claude-plugin", "marketplace.json"), encoding="utf-8"))
            self.assertNotEqual(mj["plugins"][0]["version"], ver1)
        self.assertIn("aktualizovaný", r2["message"])

    def test_neplatny_zeton(self):
        self.assertFalse(N.potvrd("../../etc")["ok"])
        self.assertFalse(N.potvrd("0" * 24)["ok"])


class NoveVerze(unittest.TestCase):
    def setUp(self):
        self.trh = os.path.join(TMP, "marketplaces", "m")
        os.makedirs(os.path.join(self.trh, ".claude-plugin"), exist_ok=True)
        os.makedirs(os.path.join(TMP, "plugins"), exist_ok=True)
        json.dump({"m": {"installLocation": self.trh}}, open(os.path.join(TMP, "plugins", "known_marketplaces.json"), "w"))

    def _trh(self, plugins):
        json.dump({"name": "m", "plugins": plugins}, open(os.path.join(self.trh, ".claude-plugin", "marketplace.json"), "w"))

    def test_verze_v_zaznamu(self):
        self._trh([{"name": "a", "source": "./a", "version": "2.0.0"}, {"name": "b", "source": "./b", "version": "1.0.0"}])
        self.assertEqual(A._jedno("a@m", {"version": "1.0.0"}, {})["nova"], "2.0.0")
        self.assertIsNone(A._jedno("b@m", {"version": "1.0.0"}, {}))
        self.assertIsNone(A._jedno("neni@m", {"version": "1"}, {}))

    def test_porovnani_souboru_bez_verze(self):
        self._trh([{"name": "c", "source": "./c"}])
        zdroj, kopie = os.path.join(self.trh, "c"), os.path.join(TMP, "kopie-c")
        for d in (zdroj, kopie):
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, "x.md"), "w").write("stejne")
        open(os.path.join(kopie, "navic.txt"), "w").write("jen v kopii")     # nevadí
        i = {"version": "abc1234abc12", "installPath": kopie}
        self.assertIsNone(A._jedno("c@m", i, {}))
        open(os.path.join(zdroj, "x.md"), "w").write("novejsi")
        self.assertEqual(A._jedno("c@m", i, {})["nova"], "novější")

    def test_vzdaleny_commit(self):
        self._trh([{"name": "d", "source": {"source": "github", "repo": "a/b"}}])
        i = {"version": "1111111aaaa2", "gitCommitSha": "1111111aaaa2" + "0" * 28}
        self.assertEqual(A._jedno("d@m", i, {"d@m": "2222222" + "0" * 33})["nova"], "2222222")
        self.assertIsNone(A._jedno("d@m", i, {"d@m": i["gitCommitSha"]}))

    def test_porovnani_verzi_aladin(self):
        self.assertTrue(A._novejsi("1.10.0", "1.9.0"))
        self.assertFalse(A._novejsi("1.0.0", "1.0.0"))
        self.assertFalse(A._novejsi("1.0", "1.0.1"))

    def test_kontrola_cte_instalovane_a_obnova_je_omezena(self):
        self._trh([{"name": "a", "source": "./a", "version": "2.0.0"}])
        json.dump({"plugins": {"a@m": [{"scope": "user", "version": "1.0.0"}], "x@builtin": [{"version": "unknown"}]}},
                  open(os.path.join(TMP, "plugins", "installed_plugins.json"), "w"))
        with mock.patch.object(A, "obnov", return_value=False):
            k = A.kontrola()
        self.assertEqual(list(k["nove"]), ["a@m"])
        self.assertEqual(k["nove"]["a@m"]["rozsah"], "user")
        # obnova nejvýš jednou za 6 hodin
        A._uloz_stav({"obnoveno": __import__("time").time()})
        with mock.patch.object(A.threading, "Thread") as vlakno:
            self.assertFalse(A.obnov())
            vlakno.assert_not_called()
            self.assertTrue(A.obnov(sila=True))
            vlakno.assert_called_once()
        A._BEZI["on"] = False


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
