#!/usr/bin/env python3
"""gateway/uklid_tydne.py: what is offered, that nothing else can be deleted, the bin and back,
the weekly window and its switch.

    python3 tools/test_uklid_tydne.py
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-uklid-test-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_ULOZISTE_DIR"] = os.path.join(TMP, "gateway", "uloziste")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")

from gateway import uklid_tydne as ut  # noqa: E402
from gateway import uloziste, workspace  # noqa: E402

USER = {"id": 7, "email": "tester@example.com", "name": "Tester"}
MB = 1024 * 1024
DEN = 86400


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Uklid(unittest.TestCase):
    def setUp(self):
        os.makedirs(os.path.join(TMP, "users"), exist_ok=True)
        self.home = tempfile.mkdtemp(dir=os.path.join(TMP, "users"))
        shutil.rmtree(uloziste.DIR, ignore_errors=True)
        os.makedirs(uloziste.DIR)
        puvodni = workspace.home_for
        workspace.home_for = lambda user: self.home
        self.addCleanup(setattr, workspace, "home_for", puvodni)
        for name, hodnota in (("MIN_SLOZKA", MB), ("MIN_SOUBOR", MB), ("MIN_UKAZAT", MB)):
            self.addCleanup(setattr, ut, name, getattr(ut, name))
            setattr(ut, name, hodnota)

    def napis(self, rel, bajtu=2 * MB, dni=60, obsah=b"x"):
        path = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write((obsah * (bajtu // len(obsah) + 1))[:bajtu])
        t = time.time() - dni * DEN
        os.utime(path, (t, t))
        return path

    def sken(self, **zmeny):
        rec = dict(uloziste.skenuj_domov(self.home), uid=7, email=USER["email"], **zmeny)
        uloziste._ulozit(uloziste.SKEN, {"cas": rec["cas"], "lide": {"7": rec}})
        return rec

    def polozka(self, druh):
        return next((p for p in ut.nabidka(USER) if p["druh"] == druh), None)

    def je(self, rel):
        return os.path.lexists(os.path.join(self.home, rel))

    def test_skutecny_rozbor(self):
        self.napis("stary/data.bin", 3 * MB)
        self.napis("stary/node_modules/x/a.js", 25 * MB)
        self.napis("zivy/data.bin", 3 * MB, dni=0)
        self.napis("Obsidian/tester/priloha.bin", 3 * MB)
        self.napis(".ssh/velky.bin", 3 * MB)
        self.napis(".cache/uv/kolo.whl", 60 * MB)
        self.sken()
        self.assertEqual({(p["druh"], p["cesta"]) for p in ut.nabidka(USER)},
                         {("slozka", "stary"), ("node_modules", "stary/node_modules"), ("mezipamet", ".cache/uv")})
        self.assertTrue(self.polozka("mezipamet")["vybrano"])
        self.assertFalse(self.polozka("slozka")["vybrano"])

    def test_docasne_hned_a_slozka_do_kose(self):
        self.napis("stary/data.bin", 3 * MB)
        self.napis(".cache/uv/kolo.whl", 60 * MB)
        os.chmod(os.path.join(self.home, ".cache/uv"), 0o500)      # read-only folders must go too
        self.sken()
        r = ut.smazat(USER, [p["id"] for p in ut.nabidka(USER)], spustit=False)
        self.assertEqual((r["hotovo"], r["chyby"]), (2, []))
        self.assertGreater(r["uvolneno"], 50 * MB)
        self.assertGreater(r["do_kose"], 2 * MB)
        self.assertFalse(self.je("stary"))
        self.assertEqual(os.listdir(os.path.join(self.home, ".cache/uv")), [])   # the folder itself stays
        self.assertEqual(ut.nabidka(USER), [])
        ut.vysypat(USER)
        (k,) = ut.prehled(USER)["kos"]
        self.assertEqual(os.listdir(os.path.join(self.home, ut.KOS)), [k["id"]])  # only the folder waits
        self.assertEqual(ut.vratit(USER, k["id"]), "stary")
        self.assertTrue(self.je("stary/data.bin"))
        self.assertEqual(ut.prehled(USER)["kos"], [])

    def test_kos_se_vysype_po_tydnu(self):
        self.napis("stary/data.bin", 3 * MB)
        self.sken()
        ut.smazat(USER, [self.polozka("slozka")["id"]], spustit=False)
        ut.vysypat(USER, now=time.time() + 6.9 * DEN)
        self.assertEqual(len(ut.prehled(USER)["kos"]), 1)
        ut.vysypat(USER, now=time.time() + 7.1 * DEN)
        self.assertEqual(ut.prehled(USER)["kos"], [])
        self.assertEqual(os.listdir(os.path.join(self.home, ut.KOS)), [])

    def test_vratit_neprepise_nove(self):
        self.napis("stary/data.bin", 3 * MB)
        self.sken()
        ut.smazat(USER, [self.polozka("slozka")["id"]], spustit=False)
        self.napis("stary/nove.txt", 10, dni=0)
        with self.assertRaises(ValueError):
            ut.vratit(USER, ut.prehled(USER)["kos"][0]["id"])
        self.assertTrue(self.je("stary/nove.txt"))
        self.assertEqual(len(ut.prehled(USER)["kos"]), 1)

    def test_jen_z_nabidky(self):
        self.napis("stary/data.bin", 3 * MB)
        self.napis("zivy/data.bin", 3 * MB, dni=0)
        self.sken()
        for spatne in (["zivy"], ["../jiny"], [ut._id("slozka", "zivy")], [], None):
            with self.subTest(ids=spatne), self.assertRaises(ValueError):
                ut.smazat(USER, spatne, spustit=False)
        self.assertTrue(self.je("zivy/data.bin"))

    def test_odkaz_misto_slozky(self):
        cizi = os.path.join(TMP, "users", "cizi")
        os.makedirs(os.path.join(cizi, "stary"), exist_ok=True)
        self.napis("stary/data.bin", 3 * MB)
        self.napis("obal/archiv.zip", 11 * MB)
        self.napis("obal/zivy.txt", 10, dni=0)
        self.sken()
        self.assertEqual({p["druh"] for p in ut.nabidka(USER)}, {"slozka", "archiv"})
        idents = [p["id"] for p in ut.nabidka(USER)]
        shutil.rmtree(os.path.join(self.home, "stary"))
        shutil.rmtree(os.path.join(self.home, "obal"))
        os.symlink(os.path.join(cizi, "stary"), os.path.join(self.home, "stary"))
        os.symlink(cizi, os.path.join(self.home, "obal"))
        with open(os.path.join(cizi, "archiv.zip"), "w") as fh:
            fh.write("cizi")
        with self.assertRaises(ValueError):
            ut.smazat(USER, idents, spustit=False)
        self.assertTrue(os.path.isdir(os.path.join(cizi, "stary")))
        self.assertTrue(os.path.isfile(os.path.join(cizi, "archiv.zip")))

    def test_stejne_kopie_nechaji_jednu(self):
        for rel in ("a/video.mp4", "b/video.mp4", "c/video.mp4"):
            self.napis(rel, 6 * MB, dni=1, obsah=b"abc")
        self.sken()
        p = self.polozka("duplicity")
        self.assertEqual(len(p["cesty"]), 2)
        ut.smazat(USER, [p["id"]], spustit=False)
        self.assertEqual([self.je(f"{x}/video.mp4") for x in "abc"], [True, False, False])
        self.assertEqual(len(ut.prehled(USER)["kos"]), 2)

    def test_sberna_slozka_po_projektech(self):
        self.napis("projects/stary/data.bin", 3 * MB)
        self.napis("projects/dalsi/video.mp4", 101 * MB, dni=40)
        self.napis("projects/zivy/data.bin", 3 * MB, dni=0)
        self.sken()
        self.assertEqual({(p["druh"], p["cesta"]) for p in ut.nabidka(USER)},
                         {("slozka", "projects/stary"), ("slozka", "projects/dalsi")})

    def test_bezici_program_se_nenabizi(self):
        path = self.napis("sluzba/.venv/lib/a.py", 25 * MB)
        self.napis("sluzba/app.py", 100)
        self.sken()
        self.assertEqual({p["druh"] for p in ut.nabidka(USER)}, {"venv", "slozka"})
        os.utime(path, (time.time(), os.stat(path).st_mtime))     # read today, not changed
        self.sken()
        self.assertEqual(ut.nabidka(USER), [])

    def test_vnoreny_se_pocita_jednou(self):
        self.napis("stary/data.bin", 12 * MB)
        self.napis("stary/node_modules/x/a.js", 25 * MB)
        self.sken()
        nabidka = ut.nabidka(USER)
        self.assertEqual({p["druh"] for p in nabidka}, {"slozka", "node_modules"})
        slozka = self.polozka("slozka")
        self.assertEqual(ut.soucet(nabidka), slozka["bajtu"])
        r = ut.smazat(USER, [p["id"] for p in nabidka], spustit=False)
        self.assertEqual(r, {"hotovo": 2, "chyby": [], "uvolneno": 0, "do_kose": slozka["bajtu"]})
        self.assertEqual([k["cesta"] for k in ut.prehled(USER)["kos"]], ["stary"])

    def test_jednou_tydne_nechat_a_vypnout(self):
        self.napis("stary/data.bin", 3 * MB)
        self.sken()
        self.assertTrue(ut.prehled(USER)["ukazat"])
        ut.videno(USER)
        self.assertFalse(ut.prehled(USER)["ukazat"])
        self.sken(cas=int(time.time() + 7.5 * DEN))
        self.assertTrue(ut.prehled(USER, now=time.time() + 8 * DEN)["ukazat"])
        ut.nastavit(USER, False)
        self.assertFalse(ut.prehled(USER, now=time.time() + 8 * DEN)["ukazat"])
        ut.nastavit(USER, True)
        ut.nechat(USER, self.polozka("slozka")["id"])
        self.sken()                                            # a kept thing does not come back with a new scan
        self.assertEqual(ut.nabidka(USER), [])
        self.assertEqual(ut.prehled(USER)["nechano"], 1)
        ut.ukazat_nechane(USER)
        self.assertTrue(self.polozka("slozka"))

    def test_soubory_programu_se_nenabizi(self):
        # deleting one file from inside a database or a program breaks the whole of it
        for rel in ("mariadb/data/ibdata1", "app/lib/jadro.so", "repo/.git/objects/pack/a.pack"):
            self.napis(rel, 101 * MB, dni=60)
            self.napis(rel.split("/")[0] + "/zivy.txt", 10, dni=0)
        self.napis("app/video.mp4", 101 * MB, dni=60, obsah=b"v")
        self.sken()
        self.assertEqual([(p["druh"], p["cesta"]) for p in ut.nabidka(USER)], [("velky", "app/video.mp4")])

    def test_odkladiste_starych_chatu(self):
        tmp = ".cache/claude-tmp/claude-1/projekt/"
        self.napis(tmp + "stary/a.bin", 30 * MB, dni=20)
        self.napis(tmp + "zivy/a.bin", 30 * MB, dni=20)
        self.napis(tmp + "zivy/b.txt", 10, dni=1)
        self.sken()
        p = self.polozka("odkladiste")
        self.assertEqual((p["cesty"], p["vybrano"]), ([tmp + "stary"], True))
        ut.smazat(USER, [p["id"]], spustit=False)
        self.assertEqual((self.je(tmp + "stary"), self.je(tmp + "zivy/a.bin")), (False, True))
        self.assertEqual(ut.prehled(USER)["kos"], [])

    def test_kos_se_nenabizi_ani_nehlasi(self):
        self.napis("stary/archiv.zip", 12 * MB)
        self.sken()
        ut.smazat(USER, [self.polozka("slozka")["id"]], spustit=False)
        rec = self.sken()
        self.assertEqual(rec["nalezy"], [])
        self.assertEqual(ut.nabidka(USER), [])


if __name__ == "__main__":
    unittest.main()
