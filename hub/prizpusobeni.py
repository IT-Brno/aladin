"""
Přizpůsobení — osobní nastavení člověka (Nastavení → Přizpůsobit → O mně a Aladin).

Drží se v hub-config.json pod klíčem `prizpusobeni`, takže je na počítači
jedno pro celý hub a v prostoru na serveru má každý své (hub-config prostoru):

    {"o_mne": "…", "jak_odpovidat": "…", "osloveni": "ty", "delka": "strucne",
     "jazyk": "cs", "pokyny_zapnute": true,
     "veta": "Co dnes postavíme?", "rychle": [{"nazev": "…", "text": "…"}],
     "akcent": "#e0356b"}

- `o_mne`, `jak_odpovidat`, `osloveni`, `delka`, `jazyk` → `pokyn()`: kousek
  textu do --append-system-prompt každého chatu s Claudem (core.cmd_agent).
  `pokyny_zapnute: false` ho dočasně vypne a nic se nesmaže.
- `veta` → věta pod pozdravem na úvodní obrazovce (místo náhodné).
- `rychle` → vlastní rychlé zprávy pod polem na úvodu (hub/static/prizpusobit.js).
- `akcent` → barva zvýraznění okna ("" = výchozí neutrální, hub/static/prizpusobit.css).

Nic z toho není tajné, a proto to jde i exportovat do souboru (`export()`)
a vrátit (`importuj()`).
"""
import re

from . import core

KLIC = "prizpusobeni"
MAX_TEXT = 2000          # o_mne a jak_odpovidat — jde do každého chatu, tak ať to nežere kontext
MAX_VETA = 120
MAX_RYCHLE = 8
MAX_NAZEV = 40
MAX_RYCHLA = 2000
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

OSLOVENI = {
    "": "",
    "ty": "Tykej mi.",
    "vy": "Vykej mi.",
}
DELKY = {
    "": "",
    "strucne": "Odpovídej stručně: jen to podstatné, bez úvodů, shrnutí a opakování.",
    "podrobne": "Odpovídej podrobně: vysvětli postup, souvislosti a proč, klidně s příklady.",
}
JAZYKY = {
    "": "",
    "cs": "Odpovídej česky, i když napíšu jinak.",
    "sk": "Odpovídej slovensky, i když napíšu jinak.",
    "en": "Odpovídej anglicky (in English), i když napíšu jinak.",
    "de": "Odpovídej německy (auf Deutsch), i když napíšu jinak.",
}

VYCHOZI = {
    "o_mne": "",
    "jak_odpovidat": "",
    "osloveni": "",
    "delka": "",
    "jazyk": "",
    "pokyny_zapnute": True,
    "veta": "",
    "rychle": [],
    "akcent": "",
}


def _text(v, limit, jeden_radek=False):
    s = str(v if v is not None else "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Řídicí znaky (kromě nového řádku a tabulátoru) nemají v pokynu co dělat.
    s = "".join(ch for ch in s if ch in "\n\t" or ord(ch) >= 32)
    if jeden_radek:
        s = " ".join(s.split())
    else:
        s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s[:limit].strip()


def _volba(v, moznosti, co):
    v = str(v or "")
    if v not in moznosti:
        raise ValueError(f"Neznámá volba: {co}.")
    return v


def _rychle(v):
    if v in (None, ""):
        return []
    if not isinstance(v, list):
        raise ValueError("Rychlé zprávy musí být seznam.")
    out = []
    for r in v:
        if isinstance(r, str):
            r = {"text": r}
        if not isinstance(r, dict):
            continue
        text = _text(r.get("text"), MAX_RYCHLA)
        if not text:
            continue
        nazev = _text(r.get("nazev"), MAX_NAZEV, jeden_radek=True) or _text(text, MAX_NAZEV, jeden_radek=True)
        out.append({"nazev": nazev, "text": text})
        if len(out) >= MAX_RYCHLE:
            break
    return out


def normalizuj(data, zaklad=None):
    """Očištěné nastavení: `zaklad` (nebo výchozí) + známé klíče z `data`.
    Neznámé klíče se zahodí, špatná volba vyhodí ValueError s větou pro člověka."""
    if not isinstance(data, dict):
        raise ValueError("Nastavení musí být objekt.")
    out = dict(VYCHOZI)
    if isinstance(zaklad, dict):
        out.update({k: zaklad[k] for k in VYCHOZI if k in zaklad})
    if "o_mne" in data:
        out["o_mne"] = _text(data["o_mne"], MAX_TEXT)
    if "jak_odpovidat" in data:
        out["jak_odpovidat"] = _text(data["jak_odpovidat"], MAX_TEXT)
    if "osloveni" in data:
        out["osloveni"] = _volba(data["osloveni"], OSLOVENI, "tykání")
    if "delka" in data:
        out["delka"] = _volba(data["delka"], DELKY, "délka odpovědí")
    if "jazyk" in data:
        out["jazyk"] = _volba(data["jazyk"], JAZYKY, "jazyk odpovědí")
    if "pokyny_zapnute" in data:
        out["pokyny_zapnute"] = data["pokyny_zapnute"] is not False
    if "veta" in data:
        out["veta"] = _text(data["veta"], MAX_VETA, jeden_radek=True)
    if "rychle" in data:
        out["rychle"] = _rychle(data["rychle"])
    if "akcent" in data:
        a = str(data["akcent"] or "").strip()
        if a and not HEX_RE.match(a):
            raise ValueError("Barva musí vypadat jako #rrggbb.")
        out["akcent"] = a.lower()
    return out


def nacti(cfg=None):
    """Uložené nastavení (vždy úplné, s výchozími hodnotami)."""
    raw = (cfg if cfg is not None else core.CONFIG).get(KLIC)
    try:
        return normalizuj(raw if isinstance(raw, dict) else {})
    except ValueError:
        # Ručně rozbitý hub-config: radši výchozí než pád hubu.
        out = dict(VYCHOZI)
        for k in VYCHOZI:
            if k in raw:
                try:
                    out[k] = normalizuj({k: raw[k]})[k]
                except (ValueError, TypeError):
                    pass
        return out


def uloz(data, nahradit=False):
    """Změní předané klíče (`nahradit` = celé nastavení podle `data`) a zapíše."""
    nove = normalizuj(data, None if nahradit else nacti())
    core.save_config({KLIC: nove})
    return nove


def pokyn(nast=None):
    """Text do --append-system-prompt ("" = nic nastaveno nebo vypnuto)."""
    n = nacti() if nast is None else normalizuj(nast)
    if not n["pokyny_zapnute"]:
        return ""
    casti = []
    if n["o_mne"]:
        casti.append("O mně:\n" + n["o_mne"])
    styl = [t for t in (OSLOVENI[n["osloveni"]], DELKY[n["delka"]], JAZYKY[n["jazyk"]]) if t]
    if n["jak_odpovidat"]:
        styl.append(n["jak_odpovidat"])
    if styl:
        casti.append("Jak mi odpovídat:\n" + "\n".join(styl))
    if not casti:
        return ""
    return ("## Osobní nastavení uživatele\n"
            "Tohle si uživatel napsal v Aladinu (Nastavení → Odpovědi a paměť) pro všechny své chaty. "
            "Řiď se tím, pokud to neodporuje pravidlům Aladina, bezpečnosti nebo tomu, co v chatu "
            "výslovně chce jinak.\n\n" + "\n\n".join(casti))


def export():
    """Soubor na přenos přizpůsobení jinam (bez tajných údajů — žádné nejsou)."""
    return {"aladin_prizpusobeni": 1, **nacti()}


def importuj(data):
    if not isinstance(data, dict) or data.get("aladin_prizpusobeni") != 1:
        raise ValueError("Tohle není soubor s přizpůsobením Aladina.")
    return uloz({k: v for k, v in data.items() if k in VYCHOZI}, nahradit=True)


def stav():
    """Odpověď pro /api/prizpusobeni: nastavení, co z něj dostane Claude, a limity."""
    n = nacti()
    return {"ok": True, "nastaveni": n, "pokyn": pokyn(n),
            "limity": {"text": MAX_TEXT, "veta": MAX_VETA, "rychle": MAX_RYCHLE,
                       "nazev": MAX_NAZEV, "rychla": MAX_RYCHLA}}
