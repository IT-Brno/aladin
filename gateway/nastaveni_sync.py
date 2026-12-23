"""
Úložiště osobního nastavení na serveru (Nastavení → Data a synchronizace v appce).

Appka na počítači (hub/synchronizace.py) sem posílá to, co si člověk nastavil
— vzhled, „O mně“, panel, hlas bez klíčů, agenty, oznámení — a na novém
počítači si to po přihlášení stáhne. Prostor na serveru (telefon) si odsud
bere totéž přes žeton prostoru.

Co tu leží, je seznam klíčů s hodnotou a časem poslední změny:

    {"schema": 1, "rev": 7, "zmeneno": 1734…, "zarizeni": "pc-kuchyn",
     "data": {"vzhled.pc.motiv": {"v": "claude", "t": 1734…, "z": "pc-kuchyn"},
              "agenti.3fa2…": {"v": null, "t": …}}}       # null = smazáno

Pravidla:

* **Jen povolené klíče** (`KLIC_RE` + `SKUPINY`) a nic, co vypadá jako heslo
  nebo klíč (`tajne()`): appka tajné věci sama nikdy neposílá, tohle je druhá
  pojistka, kdyby se v ní něco rozbilo. Takový zápis brána odmítne celý.
* **Optimistický zámek** (`rev`): zápis s jinou revizí, než jakou appka
  četla, se nezapíše ({"ok": false, "konflikt": true}) a appka si nejdřív
  stáhne novou a sloučí. Schválně jako 200, ne 409: appka volá bránu přes
  hub/account.py, který kód odpovědi dál nepředává.
* **Čas změny je čas brány**: appka posílá svůj odhad a brána ho srovná
  s vlastními hodinami (`t` nesmí být z budoucnosti). Počítač s ujetými
  hodinami tak nemůže „vyhrát“ všechno navždy.
* **Historie** (`HISTORIE` posledních stavů) pro „Obnovit předchozí“. Nový
  snímek vzniká jen před zápisem, který něco mění, a nejvýš jednou za
  `SNIMEK_S` (hromadné nahrání a obnova vždycky).

Soubory jsou v GATEWAY_DIR/nastaveni/<uid>.json a <uid>.historie.json (0600),
mimo domov — prostor je nemůže přepsat jinak než přes tohle rozhraní.
"""
import contextlib
import fcntl
import json
import os
import re
import threading
import time

from . import config

SCHEMA = 1
DIR = os.path.join(config.GATEWAY_DIR, "nastaveni")
MAX_DOKUMENT = 768 * 1024        # celé nastavení jednoho člověka (JSON)
MAX_HODNOTA = 96 * 1024          # jedna hodnota (agent s dlouhými pokyny)
MAX_KLICU = 1500
MAX_POZADAVEK = 1024 * 1024      # tělo požadavku (server.py to hlídá před čtením)
HISTORIE = 10
SNIMEK_S = 10 * 60
NAHROBEK_S = 180 * 86400         # smazané klíče se pamatují půl roku, pak zmizí

# Skupiny = první část klíče. Co kam patří, rozhoduje appka (hub/synchronizace.py);
# brána jen nepustí nic mimo ně.
SKUPINY = ("vzhled", "osobni", "panel", "hlas", "agenti", "upozorneni")
KLIC_RE = re.compile(r"^(%s)(\.[a-z0-9_-]{1,64}){1,3}$" % "|".join(SKUPINY))

# Klíče v hodnotách, které nesmí nikdy dorazit (ani vnořené), a tvary tajných
# řetězců. Volné texty („O mně“) smí slovo heslo obsahovat — zakázané jsou
# jen hodnoty, které vypadají jako skutečný klíč.
TAJNY_KLIC = re.compile(r"(token|secret|password|passwd|heslo|authorization|api[-_]?key|apikey|"
                        r"bearer|cookie|credential|private[-_]?key|session|otp|totp)", re.I)
TAJNA_HODNOTA = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{8,}|\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|\bxox[abposr]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.|\bBearer\s+[A-Za-z0-9._~+/-]{16,}"
    r"|\bAIza[0-9A-Za-z_-]{30,}|\bya29\.[0-9A-Za-z_-]{20,}|\bglpat-[A-Za-z0-9_-]{20,}"
    r"|\b(?:vxd_|ptk_(?:\d{1,9}\.)?)[a-f0-9]{24}\b|\bxi-api-key\b"
    r"|(?i:[?&#](access_token|refresh_token|id_token|token|api_?key|key|secret|password|passwd|sig|signature|auth)"
    r"=[^&#\s]{8,}))")

_LOCK = threading.Lock()


class Chyba(ValueError):
    """Odmítnutý zápis — věta pro člověka a HTTP kód."""

    def __init__(self, zprava, kod=400, **navic):
        super().__init__(zprava)
        self.kod = kod
        self.navic = navic


def tajne(hodnota, _hloubka=0):
    """Cesta k první věci, která vypadá jako tajemství (""), jinak "".

    Prochází i vnořené seznamy a objekty — u objektu kontroluje jména klíčů
    i hodnoty."""
    if _hloubka > 12:
        return "příliš hluboko"
    if isinstance(hodnota, str):
        return "hodnota" if TAJNA_HODNOTA.search(hodnota) else ""
    if isinstance(hodnota, dict):
        for k, v in hodnota.items():
            if TAJNY_KLIC.search(str(k)):
                return str(k)
            if TAJNA_HODNOTA.search(str(k)):
                return "klíč"
            hit = tajne(v, _hloubka + 1)
            if hit:
                return f"{k}.{hit}"
        return ""
    if isinstance(hodnota, list):
        for i, v in enumerate(hodnota):
            hit = tajne(v, _hloubka + 1)
            if hit:
                return f"{i}.{hit}"
    return ""


def _cesta(user, co=""):
    return os.path.join(DIR, "%d%s.json" % (int(user["id"]), co))


@contextlib.contextmanager
def _zamek(user):
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    with _LOCK:
        fd = os.open(_cesta(user, ".lock"), os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def _cti(cesta, vychozi):
    try:
        with open(cesta, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return vychozi
    return data if isinstance(data, type(vychozi)) else vychozi


def _zapis(cesta, data):
    tmp = f"{cesta}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    os.chmod(tmp, 0o600)
    os.replace(tmp, cesta)


def _prazdny():
    return {"schema": SCHEMA, "rev": 0, "zmeneno": 0, "zarizeni": "", "data": {}, "meta": {}}


def _nacti(user):
    doc = _cti(_cesta(user), {})
    if not doc or doc.get("schema") != SCHEMA or not isinstance(doc.get("data"), dict):
        return _prazdny()
    doc.setdefault("meta", {})
    return doc


def _zarizeni(jmeno):
    return " ".join(str(jmeno or "").split())[:60]


def nacti(user, od_rev=None):
    """Co je na serveru. S `od_rev` rovným aktuální revizi jen {"stejne": True}
    (appka se ptá každou chvíli a většinou se nic nezměnilo)."""
    doc = _nacti(user)
    out = {"ok": True, "schema": SCHEMA, "rev": int(doc.get("rev") or 0), "cas": time.time(),
           "zmeneno": doc.get("zmeneno") or 0, "zarizeni": doc.get("zarizeni") or "",
           "meta": doc.get("meta") or {}}
    if od_rev is not None and str(od_rev) == str(out["rev"]):
        return {**out, "stejne": True}
    return {**out, "data": doc.get("data") or {}}


def _over_zmeny(zmeny):
    if not isinstance(zmeny, dict):
        raise Chyba("Změny musí být objekt.")
    if len(zmeny) > MAX_KLICU:
        raise Chyba("Moc položek najednou.")
    out = {}
    for klic, polozka in zmeny.items():
        klic = str(klic)
        if not KLIC_RE.match(klic) or TAJNY_KLIC.search(klic):
            # Key names like "vzhled.pc.token" are never produced by the app.
            raise Chyba(f"Tohle se na server neukládá: {klic[:80]}")
        if not isinstance(polozka, dict) or "v" not in polozka:
            raise Chyba(f"Chybí hodnota: {klic}")
        v = polozka["v"]
        hit = tajne(v)
        if hit:
            raise Chyba(f"„{klic}“ vypadá jako heslo nebo klíč ({hit}) — takové věci se na server neposílají.")
        try:
            velikost = len(json.dumps(v, ensure_ascii=False))
        except (TypeError, ValueError):
            raise Chyba(f"Neplatná hodnota: {klic}")
        if velikost > MAX_HODNOTA:
            raise Chyba(f"Položka {klic} je moc velká.", 413)
        try:
            t = float(polozka.get("t") or 0)
        except (TypeError, ValueError):
            t = 0.0
        out[klic] = {"v": v, "t": t}
    return out


def _snimek(user, doc, ted, vzdy=False):
    """Uloží dosavadní stav do historie (před zápisem, který ho mění)."""
    if not doc.get("rev"):
        return
    hist = _cti(_cesta(user, ".historie"), [])
    if not vzdy and hist and ted - float(hist[-1].get("cas") or 0) < SNIMEK_S:
        return
    hist.append({"rev": doc["rev"], "cas": doc.get("zmeneno") or ted, "zarizeni": doc.get("zarizeni") or "",
                 "data": doc.get("data") or {}})
    _zapis(_cesta(user, ".historie"), hist[-HISTORIE:])


def _uklid(data, ted):
    for k in [k for k, p in data.items() if p.get("v") is None and ted - float(p.get("t") or 0) > NAHROBEK_S]:
        data.pop(k, None)


def zapsat(user, zmeny, rev, zarizeni="", hromadne=False, meta=None):
    """Zapíše změněné klíče. `rev` = revize, ze které appka vycházela.

    `hromadne` (první nahrání, „Nahrát tyto ze zařízení“, „Sloučit“): před
    zápisem vždycky vznikne snímek do historie, ať jde krok vrátit. Nic se
    tím nemaže — co appka neposlala, zůstává. Vrací {"ok", "rev", "cas"}
    nebo vyhodí Chyba (409 při souběhu)."""
    zmeny = _over_zmeny(zmeny)
    ted = time.time()
    with _zamek(user):
        doc = _nacti(user)
        if int(rev if rev is not None else -1) != int(doc.get("rev") or 0):
            raise Chyba("Nastavení na serveru se mezitím změnilo.", 409, rev=int(doc.get("rev") or 0))
        data = dict(doc.get("data") or {})
        kdo = _zarizeni(zarizeni)
        zmeneno = False
        for klic, p in zmeny.items():
            # Čas změny nesmí být z budoucnosti (ujeté hodiny počítače).
            t = min(p["t"] or ted, ted)
            stary = data.get(klic)
            if stary and stary.get("v") == p["v"]:
                continue
            data[klic] = {"v": p["v"], "t": t, "z": kdo}
            zmeneno = True
        novy_meta = dict(doc.get("meta") or {})
        if isinstance(meta, dict):
            for k in ("prostor",):
                if k in meta and novy_meta.get(k) != bool(meta[k]):
                    novy_meta[k] = bool(meta[k])
                    zmeneno = True
        if not zmeneno:
            return {"ok": True, "rev": int(doc.get("rev") or 0), "cas": ted, "beze_zmeny": True}
        _uklid(data, ted)
        if len(data) > MAX_KLICU:
            raise Chyba("Nastavení má moc položek.", 413)
        novy = {"schema": SCHEMA, "rev": int(doc.get("rev") or 0) + 1, "zmeneno": ted, "zarizeni": kdo,
                "data": data, "meta": novy_meta}
        if len(json.dumps(novy, ensure_ascii=False)) > MAX_DOKUMENT:
            raise Chyba("Nastavení je na server moc velké.", 413)
        _snimek(user, doc, ted, vzdy=hromadne)
        _zapis(_cesta(user), novy)
        return {"ok": True, "rev": novy["rev"], "cas": ted}


def historie(user):
    """Předchozí stavy, nejnovější první (bez dat — ta jen při obnově)."""
    hist = _cti(_cesta(user, ".historie"), [])
    out = []
    for h in reversed(hist):
        if not isinstance(h, dict):
            continue
        data = h.get("data") or {}
        out.append({"id": int(h.get("rev") or 0), "cas": h.get("cas") or 0, "zarizeni": h.get("zarizeni") or "",
                    "polozek": sum(1 for p in data.values() if isinstance(p, dict) and p.get("v") is not None)})
    return {"ok": True, "historie": out}


def obnovit(user, rev_id, zarizeni=""):
    """Vrátí stav z historie jako novou revizi. Časy dostanou „teď“, ať obnova
    vyhraje i na zařízeních, která mezitím změnila něco svého."""
    with _zamek(user):
        hist = _cti(_cesta(user, ".historie"), [])
        snimek = next((h for h in hist if isinstance(h, dict) and int(h.get("rev") or 0) == int(rev_id)), None)
        if not snimek:
            raise Chyba("Tenhle stav už v historii není.", 404)
        doc = _nacti(user)
        ted = time.time()
        kdo = _zarizeni(zarizeni) or "obnova"
        data = {}
        for klic, p in (snimek.get("data") or {}).items():
            if isinstance(p, dict) and KLIC_RE.match(str(klic)):
                data[klic] = {"v": p.get("v"), "t": ted, "z": kdo}
        # Co dnes je a ve snímku nebylo, se smaže (jinak by obnova nic nevrátila).
        for klic, p in (doc.get("data") or {}).items():
            if klic not in data and p.get("v") is not None:
                data[klic] = {"v": None, "t": ted, "z": kdo}
        _snimek(user, doc, ted, vzdy=True)
        novy = {"schema": SCHEMA, "rev": int(doc.get("rev") or 0) + 1, "zmeneno": ted, "zarizeni": kdo,
                "data": data, "meta": doc.get("meta") or {}}
        _zapis(_cesta(user), novy)
        return {"ok": True, "rev": novy["rev"], "cas": ted}


def smazat(user):
    """Zapomene nastavení i historii (Nastavení → Data a synchronizace → Smazat ze serveru)."""
    with _zamek(user):
        for co in ("", ".historie"):
            try:
                os.remove(_cesta(user, co))
            except FileNotFoundError:
                pass
    return {"ok": True, "rev": 0}


def obsluha(user, method, route, form, query):
    """Jedno místo pro /gw/nastaveni* (volá gateway/server.py). Vrací (dict, kód)."""
    try:
        if route == "/gw/nastaveni":
            if method == "GET":
                od = (query.get("od") or [None])[0]
                return nacti(user, od), 200
            if method != "POST":
                return {"error": "Jen GET nebo POST."}, 405
            return zapsat(user, form.get("zmeny") or {}, form.get("rev"), form.get("zarizeni"),
                          bool(form.get("hromadne")), form.get("meta")), 200
        if route == "/gw/nastaveni/historie":
            return historie(user), 200
        if method != "POST":
            return {"error": "Jen POST."}, 405
        if route == "/gw/nastaveni/obnovit":
            return obnovit(user, form.get("id") or 0, form.get("zarizeni")), 200
        if route == "/gw/nastaveni/smazat":
            return smazat(user), 200
    except Chyba as exc:
        if exc.kod == 409:
            return {"ok": False, "konflikt": True, "error": str(exc), **exc.navic}, 200
        return {"error": str(exc), **exc.navic}, exc.kod
    except (TypeError, ValueError):
        return {"error": "Neplatný požadavek."}, 400
    return {"error": "Neznámá adresa."}, 404
