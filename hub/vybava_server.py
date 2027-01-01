"""
Skilly a pluginy z počítače samy na server.

Přihlášený počítač pošle do svého prostoru na serveru vlastní skilly
(`~/.claude/skills`, i ty z účtu Claude, které nejsou od Anthropic) a pluginy
appky (`~/.claude/hub-plugins`). Jen tímhle směrem a jen přidává: co si člověk
na serveru upravil nebo založil sám, se nepřepíše, a nic se nemaže.

Neposílá se složka, ve které je něco jako heslo nebo klíč, ani složka větší než
MAX_BAJTU. Vypnout jde v hub-config.json: "vybava_na_server": false.
"""
import base64
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request

from . import account, core, pluginy, synchronizace, zrcadlo

KAZDYCH = 300                       # s
MAX_BAJTU = 1_500_000               # jedna složka
MAX_SOUBORU = 200
VYNECHAT = {".git", "node_modules", "__pycache__", ".venv", "venv"}
STAV_PC = "hub-vybava-server.json"  # počítač: co už server má
STAV_SRV = "hub-vybava-z-pc.json"   # server: co sem přišlo z počítače

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_LOCK = threading.Lock()
_STARTED = False


def _cti(jmeno):
    try:
        with open(os.path.join(core.CLAUDE_DIR, jmeno), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def _uloz(jmeno, data):
    cesta = os.path.join(core.CLAUDE_DIR, jmeno)
    try:
        os.makedirs(core.CLAUDE_DIR, exist_ok=True)
        with open(cesta + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(cesta + ".tmp", cesta)
    except OSError as exc:
        core.log_error("výbava na server: stav", exc)


def _tajny_soubor(jmeno, obsah):
    low = jmeno.lower()
    if low.startswith((".env", "credentials", "id_rsa", "id_ed25519")) or low.endswith((".pem", ".key", ".p12")):
        return True
    return bool(synchronizace.TAJNA_HODNOTA.search(obsah.decode("utf-8", "ignore")))


def nacti_slozku(cesta):
    """{relativní cesta: bajty}, nebo None, když se složka neposílá."""
    out, celkem = {}, 0
    for koren, slozky, soubory in os.walk(cesta):
        slozky[:] = [s for s in slozky if s not in VYNECHAT and not os.path.islink(os.path.join(koren, s))]
        for jmeno in soubory:
            plna = os.path.join(koren, jmeno)
            if os.path.islink(plna):
                continue
            try:
                celkem += os.path.getsize(plna)
                if celkem > MAX_BAJTU or len(out) >= MAX_SOUBORU:
                    return None
                with open(plna, "rb") as fh:
                    obsah = fh.read()
            except OSError:
                return None
            if _tajny_soubor(jmeno, obsah):
                return None
            out[os.path.relpath(plna, cesta).replace(os.sep, "/")] = obsah
    return out or None


def otisk(soubory):
    h = hashlib.sha256()
    for rel in sorted(soubory):
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(soubory[rel]).digest())
    return h.hexdigest()


def _skilly():
    root = os.path.join(core.CLAUDE_DIR, "skills")
    try:
        jmena = sorted(os.listdir(root))
    except OSError:
        return
    for jmeno in jmena:
        cesta = os.path.join(root, jmeno)
        if jmeno != "synced" and os.path.isfile(os.path.join(cesta, "SKILL.md")):
            yield jmeno, cesta
    # Skilly z účtu Claude: jen vlastní, od Anthropic má server svoje.
    synced = os.path.join(root, "synced")
    try:
        ucty = os.listdir(synced)
    except OSError:
        return
    for ucet in ucty:
        try:
            with open(os.path.join(synced, ucet, "manifest.json"), encoding="utf-8") as fh:
                polozky = json.load(fh).get("skills") or []
        except (OSError, ValueError, AttributeError):
            continue
        for p in polozky:
            jmeno = str((p or {}).get("name") or "")
            cesta = os.path.join(synced, ucet, jmeno)
            if not str(p.get("source") or "").startswith("anthropic") and pluginy.ID_RE.match(jmeno) \
                    and os.path.isfile(os.path.join(cesta, "SKILL.md")):
                yield jmeno, cesta


def polozky():
    """Co tenhle počítač nabízí serveru: (druh, jméno, složka)."""
    videne = set()
    for jmeno, cesta in _skilly():
        if pluginy.ID_RE.match(jmeno) and jmeno not in videne:
            videne.add(jmeno)
            yield "skill", jmeno, cesta
    for p in pluginy.appka_seznam()["plugins"]:
        if not p.get("error"):
            yield "plugin", p["id"], os.path.join(pluginy.slozka(), p["id"])


# ── počítač ──────────────────────────────────────────────────────────────────
def _poslat(telo):
    req = urllib.request.Request(account._base() + "/api/vybava-z-pc",
                                 data=json.dumps(telo).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", account.UA)
    req.add_header("Cookie", "gw_session=" + str(core.CONFIG.get("gw_token") or ""))
    with _OPENER.open(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def projit():
    """Jedno kolo: pošle, co se od minula změnilo. Vrací počet poslaných."""
    if not zrcadlo.pripojeno() or core.CONFIG.get("vybava_na_server", True) is False:
        return 0
    stav, server = _cti(STAV_PC), account._base()
    maji = stav.get(server) if isinstance(stav.get(server), dict) else {}
    zapnute = set(pluginy.zapnute())
    poslano = 0
    for druh, jmeno, cesta in polozky():
        soubory = nacti_slozku(cesta)
        if soubory is None:
            continue
        klic, znak = f"{druh}:{jmeno}", otisk(soubory)
        if maji.get(klic) == znak:
            continue
        try:
            res = _poslat({"druh": druh, "jmeno": jmeno, "zapnuto": druh == "plugin" and jmeno in zapnute,
                           "soubory": {r: base64.b64encode(b).decode("ascii") for r, b in soubory.items()}})
        except (urllib.error.URLError, OSError, ValueError) as exc:
            core.log(f"výbava na server: {klic} neodešel ({exc})")
            break                       # server teď neodpovídá nebo to ještě neumí
        if not isinstance(res, dict) or not res.get("ok"):
            continue
        maji[klic] = znak
        poslano += 1
        stav[server] = maji
        _uloz(STAV_PC, stav)
    return poslano


def start():
    global _STARTED
    with _LOCK:
        if _STARTED or core.on_gateway() or core.TEST_MODE:
            return
        _STARTED = True

    def smycka():
        time.sleep(40)                  # napřed ať naběhne appka
        while True:
            try:
                projit()
            except Exception as exc:    # pozadí nesmí spadnout
                core.log_error("výbava na server", exc)
            time.sleep(KAZDYCH)

    threading.Thread(target=smycka, name="vybava-server", daemon=True).start()


# ── server ───────────────────────────────────────────────────────────────────
def prijmout(payload):
    """Prostor na serveru: uloží složku z počítače, pokud tím nic nepřepíše."""
    druh, jmeno = str(payload.get("druh") or ""), str(payload.get("jmeno") or "")
    if druh not in ("skill", "plugin") or not pluginy.ID_RE.match(jmeno) or jmeno == "synced":
        return {"ok": False, "message": "Neplatná položka."}
    if druh == "plugin" and not pluginy.povoleno():
        return {"ok": False, "message": "Pluginy appky jsou tady vypnuté správcem."}
    soubory, celkem = {}, 0
    raw = payload.get("soubory")
    if not isinstance(raw, dict) or not raw or len(raw) > MAX_SOUBORU:
        return {"ok": False, "message": "Neplatný obsah."}
    for rel, data in raw.items():
        casti = str(rel).split("/")
        if any(c in ("", ".", "..") or "\\" in c or ":" in c for c in casti):
            return {"ok": False, "message": "Neplatná cesta."}
        try:
            soubory[str(rel)] = base64.b64decode(str(data), validate=True)
        except ValueError:
            return {"ok": False, "message": "Poškozený soubor."}
        celkem += len(soubory[str(rel)])
    if celkem > MAX_BAJTU:
        return {"ok": False, "message": "Moc velké."}

    root = pluginy.slozka() if druh == "plugin" else os.path.join(core.CLAUDE_DIR, "skills")
    cil = os.path.join(root, jmeno)
    klic, znak = f"{druh}:{jmeno}", otisk(soubory)
    with _LOCK:
        stav = _cti(STAV_SRV)
        je_tu = os.path.exists(cil)
        if je_tu:
            ted = nacti_slozku(cil)
            ted = otisk(ted) if ted else ""
            if ted == znak:
                stav[klic] = znak
                _uloz(STAV_SRV, stav)
                return {"ok": True, "stav": "stejne"}
            if os.path.islink(cil) or not ted or stav.get(klic) != ted:
                return {"ok": True, "stav": "ponechano"}     # serverová verze je jiná — zůstává
        for rel, data in soubory.items():
            cesta = os.path.join(cil, *rel.split("/"))
            os.makedirs(os.path.dirname(cesta), exist_ok=True)
            with open(cesta, "wb") as fh:
                fh.write(data)
        # Soubory, které v počítači zmizely, ale přišly odsud: pryč s nimi.
        for rel in (nacti_slozku(cil) or {}):
            if rel not in soubory:
                os.remove(os.path.join(cil, *rel.split("/")))
        stav[klic] = znak
        _uloz(STAV_SRV, stav)
    if druh == "plugin" and not je_tu and payload.get("zapnuto"):
        pluginy.appka_zapni(jmeno, True)
    core.log(f"výbava z počítače: {klic} {'aktualizováno' if je_tu else 'přidáno'}")
    return {"ok": True, "stav": "ulozeno"}
