"""
Rozložení okna — kde který blok leží a jak je velký (hub/static/rozlozeni.js,
„Upravit rozložení“ v panelu vpravo a v Nastavení → Vzhled).

V hub-config.json pod klíčem `rozlozeni`; None = výchozí rozložení. V prostoru
na serveru má každý svoje. Na telefonu se nepoužívá.

    {"lista": "nahore" | "dole",
     "sloupce": ["levy", "hlavni", "pravy"],       # pořadí sloupců zleva
     "zony": {"pravy": ["ukol", "postup"],          # bloky v pravém sloupci
              "levy_nad": [], "levy_pod": ["akce"], # nad / pod seznamem chatů
              "hlavni_nad": [], "hlavni_pod": []},  # nad / pod chatem, vedle sebe
     "rozmery": {"soubory": {"v": 240}, "akce": {"s": 320}},
     "skryte": ["prenos"],
     "tlacitka": {"lista": ["zvonek", "nastaveni"],  # horní lišta zleva
                  "menu": ["novy", "hledat"],         # nabídka nad chaty shora
                  "skryte": ["obnovit"]}}             # Nastavení schovat nejde
"""
import re

from . import core

KLIC = "rozlozeni"
SLOUPCE = ("levy", "hlavni", "pravy")
ZONY = ("levy_nad", "levy_pod", "hlavni_nad", "hlavni_pod", "pravy")
BLOK_RE = re.compile(r"^(ukol|postup|agenti|pozadi|soubory|poznamky|sdileni|prenos|ostatni|akce|stopky"
                     r"|plugin:[a-z0-9][a-z0-9._-]{0,63}(:[a-z0-9][a-z0-9._-]{0,63})?)$")
TLACITKA = ("zvonek", "obnovit", "motiv", "stazeni", "nahravani", "statistiky", "tabule", "nastaveni", "chyba",
            "novy", "firma", "hledat", "projekty", "agenti", "obsidian", "prizpusobit", "terminal")
MAX_BLOKU = 40
VYSKA = (80, 900)
SIRKA = (160, 1600)


def _bloky(v, uz):
    if not isinstance(v, list):
        raise ValueError("Bloky musí být seznam.")
    out = []
    for x in v:
        if isinstance(x, str) and BLOK_RE.match(x) and x not in uz and len(uz) < MAX_BLOKU:
            uz.add(x)
            out.append(x)
    return out


def _cislo(v, meze):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1e6:
        return None
    return int(max(meze[0], min(meze[1], v)))


def _tlacitka(d):
    """Pořadí a umístění tlačítek. Co chybí, doplní stránka na výchozí místo."""
    if d is None:
        d = {}
    if not isinstance(d, dict) or any(not isinstance(d.get(k) or [], list) for k in ("lista", "menu", "skryte")):
        raise ValueError("Tlačítka musí být objekt se seznamy.")
    uz, out = set(), {}
    for kam in ("lista", "menu"):
        out[kam] = []
        for x in d.get(kam) or []:
            if x in TLACITKA and x not in uz:
                uz.add(x)
                out[kam].append(x)
    skryte = d.get("skryte") or []
    out["skryte"] = [x for x in TLACITKA if x in skryte and x != "nastaveni"]
    return out


def normalizuj(d):
    """Vyčištěné rozložení, nebo None (výchozí). ValueError na špatný tvar."""
    if d is None:
        return None
    if not isinstance(d, dict):
        raise ValueError("Rozložení musí být objekt.")
    sloupce = d.get("sloupce")
    if not isinstance(sloupce, list) or sorted(map(str, sloupce)) != sorted(SLOUPCE):
        sloupce = list(SLOUPCE)
    zony = d.get("zony") or {}
    if not isinstance(zony, dict):
        raise ValueError("Zóny musí být objekt.")
    uz = set()
    out = {"lista": "dole" if d.get("lista") == "dole" else "nahore", "sloupce": list(sloupce),
           "zony": {z: _bloky(zony.get(z) or [], uz) for z in ZONY},
           "rozmery": {}, "skryte": _bloky(d.get("skryte") or [], set()),
           "tlacitka": _tlacitka(d.get("tlacitka"))}
    rozmery = d.get("rozmery") or {}
    if not isinstance(rozmery, dict):
        raise ValueError("Rozměry musí být objekt.")
    for blok, r in list(rozmery.items())[:MAX_BLOKU]:
        if not BLOK_RE.match(str(blok)) or not isinstance(r, dict):
            continue
        cisla = {"v": _cislo(r.get("v"), VYSKA), "s": _cislo(r.get("s"), SIRKA)}
        cisla = {k: v for k, v in cisla.items() if v is not None}
        if cisla:
            out["rozmery"][blok] = cisla
    return out


def nacti():
    try:
        return normalizuj(core.CONFIG.get(KLIC))
    except ValueError:
        return None


def uloz(d):
    nove = normalizuj(d)
    core.save_config({KLIC: nove})
    return nove


def stav():
    return {"ok": True, "nastaveni": nacti()}
