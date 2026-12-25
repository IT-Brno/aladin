#!/usr/bin/env python3
"""gateway/zaloha.sh with HUB_ZALOHA_VZDALENE: streamed off the server, readable after decryption,
nothing left on the disk, old backups pruned, a cut upload never passes for a backup.
Runs the real script with real gpg, zstd and rclone (local folder as the remote)."""
import glob
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKRIPT = os.path.join(ROOT, "gateway", "zaloha.sh")
CHYBI = [p for p in ("rclone", "gpg", "zstd", "tar") if not shutil.which(p)]


def soubor(cesta, data):
    with open(cesta, "wb") as fh:
        fh.write(data)


def cti(cesta):
    with open(cesta) as fh:
        return fh.read()


@unittest.skipIf(CHYBI, "missing: " + ", ".join(CHYBI))
class ZalohaVzdalene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.klice = tempfile.mkdtemp(prefix="gk")
        cls.genv = dict(os.environ, GNUPGHOME=cls.klice)
        subprocess.run(["gpg", "--batch", "--quiet", "--passphrase", "", "--quick-gen-key", "zaloha@test", "rsa2048",
                        "encr", "never"], env=cls.genv, check=True, capture_output=True)
        cls.verejny = subprocess.run(["gpg", "--armor", "--export"], env=cls.genv, check=True, capture_output=True).stdout

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["gpgconf", "--kill", "all"], env=cls.genv, capture_output=True)
        shutil.rmtree(cls.klice, ignore_errors=True)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src, self.dest, self.cil = (os.path.join(self.tmp, n) for n in ("hub", "dest", "cil"))
        os.makedirs(os.path.join(self.src, "users", "a", ".cache"))
        os.makedirs(self.cil)
        self.zapis("users/a/prace.txt", "prvni")
        self.zapis("users/a/.cache/x", "cache")
        self.key = os.path.join(self.tmp, "k.asc")
        soubor(self.key, self.verejny)
        soubor(os.path.join(self.tmp, "rc.conf"), b"")
        # the target comes from the settings file; the count of full ones is overridden by the environment
        soubor(os.path.join(self.tmp, "zaloha.conf"), f"# cil\nHUB_ZALOHA_VZDALENE={self.cil}\nHUB_ZALOHA_KEEP=9\n".encode())

    def zapis(self, rel, text):
        soubor(os.path.join(self.src, rel), text.encode())

    def spust(self, *args, cesta=""):
        e = dict(os.environ, HUB_ZALOHA_SRC=self.src, HUB_ZALOHA_DEST=self.dest, HUB_ZALOHA_KEY=self.key,
                 HUB_ZALOHA_GNUPG=os.path.join(self.tmp, "ring"),
                 HUB_ZALOHA_LOG=os.path.join(self.tmp, "log"), HUB_ZALOHA_NASTAVENI=os.path.join(self.tmp, "zaloha.conf"),
                 HUB_ZALOHA_RCLONE=os.path.join(self.tmp, "rc.conf"), HUB_ZALOHA_KEEP="2", HUB_ZALOHA_ROZDILY="2",
                 PATH=(cesta + ":" if cesta else "") + os.environ["PATH"])
        return subprocess.run(["bash", SKRIPT, *args], env=e, capture_output=True, text=True)

    def v_ulozisti(self):
        return sorted(os.path.basename(f) for f in glob.glob(self.cil + "/hub-*"))

    def obsah(self, name):
        kam = tempfile.mkdtemp(dir=self.tmp)
        subprocess.run(f"gpg --batch --quiet --decrypt '{self.cil}/{name}' | zstd -dq | tar -xf - -C '{kam}'",
                       shell=True, check=True, env=self.genv, capture_output=True)
        return kam

    def test_plna_a_rozdilova(self):
        r = self.spust()
        self.assertEqual(r.returncode, 0, r.stderr + cti(os.path.join(self.tmp, "log")))
        (plna,) = self.v_ulozisti()
        kam = self.obsah(plna)
        self.assertEqual(cti(kam + "/hub/users/a/prace.txt"), "prvni")
        self.assertFalse(os.path.exists(kam + "/hub/users/a/.cache"))
        # nothing but the marks stays on the server
        self.assertEqual(sorted(f for f in os.listdir(self.dest) if not f.startswith(".")), ["vzdalena", "vzdalena-plna"])
        # pretend the full one is from yesterday: the next run makes a differential with new files only
        stara = "hub-" + subprocess.run(["date", "-d", "yesterday", "+%Y%m%d-%H%M"], capture_output=True,
                                        text=True).stdout.strip() + ".tar.zst.gpg"
        os.rename(os.path.join(self.cil, plna), os.path.join(self.cil, stara))
        self.zapis("users/a/nove.txt", "druhy")
        self.assertEqual(self.spust().returncode, 0)
        rozdil = [n for n in self.v_ulozisti() if "-rozdil-od-" in n]
        self.assertEqual(len(rozdil), 1)
        self.assertEqual(cti(self.obsah(rozdil[0]) + "/hub/users/a/nove.txt"), "druhy")

    def test_uklid_starych(self):
        for n in ("hub-20250101-0130", "hub-20250108-0130", "hub-20250115-0130", "hub-20250102-0130-rozdil-od-20250101-0130"):
            soubor(os.path.join(self.cil, n + ".tar.zst.gpg"), b"x")
        soubor(os.path.join(self.cil, "poznamka.txt"), b"cizi")
        self.assertEqual(self.spust().returncode, 0)
        zbylo = self.v_ulozisti()
        self.assertEqual(len(zbylo), 2)
        self.assertIn("hub-20250115-0130.tar.zst.gpg", zbylo)
        self.assertTrue(os.path.exists(os.path.join(self.cil, "poznamka.txt")))

    def test_useknute_nahravani_neni_zaloha(self):
        stara = os.path.join(self.cil, "hub-20250101-0130.tar.zst.gpg")
        soubor(stara, b"x")
        bin_ = os.path.join(self.tmp, "bin")
        os.makedirs(bin_)
        with open(bin_ + "/rclone", "w") as fh:   # rcat stores only a part and still says it is fine
            fh.write('#!/bin/bash\nfor a in "$@"; do last="$a"; done\n'
                     'if [[ " $* " == *" rcat "* ]]; then mkdir -p "$(dirname "$last")"; head -c 50 >"$last"; cat >/dev/null; exit 0; fi\n'
                     f'exec {shutil.which("rclone")} "$@"\n')
        os.chmod(bin_ + "/rclone", 0o755)
        r = self.spust(cesta=bin_)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.v_ulozisti(), ["hub-20250101-0130.tar.zst.gpg"])
        self.assertFalse(os.path.exists(os.path.join(self.dest, "vzdalena")))

    def test_nedostupne_uloziste(self):
        shutil.rmtree(self.cil)
        self.assertNotEqual(self.spust().returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.dest, "vzdalena")))


if __name__ == "__main__":
    unittest.main()
