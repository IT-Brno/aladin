"""
Komunita na bráně — co používají a sdílejí kolegové z téže firmy.

Hub (hub/komunita.py) sem posílá dvě věci:

* **co používám** (`pouzivam`) — recepty z katalogů (pluginy z marketplace,
  skilly Aladina, služby a katalog napojení, konektory claude.ai). Z nich se
  počítá „používá 5 kolegů“. Jde vypnout (`ukazovat: false`) — pak se smaže.
* **co sdílím** (`sdilet`) — recept, který člověk kolegům výslovně nabídl
  (i vlastní adresu MCP serveru nebo agenta). Vidí ho lidé z firem, kde je
  sdílející členem (ne host).

Kdo je kolega, se počítá při každém čtení z gateway/firmy.py — kdo z firmy
odejde, přestane vidět i být vidět. Do registru se nikdy nedostane nic než
recept prošlý hub.komunita.cisty_recept (whitelist bez tajemství, cest
a přihlášení) — i když ho poslal hub v prostoru, kterému brána nevěří.

Hub v prostoru se ptá žetonem prostoru (jen loopback), appka na počítači
tokenem zařízení — oboje řeší gateway/server.py, sem přijde už jen uživatel.
"""
import contextlib
import fcntl
import json
import os
import threading
import time

from hub import komunita as recepty

from . import config, firmy, shared

DIR = os.environ.get("HUB_GW_KOMUNITA_DIR", os.path.join(config.GATEWAY_DIR, "komunita"))
REGISTRY = os.path.join(DIR, "registr.json")
MAX_POUZIVAM = 300                 # receptů „co používám“ na člověka
MAX_SDILIM = 100                   # výslovně sdílených na člověka
STARE = 90 * 24 * 3600             # co člověk 90 dní nenahlásil, se nepočítá
_LOCK = threading.Lock()


@contextlib.contextmanager
def _locked():
    with _LOCK:
        os.makedirs(DIR, mode=0o700, exist_ok=True)
        with open(REGISTRY + ".lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def _load():
    try:
        with open(REGISTRY, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    lide = data.get("lide") if isinstance(data, dict) else None
    return lide if isinstance(lide, dict) else {}


def _save(lide):
    tmp = REGISTRY + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"lide": lide}, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, REGISTRY)


def _jmeno(uid):
    u = shared.ACCOUNTS.by_id(int(uid)) if shared.ACCOUNTS else None
    if not u or u.get("disabled"):
        return ""
    return (u.get("name") or "").strip() or str(u.get("email") or "").split("@")[0]


def _moje_firmy(user):
    """[{zkratka, nazev, role}] — firmy, kde je člověk členem."""
    return [{"zkratka": f["zkratka"], "nazev": f["nazev"], "role": f["role"]}
            for f in firmy.firmy_for(user)]


def _kolegove(user, moje):
    """{uid: {firmy, kde smí sdílet}} — lidé z mých firem kromě mě."""
    out = {}
    me = int(user["id"])
    for f in moje:
        for c in firmy.clenove(f["zkratka"]):
            uid = int(c["id"])
            if uid == me:
                continue
            k = out.setdefault(uid, {"firmy": set(), "zapis": set()})
            k["firmy"].add(f["zkratka"])
            if c.get("role") in ("kapitan", "clen"):
                k["zapis"].add(f["zkratka"])
    return out


def _cisty_seznam(raw, limit):
    """Recepty, které prošly sítem; co ne, se tiše zahodí (počítání nesmí
    spadnout kvůli jedné divné položce, sdílení řeší sdilet() samo)."""
    out, videne = [], set()
    for r in raw if isinstance(raw, list) else []:
        try:
            r = recepty.cisty_recept(r)
        except ValueError:
            continue
        # Agenty a vlastní adresy se nepočítají — ty jen výslovným sdílením.
        if r["druh"] == "agent" or (r["druh"] == "napojeni" and r["typ"] == "url"):
            continue
        k = recepty.klic(r)
        if k in videne:
            continue
        videne.add(k)
        out.append(r)
        if len(out) >= limit:
            break
    return out


def _zaznam(lide, uid):
    z = lide.get(str(int(uid)))
    if not isinstance(z, dict):
        z = {}
    z.setdefault("ukazovat", True)
    z.setdefault("pouzivam", [])
    z.setdefault("sdilim", [])
    return z


# ── akce ─────────────────────────────────────────────────────────────────────
def prehled(user, pouzivam=None):
    """Uloží, co používám (když to mám zapnuté), a vrátí, co mají kolegové."""
    moje = _moje_firmy(user)
    uid = str(int(user["id"]))
    with _locked():
        lide = _load()
        z = _zaznam(lide, uid)
        if pouzivam is not None and z["ukazovat"] and moje:
            z["pouzivam"] = _cisty_seznam(pouzivam, MAX_POUZIVAM)
            z["t"] = int(time.time())
            lide[uid] = z
            _save(lide)
    kolegove = _kolegove(user, moje)
    moje_slugy = {f["zkratka"] for f in moje}
    ted = time.time()
    polozky = {}

    def pridej(r):
        k = recepty.klic(r)
        if k not in polozky:
            polozky[k] = {"recept": r, "pouziva": 0, "sdileli": [], "poznamka": ""}
        return polozky[k]

    for kid, info in kolegove.items():
        kz = lide.get(str(kid))
        if not isinstance(kz, dict):
            continue
        jmeno = _jmeno(kid)
        if not jmeno:
            continue
        if kz.get("ukazovat", True) and ted - int(kz.get("t") or 0) < STARE:
            for r in _cisty_seznam(kz.get("pouzivam"), MAX_POUZIVAM):
                pridej(r)["pouziva"] += 1
        for s in kz.get("sdilim") or []:
            if not isinstance(s, dict):
                continue
            # Sdílí do firem, kde smí zapisovat — a jen když jsem v nich i já.
            if not (set(s.get("firmy") or []) & info["zapis"] & moje_slugy):
                continue
            try:
                r = recepty.cisty_recept(s.get("recept"))
            except ValueError:
                continue
            p = pridej(r)
            if jmeno not in p["sdileli"]:
                p["sdileli"].append(jmeno)
            if s.get("poznamka") and not p["poznamka"]:
                p["poznamka"] = str(s["poznamka"])[:200]
    serazene = sorted(polozky.values(), key=lambda p: (-len(p["sdileli"]), -p["pouziva"],
                                                       recepty.nazev(p["recept"]).lower()))
    return {"ok": True, "firmy": moje, "polozky": serazene, "ukazovat": z["ukazovat"],
            "sdilim": [recepty.klic(s["recept"]) for s in z["sdilim"]
                       if isinstance(s, dict) and isinstance(s.get("recept"), dict)
                       and _platny(s["recept"])],
            "muzu_sdilet": any(f["role"] in ("kapitan", "clen") for f in moje)}


def _platny(r):
    try:
        recepty.cisty_recept(r)
        return True
    except ValueError:
        return False


def sdilet(user, recept, poznamka="", jen_firmy=None):
    """Výslovně nabídne recept kolegům ve firmách, kde smím zapisovat."""
    r = recepty.cisty_recept(recept)                  # Odmitnuto je ValueError
    poznamka = " ".join(str(poznamka or "").split())[:200]
    if recepty.najdi_problemy(poznamka):
        raise ValueError("Poznámka obsahuje něco, co vypadá jako heslo, klíč nebo cesta — nesdílím.")
    zapis = [f["zkratka"] for f in _moje_firmy(user) if f["role"] in ("kapitan", "clen")]
    if jen_firmy:
        zapis = [s for s in zapis if s in set(jen_firmy)]
    if not zapis:
        raise PermissionError("Sdílet můžeš jen ve firmě, kde jsi člen nebo generál.")
    k = recepty.klic(r)
    uid = str(int(user["id"]))
    with _locked():
        lide = _load()
        z = _zaznam(lide, uid)
        ostatni = [s for s in z["sdilim"] if isinstance(s, dict) and _platny(s.get("recept"))
                   and recepty.klic(recepty.cisty_recept(s["recept"])) != k]
        if len(ostatni) >= MAX_SDILIM:
            raise ValueError(f"Sdílet jde nejvýš {MAX_SDILIM} položek — nejdřív některé zruš.")
        ostatni.append({"recept": r, "poznamka": poznamka, "firmy": sorted(zapis), "t": int(time.time())})
        z["sdilim"] = ostatni
        lide[uid] = z
        _save(lide)
    return {"ok": True, "klic": k,
            "message": f"„{recepty.nazev(r)}“ teď vidí kolegové. Přihlašovací údaje ani klíče se neposílají — "
                       "každý se přihlásí sám."}


def zrusit(user, k):
    k = str(k or "")
    uid = str(int(user["id"]))
    with _locked():
        lide = _load()
        z = _zaznam(lide, uid)
        pred = len(z["sdilim"])
        z["sdilim"] = [s for s in z["sdilim"] if isinstance(s, dict) and _platny(s.get("recept"))
                       and recepty.klic(recepty.cisty_recept(s["recept"])) != k]
        lide[uid] = z
        _save(lide)
    return {"ok": True, "zruseno": pred != len(z["sdilim"]), "message": "Už to s kolegy nesdílíš."}


def nastaveni(user, ukazovat):
    uid = str(int(user["id"]))
    with _locked():
        lide = _load()
        z = _zaznam(lide, uid)
        z["ukazovat"] = bool(ukazovat)
        if not z["ukazovat"]:
            z["pouzivam"] = []                       # vypnuto = pryč i to, co už tu bylo
            z.pop("t", None)
        lide[uid] = z
        _save(lide)
    return {"ok": True, "ukazovat": z["ukazovat"]}


def forget_user(uid):
    """Smazaný účet: pryč i z komunity (gateway/admin.py cmd_remove)."""
    with _locked():
        lide = _load()
        if lide.pop(str(int(uid)), None) is not None:
            _save(lide)


def api(user, form):
    """Jedna vstupní brána pro /gw/komunita/* (gateway/server.py)."""
    if not user or (user.get("verejny") or user.get("disabled")):
        raise PermissionError("Komunita je jen pro lidi z firem na tomhle serveru.")
    if not isinstance(form, dict):
        raise ValueError("Neplatný požadavek.")
    akce = str(form.get("akce") or "prehled")
    if akce == "prehled":
        return prehled(user, form.get("pouzivam"))
    if akce == "sdilet":
        firmy_vyber = form.get("firmy") if isinstance(form.get("firmy"), list) else None
        return sdilet(user, form.get("recept"), form.get("poznamka") or "", firmy_vyber)
    if akce == "zrusit":
        return zrusit(user, form.get("klic"))
    if akce == "nastaveni":
        return nastaveni(user, form.get("ukazovat") is not False)
    raise ValueError("Neznámá akce.")
