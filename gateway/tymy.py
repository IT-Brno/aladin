"""
Lidé v týmech agentů — zakladatel pustí kolegy do společného rozhovoru týmu
(hub/tymy.py).

Tým, agenti i rozhovor zůstávají v prostoru zakladatele: agenti běží u něj a na
jeho limit. Brána drží jen to, kdo do kterého týmu smí (GATEWAY_DIR/tymy.json),
a za kolegu z rozhovoru čte a do něj píše — prohlížeč kolegy se k cizímu hubu
nedostane.

* měnit lidi a co smí: jen zakladatel,
* číst: členové; starší zprávy než jejich přidání jen se svolením,
* psát a rozhodovat body: členové s právem psát, pod svým jménem. K čemu se
  agenti kvůli nim dostanou, určuje zakladatel (hub/sdileni.py).

Lidé z veřejné registrace (externisté) do týmů nesmí.
"""
import contextlib
import fcntl
import json
import os
import secrets
import threading
import time

from . import config, shared

REGISTRY = os.path.join(config.GATEWAY_DIR, "tymy.json")
_LOCK = threading.Lock()
_DIVA, DIVA_S = {}, 15.0          # id → {uid: čas}; kdo se dívá, nepotřebuje zvonek
_ZVONEK, ZVONEK_ZA_HODINU = {}, 20


@contextlib.contextmanager
def _locked():
    with _LOCK:
        os.makedirs(os.path.dirname(REGISTRY), exist_ok=True)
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
    tymy = data.get("tymy") if isinstance(data, dict) else None
    return tymy if isinstance(tymy, dict) else {}


def _save(tymy):
    tmp = REGISTRY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"tymy": tymy}, fh, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, REGISTRY)


def _account(uid):
    return shared.ACCOUNTS.by_id(uid) if shared.ACCOUNTS and uid else None


def _jmeno(u):
    return (u.get("name") or u.get("email") or "?") if u else ""


def klic(user):
    """Klíč člověka v rozhovoru (zakladatel má prázdný)."""
    return "u%d" % int(user["id"])


def role(user, entry):
    """'majitel' | 'pise' | 'cte' | ''."""
    uid = int(user["id"])
    if entry.get("owner") == uid:
        return "majitel"
    if shared.verejny(user) or uid not in entry.get("members", []):
        return ""
    return "pise" if uid in entry.get("psat", []) else "cte"


def _claude_dir(owner):
    from . import workspace
    return os.path.join(workspace.home_for(owner), ".claude")


def _nazvy(owner):
    """{tid: název} z domova zakladatele — rozpuštěný tým tam už není."""
    from hub import tymy as jadro
    try:
        return {t["id"]: t.get("nazev") or "Tým" for t in jadro._nacti(_claude_dir(owner))["tymy"]}
    except OSError:
        return {}


def lide(entry):
    """Seznam pro hub zakladatele: kdo je v týmu, ať agenti a zmínky znají jména."""
    clenove = [u for u in (_account(m) for m in entry.get("members", [])) if u and not u.get("disabled")]
    if not clenove:
        return []
    return [{"klic": "", "jmeno": _jmeno(_account(entry["owner"]))}] + [{"klic": klic(u), "jmeno": _jmeno(u)} for u in clenove]


def _public(rid, entry):
    clenove = []
    for m in entry.get("members", []):
        u = _account(m)
        if u:
            clenove.append({"email": u["email"], "name": u.get("name", ""), "pise": m in entry.get("psat", [])})
    return {"id": rid, "tym": entry["tym"], "clenove": clenove, "omezeni": entry.get("omezeni"),
            "historie": bool(entry.get("historie")), "behy": bool(entry.get("behy"))}


def seznam(user):
    """Moje týmy s lidmi a týmy, kam mě pustil někdo jiný."""
    out, nazvy = {"moje": [], "semnou": []}, {}
    for rid, entry in _load().items():
        r = role(user, entry)
        if r == "majitel":
            out["moje"].append(_public(rid, entry))
        elif r:
            owner = _account(entry["owner"])
            if not owner or owner.get("disabled"):
                continue
            if owner["id"] not in nazvy:
                nazvy[owner["id"]] = _nazvy(owner)
            nazev = nazvy[owner["id"]].get(entry["tym"])
            if nazev:
                out["semnou"].append({"id": rid, "nazev": nazev, "majitel": _jmeno(owner), "psat": r == "pise"})
    out["semnou"].sort(key=lambda t: (t["nazev"].casefold(), t["id"]))
    return out


BEZE_ZMENY = object()


def nastav(user, tym, emails, psat_emails, omezeni=BEZE_ZMENY, historie=None, behy=None):
    """Zakladatel mění lidi v týmu a co smí. Vrací (id, záznam, přibyl někdo?)."""
    from hub import sdileni
    from hub import tymy as jadro
    tym = str(tym or "")
    jadro.cesta_logu(tym, "x")                          # tvar id
    if shared.verejny(user):
        raise ValueError("Z veřejného účtu lidi do týmu přidat nejde.")
    if tym not in _nazvy(user):
        raise ValueError("Takový tým nemáš.")
    uid = int(user["id"])
    ids, _ = shared._resolve(emails)
    psat, _ = shared._resolve(psat_emails)
    ids = [i for i in ids if i != uid and not shared.verejny(_account(i))]
    ted = time.time()
    with _locked():
        vse = _load()
        rid = next((r for r, e in vse.items() if e.get("owner") == uid and e.get("tym") == tym), None)
        if rid is None:
            rid = secrets.token_urlsafe(9)
            # Bez volby zakladatele si ostatní s agenty jen povídají.
            vse[rid] = {"owner": uid, "tym": tym, "members": [], "od": {}, "omezeni": sdileni.cisti({})}
        e = vse[rid]
        novi = [i for i in ids if i not in e["members"]]
        e.update(members=ids, psat=[i for i in psat if i in ids],
                 od={str(i): (e.get("od") or {}).get(str(i)) or ted for i in ids})
        if omezeni is not BEZE_ZMENY:
            e["omezeni"] = sdileni.cisti(omezeni)       # None = všechno jako zakladatel
        if historie is not None:
            e["historie"] = bool(historie)
        if behy is not None:
            e["behy"] = bool(behy)
        if not ids:
            del vse[rid]
        _save(vse)
    nazev = _nazvy(user)[tym]
    for i in novi:
        _oznam(_account(i), f"{_jmeno(user)} tě přidal(a) do týmu „{nazev}“",
               "Najdeš ho v levém panelu v části Agenti. Píšete si tam spolu i s agenty.", user,
               {"co": "sdileny", "id": rid})
    return rid, e, bool(novi)


def odejit(user, rid):
    uid = int(user["id"])
    with _locked():
        vse = _load()
        e = vse.get(rid)
        if not e or uid not in e.get("members", []):
            raise ValueError("V tomhle týmu nejsi.")
        e["members"] = [m for m in e["members"] if m != uid]
        e["psat"] = [m for m in e.get("psat", []) if m != uid]
        (e.get("od") or {}).pop(str(uid), None)
        if not e["members"]:
            del vse[rid]
        _save(vse)
    return e


def ziskat(user, rid, psat=False):
    """Tímhle projde každé čtení i zápis kolegy. Vrací (záznam, role)."""
    entry = _load().get(str(rid or ""))
    r = role(user, entry) if entry else ""
    if not r or (psat and r == "cte"):
        raise ValueError("Do tohohle týmu nemáš přístup.")
    return entry, r


def cteni_args(user, rid, entry, r):
    """Co z rozhovoru smí člověk vidět."""
    _DIVA.setdefault(rid, {})[int(user["id"])] = time.time()
    if r == "majitel":
        return {"tym": entry["tym"], "od": 0, "behy": True, "clen": False}
    od = 0 if entry.get("historie") else (entry.get("od") or {}).get(str(user["id"])) or time.time()
    return {"tym": entry["tym"], "od": od, "behy": bool(entry.get("behy")), "clen": True}


def cteni_offline(owner, args):
    """Prostor zakladatele spí: rozhovor jde číst i tak, rovnou z jeho souboru."""
    from hub import tymy as jadro
    return jadro.cteni(args["tym"], clen=args["clen"], od=args["od"], behy=False, claude_dir=_claude_dir(owner))


def _oznam(u, title, text, od=None, kam=None):
    from . import oznameni
    if not u or u.get("disabled"):
        return
    ted = time.time()
    casy = [t for t in _ZVONEK.get(u["id"], []) if ted - t < 3600]
    if len(casy) < ZVONEK_ZA_HODINU:
        oznameni.pridat(u["id"], u["email"], title, text, kind="tym", sender=_jmeno(od) or "Tým agentů",
                        sender_email=(od or {}).get("email") or "", meta={"tym": kam or {}})
        casy.append(ted)
    _ZVONEK[u["id"]] = casy


def upozorni(owner, args):
    """Hub zakladatele hlásí: někoho v rozhovoru oslovili jménem, nebo se čeká na jeho
    rozhodnutí. Zvonek dostane jen ten, kdo v tom týmu opravdu je."""
    tym, klice = str(args.get("tym") or ""), args.get("klice") if isinstance(args.get("klice"), list) else []
    rid, entry = next(((r, e) for r, e in _load().items()
                       if e.get("owner") == int(owner["id"]) and e.get("tym") == tym), ("", None))
    if not entry:
        return {"ok": True, "komu": 0}
    nazev = _nazvy(owner).get(tym) or "Tým"
    kdo = " ".join(str(args.get("od") or "").split())[:60] or _jmeno(owner)
    title = (f"Tým „{nazev}“: čeká se na tvoje rozhodnutí" if args.get("duvod") == "rozhodnuti"
             else f"{kdo} ti píše v týmu „{nazev}“")
    lide_ = {klic(u): u for u in (_account(m) for m in entry.get("members", [])) if u}
    lide_[""] = _account(entry["owner"])
    ted, n = time.time(), 0
    for k in list(dict.fromkeys(str(x) for x in klice))[:30]:
        u = lide_.get(k)
        if u and ted - (_DIVA.get(rid) or {}).get(u["id"], 0) > DIVA_S:
            _oznam(u, title, str(args.get("text") or "")[:300],
                   kam={"co": "sdileny", "id": rid} if k else {"co": "tym", "id": tym})
            n += 1
    return {"ok": True, "komu": n}


def forget_user(uid):
    """Smazaný účet: jeho týmy zmizí, z cizích odejde."""
    with _locked():
        vse = _load()
        for rid, e in list(vse.items()):
            e["members"] = [m for m in e.get("members", []) if m != uid]
            e["psat"] = [m for m in e.get("psat", []) if m != uid]
            if e.get("owner") == uid or not e["members"]:
                del vse[rid]
        _save(vse)
