"""Pravidla uživatele se vracejí i po zkrácení konverzace (hooks/session-start.py) a automatické ukládání
změněné pravidlo přepíše (hooks/memory-autosave.py). Bez sítě, hook se pouští jako u Claude Code.

    python3 tools/test_pamet_pravidla.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "session-start.py")


class Pravidla(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pravidla-")
        self.projekt = os.path.join(self.d, ".claude", "projects", "C--Users-x")
        self.pamet = os.path.join(self.projekt, "memory")
        self.brain = os.path.join(self.d, "Obsidian", "Claude-Brain")
        os.makedirs(self.pamet)
        os.makedirs(os.path.join(self.brain, "memory"))
        self.prepis = os.path.join(self.projekt, "a.jsonl")
        open(self.prepis, "w").close()

    def poznamka(self, jmeno, telo, typ="feedback", stari=0, kam=None):
        p = os.path.join(kam or self.pamet, jmeno)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(f"---\nname: x\nmetadata:\n  type: {typ}\n---\n{telo}\n")
        t = 1_700_000_000 - stari
        os.utime(p, (t, t))

    def hook(self, source="compact", vstup=None):
        env = {**os.environ, "HOME": self.d, "USERPROFILE": self.d, "CLAUDE_CONFIG_DIR": os.path.join(self.d, ".claude")}
        data = json.dumps({"source": source, "transcript_path": self.prepis}) if vstup is None else vstup
        r = subprocess.run([sys.executable, HOOK], input=data.encode(), env=env, capture_output=True, timeout=20)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_pravidla_cela_a_nejnovejsi_prvni(self):
        self.poznamka("feedback-stare.md", "Kanalizace hnědě.", stari=500)
        self.poznamka("feedback-nove.md", "PDF úplně černě.")
        self.poznamka("project_x.md", "Tajná historie projektu.", typ="project")
        t = self.hook()
        self.assertLess(t.index("PDF úplně černě."), t.index("Kanalizace hnědě."))
        self.assertIn("platí novější", t)
        self.assertIn("právě zkrátila", t)
        self.assertNotIn("Tajná historie", t)
        self.assertNotIn("právě zkrátila", self.hook("startup"))

    def test_pamet_z_obsidianu_a_stejna_slozka_jen_jednou(self):
        self.poznamka("feedback_b.md", "Piš česky.", kam=os.path.join(self.brain, "memory"))
        self.assertIn("Piš česky.", self.hook())
        os.rmdir(self.pamet)
        try:
            os.symlink(os.path.join(self.brain, "memory"), self.pamet)
        except OSError:
            self.skipTest("bez symlinků")
        self.assertEqual(self.hook().count("Piš česky."), 1)

    def test_vejde_se_do_stropu_hooku(self):
        for i in range(40):
            self.poznamka(f"feedback-{i:02}.md", f"PRAVIDLO{i} " + "slovo " * 400, stari=i)
        with open(os.path.join(self.brain, "memory", "session-state.md"), "w", encoding="utf-8") as fh:
            fh.write("řádek stavu\n" * 3000)
        t = self.hook()
        self.assertLess(len(t), 10_000)              # delší výstup hooku Claude Code zkrátí na ukázku
        self.assertIn("PRAVIDLO0 ", t)
        self.assertIn("Další pravidla si přečti", t)

    def test_bez_pravidel_jako_driv_a_nic_ho_neshodi(self):
        with open(os.path.join(self.brain, "memory", "session-state.md"), "w", encoding="utf-8") as fh:
            fh.write("Stav XY")
        for vstup in ("", "nesmysl", "[]", '{"transcript_path": 5}', None):
            t = self.hook(vstup=vstup)
            self.assertIn("Stav XY", t)
            self.assertNotIn("PRAVIDLA", t)
        with open(os.path.join(self.pamet, "feedback-rozbita.md"), "wb") as fh:
            fh.write(b"\xff\xfe\x00---")
        self.hook()

    def test_obri_konverzace(self):
        self.assertNotIn("obří", self.hook())
        with open(self.prepis, "r+b") as fh:
            fh.truncate(1700 * 1024 * 1024)          # řídký soubor, místo nezabere
        self.assertIn("1.7 GB", self.hook())
        self.assertNotIn("obří", self.hook("startup"))

    def test_ukladani_zna_zmenu_pravidla(self):
        spec = importlib.util.spec_from_file_location("autosave", os.path.join(ROOT, "hooks", "memory-autosave.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        t = m.PROMPT.format(reason="ended", today="2026-12-22", projects="", notes="", edited="", digest="")
        self.assertIn("The latest statement wins", t)
        self.assertIn("feedback_<slug>.md", t)


if __name__ == "__main__":
    unittest.main()
