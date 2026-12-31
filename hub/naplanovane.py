"""
Naplánované úlohy: Claude dostane zadání sám, v nastavený čas a opakovaně
(„každý den v 7:00 projdi objednávky“, „v pondělí shrň minulý týden“).

Úloha = název, zadání (první zpráva Claudovi), složka projektu, model a kdy.
V daný čas hub otevře nový tab s Claudem v té složce a zadání mu pošle —
stejně jako úkol ze serveru (server.open_ukol_tab). Výsledek je tedy obyčejný
chat: jde ho číst, pokračovat v něm a najde se v seznamu chatů.

Kdy (pole `kdy.typ`):
  hodinove  — každou hodinu v minutu `cas` („:15“), volitelně jen v `dny`
  denne     — každý den v `cas`
  pracovni  — po–pá v `cas`
  tydne     — ve vybrané `dny` (0 = pondělí … 6 = neděle) v `cas`
  mesicne   — každý měsíc `den` (1–28) v `cas`

Hub běží, jen když běží appka (na počítači) nebo prostor (na serveru). Úloha,
která mezitím propadla, se po startu doběhne jednou — když nepropadla víc než
DOHNAT_S. Starší se přeskočí a čeká se na další termín. Když předchozí běh
téže úlohy ještě pracuje, nový se nespustí (dvě stejné práce by se praly).

Úloha patří agentovi (pole `postava`, hub/postavy.py): spouští se s jeho pokyny,
modelem, úsilím, režimem a složkou (vlastní hodnota úlohy má přednost). V UI se
úlohy jmenují „plány“ a jsou u agenta; staré úlohy bez agenta převede postavy.py.

Uloženo v ~/.claude/hub-naplanovane.json. Žádná výjimka z hlídače ven nejde.
"""
import datetime
import json
import urllib.request
import os
import re
import threading
import time
import uuid

from . import core

TYPY = ("hodinove", "denne", "pracovni", "tydne", "mesicne")
DOHNAT_S = 12 * 3600          # propadlý běh se po startu doběhne, je-li čerstvější
KAZDYCH_S = 30                # jak často hlídač kouká na hodiny
REZIMY = ("", "default", "acceptEdits", "auto", "bypassPermissions")   # ""= podle nastavení Claude Code
EFFORTY = ("", "low", "medium", "high", "xhigh", "max")
# Přepínač „běží bez člověka“: v naplánovaném tabu nikdo neodpoví, takže se
# Claude nesmí na nic ptát (třeba na cloudovou úlohu u /loop).
BEZ_CLOVEKA = ("Tohle je naplánovaná úloha bez člověka u počítače: nikdo ti neodpoví. "
               "Na nic se neptej, nenabízej cloudové ani opakované úlohy, rozhoduj se sám "
               "a na konci stručně napiš, co jsi udělal.\n\n")
MAX_ULOH = 100
MAX_ZADANI = 20_000
_CAS = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

_LOCK = threading.RLock()


def soubor():
    return os.path.join(core.CLAUDE_DIR, "hub-naplanovane.json")


def _nacti():
    try:
        with open(soubor(), encoding="utf-8") as fh:
            data = json.load(fh)
        ulohy = data.get("ulohy") if isinstance(data, dict) else None
        return [u for u in (ulohy or []) if isinstance(u, dict) and u.get("id")]
    except (OSError, ValueError):
        return []


def _uloz(ulohy):
    cil = soubor()
    os.makedirs(os.path.dirname(cil), exist_ok=True)
    tmp = cil + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"ulohy": ulohy}, fh, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, cil)


# ── kdy ─────────────────────────────────────────────────────────────────────

def _hm(cas):
    m = _CAS.match(str(cas or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else (8, 0)


def _cisty_kdy(kdy):
    """Zkontrolovaný a doplněný rozpis — cokoli divného se opraví na rozumné."""
    kdy = kdy if isinstance(kdy, dict) else {}
    typ = kdy.get("typ") if kdy.get("typ") in TYPY else "denne"
    h, m = _hm(kdy.get("cas"))
    dny = sorted({int(d) for d in (kdy.get("dny") or []) if str(d).lstrip("-").isdigit() and 0 <= int(d) <= 6})
    try:
        den = min(28, max(1, int(kdy.get("den") or 1)))
    except (TypeError, ValueError):
        den = 1
    out = {"typ": typ, "cas": f"{h:02d}:{m:02d}"}
    if typ == "tydne":
        out["dny"] = dny or [0]
    elif typ == "hodinove" and dny:
        out["dny"] = dny
    if typ == "mesicne":
        out["den"] = den
    return out


def dalsi_beh(kdy, po):
    """První termín úlohy ostře po `po` (datetime, místní čas), nebo None."""
    kdy = _cisty_kdy(kdy)
    h, m = _hm(kdy["cas"])
    typ = kdy["typ"]
    zacatek = po.replace(second=0, microsecond=0)
    if typ == "hodinove":
        t = zacatek.replace(minute=m)
        if t <= po:
            t += datetime.timedelta(hours=1)
        dny = set(kdy.get("dny") or range(7))
        for _ in range(24 * 8):
            if t.weekday() in dny:
                return t
            t += datetime.timedelta(hours=1)
        return None
    if typ == "mesicne":
        t = zacatek.replace(day=kdy["den"], hour=h, minute=m)
        if t <= po:
            rok, mesic = (t.year + 1, 1) if t.month == 12 else (t.year, t.month + 1)
            t = t.replace(year=rok, month=mesic)
        return t
    dny = {"denne": set(range(7)), "pracovni": {0, 1, 2, 3, 4}}.get(typ) or set(kdy.get("dny") or [0])
    t = zacatek.replace(hour=h, minute=m)
    if t <= po:
        t += datetime.timedelta(days=1)
    for _ in range(8):
        if t.weekday() in dny:
            return t
        t += datetime.timedelta(days=1)
    return None


def popis(kdy):
    """Lidsky: „každý den v 7:00“, „po, st v 9:30“…"""
    kdy = _cisty_kdy(kdy)
    jmena = ["po", "út", "st", "čt", "pá", "so", "ne"]
    h, m = _hm(kdy["cas"])
    cas = f"{h}:{m:02d}"
    typ = kdy["typ"]
    if typ == "hodinove":
        dny = kdy.get("dny")
        return f"každou hodinu v :{m:02d}" + (" (" + ", ".join(jmena[d] for d in dny) + ")" if dny else "")
    if typ == "denne":
        return f"každý den v {cas}"
    if typ == "pracovni":
        return f"v pracovní dny v {cas}"
    if typ == "mesicne":
        return f"každý měsíc {kdy['den']}. v {cas}"
    return ", ".join(jmena[d] for d in kdy.get("dny") or [0]) + f" v {cas}"


# ── úlohy ───────────────────────────────────────────────────────────────────

def _verejna(u, ted=None):
    ted = ted or datetime.datetime.now()
    dalsi = dalsi_beh(u.get("kdy"), ted) if u.get("zapnuto", True) else None
    return {**u, "popis": popis(u.get("kdy")),
            "dalsi": int(dalsi.timestamp()) if dalsi else 0}


def seznam():
    with _LOCK:
        return [_verejna(u) for u in _nacti()]


class Chyba(ValueError):
    pass


class Pockat(Chyba):
    """Stopka nebo brzda (hub/stopka.py): úloha teď nezačne a zkusí se později.
    `brzda` = čeká se na uvolnění, úloha se mezitím nezahodí."""

    def __init__(self, text, brzda=False):
        super().__init__(text)
        self.brzda = brzda


def uloz(data):
    """Nová úloha (bez `id`) nebo úprava existující. Vrací uloženou úlohu."""
    if not isinstance(data, dict):
        raise Chyba("Chybí úloha.")
    nazev = " ".join(str(data.get("nazev") or "").split())[:80]
    zadani = str(data.get("zadani") or "").strip()[:MAX_ZADANI]
    if not zadani:
        raise Chyba("Napiš, co má Claude udělat.")
    pocitac = str(data.get("pocitac") or "").strip()[:80]
    slozka = str(data.get("slozka") or "").strip()
    postava = str(data.get("postava") or "").strip()
    if postava:
        from . import postavy
        if not postavy.najdi(postava):
            raise Chyba("Takový agent není.")
    if postava and not slozka:
        pass              # složka agenta (prázdná = domovská), dosadí se při spuštění
    elif not pocitac:       # složka na jiném počítači tady ověřit nejde
        slozka = os.path.expanduser(slozka) or core.HOME
        if not os.path.isdir(slozka):
            raise Chyba(f"Složka {slozka} neexistuje.")
    model = str(data.get("model") or "").strip()[:60]
    if model and not re.fullmatch(r"[A-Za-z0-9._\[\]-]+", model):
        raise Chyba("Neplatný model.")
    rezim = str(data.get("rezim") or "")
    effort = str(data.get("effort") or "")
    if rezim not in REZIMY:
        raise Chyba("Neplatný režim oprávnění.")
    if effort not in EFFORTY:
        raise Chyba("Neplatné úsilí (effort).")
    bez_cloveka = bool(data.get("bez_cloveka"))
    with _LOCK:
        ulohy = _nacti()
        uid = str(data.get("id") or "")
        stara = next((u for u in ulohy if u["id"] == uid), None) if uid else None
        if not stara and len(ulohy) >= MAX_ULOH:
            raise Chyba(f"Víc než {MAX_ULOH} naplánovaných úloh mít nejde.")
        u = stara or {"id": uuid.uuid4().hex[:12], "vytvoreno": int(time.time()), "posledni": 0}
        kdy = _cisty_kdy(data.get("kdy"))
        u.update({"nazev": nazev or zadani.split("\n")[0][:60], "zadani": zadani,
                  "slozka": slozka, "model": model, "kdy": kdy,
                  "rezim": rezim, "effort": effort, "bez_cloveka": bez_cloveka, "pocitac": pocitac,
                  "postava": postava or (stara or {}).get("postava", ""),
                  "zapnuto": bool(data.get("zapnuto", True))})
        if stara and stara.get("kdy") != kdy:
            # Nový rozpis platí od teď — starý propadlý termín se nedohání.
            u["od"] = int(time.time())
        if not stara:
            u["od"] = int(time.time())
            ulohy.append(u)
        _uloz(ulohy)
        return _verejna(u)


def nastav_postavu(uid, postava):
    """Přiřadí úlohu agentovi (převod starých úloh, postavy.prevest_ulohy)."""
    with _LOCK:
        ulohy = _nacti()
        for u in ulohy:
            if u["id"] == uid:
                u["postava"] = postava
                _uloz(ulohy)
                return _verejna(u)
    raise Chyba("Taková úloha není.")


def smaz(uid):
    with _LOCK:
        ulohy = _nacti()
        zbyle = [u for u in ulohy if u["id"] != uid]
        if len(zbyle) == len(ulohy):
            raise Chyba("Taková úloha není.")
        _uloz(zbyle)
    return {"ok": True}


def prepni(uid, zapnuto, pozastaveno=False):
    with _LOCK:
        ulohy = _nacti()
        u = next((x for x in ulohy if x["id"] == uid), None)
        if not u:
            raise Chyba("Taková úloha není.")
        u["zapnuto"] = bool(zapnuto)
        u["pozastaveno"] = bool(pozastaveno)     # vypnula ho pauza agenta, ne člověk
        if zapnuto:
            u["od"] = int(time.time())       # po zapnutí se nedohání, co propadlo vypnuté
        _uloz(ulohy)
        return _verejna(u)


# ── spouštění ───────────────────────────────────────────────────────────────

def _bezi_jeste(hub, u):
    """Pracuje ještě tab z minulého běhu téhle úlohy?"""
    sid = u.get("posledni_tab")
    s = hub.sessions.get(sid) if sid else None
    # Po restartu hubu se čísla tabů počítají znovu — číslo musí sedět i s názvem.
    if not s or s.exited or s.title != "🕒 " + (u.get("nazev") or "Naplánovaná úloha"):
        return False
    try:
        from . import uspavani
        return bool(uspavani.pracuje(s))
    except Exception:
        return False


def _brana(op, args=None, computer=""):
    """Volání brány přes most na počítač (jen v prostoru na serveru)."""
    url = os.environ.get("HUB_POCITAC_URL", "").rstrip("/")
    token = os.environ.get("HUB_POCITAC_TOKEN", "")
    if not core.on_gateway() or not url or not token:
        raise Chyba("Na jiný počítač jde úlohu poslat jen z prostoru na serveru.")
    body = json.dumps({"op": op, "args": args or {}, "computer": computer or ""}).encode("utf-8")
    req = urllib.request.Request(url + "/gw/pocitac/volani", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Hub-Pocitac": token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as res:
            data = json.loads(res.read().decode("utf-8") or "{}")
    except (OSError, ValueError) as exc:
        raise Chyba(f"Brána neodpovídá: {exc}") from None
    if not data.get("ok"):
        raise Chyba(data.get("error") or "Brána úlohu nepřijala.")
    return data


def pocitace():
    """Počítače, na které jde úlohu poslat ([] mimo prostor na serveru)."""
    try:
        return [{"name": str(c.get("name") or ""), "online": bool(c.get("online"))}
                for c in _brana("list").get("computers") or [] if c.get("name")]
    except Chyba:
        return []


def spust(uid, hub=None, rucne=True):
    """Pustí úlohu hned. Vrací info o otevřeném tabu."""
    from . import server
    hub = hub or server.HUB
    with _LOCK:
        ulohy = _nacti()
        u = next((x for x in ulohy if x["id"] == uid), None)
        if not u:
            raise Chyba("Taková úloha není.")
        if _bezi_jeste(hub, u):
            raise Chyba("Minulý běh téhle úlohy ještě pracuje.")
        if u.get("pocitac"):
            # Jiný počítač: zadání se nechá bráně a otevře se tam, až bude online.
            text = (BEZ_CLOVEKA if u.get("bez_cloveka") else "") + u["zadani"]
            if u.get("postava"):
                from . import postavy
                pk = postavy.pokyn(u["postava"], prenosny=True)
                if pk:
                    text = pk + "\n\n---\n\n" + text
            _brana("ukol-novy", {"title": u.get("nazev") or "Naplánovaná úloha", "text": text,
                                 "folder": u.get("slozka") or "", "files": [],
                                 # the gateway reads the target computer from the task itself
                                 "computer": u["pocitac"]})
            u["posledni"] = int(time.time())
            u["behu"] = int(u.get("behu") or 0) + 1
            _uloz(ulohy)
            core.log(f"naplánovaná úloha „{u.get('nazev')}“ poslána počítači {u['pocitac']}")
            return {"ok": True, "pocitac": u["pocitac"]}
        from . import account, stopka
        if account.zamceno():
            # Termín se neztratí: úloha se pustí, jakmile se člověk přihlásí.
            raise Pockat(str(account.NutnePrihlaseni()), True)
        st = stopka.zablokovano()
        if stopka.plati_pro(st, "claude", u.get("slozka") or ""):
            raise Pockat(st["text"], bool(st.get("brzda") or st.get("predplatne")))
        a_slozka, a_model, a_navic, a_rezim, a_effort = "", "", [], "", ""
        if u.get("postava"):
            from . import postavy
            a = postavy.najdi(u["postava"]) or {}
            a_slozka, a_model, _ = postavy.spusteni(u["postava"])
            a_rezim, a_effort = postavy.rezim(a), a.get("effort") or ""
            a_navic = [x for x in _ if not x.startswith(("--permission-mode=", "--effort="))]
        slozka = u.get("slozka") or a_slozka or core.HOME
        if not os.path.isdir(slozka):
            slozka = core.HOME
        titulek = "🕒 " + (u.get("nazev") or "Naplánovaná úloha")
        navic = list(a_navic)
        rezim = u.get("rezim") or a_rezim
        if u.get("bez_cloveka") and not rezim:
            # Nobody can answer a permission prompt, but full bypass is not the default:
            # "auto" runs on its own and still blocks dangerous actions.
            rezim = "auto"
        if rezim in REZIMY and rezim:
            navic.append("--permission-mode=" + rezim)
        effort = u.get("effort") or a_effort
        if effort in EFFORTY and effort:
            navic.append("--effort=" + effort)
        zadani = (BEZ_CLOVEKA if u.get("bez_cloveka") else "") + u["zadani"]
        if u.get("postava"):
            from . import tymy, vlakno
            if vlakno.enabled():
                vlakno.write_md(u["postava"])     # so the run knows what was said before
            if tymy.vyrizene(u["postava"]):
                zadani += "\n\n" + tymy.vyrizene(u["postava"])
        session = hub.open("project", slozka, titulek, 120, 32, agent="claude",
                           model=u.get("model") or a_model, prompt=zadani, navic=navic or None,
                           postava=u.get("postava") or "")
        session.vlastni_nazev = True          # název úlohy, ne vymyšlený z obsahu
        chat = getattr(session, "chat_id", "")
        if chat:          # the thread shows these as background runs
            u["chaty"] = ((u.get("chaty") or []) + [chat])[-30:]
        hub.broadcast({"t": "tab-opened", **session.info()})
        u["posledni"] = int(time.time())
        u["posledni_tab"] = session.id
        u["behu"] = int(u.get("behu") or 0) + 1
        _uloz(ulohy)
    core.log(f"naplánovaná úloha „{u.get('nazev')}“ spuštěna" + (" ručně" if rucne else "")
             + f" (tab {session.id}, {slozka})")
    return {"ok": True, "tab": session.id}


def _splatne(ted):
    """Úlohy, na které právě došlo (id), podle posledního běhu a rozpisu."""
    out = []
    for u in _nacti():
        if not u.get("zapnuto", True):
            continue
        od = max(int(u.get("posledni") or 0), int(u.get("od") or u.get("vytvoreno") or 0))
        if not od:
            continue
        termin = dalsi_beh(u.get("kdy"), datetime.datetime.fromtimestamp(od))
        if not termin or termin > ted:
            continue
        # A term the brake is holding stays due however long it takes.
        if (ted - termin).total_seconds() > DOHNAT_S and u.get("ceka") != int(termin.timestamp()):
            # Appka byla dlouho zavřená: tenhle termín propadl, čeká se na další.
            with _LOCK:
                vse = _nacti()
                for x in vse:
                    if x["id"] == u["id"]:
                        x["od"] = int(ted.timestamp())
                _uloz(vse)
            core.log(f"naplánovaná úloha „{u.get('nazev')}“: termín {termin:%d. %m. %H:%M} "
                     "propadl (appka neběžela), čekám na další")
            continue
        out.append(u["id"])
    return out


def _oznac_cekani(uid):
    """Remember on disk which term the brake holds: it survives the space
    sleeping, and the gateway wakes the space for it (gateway/budik.py)."""
    with _LOCK:
        vse = _nacti()
        for x in vse:
            od = max(int(x.get("posledni") or 0), int(x.get("od") or x.get("vytvoreno") or 0))
            if x["id"] != uid or not od:
                continue
            termin = dalsi_beh(x.get("kdy"), datetime.datetime.fromtimestamp(od))
            if termin and x.get("ceka") != int(termin.timestamp()):
                x["ceka"] = int(termin.timestamp())
                _uloz(vse)


def hlidej(hub):
    """Vlákno hubu: jednou za KAZDYCH_S spustí, na co došlo."""
    time.sleep(20)                 # ať start hubu doběhne (obnova tabů)
    while True:
        try:
            from . import baterie
            # Dochází baterie: úlohy počkají na nabíječku (do DOHNAT_S se doženou).
            for uid in [] if baterie.stoji() else _splatne(datetime.datetime.now()):
                try:
                    spust(uid, hub, rucne=False)
                except Pockat as exc:
                    if exc.brzda:
                        _oznac_cekani(uid)
                    continue              # termín zůstává splatný, pustí se po uvolnění
                except Chyba as exc:
                    core.log(f"naplánovaná úloha {uid}: {exc}", "warn")
                    with _LOCK:      # odložit do dalšího termínu, ať to nezkouší každých 30 s
                        vse = _nacti()
                        for x in vse:
                            if x["id"] == uid:
                                x["od"] = int(time.time())
                        _uloz(vse)
        except Exception as exc:
            core.log_error("naplánované úlohy", exc)
        time.sleep(KAZDYCH_S)


def start(hub):
    if core.TEST_MODE:
        return
    threading.Thread(target=hlidej, args=(hub,), name="naplanovane", daemon=True).start()
