"""Dvě chyby, které se projeví jen na Windows. Spuštění: py -3 tests/test_windows_soubory.py"""
import json, os, subprocess, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import core, fronta, nahravani, zrcadlo


class Nahravani(unittest.TestCase):
    def test_start_nenecha_bezet_sirotka(self):
        d = tempfile.mkdtemp()
        spustene = []
        puvodni = (nahravani.slozka, nahravani._soubor_stavu, nahravani.prikaz, nahravani.lze, nahravani._zije,
                   subprocess.Popen)

        def popen(*a, **k):
            p = puvodni[5](*a, **k)
            spustene.append(p)
            return p

        nahravani.slozka = lambda: d
        nahravani._soubor_stavu = lambda: os.path.join(d, "stav.json")
        # místo ffmpeg proces, který jen běží a drží přesměrovaný log, stejně jako on
        nahravani.prikaz = lambda cil, zvuk: [sys.executable, "-c", "import time; time.sleep(30)"]
        nahravani.lze = lambda: ""
        nahravani._zije = lambda pid, cil: any(p.pid == pid and p.poll() is None for p in spustene)
        subprocess.Popen = popen
        try:
            out = nahravani.start()
            self.assertTrue(out["bezi"], out)
            self.assertTrue(os.path.isfile(os.path.join(d, "stav.json")), "bez stavu nejde nahrávání zastavit")
            nahravani.start()
            self.assertEqual(len(spustene), 1, "druhé kliknutí spustilo další nahrávání")
        finally:
            (nahravani.slozka, nahravani._soubor_stavu, nahravani.prikaz, nahravani.lze, nahravani._zije,
             subprocess.Popen) = puvodni
            for p in spustene:
                p.kill()
                p.wait()


class ZapisPriCteni(unittest.TestCase):
    """os.replace na Windows skončí WinError 5, když cíl někdo zrovna čte."""

    def _behem_cteni(self, cil, zapis):
        with open(cil, "w", encoding="utf-8") as fh:
            fh.write("{}")
        ctenar = open(cil, encoding="utf-8")
        t = threading.Timer(0.3, ctenar.close)
        t.start()
        try:
            zapis()
        finally:
            t.join()

    def test_kopie_chatu(self):
        cil = os.path.join(tempfile.mkdtemp(), "hub-zrcadlo.json")
        puvodni, zrcadlo.STAV = zrcadlo.STAV, cil
        try:
            self._behem_cteni(cil, lambda: zrcadlo._uloz({"a": 1}))
            with open(cil, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), {"a": 1})
        finally:
            zrcadlo.STAV = puvodni


if __name__ == "__main__":
    unittest.main(verbosity=2)
