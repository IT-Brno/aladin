"""
Počítač počítá, kopie chatů je na serveru — strana hubu (brána: gateway/zrcadlo.py).

* Počítač přihlášený k víc serverům obsluhuje všechny naráz: chat patří serveru
  podle svého místa (hub/misto.py), stav i chyby jsou pro každý server zvlášť.
* Na počítači přihlášeném k serveru běží Claude tady (výkon počítače, server
  odpočívá) a každý chat se průběžně kopíruje do prostoru na serveru: každých
  pár vteřin jdou bráně jen nové celé řádky přepisu. Na telefonu je tak chat
  vidět a dá se v něm pokračovat.
* Chat běží vždycky jen na jednom místě. Když si ho telefon vezme, brána to
  řekne v odpovědi na kopírování (`uvolnit`): počítač nechá Clauda dopsat
  odpověď, tab zavře, pošle poslední řádky a chat pustí. Opačně si počítač
  chat ze serveru vezme přes `prevzit` — prostor ho po dopsání odpovědi pustí
  a počítač si stáhne přepis.
* V prostoru na serveru se odsud jen ptá brány, kde který chat běží
  (`stav_prostoru`), a žádá o převzetí (`na_server`); tab, který si bere
  počítač, zavře `uvolnit_v_prostoru`.

Stav na počítači: ~/.claude/hub-zrcadlo.json — kolik řádků kterého chatu už
server má (a kde v souboru končí), a které chaty drží server.
"""
import contextlib
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from . import account, core, prenos

STAV = os.path.join(core.CLAUDE_DIR, "hub-zrcadlo.json")
KAZDYCH = 10              # s mezi kopírováním
PRVNI_DNI = 60            # kopírují se chaty z posledních dnů (jako seznam na bráně, SEZNAM_DNI)
DAVKA = 5 * 1024 * 1024   # bajtů řádků v jednom požadavku
SEZNAM_TTL = 30           # s — seznam chatů na serveru pro panel
SESSION_ID = prenos.SESSION_ID

_LOCK = threading.Lock()
_STAV_LOCK = threading.RLock()     # the state file holds all servers: read-modify-write
_BEHY = {}                         # server → its run state (_beh)
_VIDENO = set()                    # delivered message ids (unique across servers)
_CTX = threading.local()           # the server this thread is working with (_na)
_STARTED = False
HUB = None                # server.HUB — taby (chat_tabs, close, broadcast)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _servery():
    """[(adresa, token)] všech serverů, kde je počítač přihlášený — aktivní první."""
    return [(base, token) for base, token, _user in account._vsechny_prihlasene()]


def _base():
    """Server, se kterým toto vlákno zrovna pracuje (jinak aktivní)."""
    return getattr(_CTX, "base", "") or account._base()


@contextlib.contextmanager
def _na(base):
    """Uvnitř bloku patří stav, seznam i volání brány serveru `base`."""
    before = getattr(_CTX, "base", "")
    _CTX.base = base
    try:
        yield
    finally:
        _CTX.base = before


def _call(path, **kw):
    """Brána serveru z kontextu, vždy s jeho vlastním tokenem (nikdy cizím)."""
    base = _base()
    return account._call(path, token=account.token_pro(base), base=base, **kw)


def _beh():
    with _LOCK:
        return _BEHY.setdefault(_base(), {"posledni": 0.0, "chyba": "", "pocet": 0, "uvolnit": set(),
                                          "seznam": None, "seznam_cas": 0.0, "doruceno": [],
                                          "kolo": threading.Lock(), "sirotci": 0.0})


def server_chatu(chat):
    """Server, kterému chat patří: místo chatu, jinak ten, co už o něm ví, jinak aktivní."""
    from . import misto
    servery = [b for b, _t in _servery()]
    m = misto.pro_chat(chat)
    if m and m.get("kde") == "server":
        base = account.normalize(m.get("server") or "")
        if base in servery:
            return base
    for base in servery:
        with _na(base):
            seznam = _beh()["seznam"] or []
            data = _nacti()
        if any(c.get("id") == chat for c in seznam) or chat in data["server"] or chat in data["chaty"]:
            return base
    vychozi = misto.vychozi().get("server", "")
    return vychozi if vychozi in servery else account._base()


def pripojeno():
    """Počítač přihlášený k bráně (ne zkušební hub): chaty ze serveru se ukazují
    v seznamu a dají se převzít — i když se chaty z počítače na server nekopírují."""
    return not core.on_gateway() and not core.TEST_MODE and bool(_servery())


def na_serveru():
    """V přepínači místa je vybraný prostor na serveru (ne „Počítač“)."""
    return core.CONFIG.get("server_napojeni", True) is not False


def zapnuto():
    """Kopírovat chaty z počítače na server? Přihlášený počítač a nevypnutá kopie.
    Které chaty, rozhoduje jejich místo (hub/misto.py, _kandidati): chat
    s místem „Počítač“ zůstává jen tady (Jura, 6. 11. 2026)."""
    return pripojeno() and core.CONFIG.get("zrcadlo", True) is not False


def byl_na_serveru(chat):
    """Starší chat bez uloženého místa, který se už kopíroval na server (nebo ho
    server drží): jeho místo je osobní prostor na serveru. Jinak None."""
    if not pripojeno():
        return None
    for base, _token in _servery():
        with _na(base):
            data = _nacti()
        if chat in data["chaty"] or chat in data["server"]:
            return {"kde": "server", "server": base, "prostor": 0}
    return None


# ── stav na disku ────────────────────────────────────────────────────────────
def _soubor():
    """Celý stavový soubor: {"servery": {adresa: stav}}. Starší plochý zápis
    (jeden server) patří tomu, který je teď aktivní."""
    try:
        with open(STAV, encoding="utf-8") as fh:
            vse = json.load(fh)
    except (OSError, ValueError):
        vse = {}
    if not isinstance(vse, dict):
        vse = {}
    if not isinstance(vse.get("servery"), dict):
        stary = {k: v for k, v in vse.items() if k != "servery"}
        vse = {"servery": {account._base(): stary} if stary and account._base() else {}}
    return vse


def _nacti():
    """Stav pro server z kontextu (_na)."""
    with _STAV_LOCK:
        data = _soubor()["servery"].get(_base())
    if not isinstance(data, dict):
        data = {}
    data.setdefault("chaty", {})
    data.setdefault("od", time.time() - PRVNI_DNI * 86400)
    # Do 2.130 se kopírovaly jen chaty z posledních 3 dnů od zapnutí — na serveru pak
    # chyběla starší historie. Jednou se hranice posune na PRVNI_DNI zpátky.
    if not data.get("od_v2"):
        data["od"] = min(float(data["od"]), time.time() - PRVNI_DNI * 86400)
        data["od_v2"] = 1
    data.setdefault("server", [])          # chaty, které teď drží server
    data.setdefault("smazat", [])          # smazané chaty, které server ještě nemá odepsané
    data.setdefault("sdilene", [])         # chaty sdílené z PC — kopírují se i s vypnutou kopií
    return data


def _uloz(data):
    with _STAV_LOCK:
        vse = _soubor()
        vse["servery"][_base()] = data
        tmp = STAV + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(vse, fh)
        os.replace(tmp, STAV)


# ── čtení přepisů ────────────────────────────────────────────────────────────
def _ofset_radku(path, n):
    """Bajt, kde v souboru začíná řádek číslo `n` (po n celých řádcích)."""
    if n <= 0:
        return 0
    pos, videno = 0, 0
    with open(path, "rb") as fh:
        while True:
            kus = fh.read(1024 * 1024)
            if not kus:
                return pos
            i = 0
            while videno < n:
                j = kus.find(b"\n", i)
                if j < 0:
                    break
                videno += 1
                i = j + 1
            if videno >= n:
                return pos + i
            pos += len(kus)


MAX_RADEK = 2 * 1024 * 1024   # bajtů jednoho řádku v kopii (nginx před bránou bere 25 MB)
MAX_RETEZEC = 200 * 1024        # delší text uvnitř řádku se v kopii zkrátí
VYNECHANO = "[{co} zůstal jen na počítači ({kb} kB) — do kopie na serveru se nevešel]"


def _velikost(radek):
    """Kolik řádek zabere v požadavku (JSON escapuje uvozovky i diakritiku)."""
    return len(json.dumps(radek))


def _zmensit(radek):
    """Řádek přepisu zmenšený pro kopii: obrázky a přílohy v base64 se nahradí
    poznámkou, dlouhé texty zkrátí. Zůstane platný JSON se stejným uuid, takže
    chat na serveru navazuje dál. Přepis na počítači se nemění."""
    try:
        data = json.loads(radek)
    except ValueError:
        data = None

    def projdi(x):
        if isinstance(x, dict):
            zdroj = x.get("source") if isinstance(x.get("source"), dict) else None
            if x.get("type") in ("image", "document") and zdroj and \
                    len(str(zdroj.get("data") or "")) > MAX_RETEZEC // 4:
                co = "Obrázek" if x["type"] == "image" else "Dokument"
                return {"type": "text", "text": VYNECHANO.format(co=co, kb=len(str(zdroj["data"])) * 3 // 4 // 1024)}
            return {k: projdi(v) for k, v in x.items()}
        if isinstance(x, list):
            return [projdi(v) for v in x]
        if isinstance(x, str) and len(x) > MAX_RETEZEC:
            return x[:MAX_RETEZEC] + "\n" + VYNECHANO.format(co="Zbytek textu", kb=(len(x) - MAX_RETEZEC) // 1024)
        return x
    if isinstance(data, dict):
        mensi = json.dumps(projdi(data), ensure_ascii=False)
        if _velikost(mensi) <= MAX_RADEK:
            return mensi
        # Pořád moc: jen kostra zprávy, ať řetěz uuid v chatu nepraskne.
        kostra = {k: data[k] for k in ("type", "uuid", "parentUuid", "sessionId", "timestamp", "cwd",
                                       "isSidechain", "userType", "version", "gitBranch") if k in data}
        zprava = data.get("message") if isinstance(data.get("message"), dict) else {}
        if zprava.get("role"):
            kostra["message"] = {"role": zprava["role"], "content": [
                {"type": "text", "text": VYNECHANO.format(co="Obsah zprávy", kb=len(radek) // 1024)}]}
        return json.dumps(kostra, ensure_ascii=False)
    return json.dumps({"type": "system", "content": VYNECHANO.format(co="Řádek", kb=len(radek) // 1024)},
                      ensure_ascii=False)


def _nove_radky(path, ofset, limit):
    """Celé řádky od bajtu `ofset` (nejvýš ~limit bajtů v požadavku) → (řádky,
    nový ofset). Useknutý konec (Claude zrovna zapisuje) počká na příště. Obří
    řádek (obrázek v base64…) jde zmenšený — jinak by ho server odmítl celý
    a s ním každou další dávku z počítače."""
    out, velikost = [], 0
    with open(path, "rb") as fh:
        fh.seek(ofset)
        for raw in fh:
            if not raw.endswith(b"\n"):
                break
            radek = raw[:-1].decode("utf-8", "replace")
            vaha = _velikost(radek)
            if vaha > MAX_RADEK:
                radek = _zmensit(radek)
                vaha = _velikost(radek)
            if velikost + vaha > limit and out:
                break
            out.append(radek)
            velikost += vaha
            ofset += len(raw)
    return out, ofset


def _kandidati(data, jen=None):
    """Přepisy chatů změněné od posledního kopírování: [(id, cesta, velikost)].
    `jen` = jen tyhle chaty (sdílené); s vypnutou kopií se berou jen sdílené."""
    root = os.path.join(core.CLAUDE_DIR, "projects")
    out = []
    try:
        slozky = [e for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return out
    server = set(data["server"])
    sdilene = set(data.get("sdilene") or [])
    if jen is None and not zapnuto():
        jen = sdilene
    from . import misto
    mista = misto.vsechny_chaty()
    base = _base()
    for slozka in slozky:
        try:
            soubory = list(os.scandir(slozka.path))
        except OSError:
            continue
        for f in soubory:
            cid = f.name[:-6] if f.name.endswith(".jsonl") else ""
            if not SESSION_ID.fullmatch(cid) or cid in server or not f.is_file(follow_symlinks=False):
                continue
            if jen is not None and cid not in jen:
                continue
            st = f.stat(follow_symlinks=False)
            known = data["chaty"].get(cid)
            if cid in sdilene:
                # Sdílený chat: na server vždycky (ostatní ho jinak neuvidí), celý.
                if not (known and known.get("velikost") == st.st_size):
                    out.append((cid, f.path, st.st_size, st.st_mtime))
                continue
            # Místo chatu: na server jen chaty s místem na tomhle serveru; starší chat
            # bez místa jen když se kopíroval už dřív.
            m = mista.get(cid)
            if m is not None and (m.get("kde") != "server" or account.normalize(m.get("server") or "") != base):
                continue
            if m is None and not known:
                continue
            if not known and st.st_mtime < data["od"]:
                continue
            if known and known.get("velikost") == st.st_size:
                continue
            out.append((cid, f.path, st.st_size, st.st_mtime))
    out.sort(key=lambda x: -x[3])
    return out


# ── smyčka na počítači ──────────────────────────────────────────────────────
def start(hub):
    """Spustí kopírování (jednou za běh). Na serveru a ve zkoušce nic."""
    global _STARTED, HUB
    HUB = hub
    if core.on_gateway() or core.TEST_MODE:
        return
    with _LOCK:
        if _STARTED:
            return
        _STARTED = True
    threading.Thread(target=_smycka, daemon=True, name="zrcadlo").start()


def _smycka():
    time.sleep(8)
    bezici = {}
    while True:
        for base, _token in _servery():
            if base in bezici and bezici[base].is_alive():
                continue
            bezici[base] = threading.Thread(target=_jeden_server, args=(base,), daemon=True,
                                            name="zrcadlo-kolo")
            bezici[base].start()
        time.sleep(KAZDYCH)


def _jeden_server(base):
    with _na(base):
        try:
            if zapnuto() or (pripojeno() and _nacti().get("sdilene")):
                _kolo_serveru()
        except Exception as exc:                  # smyčka nesmí umřít
            _beh()["chyba"] = str(exc)[:200]
            core.log_error("kopie chatů na server", exc)


def _tab_chatu(chat):
    """(id tabu, session) tabu, ve kterém chat běží, nebo (None, None)."""
    if not HUB:
        return None, None
    sid = HUB.chat_tabs().get(chat)
    return (sid, HUB.sessions.get(sid)) if sid is not None else (None, None)


def _pracuje(session):
    from . import mcp_tools
    try:
        cesta = core.transcript_for(session)
        return bool(cesta and mcp_tools._pracuje(cesta))
    except Exception:
        return False


def _pust_taby(data):
    """Chaty, které si bere telefon: tab se zavře, až Claude dopíše odpověď.
    Vrací chaty, které jde v tomhle kole pustit (poslední řádky jdou s nimi)."""
    beh = _beh()
    with _LOCK:
        chce = set(beh["uvolnit"])
    pustit = []
    for chat in chce:
        sid, session = _tab_chatu(chat)
        if session is not None:
            if _pracuje(session):
                continue                          # dopisuje — příště
            titulek = session.title
            HUB.close(sid)
            HUB.broadcast({"t": "zrcadlo-odchod", "chat": chat, "title": titulek, "tab": sid})
        pustit.append(chat)
    return pustit


def smazano(chat):
    """Chat smazaný na počítači — kopie na serveru má zmizet taky. Zapíše se do
    fronty (přežije vypnutý počítač nebo server) a odešle se v dalším kole."""
    chat = str(chat or "")
    if not SESSION_ID.fullmatch(chat) or not (zapnuto() or pripojeno()):
        return False
    servery = [b for b, _t in _servery()]
    znaji = []
    for base in servery:
        with _na(base):
            data = _nacti()
            seznam = _beh()["seznam"] or []
        if chat in data["chaty"] or chat in data["server"] or any(c.get("id") == chat for c in seznam):
            znaji.append(base)
    for base in znaji or servery:
        with _na(base):
            beh = _beh()
            with _STAV_LOCK:
                data = _nacti()
                if chat not in data["smazat"]:
                    data["smazat"].append(chat)
                data["smazat"] = data["smazat"][-200:]
                data["chaty"].pop(chat, None)
                _uloz(data)
            # Ze seznamu ze serveru hned pryč — jinak by se chat do smazání na serveru
            # (prostor spí, server nedostupný, přihlášení vypršelo) v seznamu vracel.
            if isinstance(beh["seznam"], list):
                beh["seznam"] = [c for c in beh["seznam"] if c.get("id") != chat]
    threading.Thread(target=_posli_smazane, daemon=True, name="zrcadlo-smazat").start()
    return True


def _posli_smazane():
    """Odešle fronty smazaných chatů bránám; co se nepovede, zůstane na příště."""
    mine = getattr(_CTX, "base", "")
    for base in [mine] if mine else [b for b, _t in _servery()]:
        with _na(base):
            fronta = list(_nacti()["smazat"])
            hotovo = []
            for cid in fronta:
                res, _err, _kind = _call("/gw/zrcadlo/smazat", timeout=40, payload={"chat": cid})
                if res is not None and res.get("ok"):
                    hotovo.append(cid)
            if hotovo:
                with _STAV_LOCK:
                    data = _nacti()
                    data["smazat"] = [c for c in data["smazat"] if c not in hotovo]
                    _uloz(data)
                _beh()["seznam_cas"] = 0.0


SIROTCI_KAZDYCH = 60      # s — jak často se porovnává server s tím, co je na počítači
SIROTCI_NAJEDNOU = 25     # nejvíc smazaných kopií za jedno porovnání


def uklid_sirotku():
    """Kopie na serveru, které už na počítači nemají přepis (smazal jsem je tady,
    ještě než to hub uměl hlásit, nebo ručně ze složky): zmizí ze serveru taky.
    Bere se jen to, co sem kopíroval právě tenhle počítač (`drzi` = pc a stejné
    id počítače) a co tu doopravdy nikde není — přesun do koše na serveru jde
    vrátit. Když složka s přepisy na počítači není vidět, nedělá se nic."""
    beh = _beh()
    if time.time() - beh["sirotci"] < SIROTCI_KAZDYCH:
        return
    beh["sirotci"] = time.time()
    root = os.path.join(core.CLAUDE_DIR, "projects")
    if not os.path.isdir(root):
        return
    from . import pocitac
    res, _err, _kind = _call("/gw/zrcadlo/seznam", timeout=20)
    seznam = (res or {}).get("chaty") if res else None
    if not seznam:
        return
    ja = pocitac.device_id()
    data = _nacti()
    fronta = set(data["smazat"])
    nove = []
    for c in seznam:
        cid = str(c.get("id") or "")
        if not SESSION_ID.fullmatch(cid) or c.get("drzi") != "pc" or c.get("pocitac") != ja or cid in fronta:
            continue
        if prenos.najdi(core.CLAUDE_DIR, cid)[0] or _tab_chatu(cid)[0] is not None:
            continue
        nove.append(cid)
        if len(nove) >= SIROTCI_NAJEDNOU:
            break
    if not nove:
        return
    with _STAV_LOCK:
        data = _nacti()
        data["smazat"] = (data["smazat"] + [c for c in nove if c not in data["smazat"]])[-200:]
        for cid in nove:
            data["chaty"].pop(cid, None)
        _uloz(data)




def sdilene_vsechny():
    """Sdílené chaty ze všech serverů."""
    out = set()
    for base, _token in _servery():
        with _na(base):
            out |= set(_nacti().get("sdilene") or [])
    return out


def sdilet(chat):
    """Chat sdílený z appky na PC: kopíruje se na server i s vypnutou kopií chatů
    a hned teď (na pozadí, jen on) — okno sdílení na to nečeká."""
    if not SESSION_ID.fullmatch(str(chat or "")) or not pripojeno():
        return
    base = server_chatu(chat)
    with _na(base), _STAV_LOCK:
        data = _nacti()
        if chat not in data["sdilene"]:
            data["sdilene"] = (data["sdilene"] + [chat])[-300:]
            _uloz(data)

    def hned():
        try:
            with _na(base):
                _kolo_serveru(jen={chat})
        except Exception as exc:
            core.log_error("kopie sdíleného chatu", exc)
    threading.Thread(target=hned, daemon=True, name="zrcadlo-sdileny").start()


def kolo(jen=None):
    """Jedno kopírování na všechny servery: nové řádky změněných chatů, uvolnění,
    co chce telefon. `jen` = zkopírovat jen tyhle chaty (sdílení), bez úklidu."""
    for base, _token in _servery():
        with _na(base):
            _kolo_serveru(jen)


def _kolo_serveru(jen=None):
    with _beh()["kolo"]:
        return _kolo(jen)


def _kolo(jen=None):
    if jen is None:
        uklid_sirotku()
        if _nacti().get("smazat"):
            _posli_smazane()
    data = _nacti()
    pustit = _pust_taby(data) if jen is None else []
    davka, velikost, mapa = [], 0, {}
    for cid, path, size, _mtime in _kandidati(data, jen) + [(c, *_cesta_a_velikost(c)) for c in pustit]:
        if cid in mapa or not path:
            continue
        k = data["chaty"].get(cid) or {"radky": 0, "ofset": 0}
        try:
            radky, ofset = _nove_radky(path, int(k.get("ofset") or 0), max(1, DAVKA - velikost))
        except OSError:
            continue
        mapa[cid] = (path, size, ofset, len(radky), k)
        davka.append({"id": cid, "od": int(k.get("radky") or 0), "radky": radky,
                      "titulek": _titulek(path), "cwd": prenos._cwd_z_prepisu(path)})
        velikost += sum(_velikost(r) for r in radky)
        if velikost >= DAVKA or len(davka) >= 40:
            break
    from . import pocitac
    beh = _beh()
    with _LOCK:
        doruceno = list(beh["doruceno"])
    res, err, _kind = _call("/gw/zrcadlo/sync", timeout=60, payload={
                                        "pocitac": pocitac.device_id(), "jmeno": socket.gethostname(),
                                        "chaty": davka, "doruceno": doruceno})
    if res is None:
        beh["chyba"] = err
        return
    with _LOCK:
        beh["doruceno"] = [d for d in beh["doruceno"] if d not in doruceno]
    for z in res.get("zpravy") or []:
        if isinstance(z, dict):
            _prijmi_zpravu(z)
    hotove = []                               # pouštěné chaty, které server má celé
    for cid, r in (res.get("chaty") or {}).items():
        if cid not in mapa:
            continue
        path, size, ofset, poslano, k = mapa[cid]
        stav = r.get("stav")
        if stav == "ok":
            konec = ofset >= size
            data["chaty"][cid] = {"radky": int(r.get("radky") or 0), "ofset": ofset,
                                  # Velikost jen když je všechno venku — jinak příště znovu.
                                  "velikost": size if konec else -1}
            if konec and cid in pustit:
                hotove.append(cid)
        elif stav == "od":
            # Server má jiný počet řádků (první kopie, ztracená odpověď):
            # od jeho čísla se pošle znovu.
            n = int(r.get("radky") or 0)
            data["chaty"][cid] = {"radky": n, "ofset": _ofset_radku(path, n), "velikost": -1}
        elif stav == "server":
            if cid not in data["server"]:
                data["server"].append(cid)
    # Pustit až po potvrzeném zápisu posledních řádků — jinak by se konec
    # odpovědi na serveru ztratil. Co se nedopsalo, pustí se příště.
    if hotove:
        r2, err, _kind = _call("/gw/zrcadlo/sync", timeout=60, payload={
                                           "pocitac": pocitac.device_id(), "jmeno": socket.gethostname(),
                                           "chaty": [], "uvolneno": hotove})
        if r2 is None:
            hotove = []
        for cid in hotove:
            if cid not in data["server"]:
                data["server"].append(cid)
    data["server"] = data["server"][-500:]
    data["sdilene"] = _nacti().get("sdilene") or []     # mezitím mohl přibýt sdílený chat
    _uloz(data)
    with _LOCK:
        beh["uvolnit"] = set(res.get("uvolnit") or []) - set(hotove)
        beh["posledni"] = time.time()
        beh["chyba"] = ""
        beh["pocet"] = len(data["chaty"])
        if pustit:
            beh["seznam_cas"] = 0.0


# ── Zprávy od ostatních do chatu sdíleného z počítače ─────────────────────────
def _prijmi_zpravu(z):
    """Zpráva kolegy / hosta z odkazu (gateway/zrcadlo.py zprava_pro_pocitac) do
    chatu, který běží tady. Zavřený chat se otevře. Doručení se potvrdí příště."""
    zid, chat = str(z.get("id") or ""), str(z.get("chat") or "")
    if not zid or not SESSION_ID.fullmatch(chat):
        return
    with _LOCK:
        if zid in _VIDENO:
            return
        if len(_VIDENO) > 500:
            _VIDENO.clear()
        _VIDENO.add(zid)
    text = str(z.get("text") or "")
    # Přílohy od hosta: uloží se tady a značka v textu se nahradí cestou, ať je Claude přečte.
    import base64
    for p in (z.get("prilohy") or [])[:8]:
        if not isinstance(p, dict):
            continue
        try:
            raw = base64.b64decode(str(p.get("data") or ""), validate=True)
            cesta = core.save_upload(str(p.get("name") or "priloha"), raw) if raw else ""
        except (ValueError, OSError):
            cesta = ""
        text = text.replace("{{priloha:%s}}" % str(p.get("id") or ""), cesta or "(příloha se nenahrála)")
    text = re.sub(r"\{\{priloha:[0-9a-f]{12}\}\}", "(příloha není k dispozici)", text)
    threading.Thread(target=_dorucit, args=(zid, chat, text, str(z.get("kdo") or ""), _base()),
                     daemon=True, name="sdileni-zprava").start()


def _dorucit(zid, chat, text, kdo, base=""):
    import re as _re
    text = _re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text).strip()
    if not text or not HUB:
        return
    _sid, session = _tab_chatu(chat)
    if session is None:
        path, _sub = prenos.najdi(core.CLAUDE_DIR, chat)
        if not path:
            return
        cwd = prenos._cwd_z_prepisu(path)
        if not cwd or not os.path.isdir(cwd):
            cwd = core.HOME
        try:
            HUB.open("project", cwd, _titulek(path) or "Sdílený chat", 120, 32, agent="claude", resume=chat)
        except Exception as exc:
            core.log_error("sdílený chat se nepodařilo otevřít", exc)
            return
        for _ in range(40):
            time.sleep(0.5)
            _sid, session = _tab_chatu(chat)
            if session is not None:
                break
        time.sleep(4)                         # ať Claude Code naběhne, než dostane text
    if session is None or getattr(session, "exited", False):
        return
    kdo = _re.sub(r"[\r\n\[\]]", " ", kdo).strip()[:60]
    body = (f"[{kdo}] " if kdo else "") + text
    data = ("\x1b[200~" + body + "\x1b[201~") if "\n" in body else body
    session.write(data.encode("utf-8"))
    threading.Timer(0.25, lambda: None if session.exited else session.write(b"\r")).start()
    with _na(base):
        beh = _beh()                              # confirmed to the server it came from
    with _LOCK:
        beh["doruceno"].append(zid)
    core.log(f"sdílení: zpráva od {kdo or '?'} doručena do chatu {chat[:8]}")


def _cesta_a_velikost(chat):
    path, _sub = prenos.najdi(core.CLAUDE_DIR, chat)
    try:
        st = os.stat(path) if path else None
    except OSError:
        st = None
    return (path, st.st_size if st else 0, st.st_mtime if st else 0)


def _titulek(path):
    from . import chats
    try:
        return chats.title_for(path)
    except Exception:
        return ""


# ── pro stránku na počítači ─────────────────────────────────────────────────
def prehled(obnovit=False):
    """Stav kopírování a chaty na serveru (pro panel a Nastavení → Účet).
    Seznam chatů na serveru jde i s vypnutou kopií: co člověk dělal na serveru,
    má vidět i v appce na počítači (Adam Uher, 6. 11. 2026)."""
    zap = zapnuto()
    pripojen = pripojeno()
    servery = [base for base, _t in _servery()] if pripojen else []
    vysledky = {}

    def jeden(base):
        with _na(base):
            vysledky[base] = _seznam_serveru(obnovit)
    vlakna = [threading.Thread(target=jeden, args=(b,), daemon=True) for b in servery[1:]]
    for t in vlakna:
        t.start()
    if servery:
        jeden(servery[0])
    for t in vlakna:
        t.join()
    chaty, drzi, smazane, chyby, posledni, pocet = [], [], set(), [], 0, 0
    videno = {}
    for base in servery:
        with _na(base):
            data, beh = _nacti(), _beh()
        drzi += data["server"]
        smazane |= set(data.get("smazat") or [])
        if beh["chyba"]:
            chyby.append(beh["chyba"] if len(servery) < 2 else f"{account._host(base)}: {beh['chyba']}")
        posledni = max(posledni, int(beh["posledni"]))
        pocet += beh["pocet"]
        for c in vysledky.get(base) or []:
            item = {**c, "zserveru": base, "host": account._host(base)}
            old = videno.get(c.get("id"))
            if old is None:
                videno[c.get("id")] = len(chaty)
                chaty.append(item)
            elif c.get("drzi") == "server":          # moved between servers: the holder wins
                chaty[old] = item
    return {"zapnuto": zap, "pripojeno": pripojen, "na_serveru": na_serveru(),
            "nastaveno": core.CONFIG.get("zrcadlo", True) is not False,
            "posledni": posledni, "chyba": "; ".join(chyby)[:300], "pocet": pocet, "server": drzi,
            # Chaty smazané na počítači, které server ještě nesmazal: v seznamu se neukazují.
            "chaty": [c for c in chaty if c.get("id") not in smazane]}


def _seznam_serveru(obnovit):
    """Seznam chatů na serveru z kontextu (s krátkou pamětí); při chybě poslední známý."""
    beh = _beh()
    with _LOCK:
        if not obnovit and time.time() - beh["seznam_cas"] < SEZNAM_TTL and beh["seznam"] is not None:
            return beh["seznam"]
    res, err, _kind = _call("/gw/zrcadlo/seznam", timeout=12)
    seznam = (res or {}).get("chaty") if res else None
    with _LOCK:
        if seznam is None:
            beh["chyba"] = err
            return beh["seznam"] or []
        beh["seznam"], beh["seznam_cas"] = seznam, time.time()
    return seznam


def prevzit(chat):
    """Počítač si bere chat, který drží server: server ho pustí, přepis se
    stáhne a zapíše sem. → {ok, chat, cwd, title}."""
    chat = str(chat or "")
    if not SESSION_ID.fullmatch(chat):
        raise ValueError("Neplatný chat.")
    if not pripojeno():
        raise ValueError("Appka není přihlášená k serveru.")
    base = next((c["zserveru"] for c in prehled()["chaty"] if c.get("id") == chat), "") or server_chatu(chat)
    with _na(base):
        return _prevzit(chat)


def _prevzit(chat):
    from . import pocitac
    res, err, _kind = _call("/gw/zrcadlo/prevzit", timeout=200,
                            payload={"chat": chat, "pocitac": pocitac.device_id()})
    if res is None or not res.get("ok"):
        raise ValueError((res or {}).get("error") or err or "Server chat nepustil.")
    radky, od, celkem = [], 0, None
    while celkem is None or od < celkem:
        d, err, _kind = _call("/gw/zrcadlo/stahnout", timeout=120, payload={"chat": chat, "od": od})
        if d is None or not d.get("ok"):
            raise ValueError((d or {}).get("error") or err or "Chat se nepodařilo stáhnout.")
        celkem = int(d.get("celkem") or 0)
        kus = d.get("radky") or []
        if not kus:
            break
        radky += kus
        od += len(kus)
    stary, _sub = prenos.najdi(core.CLAUDE_DIR, chat)
    cwd = prenos._cwd_z_prepisu(stary) if stary else ""
    if not cwd or not os.path.isdir(cwd):
        cwd = res.get("cwd_pc") if os.path.isdir(res.get("cwd_pc") or "") else core.HOME
    folder = os.path.dirname(stary) if stary else os.path.join(core.CLAUDE_DIR, "projects", prenos.slug(cwd))
    os.makedirs(folder, exist_ok=True)
    cil = os.path.join(folder, chat + ".jsonl")
    if stary:
        try:
            import shutil
            shutil.copyfile(stary, stary + ".bak")
        except OSError:
            pass
    import io
    tmp = cil + ".zrcadlo-tmp"
    with open(tmp, "wb") as fh:
        surove = b"".join(r.encode("utf-8") + b"\n" for r in radky)
        for kus in prenos._prepis_cwd(io.BytesIO(surove), cwd):
            fh.write(kus)
    os.replace(tmp, cil)
    size = os.path.getsize(cil)
    data = _nacti()
    data["server"] = [c for c in data["server"] if c != chat]
    data["chaty"][chat] = {"radky": len(radky), "ofset": size, "velikost": size}
    _uloz(data)
    # Místo chatu: zůstává na serveru (osobní, nebo firma podle cesty na serveru).
    try:
        from . import misto
        with _LOCK:
            hit = next((c for c in (_beh()["seznam"] or []) if c.get("id") == chat), {})
        misto.uloz_chat(chat, {"kde": "server", "server": _base(), "prostor": 0,
                               "firma": hit.get("firma") or "", "nazev": hit.get("firma_nazev") or ""})
    except Exception as exc:
        core.log_error("místo převzatého chatu", exc)
    _beh()["seznam_cas"] = 0.0
    core.log(f"zrcadlo: chat {chat[:8]} převzat ze serveru ({len(radky)} řádků)")
    return {"ok": True, "chat": chat, "cwd": cwd, "title": _titulek(cil) or res.get("titulek") or "Chat"}


def nastav(zapnout):
    core.save_config({"zrcadlo": bool(zapnout)})
    return prehled()


# ── v prostoru na serveru ───────────────────────────────────────────────────
_PROSTOR = {"cas": 0.0, "chaty": {}}


def _brana(op, args):
    """Volání brány z prostoru (žeton prostoru, jen loopback brány)."""
    url = os.environ.get("HUB_POCITAC_URL", "").rstrip("/")
    token = os.environ.get("HUB_POCITAC_TOKEN", "")
    if not core.on_gateway() or not url or not token:
        return None
    body = json.dumps({"op": op, "args": args}).encode("utf-8")
    req = urllib.request.Request(url + "/gw/pocitac/volani", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Hub-Pocitac": token})
    try:
        with _OPENER.open(req, timeout=20) as res:
            return json.loads(res.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:               # stará brána tuhle adresu nezná
            return {"ok": False, "error": "Tohle bude fungovat, až se server aktualizuje."}
        return None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def stav_prostoru():
    """Kde běží chaty, které sem kopíruje počítač: {id: {drzi, jmeno, online, uvolnit}}."""
    if time.time() - _PROSTOR["cas"] < 5:
        return _PROSTOR["chaty"]
    out = _brana("zrcadla", {})
    if out and out.get("ok"):
        _PROSTOR["chaty"], _PROSTOR["cas"] = out.get("chaty") or {}, time.time()
    return _PROSTOR["chaty"]


def na_server(chat, vynutit=False):
    """Telefon chce chat, který drží počítač → {stav: "server"|"ceka", pocitac}."""
    out = _brana("zrcadlo-na-server", {"chat": str(chat or ""), "vynutit": bool(vynutit)})
    if not out or not out.get("ok"):
        raise ValueError((out or {}).get("error") or "Brána teď neodpovídá, zkus to za chvíli.")
    _PROSTOR["cas"] = 0.0
    return out


def uvolnit_v_prostoru(hub, chat, cekat=150):
    """Počítač si bere chat, který běží tady: tab se zavře, až Claude dopíše
    odpověď. False = pořád pracuje (počítač to zkusí znovu)."""
    chat = str(chat or "")
    if not re.fullmatch(SESSION_ID.pattern, chat):
        return False
    konec = time.time() + cekat
    while True:
        sid = hub.chat_tabs().get(chat)
        session = hub.sessions.get(sid) if sid is not None else None
        if session is None:
            return True
        if not _pracuje(session):
            hub.broadcast({"t": "zrcadlo-odchod", "chat": chat, "title": session.title, "kam": "pc", "tab": sid})
            hub.close(sid)
            return True
        if time.time() > konec:
            return False
        time.sleep(2)
