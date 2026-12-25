"""
Čas z běžné věty: „za 20 minut“, „za hodinu a půl“, „v 19:00“, „zítra v osm ráno“,
„v pátek v 10“. Používají ho okamžité povely a připomínky (hub/povely.py).

`najdi(text, ted)` vrací (kdy, začátek, konec) — kdy je datetime, čísla ukazují, která
část věty to byla — nebo None. Text má být malými písmeny a bez diakritiky (`holy`).
"""
import datetime
import re
import unicodedata

CISLA = {"jedna": 1, "jednu": 1, "jeden": 1, "dva": 2, "dve": 2, "tri": 3, "ctyri": 4, "pet": 5, "sest": 6, "sedm": 7,
         "osm": 8, "devet": 9, "deset": 10, "jedenact": 11, "dvanact": 12, "trinact": 13, "ctrnact": 14, "patnact": 15,
         "sestnact": 16, "sedmnact": 17, "osmnact": 18, "devatenact": 19, "dvacet": 20, "dvacet pet": 25, "tricet": 30,
         "ctyricet": 40, "ctyricet pet": 45, "padesat": 50, "sedesat": 60, "devadesat": 90}
_SLOVA = "|".join(sorted(CISLA, key=len, reverse=True))
_CISLO = rf"(?:\d{{1,4}}|{_SLOVA})"
DNY = ("pondeli", "utery", "stredu", "ctvrtek", "patek", "sobotu", "nedeli")
_JEDNOTKA = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_ZA = re.compile(
    rf"\bza (?:(?P<pul>pul hodiny|pulhodinu|pul hodinky)|(?P<ctvrt>ctvrt hodiny|ctvrthodinu)|(?P<trictvrte>tri ?ctvrte hodiny)"
    rf"|(?P<n>{_CISLO})? ?(?P<j>sekund[uy]?|vterin[uy]?|s|minut(?:u|y|ku|ky|ek)?|min|hodin(?:u|y|ku|ky|ek)?|h|den|dny|dni|tyden)"
    rf"(?: a (?P<a>pul|ctvrt|{_CISLO} ?minut[uy]?))?)\b")
_VE = re.compile(
    rf"(?:\b(?P<den>dnes|zitra|pozitri|(?:v|ve|pristi) (?:{'|'.join(DNY)}))\b,? ?)?"
    rf"(?:\b(?P<cast>rano|dopoledne|odpoledne|vecer|v noci) )?"
    rf"\b(?:v|ve|na|od|o) (?P<h>\d{{1,2}}|{_SLOVA})(?:[:.](?P<m>\d\d))?(?: ?hodin[uy]?| ?h)?\b(?: (?P<po>rano|dopoledne|odpoledne|vecer|v noci)\b)?"
    rf"(?:,? (?P<den2>dnes|zitra|pozitri|(?:v|ve|pristi) (?:{'|'.join(DNY)}))\b)?")
_JEN_DEN = re.compile(r"\b(?P<den>zitra|pozitri)(?: (?P<cast>rano|dopoledne|odpoledne|vecer))?\b")
CASTI = {"rano": 7, "dopoledne": 9, "odpoledne": 14, "vecer": 19}


def holy(text):
    """Malá písmena bez háčků a čárek; délka zůstává, ať čísla ukazují i do původní věty."""
    return "".join((unicodedata.normalize("NFD", z)[0] if len(z.lower()) == 1 else z).lower() for z in text)


def cislo(text):
    return int(text) if text.isdigit() else CISLA.get(text, 0)


def delka(text):
    """Vteřiny z „10 minut“, „hodinu a půl“, „půl hodiny“ (bez „za“) nebo 0."""
    m = _ZA.fullmatch("za " + text.strip())
    return _vterin(m) if m else 0


def _vterin(m):
    if m["pul"]:
        return 1800
    if m["ctvrt"]:
        return 900
    if m["trictvrte"]:
        return 2700
    if not m["n"] and m["j"] in ("s", "min", "h", "minut", "hodin", "dny", "dni"):
        return 0
    n = cislo(m["n"]) if m["n"] else 1
    druh = "d" if m["j"].startswith("d") else "t" if m["j"].startswith("t") else "h" if m["j"].startswith("h") \
        else "m" if m["j"].startswith("m") else "s"
    v = n * (7 * 86400 if druh == "t" else _JEDNOTKA[druh])
    if m["a"]:
        zlomek = {"pul": .5, "ctvrt": .25}.get(m["a"])
        v += _JEDNOTKA.get(druh, 86400) * zlomek if zlomek else cislo(re.sub(r" ?minut[uy]?$", "", m["a"])) * 60
    return int(v)


def _den(slovo, ted):
    if not slovo or slovo == "dnes":
        return 0
    if slovo in ("zitra", "pozitri"):
        return 1 if slovo == "zitra" else 2
    return (DNY.index(slovo.split()[-1]) - ted.weekday()) % 7 or 7


def najdi(text, ted=None):
    ted = ted or datetime.datetime.now()
    m = _ZA.search(text)
    if m:
        v = _vterin(m)
        return (ted + datetime.timedelta(seconds=v), m.start(), m.end()) if 0 < v <= 366 * 86400 else None
    for m in _VE.finditer(text):
        h, minuta = cislo(m["h"]), int(m["m"] or 0)
        if h > 24 or minuta > 59:
            continue
        cast = m["cast"] or m["po"] or ""
        slovo = m["den"] or m["den2"] or ""
        if cast in ("odpoledne", "vecer") and h < 12:
            h += 12
        kdy = ted.replace(hour=h % 24, minute=minuta, second=0, microsecond=0)
        posun = _den(slovo, ted) + (h == 24)
        kdy += datetime.timedelta(days=posun)
        if kdy <= ted:
            if slovo == "dnes":
                return None
            if slovo:
                kdy += datetime.timedelta(days=7)
            elif not cast and h < 12 and not m["m"] and kdy + datetime.timedelta(hours=12) > ted:
                kdy += datetime.timedelta(hours=12)        # odpoledne řečené „ve tři“ je patnáct hodin
            else:
                kdy += datetime.timedelta(days=1)
        return kdy, m.start(), m.end()
    m = _JEN_DEN.search(text)
    if m:
        kdy = (ted + datetime.timedelta(days=_den(m["den"], ted))).replace(hour=CASTI.get(m["cast"] or "dopoledne"), minute=0, second=0, microsecond=0)
        return kdy, m.start(), m.end()
    return None


def rekni(kdy, ted=None):
    """„v 19:00“, „zítra v 8:00“, „v pátek 25. 12. v 10:00“ """
    ted = ted or datetime.datetime.now()
    dnu = (kdy.date() - ted.date()).days
    hodina = f"v {kdy.hour}:{kdy.minute:02d}"
    if dnu == 0:
        return hodina
    if dnu == 1:
        return "zítra " + hodina
    den = ("v pondělí", "v úterý", "ve středu", "ve čtvrtek", "v pátek", "v sobotu", "v neděli")[kdy.weekday()]
    return f"{den} {kdy.day}. {kdy.month}. {hodina}"
