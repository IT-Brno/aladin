"""
Fronta zpráv na serveru — zpráva Claudovi se nejdřív uloží, pak se doručí.

Dřív zpráva z bubliny žila jen v paměti stránky: restart prostoru, obnovení
okna nebo usnutý telefon ji smazaly a Claude se o ní nikdy nedozvěděl. Teď
okno zprávu předá serveru (`pridej`), ten ji drží v ~/.claude/hub-fronta.json
a vlákno `hlidej` ji píše do terminálu Claude Code, až je na to klid:

  * tab běží a Claude po startu dokreslil (výstup ztichl),
  * Claude nepracuje (nic nečeká na nástroj ani na odpověď v dialogu — vstup
    by se jinak trefil do dialogu).

Doručeno = zpráva je v přepisu konverzace (obyčejný `user` nebo `enqueue`
ve frontě Claude Code). Teprve pak se ze souboru smaže. Dokud to nejde
poznat, zůstává: po restartu hubu se zkusí znovu, ať se nic neztratí.
Duplikát nehrozí — před každým dalším pokusem se přepis ověří znovu a text
se napíše nejvýš jednou; potom už jen Enter a nakonec zpráva čeká na
„Poslat znovu“ od člověka.

Pozastavení (`pauza`) je u konverzace: zprávy zůstanou uložené, nic se
nedoručuje, dokud ho někdo nezruší.
"""
import json
import os
import re
import threading
import time

from . import account, baterie, citace
from . import core, cteni

SOUBOR = os.path.join(core.CLAUDE_DIR, "hub-fronta.json")
MAX_ZPRAVA = 20000
MAX_VE_FRONTE = 50
ROZJEZD_S = 10.0             # po startu Claude Code chvíli nic nebere — strop, když se pole nepozná
ROZJEZD_PO_POLI_S = 0.5      # od chvíle, kdy Claude Code ukázal pole pro zprávu (Session._pripraven_at)
KLID_S = 0.6                 # výstup musí ztichnout (za práce točí spinner, tak to stačí)
VSTUP_KLID_S = 1.0           # a okno nesmí právě psát do terminálu (/model, /effort, odpověď v dialogu)
PRACUJE_MTIME_S = 1.0        # přepis se právě teď mění → ještě se dopisuje
KROK_S = 0.25                # jak často se fronta dívá, když v ní něco čeká
POTVRZENI_S = 20.0           # tak dlouho se čeká na přepis, než se zkusí Enter
ZASEKLE_S = 150.0            # tak dlouho bez změny v přepisu = Claude se zdá zaseklý
PO_ENTERU_S = 25.0           # a tak dlouho po Enteru, než je zpráva „nedošla"
STARE_S = 7 * 86400          # co nikdo týden nechtěl, se zahodí

_lock = threading.RLock()
_polozky = []                # [{id, chat, text, ts, stav, typed, enter, pokusy}]
_pauza = set()               # id konverzací
_nacteno = False
_probud = threading.Event()


# ── uložení ──────────────────────────────────────────────────────────────────
def _nacti():
    global _nacteno
    with _lock:
        if _nacteno:
            return
        _nacteno = True
        try:
            with open(SOUBOR, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        ted = time.time() * 1000
        _polozky[:] = [p for p in (data.get("zpravy") or [])
                       if isinstance(p, dict) and p.get("text") and p.get("chat")
                       and ted - float(p.get("ts") or 0) < STARE_S * 1000]
        _pauza.update(str(c) for c in (data.get("pauza") or []))


def _uloz():
    with _lock:
        tmp = SOUBOR + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"zpravy": _polozky, "pauza": sorted(_pauza)}, fh, ensure_ascii=False)
            os.replace(tmp, SOUBOR)
            os.chmod(SOUBOR, 0o600)
            return True
        except OSError as exc:
            core.log(f"fronta zpráv: nejde uložit ({exc})", "warn")
            return False


# ── API pro okna ─────────────────────────────────────────────────────────────
def _verejne(p):
    out = {"id": p["id"], "text": p["text"], "ts": p["ts"], "stav": p["stav"]}
    if p.get("brzda"):
        out["brzda"] = p["brzda"]      # held by the brake until this time
    return out


def seznam(chat):
    _nacti()
    with _lock:
        return [_verejne(p) for p in _polozky if p["chat"] == chat]


def _cisti(text):
    """Text zprávy bez řídicích znaků; prázdný nebo moc dlouhý = ValueError."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text or "")).replace("\r", "")
    if not text.strip():
        raise ValueError("Zpráva je prázdná.")
    if len(text) > MAX_ZPRAVA:
        raise ValueError(f"Zpráva je moc dlouhá (nejvýš {MAX_ZPRAVA} znaků).")
    return text


def pridej(chat, text, id_, baterie=False):
    """Uloží zprávu do fronty konverzace. Stejné `id` v témže chatu podruhé nic nepřidá.
    `baterie` = zpráva hlídače baterie, projde i při zastavené práci."""
    _nacti()
    text = _cisti(text)
    id_ = re.sub(r"[^A-Za-z0-9_-]", "", str(id_ or ""))[:40] or f"z{int(time.time() * 1000)}"
    with _lock:
        for p in _polozky:
            if p["id"] == id_ and p["chat"] == chat:
                return _verejne(p)
        if sum(1 for p in _polozky if p["chat"] == chat) >= MAX_VE_FRONTE:
            raise ValueError("Ve frontě je moc zpráv — počkej, až je Claude převezme.")
        p = {"id": id_, "chat": chat, "text": text, "ts": int(time.time() * 1000),
             "stav": "ceka", "typed": 0, "enter": 0, "pokusy": 0}
        if baterie:
            p["baterie"] = True
        _polozky.append(p)
        _uloz()
    _probud.set()
    return _verejne(p)


def podrz(chat, text):
    """Pro cesty, které píšou do tabu přímo: když teď platí stopka nebo brzda
    (hub/stopka.py), zpráva počká ve frontě. True = vzala si ji fronta."""
    from . import stopka
    st = stopka.zablokovano(cerstve=True)
    s = _session(chat) if st and chat else None
    if not chat or not st or (s and not _drzi(st, s)):
        return False
    pridej(chat, text, "")
    return True


def probud():
    """Změnilo se, co smí odejít — projít frontu hned."""
    _probud.set()


def znovu(chat, id_):
    """Člověk klikl na „Poslat znovu“: zpráva se vrací do fronty od začátku."""
    _nacti()
    with _lock:
        for p in _polozky:
            if p["chat"] == chat and p["id"] == id_:
                p.update(stav="ceka", typed=0, enter=0, pokusy=0)
                _uloz()
                _probud.set()
                return True
    return False

def ihned(chat, id_):
    """„Přerušit a poslat hned“: Claude se zasekl (nástroj nevrací výsledek,
    dialog nikdo nevidí) — práce se přeruší Esc a zpráva se napíše."""
    _nacti()
    with _lock:
        for p in _polozky:
            if p["chat"] == chat and p["id"] == id_:
                p.update(stav="ceka", typed=0, enter=0, pokusy=0, ihned=True)
                _uloz()
                _probud.set()
                return True
    return False


def _nejde(p):
    """Proč zprávu nejde upravit ani smazat (None = jde). Volat pod `_lock`."""
    if p is None:
        return "Zpráva už ve frontě není — Claude ji převzal, nebo byla smazaná."
    if p["typed"] or p["stav"] != "ceka":
        return "Zpráva už je napsaná Claudovi, upravit ani smazat ji nejde."
    return None


def _stav_p(p):
    return p["stav"] if p is not None else "neni"


def _najdi(chat, id_):
    for p in _polozky:
        if p["chat"] == chat and p["id"] == id_:
            return p
    return None


def uprav(chat, id_, novy_text):
    """Změní text zprávy, která ještě čeká (do terminálu se nic nepsalo).
    Kontrola stavu i změna jsou pod jedním zámkem, a `_krok` si text bere pod
    stejným zámkem — zpráva se tedy nikdy nenapíše starým textem a napsaná se
    nedá měnit. Vrací {ok, stav, text|duvod}."""
    _nacti()
    try:
        text = _cisti(novy_text)
    except ValueError as exc:
        return {"ok": False, "stav": "ceka", "duvod": str(exc)}
    if re.match(r"\s*[/!]", text):
        return {"ok": False, "stav": "ceka", "duvod": "Zpráva nesmí začínat lomítkem ani vykřičníkem — to jsou příkazy, ty se neposílají přes frontu."}
    with _lock:
        p = _najdi(chat, id_)
        duvod = _nejde(p)
        if duvod:
            return {"ok": False, "stav": _stav_p(p), "duvod": duvod}
        if p["text"] == text:
            return {"ok": True, "stav": "ceka", "text": text, "zmena": False}
        stary = p["text"]
        p["text"] = text
        if not _uloz():
            p["text"] = stary                       # do souboru to nejde — ať se po restartu neztratí
            return {"ok": False, "stav": "ceka", "duvod": "Změnu se nepodařilo uložit na server."}
    _oznam(_session(chat), p, "upraveno", text)
    return {"ok": True, "stav": "ceka", "text": text, "zmena": True}


def smaz(chat, id_):
    """Smaže zprávu, která ještě čeká. Stejná pravidla jako `uprav` — navíc jde
    smazat i zpráva, kterou Claude nepřevzal (stav „nedoslo“: napsaná, Enter
    nevzal a v přepisu není). Ta se přestane hlídat a pokud text pořád stojí
    v poli Claude Code, smaže se odtud."""
    _nacti()
    with _lock:
        p = _najdi(chat, id_)
        nedosla = p is not None and p["stav"] == "nedoslo"
        duvod = None if nedosla else _nejde(p)
        if duvod:
            return {"ok": False, "stav": _stav_p(p), "duvod": duvod}
        pozice = _polozky.index(p)
        _polozky.remove(p)
        if not _uloz():
            _polozky.insert(pozice, p)
            return {"ok": False, "stav": _stav_p(p), "duvod": "Smazání se nepodařilo uložit na server."}
    s = _session(chat)
    if nedosla and s:
        _vymaz_z_pole(s, p["text"])
    _oznam(s, p, "smazano")
    return {"ok": True, "stav": "smazano"}


def _vymaz_z_pole(s, text):
    """Text nepřevzaté zprávy, který zůstal stát v poli Claude Code, smazat
    (Ctrl+E, Ctrl+U po řádcích). Jen když Claude nepracuje a nad polem
    nevisí dialog — jinak by klávesy dostal on."""
    try:
        konec = _ANSI.sub("", bytes(s.buffer[-4000:]).decode("utf-8", "replace"))
    except Exception:
        return
    nizko = konec.lower()
    zacatek = text.split("\n")[0].strip()[:24]
    vlozeni = "\n" in text or text.startswith("?")
    v_poli = (zacatek and zacatek in konec[-1500:]) or (vlozeni and "[pasted text" in nizko[-1500:])
    if not v_poli or "to interrupt" in nizko[-600:] or any(m in nizko[-600:] for m in _DIALOG):
        return
    radku = 1 if (vlozeni and len(text) > 800) else text.count("\n") + 1
    try:
        s.pty.write(("\x05\x15" + "\x7f\x15" * min(radku - 1, 200)).encode("utf-8"))
    except Exception as exc:
        core.log(f"fronta zpráv: smazání z pole selhalo ({exc})", "warn")


def zrus(chat, id_):
    return smaz(chat, id_)["ok"]


def pauza(chat, zapnout=None):
    """Zapne/vypne pozastavení; bez `zapnout` jen vrátí stav."""
    _nacti()
    with _lock:
        if zapnout is not None:
            (_pauza.add if zapnout else _pauza.discard)(chat)
            _uloz()
            _probud.set()
        return chat in _pauza


# ── doručování ───────────────────────────────────────────────────────────────
def _norm(t):
    t = re.sub(r"</?pasted_content\b[^>]*>", "", str(t or ""))
    t = re.sub(r"^\s*\[[^\]\n]{1,60}\]\s+", "", t)          # „[Jméno] " od sdílení
    return re.sub(r"\s+", " ", t).strip()


def _text_z_obsahu(obsah):
    if isinstance(obsah, str):
        return obsah
    if isinstance(obsah, list):
        return "\n".join(str(c.get("text") or "") for c in obsah
                         if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _v_prepisu(cesta, p):
    """Je zpráva v přepisu (zpracovaná, nebo zařazená do fronty Claude Code)?"""
    if not cesta or not os.path.isfile(cesta):
        return False
    klic = _norm(p["text"])[:48]
    if not klic:
        return False
    # Fronta se dívá několikrát za vteřinu: nezměněný přepis už jednou
    # „ne“ řekl, číst ho znovu (až 600 kB) nemá smysl.
    try:
        st = os.stat(cesta)
        otisk = (cesta, st.st_size, st.st_mtime_ns, p["text"])
    except OSError:
        return False
    if _NENI_V_PREPISU.get(p["id"]) == otisk:
        return False
    nalezeno = _v_prepisu_cti(cesta, p, klic)
    if nalezeno:
        _NENI_V_PREPISU.pop(p["id"], None)
    else:
        if len(_NENI_V_PREPISU) > 200:
            _NENI_V_PREPISU.clear()
        _NENI_V_PREPISU[p["id"]] = otisk
    return nalezeno


_NENI_V_PREPISU = {}


def _v_prepisu_cti(cesta, p, klic):
    try:
        with open(cesta, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 600_000))
            radky = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    od = p["ts"] - 5000
    for radek in reversed(radky):
        if "queue-operation" not in radek[:200] and '"user"' not in radek[:300]:
            continue
        try:
            e = json.loads(radek)
        except ValueError:
            continue
        ms = cteni._ms(e.get("timestamp"))
        if ms and ms < od:
            break                                   # starší už být nemohou
        if e.get("type") == "queue-operation":
            if e.get("operation") != "enqueue":
                continue
            text = _text_z_obsahu(e.get("content"))
        elif e.get("type") == "user":
            obsah = (e.get("message") or {}).get("content")
            if isinstance(obsah, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in obsah):
                continue
            text = _text_z_obsahu(obsah)
        else:
            continue
        if klic in _norm(text):
            return True
    return False


def _session(chat):
    from . import server
    for s in list(server.HUB.sessions.values()):
        if getattr(s, "exited", False):
            continue
        if not (s.kind == "project" or s.kind.startswith("slash:")):
            continue
        if chat and chat in ((getattr(s, "chat_id", "") or ""), (s.resume or "")):
            return s
    return None


def _drzi(st, s):
    from . import stopka
    return stopka.plati_pro(st, getattr(s, "agent", ""), getattr(s, "path", ""))


def cekajici_chaty():
    """Conversations with a message that still has to reach Claude."""
    _nacti()
    with _lock:
        return {p["chat"] for p in _polozky if p["stav"] != "nedoslo" and p["chat"] not in _pauza}


def ceka_na_doruceni():
    """How many messages an open tab is about to receive: the space must not be
    put to sleep over them. Those held by a stop or the brake do not count, the
    gateway wakes the space once they may go (gateway/budik.py)."""
    from . import stopka
    st = stopka.zablokovano()
    n = 0
    for chat in cekajici_chaty():
        s = _session(chat)
        if s and not (st and _drzi(st, s)):
            n += 1
    return n


def prestehuj(stary, novy):
    """A brand-new chat started again gets a new id: its messages move with it."""
    if not stary or not novy or stary == novy:
        return
    _nacti()
    with _lock:
        for p in _polozky:
            if p["chat"] == stary:
                p["chat"] = novy
        if stary in _pauza:
            _pauza.discard(stary)
            _pauza.add(novy)
        _uloz()


def chat_tabu(session):
    return (getattr(session, "chat_id", "") or getattr(session, "resume", "") or "") if session else ""


_PRIKAZ = ("<command-name>", "<local-command-stdout>", "<local-command-caveat>", "<command-message>")


def _pracuje(cesta):
    """Čeká Claude na výsledek nástroje, odpověď v dialogu, nebo zpracovává
    zprávu? Podle konce přepisu — ale bez příkazů (/model, /effort…), které
    hub posílá sám hned po startu: v čerstvém chatu jsou jediným obsahem a
    bez odpovědi Clauda by chat vypadal navždy zaneprázdněný (zpráva by
    se nikdy nedoručila)."""
    from . import mcp_tools
    try:
        age = time.time() - os.path.getmtime(cesta)
        # Jen chvilka: rozepsaný tah pozná konec přepisu níž (stop_reason).
        # Dřív 5 s (mcp_tools) — o tolik se zpráva po každé odpovědi zdržela.
        if age < PRACUJE_MTIME_S:
            return True
        if age > mcp_tools._PRACUJE_STARE_S:
            return False
        with open(cesta, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 65536))
            radky = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    for radek in reversed(radky):
        try:
            e = json.loads(radek)
        except ValueError:
            continue
        typ = e.get("type")
        if typ not in ("user", "assistant") or e.get("isSidechain") or e.get("isMeta"):
            continue
        if e.get("isCompactSummary"):
            # Souhrn po zhuštění (i „Compacted while idle“) zapisuje Claude Code
            # jako zprávu od člověka, ale nikdo na ni neodpovídá. Bez tohohle
            # vypadal nečinný chat čtvrt hodiny zaneprázdněný a zpráva čekala.
            # Kdyby se zhušťovalo uprostřed práce, točí se spinner, takže výstup
            # neztichne a do terminálu se stejně nepíše naslepo.
            return False
        zprava = e.get("message") or {}
        if typ == "user":
            text = _text_z_obsahu(zprava.get("content"))
            if text.lstrip().startswith(_PRIKAZ):
                continue                            # příkaz, ne zadání pro Clauda
            if text.lstrip().startswith("[Request interrupted"):
                return False                        # práce přerušená Esc — Claude je volný
            return True
        return zprava.get("stop_reason") in (None, "tool_use")
    return False


def _stari(cesta):
    try:
        return time.time() - os.path.getmtime(cesta)
    except OSError:
        return 0.0


def _okno_pise(s):
    """Píše do terminálu zrovna okno (automatické /model a /effort, odpověď na
    dotaz, nebo člověk v terminálu)? Dva zapisovače naráz se v poli Claude Code
    proplétají: příkaz se přilepí ke zprávě, nebo text zmizí. Server proto počká."""
    return time.time() - (getattr(s, "_vstup_at", 0.0) or 0.0) < VSTUP_KLID_S


def _rozjeto(s):
    """Claude Code po startu už bere vstup: ukázal pole pro zprávu, nebo
    uplynul strop ROZJEZD_S (kdyby se pole poznat nepodařilo)."""
    ted = time.time()
    p = getattr(s, "_pripraven_at", 0.0)
    if p and ted - p >= ROZJEZD_PO_POLI_S:
        return True
    return ted - s.started >= ROZJEZD_S


def _pripraven(s, cesta):
    if s.uspany and account.zamceno():
        return False                    # bez přihlášení se nebudí, zpráva počká ve frontě
    if s.uspany:
        threading.Thread(target=s.probud, daemon=True).start()
        return False
    if not _rozjeto(s):
        return False
    v = getattr(s, "_vystup_at", 0.0)
    # Ticho = nepřibývá text. Animace bez písmen (sníh na úvodní obrazovce Claude Code,
    # 24. 12. 2026) běží i minuty a první zpráva v novém chatu by čekala, až skončí.
    if not v or time.time() - (getattr(s, "_text_at", 0.0) or v) < KLID_S:
        return False
    if getattr(s, "_fronta", None) is not None:      # právě se probouzí
        return False
    if _okno_pise(s):
        return False
    return not _pracuje(cesta)


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Za-z0-9]")
_POSUN = re.compile(r"\x1b\[[0-9;]*[CGHf]")          # posun kurzoru = mezi slovy, která se nepřekreslila
_SPINNER = re.compile(r"\b[A-Z][A-Za-z'-]{2,}…")      # „✽ Bloviating…“ — při práci bliká pořád
_SPINNER_S = 1.5
_DIALOG = ("esc to cancel", "do you want", "enter to select", "❯ 1.", "❯1.", "(y/n)")


def _lze_za_behu(s, cesta, text):
    """Claude zrovna pracuje (běží nástroj, píše odpověď) — Claude Code si zprávu
    napsanou za běhu zařadí do své fronty a vezme ji u nejbližšího nástroje,
    stejně jako při psaní do okna přímo. Jde to jen tehdy, když na obrazovce
    není dialog (povolení, otázka, plán) — tam by se text trefil do něj.
    Dialog se pozná z konce výstupu terminálu: poslední známka práce musí být
    novější než jakákoli nabídka k potvrzení. Známka práce je „esc to interrupt“,
    nebo blikající spinner: od Claude Code 2.1.3xx se překresluje jen to, co se
    změnilo, takže nápověda se vypíše jednou na začátku tahu a z konce výstupu
    zmizí (zprávy pak čekaly až na konec práce). Při dialogu spinner nestojí na
    obrazovce a výstup ztichne — proto musí být čerstvý."""
    if text.lstrip().startswith("/"):
        return False                                 # slash příkaz fronta nebere
    try:
        konec = bytes(s.buffer[-6000:]).decode("utf-8", "replace")
    except Exception:
        return False
    cely = _ANSI.sub("", _POSUN.sub(" ", konec))
    obraz = cely.lower()
    beh = obraz.rfind("to interrupt")
    if time.time() - (getattr(s, "_vystup_at", 0.0) or 0.0) < _SPINNER_S:
        beh = max([beh] + [m.start() for m in _SPINNER.finditer(cely)])
    if beh < 0:
        return False
    return all(obraz.rfind(m) < beh for m in _DIALOG)


def _v_prikazu(s):
    """V poli Claude Code zůstal rozepsaný `! příkaz` (pod polem svítí „! for shell
    mode“). Zpráva napsaná za něj by se spustila v terminálu místo doručení."""
    try:
        obraz = _ANSI.sub("", bytes(s.buffer[-6000:]).decode("utf-8", "replace")).lower()
    except Exception:
        return False
    rezim = max(obraz.rfind("! for shell mode"), obraz.rfind("! for bash mode"))
    return rezim >= 0 and rezim > max(obraz.rfind("shift+tab to cycle"), obraz.rfind("to interrupt"))


def _napis(s, text):
    """Text a Enter zvlášť, s pauzou: slepené by je Claude Code vzal jako vložení."""
    if _v_prikazu(s):
        s.pty.write(b"\x15\x7f" * 8)                 # smazat příkaz a opustit režim; v prázdném poli nic nedělá
        time.sleep(0.2)
    vlozit = "\n" in text or text.startswith("?")
    data = citace.napis(text) or (("\x1b[200~" + text + "\x1b[201~") if vlozit else text)
    s.posledni = time.time()
    s.pty.write(data.encode("utf-8"))
    time.sleep(0.2)
    s.pty.write(b"\r")


def _oznam(s, p, stav, text=None):
    try:
        from . import server
        zprava = {"t": "fronta", "tab": s.id if s else 0, "chat": p["chat"],
                  "id": p["id"], "stav": stav}
        if text is not None:
            zprava["text"] = text
        if stav == "brzda":
            zprava["do"] = p.get("brzda")
        server.HUB.broadcast(zprava)
    except Exception as exc:                        # oznámení nesmí shodit úpravu ani doručení
        core.log(f"fronta zpráv: oznámení selhalo ({exc})", "warn")


def _krok():
    """Jeden průchod: ověří doručení, doručí, co jde, a zbytek nechá čekat."""
    _core = core
    with _lock:
        polozky = list(_polozky)
        pauzy = set(_pauza)
    zmena = False
    cekaji_ted = {}
    from . import stopka
    stoji = stopka.zablokovano()                    # nový tah teď nezačne, zpráva počká
    for p in polozky:
        s = _session(p["chat"])
        if not s:
            continue
        drzi = bool(stoji) and _drzi(stoji, s)
        # The window shows "waits for the brake until ..." under such a message.
        do = int(stoji.get("do") or 0) if drzi and stoji.get("brzda") and p["stav"] == "ceka" \
            and not p["typed"] else 0
        if bool(do) != bool(p.get("brzda")) or abs(do - (p.get("brzda") or 0)) > 60:
            p["brzda"] = do
            p.pop("ihned", None)
            _oznam(s, p, "brzda" if do else "ceka" if p["stav"] == "ceka" else p["stav"])
            zmena = True
        if p["chat"] in pauzy or not baterie.smi_dorucit(p):
            continue
        cesta = _core.transcript_for(s)
        if _v_prepisu(cesta, p):
            with _lock:
                if p in _polozky:
                    _polozky.remove(p)
            _oznam(s, p, "doruceno")
            zmena = True
            continue
        if cekaji_ted.get(p["chat"]):
            continue                                # jedna zpráva za konverzaci naráz
        ted = time.time()
        if p["stav"] == "nedoslo":
            continue
        if p["typed"]:
            # Napsáno, v přepisu zatím není. Nejdřív čekat, pak jen Enter
            # (text mohl zůstat stát v poli), pak vzdát — víc by hrozilo duplikátem.
            cekej = ted - p["typed"] / 1000
            if not p["enter"] and cekej >= POTVRZENI_S and _pripraven(s, cesta):
                s.pty.write(b"\r")
                p["enter"] = int(ted * 1000)
                zmena = True
            elif p["enter"] and ted - p["enter"] / 1000 >= PO_ENTERU_S and _pripraven(s, cesta):
                p["stav"] = "nedoslo"
                _oznam(s, p, "nedoslo")
                zmena = True
            cekaji_ted[p["chat"]] = True
            continue
        if drzi:
            continue
        pripraven = _pripraven(s, cesta)
        if not pripraven and not s.uspany and _rozjeto(s) \
                and getattr(s, "_fronta", None) is None and not p.get("ihned") \
                and not _okno_pise(s) and _pracuje(cesta) and _lze_za_behu(s, cesta, p["text"]):
            pripraven = True                        # za běhu do fronty Claude Code
        if not pripraven and not s.uspany and _rozjeto(s) \
                and getattr(s, "_fronta", None) is None:
            if p.get("ihned") and _drzi(stopka.zablokovano(cerstve=True), s):
                continue                            # nepřerušovat, když by zpráva neodešla
            if p.get("ihned"):
                # Člověk chce zprávu hned: práce se přeruší (jediné Esc — dvojité
                # by otevřelo „vrátit zprávu“) a text se napíše.
                try:
                    s.pty.write(b"\x1b")
                    time.sleep(1.0)
                    pripraven = True
                except Exception:
                    pass
                p.pop("ihned", None)
            elif not p.get("zaseklo") and _stari(cesta) > ZASEKLE_S and _pracuje(cesta):
                p["zaseklo"] = True
                _oznam(s, p, "zaseklo")
                zmena = True
        if pripraven and _drzi(stopka.zablokovano(cerstve=True), s):
            continue
        if pripraven:
            # Zpráva se „zabere“ pod zámkem: od té chvíle ji nejde upravit ani
            # smazat a text se bere až teď (ne z kopie před úpravou). Smazaná
            # nebo jinak změněná zpráva se nepíše vůbec.
            with _lock:
                if not any(x is p for x in _polozky) or p["typed"] or p["stav"] != "ceka":
                    continue
                text = p["text"]
                p["typed"] = int(time.time() * 1000)
                p["pokusy"] += 1
                p["stav"] = "odeslano"
                _uloz()
            try:
                _napis(s, text)
            except Exception as exc:                # pty zrovna zaniklo — příště znovu
                _core.log(f"fronta zpráv: zápis do tabu {s.id} selhal ({exc})", "warn")
                with _lock:
                    p.update(typed=0, stav="ceka", pokusy=max(0, p["pokusy"] - 1))
                    _uloz()
                continue
            _oznam(s, p, "odeslano")
            cekaji_ted[p["chat"]] = True
            zmena = True
    if zmena:
        _uloz()


def hlidej():
    """Vlákno na pozadí: hned po nové zprávě jeden krok, a dokud něco čeká,
    každou čtvrtvteřinu — zpráva tak odejde skoro hned, jak je Claude volný."""
    _nacti()
    while True:
        with _lock:
            ceka = bool(_polozky)
        _probud.wait(KROK_S if ceka else 1.0)
        _probud.clear()
        try:
            with _lock:
                if not _polozky:
                    continue
            _krok()
        except Exception as exc:
            core.log_error("fronta zpráv: krok selhal", exc)
        time.sleep(0.05)


def spust():
    threading.Thread(target=hlidej, name="fronta-zprav", daemon=True).start()
