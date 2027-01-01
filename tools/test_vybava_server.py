"""Skills and app plugins go from the computer to the server space (hub/vybava_server.py)."""
import base64
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ["HOME"] = os.environ["USERPROFILE"] = tmp
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import core, pluginy, vybava_server as v   # noqa: E402

CHYBY = []


def over(co, ok):
    print(("ok   " if ok else "FAIL ") + co)
    if not ok:
        CHYBY.append(co)


def napis(cesta, text):
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    with open(cesta, "w", encoding="utf-8") as fh:
        fh.write(text)


def telo(jmeno, text, druh="skill", **dalsi):
    return {"druh": druh, "jmeno": jmeno, **dalsi,
            "soubory": {"SKILL.md": base64.b64encode(text.encode()).decode()}}


SKILLY = os.path.join(core.CLAUDE_DIR, "skills")
over("zkouška běží v dočasné složce", core.CLAUDE_DIR.startswith(tmp))

# which folders leave the computer
napis(os.path.join(SKILLY, "ceny", "SKILL.md"), "# ceny")
napis(os.path.join(SKILLY, "tajny", "SKILL.md"), "# klíč sk-ant-" + "a" * 30)
napis(os.path.join(SKILLY, "sklic", "SKILL.md"), "# x")
napis(os.path.join(SKILLY, "sklic", ".env"), "A=1")
synced = os.path.join(SKILLY, "synced", "ucet")
napis(os.path.join(synced, "muj", "SKILL.md"), "# muj")
napis(os.path.join(synced, "docs", "SKILL.md"), "# docs")
napis(os.path.join(synced, "manifest.json"),
      '{"skills":[{"name":"muj","source":"user"},{"name":"docs","source":"anthropic"}]}')
over("vlastní skilly, ne od Anthropic",
     sorted(j for d, j, c in v.polozky() if d == "skill") == ["ceny", "muj", "sklic", "tajny"])
over("s klíčem se neposílá", v.nacti_slozku(os.path.join(SKILLY, "tajny")) is None)
over("s .env se neposílá", v.nacti_slozku(os.path.join(SKILLY, "sklic")) is None)

# receiving on the server
over("nový skill se uloží", v.prijmout(telo("novy", "jedna"))["stav"] == "ulozeno")
over("nová verze z počítače se přepíše", v.prijmout(telo("novy", "dva"))["stav"] == "ulozeno")
napis(os.path.join(SKILLY, "novy", "SKILL.md"), "upraveno na serveru")
over("úprava na serveru zůstává", v.prijmout(telo("novy", "tri"))["stav"] == "ponechano")
over("vlastní serverový skill zůstává", v.prijmout(telo("ceny", "jiny"))["stav"] == "ponechano")
for spatne in ({"druh": "skill", "jmeno": "../x", "soubory": {}},
               {"druh": "skill", "jmeno": "a", "soubory": {"../../x": "YQ=="}},
               {"druh": "jine", "jmeno": "a", "soubory": {"a": "YQ=="}}, telo("synced", "x")):
    over("odmítne " + str(spatne.get("jmeno")) + " " + str(list(spatne["soubory"]))[:20], v.prijmout(spatne)["ok"] is False)
r = v.prijmout(telo("muj-plugin", "x", druh="plugin", zapnuto=True))
over("plugin se uloží mezi pluginy appky",
     r["stav"] == "ulozeno" and os.path.isfile(os.path.join(pluginy.slozka(), "muj-plugin", "SKILL.md")))

print(f"\n{len(CHYBY)} chyb" if CHYBY else "\nvše ok")
sys.exit(1 if CHYBY else 0)
