"""
Agenti na počítači jako na serveru.

Přihlášený počítač ukazuje sekci Agenti, Úkoly a rozhovory týmů ze svého prostoru
na serveru, ať je v čipu místa vybráno cokoli: stejná čísla, stejná historie, žádné přepínání.
Požadavky stránky (`/api/agenti`) jdou prostoru přes bránu s tokenem zařízení.

Co je jen v počítači (agent nebo plán, který server nezná), v seznamu zůstane
a obslouží se tady. Když server neodpovídá, ukáže se všechno z počítače.
"""
import json
import time
import urllib.error
import urllib.request

from . import account, core, postavy, zrcadlo

MISTNI_AKCE = ("export", "zminka")   # pracují se soubory a cestami tohoto počítače
PAUZA_PO_CHYBE = 30                  # s — nedostupný server nesmí brzdit každý dotaz stránky
TIMEOUT = 25
PRAZDNY_SERVER = 600                 # s — kdo na serveru agenty nemá, nebudí kvůli nim prostor

_STAV = {"chyba_do": 0.0, "prazdny_do": 0.0, "jen_tady": set()}
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _volat(payload):
    base = account._base()
    req = urllib.request.Request(base + "/api/agenti", data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", account.UA)
    req.add_header("Cookie", "gw_session=" + str(core.CONFIG.get("gw_token") or ""))
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8")), 200
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode("utf-8"))
        except (ValueError, OSError):
            data = None
        # Odmítnutí od Aladina („Agent už neexistuje“) je odpověď, zbytek výpadek.
        if exc.code == 400 and isinstance(data, dict) and data.get("error"):
            return data, 400
        raise OSError(f"HTTP {exc.code}") from exc


def _cizi(payload):
    """Týká se požadavek něčeho, co je jen v tomhle počítači?"""
    return any(str(payload.get(k) or "") in _STAV["jen_tady"] for k in ("id", "tym", "od", "komu")
               if isinstance(payload.get(k), str) and payload.get(k))


def _spojit(server, tady):
    """Seznam ze serveru doplněný o to, co zná jen počítač."""
    jen = set()
    for klic in ("agenti", "ulohy", "tymy"):
        maji = {x.get("id") for x in server.get(klic) or []}
        jmena = {x.get("nazev") for x in server.get(klic) or [] if x.get("nazev")}
        # Totéž jméno pod jiným id je starší kopie téhož, ne další agent nebo tým.
        navic = [x for x in tady.get(klic) or [] if x.get("id") not in maji and x.get("nazev") not in jmena]
        server[klic] = (server.get(klic) or []) + navic
        jen.update(x.get("id") for x in navic)
    _STAV["jen_tady"] = jen
    server["ze_serveru"] = True
    server["napojeni"] = sorted(set(server.get("napojeni") or []) | set(tady.get("napojeni") or []))
    return server


def obslouzit(payload, mistni_seznam):
    """(odpověď, kód) ze serveru, nebo None = obsloužit v počítači.
    `mistni_seznam` vrací to, co by stránka dostala bez serveru."""
    akce = str(payload.get("akce") or "")
    if akce in MISTNI_AKCE or not zrcadlo.pripojeno():
        return None
    if time.time() < _STAV["chyba_do"] or _cizi(payload):
        return None
    # Server bez agentů: dokud tu něco nezaloží, obsluhuje se počítač.
    if time.time() < _STAV["prazdny_do"]:
        return None
    try:
        data, kod = _volat(payload)
    except (OSError, ValueError) as exc:
        core.log(f"agenti ze serveru: {exc}")
        _STAV["chyba_do"] = time.time() + PAUZA_PO_CHYBE
        return None
    if not isinstance(data, dict):
        return None
    if kod == 200 and isinstance(data.get("agenti"), list) and "ulohy" in data:
        if not (data["agenti"] or data["ulohy"] or data.get("tymy")):
            _STAV["prazdny_do"] = time.time() + PRAZDNY_SERVER
            _STAV["jen_tady"] = set()
            return None
        postavy.VZDALENI.clear()
        postavy.VZDALENI.update({a["id"]: a for a in data["agenti"] if isinstance(a, dict) and a.get("id")})
        data = _spojit(data, mistni_seznam())
    return data, kod
