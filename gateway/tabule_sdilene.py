"""
Tabule sdílené s vybranými lidmi (hub/static/tabule.js, /gw/tabule).

Sdílené Obsidiany jsou v prostorech jen ke čtení, živá tabule by se do nich
psát nedala. Sdílenou tabuli proto drží brána: SHARED_DIR/.tabule/<id>.json
s členy podle id účtů, vložené obrázky vedle. Kdo smí co, rozhoduje jen tady:

* číst a kreslit: člen,
* měnit členy a smazat všem: zakladatel, nebo správce, který je členem,
* odejít: člen, který ji nezaložil (i správce — smazání si musí vyžádat).

Ukládá se po prvcích (změněné + smazané id), ne celá tabule — dva lidé,
kteří kreslí naráz, si tak práci nepřepíšou.
"""
import base64
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import threading
import time

from . import config, shared

MAX_PRVKU = 400
MAX_JSON = 2 * 1024 * 1024
MAX_OBRAZEK = 8 * 1024 * 1024
MAX_OBRAZKY = 60 * 1024 * 1024          # všechny obrázky jedné tabule
MAX_TABULI = 100                        # založených jedním člověkem
MAX_TELO = 12 * 1024 * 1024
OBRAZEK_DRZET_S = 24 * 3600               # obrázek smazaný z tabule: jde vrátit krokem zpět

_ID = re.compile(r"sdil-[0-9a-f]{16}")
_OBRAZEK = re.compile(r"[0-9a-f]{24}\.(png|jpg|gif|webp)")
_DRUHY = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
_LOCK = threading.Lock()


def _slozka():
    return os.path.join(config.SHARED_DIR, ".tabule")


@contextlib.contextmanager
def _zamek():
    with _LOCK:
        os.makedirs(_slozka(), exist_ok=True)
        with open(os.path.join(_slozka(), ".lock"), "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def _cesta(tid):
    if not _ID.fullmatch(str(tid or "")):
        raise ValueError("Neplatná tabule.")
    return os.path.join(_slozka(), tid + ".json")


def _nacti(tid):
    try:
        with open(_cesta(tid), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _uloz(tid, t):
    # NaN would be written as invalid JSON and break the board for every member.
    raw = json.dumps(t, ensure_ascii=False, allow_nan=False)
    if len(raw) > MAX_JSON:
        raise ValueError("Tabule je moc velká.")
    cil = _cesta(tid)
    with open(cil + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(raw)
    os.replace(cil + ".tmp", cil)


def _vsechny():
    try:
        jmena = os.listdir(_slozka())
    except OSError:
        return []
    out = []
    for f in jmena:
        if f.endswith(".json") and _ID.fullmatch(f[:-5]):
            t = _nacti(f[:-5])
            if t:
                out.append((f[:-5], t, os.path.getmtime(os.path.join(_slozka(), f))))
    return out


def _moje(user, tid):
    """Tabule, jejíž je uživatel členem. Cizí i neexistující vypadají stejně."""
    t = _nacti(tid)
    if not t or not _smi(user, t):
        raise ValueError("Tuhle sdílenou tabuli nemáš.")
    return t


def _smi(user, t):
    """Member; an external account only of a board nobody else is on."""
    uid = int(user["id"])
    clenove = t.get("clenove", [])
    return uid in clenove and (not shared.verejny(user) or clenove == [uid])


def _popis(user, tid, t):
    uid = int(user["id"])
    lide = []
    for mid in t.get("clenove", []):
        u = shared.ACCOUNTS.by_id(mid) if shared.ACCOUNTS else None
        if u:
            lide.append({"email": u["email"], "name": u.get("name", ""), "zakladatel": mid == t.get("zakladatel")})
    return {"id": tid, "nazev": t.get("nazev") or "Bez názvu", "verze": t.get("verze", 0), "clenove": lide,
            "muj": t.get("zakladatel") == uid,
            "spravuje": t.get("zakladatel") == uid or user.get("role") == "admin"}


def _ids(emaily):
    if not isinstance(emaily, (list, str)):
        raise ValueError("Neplatný seznam lidí.")
    ids, neznami = shared._resolve(emaily)
    if neznami:
        raise ValueError("Neznám: " + ", ".join(neznami[:5]))
    return ids


def seznam(user):
    uid = int(user["id"])
    moje = sorted((x for x in _vsechny() if _smi(user, x[1])), key=lambda x: -x[2])
    return {"tabule": [_popis(user, tid, t) for tid, t, _ in moje],
            "lide": [p for p in shared.people(user) if p["email"] != user["email"]]}


def cti(user, tid, verze=None):
    t = _moje(user, tid)
    out = _popis(user, tid, t)
    if verze is None or str(verze) != str(t.get("verze", 0)):
        out["prvky"] = t.get("prvky", [])
    return out


def _nazev(v):
    return " ".join(str(v or "").split())[:80] or "Bez názvu"


_BARVA = re.compile(r"#[0-9a-fA-F]{3,8}")
_TYPY = ("box", "elipsa", "sipka", "cara", "text", "listek", "sekce", "tabulka", "obrazek")


def _cislo(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e7 and math.isfinite(v)


def _prvek(p):
    """One element as other members get it, or None when their window could not draw it.

    `soubor` (a path on disk) never passes: every member's window would read that
    file from its own space and upload it to the board.
    """
    if not (isinstance(p, dict) and isinstance(p.get("id"), str) and p.get("typ") in _TYPY):
        return None
    typ = p["typ"]
    if typ in ("sipka", "cara"):
        body = p.get("body")
        if not (isinstance(body, list) and len(body) >= (2 if typ == "sipka" else 1) and
                all(isinstance(b, list) and len(b) == 2 and _cislo(b[0]) and _cislo(b[1]) for b in body)):
            return None
    elif not all(_cislo(p.get(k)) for k in (("x", "y") if typ == "text" else ("x", "y", "w", "h"))):
        return None
    if typ == "tabulka" and not (isinstance(p.get("radky"), list) and p["radky"] and
                                 all(isinstance(r, list) for r in p["radky"])):
        return None
    if typ == "obrazek" and not _OBRAZEK.fullmatch(str(p.get("src") or "")):
        return None
    out = {k: v for k, v in p.items() if k not in ("soubor", "chybaObr", "volnaVyska")}
    if out.get("barva") and not (isinstance(out["barva"], str) and _BARVA.fullmatch(out["barva"])):
        del out["barva"]
    return out


def _prvky(v):
    out = [_prvek(p) for p in (v if isinstance(v, list) else [])]
    return [p for p in out if p][:MAX_PRVKU]


def zaloz(user, nazev, emaily, prvky=None):
    if shared.verejny(user):
        raise ValueError("Sdílet můžou jen lidé z týmu.")
    uid = int(user["id"])
    with _zamek():
        if sum(1 for _, t, _ in _vsechny() if t.get("zakladatel") == uid) >= MAX_TABULI:
            raise ValueError("Sdílených tabulí máš už moc, nějakou smaž.")
        clenove = [uid] + [i for i in _ids(emaily) if i != uid]
        tid = "sdil-" + secrets.token_hex(8)
        _uloz(tid, {"nazev": _nazev(nazev), "zakladatel": uid, "clenove": clenove, "verze": 1, "prvky": _prvky(prvky)})
    return cti(user, tid)


def _obrazky(prvky):
    return {p.get("src") for p in prvky if p.get("typ") == "obrazek"}


def _uklid_obrazku(tid, pred, po):
    """Deletes images no element uses any more, a day after the last one went (undo needs them)."""
    kam = os.path.join(_slozka(), tid)
    ted = time.time()
    for jmeno in pred - po:
        with contextlib.suppress(OSError):
            os.utime(os.path.join(kam, str(jmeno)))      # the day starts now
    try:
        soubory = list(os.scandir(kam))
    except OSError:
        return
    for e in soubory:
        with contextlib.suppress(OSError):
            if e.name not in po and ted - e.stat().st_mtime > OBRAZEK_DRZET_S:
                os.remove(e.path)


def zmen(user, tid, zmeny, smazane):
    """Sloučí změny po prvcích a vrátí celou tabuli, jak teď vypadá."""
    with _zamek():
        t = _moje(user, tid)
        podle = {p["id"]: p for p in t.get("prvky", [])}
        pred = _obrazky(podle.values())
        for i in smazane if isinstance(smazane, list) else []:
            podle.pop(str(i), None)
        for p in _prvky(zmeny):
            podle[p["id"]] = p
        if len(podle) > MAX_PRVKU:
            raise ValueError("Tabule je plná.")
        t["prvky"] = list(podle.values())
        t["verze"] = t.get("verze", 0) + 1
        _uloz(tid, t)
        _uklid_obrazku(tid, pred, _obrazky(t["prvky"]))
    return cti(user, tid)


def clenove(user, tid, emaily):
    """Nový seznam lidí (bez zakladatele, ten zůstává vždycky)."""
    with _zamek():
        t = _moje(user, tid)
        if t.get("zakladatel") != int(user["id"]) and user.get("role") != "admin":
            raise ValueError("Lidi mění jen ten, kdo tabuli založil.")
        t["clenove"] = [t["zakladatel"]] + [i for i in _ids(emaily) if i != t["zakladatel"]]
        _uloz(tid, t)
    return _popis(user, tid, t)


def odejdi_nebo_smaz(user, tid, vsem=False):
    with _zamek():
        t = _moje(user, tid)
        uid = int(user["id"])
        if t.get("zakladatel") == uid or (vsem and user.get("role") == "admin"):
            os.remove(_cesta(tid))
            shutil.rmtree(os.path.join(_slozka(), tid), ignore_errors=True)
            return {"smazano": True}
        t["clenove"] = [i for i in t["clenove"] if i != uid]
        _uloz(tid, t)
    return {"odesel": True}


def _druh(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    raise ValueError("Tohle není obrázek.")


def pridej_obrazek(user, tid, data):
    """Stejné jméno jako v prostoru (hub/tabule.py): otisk obsahu."""
    try:
        raw = base64.b64decode(str(data).split(",", 1)[1], validate=True)
    except (IndexError, ValueError):
        raise ValueError("Poškozený obrázek.")
    if len(raw) > MAX_OBRAZEK:
        raise ValueError("Obrázek je moc velký.")
    jmeno = hashlib.sha256(raw).hexdigest()[:24] + "." + _druh(raw)
    with _zamek():
        _moje(user, tid)
        kam = os.path.join(_slozka(), tid)
        os.makedirs(kam, exist_ok=True)
        cil = os.path.join(kam, jmeno)
        if not os.path.exists(cil):
            if sum(e.stat().st_size for e in os.scandir(kam)) + len(raw) > MAX_OBRAZKY:
                raise ValueError("Na tabuli je už moc obrázků.")
            with open(cil + ".tmp", "wb") as fh:
                fh.write(raw)
            os.replace(cil + ".tmp", cil)
        else:
            os.utime(cil)
    return {"jmeno": jmeno}


def obrazek(user, tid, jmeno):
    _moje(user, tid)
    if not _OBRAZEK.fullmatch(str(jmeno or "")):
        raise ValueError("Neplatný obrázek.")
    try:
        with open(os.path.join(_slozka(), tid, jmeno), "rb") as fh:
            raw = fh.read()
    except OSError:
        raise ValueError("Obrázek na tabuli není.")
    return {"jmeno": jmeno, "data": f"data:{_DRUHY[jmeno.rsplit('.', 1)[1]]};base64," + base64.b64encode(raw).decode("ascii")}


def api(user, method, query, form):
    """(odpověď, http kód) pro /gw/tabule. CSRF hlídá volající."""
    q = lambda k: (query.get(k) or [None])[0]
    try:
        if method != "POST":
            if q("id") and q("obr"):
                return obrazek(user, q("id"), q("obr")), 200
            if q("id"):
                return cti(user, q("id"), q("verze")), 200
            return seznam(user), 200
        akce, tid = str(form.get("akce") or ""), form.get("id")
        if akce == "zalozit":
            return zaloz(user, form.get("nazev"), form.get("emaily") or [], form.get("prvky") or []), 200
        if akce == "ulozit":
            return zmen(user, tid, form.get("zmeny"), form.get("smazane")), 200
        if akce == "clenove":
            return clenove(user, tid, form.get("emaily") or []), 200
        if akce == "smazat":
            return odejdi_nebo_smaz(user, tid, form.get("vsem") is True), 200
        if akce == "obrazek":
            return pridej_obrazek(user, tid, form.get("data")), 200
        return {"error": "Neznámá akce."}, 400
    except ValueError as exc:
        return {"error": str(exc)}, 400
