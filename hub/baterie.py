"""
Hlídač baterie: když dochází, Aladin práci uloží, zastaví a řekne to.

Appka umí notebook držet vzhůru i se zavřeným víkem (`bez_spanku`, hub/pozadi.py).
Bez hlídače by se na baterii vybil uprostřed práce. Na baterii proto platí:

* **upozornit** (výchozí 20 %) — oznámení v okně i v systému, práce jede dál;
* **zastavit** (výchozí 10 %) — chaty, ve kterých Claude pracuje, dostanou
  zprávu, ať uloží rozdělané soubory a skončí. Po `CAS_NA_ULOZENI` se zbylé
  přeruší. Taby se zapíšou na disk (`restart.snapshot`), chaty se uspí a appka
  pustí zámek proti spánku, takže se počítač může uspat, než se vybije úplně.

Do nabití se nespouští naplánované úlohy ani zprávy, které čekaly ve frontě.
Co člověk napíše potom sám, projde — je to jeho rozhodnutí. Po připojení
nabíječky nabídne okno „Pokračovat“; samo se nic nerozjede. Seznam zastavených
chatů přežije i vypnutí počítače (~/.claude/hub-baterie.json).

Stav se čte ze systému: Linux /sys/class/power_supply, Windows
GetSystemPowerStatus, macOS `pmset`. Na serveru a na počítači bez baterie
hlídač nic nedělá.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import core

VAROVAT = 20
ZASTAVIT = 10
CAS_NA_ULOZENI = 120        # vteřin od zprávy do přerušení
KAZDYCH = 30
SYS = "/sys/class/power_supply"
SOUBOR = os.path.join(core.CLAUDE_DIR, "hub-baterie.json")

_stav = {"faze": "ok", "chaty": [], "od": 0.0}
_lock = threading.RLock()

ZPRAVA_STOP = ("Zpráva od aplikace Aladin: baterie počítače je na {procent} % a nabíječka není připojená. "
               "Dokonči jen rozdělaný krok, ulož všechny rozpracované soubory a krátce napiš, kde jsi skončil "
               "a co zbývá. Nic nového nezačínej a zastav i úlohy na pozadí. Za {minut} min se chat zastaví.")
ZPRAVA_DAL = ("Zpráva od aplikace Aladin: nabíječka je připojená a uživatel klikl na „Pokračovat“. "
              "Zkontroluj, co je uložené, a pokračuj tam, kde jsi kvůli baterii skončil.")


# ── stav baterie ──────────────────────────────────────────────────────────────
def _cti(*cesta):
    try:
        with open(os.path.join(*cesta), encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _linux(koren=SYS):
    """Všechny baterie dohromady (ThinkPad má dvě). Baterie myši a sluchátek se nepočítají."""
    ma = plna = 0.0
    procenta, stavy = [], []
    try:
        jmena = sorted(os.listdir(koren))
    except OSError:
        return None
    for j in jmena:
        if _cti(koren, j, "type") != "Battery" or _cti(koren, j, "scope") == "Device" \
                or _cti(koren, j, "present") == "0":
            continue
        stavy.append(_cti(koren, j, "status"))
        for druh in ("energy", "charge"):
            now, full = _cti(koren, j, druh + "_now"), _cti(koren, j, druh + "_full")
            if now.isdigit() and full.isdigit() and int(full) > 0:
                ma, plna = ma + int(now), plna + int(full)
                break
        if _cti(koren, j, "capacity").isdigit():
            procenta.append(int(_cti(koren, j, "capacity")))
    if not stavy or not (plna or procenta):
        return None
    procent = 100 * ma / plna if plna else sum(procenta) / len(procenta)
    return {"procent": max(0, min(100, round(procent))), "vybiji": "Discharging" in stavy}


def _windows():
    import ctypes

    class _Stav(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    st = _Stav()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        return None
    return _z_windows(st.ACLineStatus, st.BatteryFlag, st.BatteryLifePercent)


def _z_windows(sit, priznak, procent):
    if priznak == 255 or priznak & 128 or procent > 100:      # neznámý stav / bez baterie
        return None
    return {"procent": procent, "vybiji": sit == 0}


def _z_pmset(text):
    m = re.search(r"InternalBattery.*?(\d+)%", text)
    return {"procent": int(m.group(1)), "vybiji": "'Battery Power'" in text} if m else None


def stav():
    """{"procent", "vybiji"} nebo None (počítač bez baterie, nejde zjistit)."""
    try:
        if core.IS_WINDOWS:
            return _windows()
        if core.IS_MAC:
            return _z_pmset(subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True,
                                           timeout=10).stdout)
        return _linux()
    except Exception as exc:
        core.log_error("baterie: stav", exc)
        return None


# ── rozhodování ───────────────────────────────────────────────────────────────
def meze():
    """(upozornit, zastavit) v procentech; zastavení je vždycky níž."""
    def cislo(klic, vychozi):
        v = core.CONFIG.get(klic)
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 3 <= v <= 60 else vychozi
    v, z = cislo("baterie_varovat", VAROVAT), cislo("baterie_zastavit", ZASTAVIT)
    return max(v, z + 1), z


def zapnuto():
    return core.CONFIG.get("baterie_hlidat", True) is not False and not core.on_gateway()


def dalsi(faze, st, varovat, zastavit):
    """Kam se posunout: (nová fáze, událost). Události: "varovat", "zastavit", "nabiji", ""."""
    if not st:
        return faze, ""
    if not st["vybiji"]:
        return "ok", "nabiji" if faze == "stop" else ""
    if faze == "stop":
        return "stop", ""
    if st["procent"] <= zastavit:
        return "stop", "zastavit"
    if faze == "ok" and st["procent"] <= varovat:
        return "nizko", "varovat"
    return faze, ""


def stoji():
    """Práce je zastavená kvůli baterii (fronta, naplánované úlohy, zámek proti spánku)."""
    return _stav["faze"] == "stop"


def smi_dorucit(polozka):
    """Fronta: zprávy z doby před zastavením počkají na nabíječku; naše a novější projdou."""
    return not stoji() or bool(polozka.get("baterie")) or polozka.get("ts", 0) / 1000 >= _stav["od"]


def verejne():
    """Pro okno (/api/state)."""
    st = stav() if zapnuto() or not core.on_gateway() else None
    if not st:
        return None
    v, z = meze()
    return {**st, "hlidat": zapnuto(), "varovat": v, "zastavit": z, "faze": _stav["faze"],
            "ceka": len(_stav["chaty"])}


# ── zastavení a pokračování ───────────────────────────────────────────────────
def _uloz():
    try:
        tmp = SOUBOR + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"chaty": _stav["chaty"], "od": _stav["od"]}, fh, ensure_ascii=False)
        os.replace(tmp, SOUBOR)
    except OSError as exc:
        core.log(f"baterie: stav nejde uložit ({exc})", "warn")


def _nacti():
    try:
        with open(SOUBOR, encoding="utf-8") as fh:
            data = json.load(fh)
        _stav["chaty"] = [c for c in data.get("chaty") or [] if isinstance(c, dict) and c.get("chat")]
    except (OSError, ValueError, AttributeError):
        pass


def _oznam(hub, druh, titulek, text, naleha=False):
    hub.broadcast({"t": "baterie", "druh": druh, "titulek": titulek, "text": text, "stav": verejne()})
    if core.TEST_MODE:
        return
    try:
        if core.IS_MAC:
            subprocess.run(["osascript", "-e", f'display notification "{text}" with title "{titulek}"'], timeout=10)
        elif not core.IS_WINDOWS and shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", "Aladin", "-u", "critical" if naleha else "normal",
                            "-i", "battery-caution" if naleha else "battery-good", titulek, text], timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def _chatu(n):
    return "1 chat" if n == 1 else f"{n} chaty" if 2 <= n <= 4 else f"{n} chatů"


def _zastav(hub, procent, cekat=None):
    """Uložit a přestat. Běží ve vlastním vlákně; nabíječka během čekání ho zruší."""
    from . import fronta, pozadi, restart, uspavani
    cekat = CAS_NA_ULOZENI if cekat is None else cekat
    prace = [s for s in list(hub.sessions.values()) if uspavani.pracuje(s)]
    with _lock:
        znama = {c["chat"] for c in _stav["chaty"]}
        for s in prace:
            chat = fronta.chat_tabu(s)
            if chat and chat not in znama:
                _stav["chaty"].append({"chat": chat, "nazev": s.title or "", "cesta": s.path or ""})
        _uloz()
    restart.snapshot(hub, "zavreni")
    text = f"Zbývá {procent} % a nabíječka není připojená. "
    text += (f"Ukládám a zastavuju {_chatu(len(prace))}." if prace
             else "Nic nerozjíždím, dokud ji nepřipojíš.")
    _oznam(hub, "stop", "Baterie dochází", text + " Ulož si i svoje rozdělané dokumenty.", True)
    core.log(f"baterie: {procent} %, zastavuju {_chatu(len(prace))}", "warn")
    zprava = ZPRAVA_STOP.format(procent=procent, minut=max(1, round(cekat / 60)))
    for s in prace:
        chat = fronta.chat_tabu(s)
        if chat:
            try:
                fronta.pridej(chat, zprava, f"baterie-{s.id}-{int(time.time())}", baterie=True)
            except ValueError as exc:
                core.log(f"baterie: zpráva do chatu {s.id} nešla ({exc})", "warn")
    konec = time.time() + cekat
    while time.time() < konec:
        time.sleep(min(2.0, max(0.05, cekat / 20)))
        if not stoji():
            return                                # nabíječka je zpátky, chaty doběhnou samy
        if not any(uspavani.pracuje(s) for s in prace):
            break
    for s in prace:
        if s.exited or getattr(s, "uspany", False):
            continue
        try:
            if uspavani.pracuje(s):
                s.pty.write(b"\x1b")              # jedno Esc = přerušit
                time.sleep(1.0)
            s.uspi(fronta.chat_tabu(s))
            hub.broadcast({"t": "tab-uspany", "id": s.id, "on": True})
        except Exception as exc:
            core.log_error(f"baterie: zastavení tabu {s.id}", exc)
    restart.snapshot(hub, "zavreni")
    if hasattr(os, "sync"):
        os.sync()                                 # ať je všechno opravdu na disku
    pozadi.sync()                                 # pustit zámek proti spánku
    core.log("baterie: práce uložená a zastavená, počítač se smí uspat")


def pokracuj(hub):
    """„Pokračovat“ v okně: zastavené chaty dostanou pokyn. Vrací, kolik jich bylo."""
    from . import account, fronta
    if account.zamceno():
        return 0                                  # seznam zůstane na po přihlášení
    with _lock:
        chaty, _stav["chaty"] = _stav["chaty"], []
        _uloz()
    n = 0
    for c in chaty:
        try:
            if not fronta._session(c["chat"]):
                cesta = c.get("cesta") if os.path.isdir(c.get("cesta") or "") else core.HOME
                s = hub.open("project", cesta, c.get("nazev") or "Chat", 120, 32, agent="claude", resume=c["chat"])
                hub.broadcast({"t": "tab-opened", **s.info()})
            fronta.pridej(c["chat"], ZPRAVA_DAL, f"baterie-dal-{c['chat'][:8]}-{int(time.time())}", baterie=True)
            n += 1
        except Exception as exc:
            core.log_error("baterie: pokračování chatu", exc)
    return n


def zahod():
    with _lock:
        _stav["chaty"] = []
        _uloz()


def krok(hub, st):
    """Jeden průchod hlídače (zvlášť kvůli testům)."""
    from . import pozadi
    if not zapnuto():
        if stoji():
            _stav["faze"] = "ok"
            pozadi.sync()
        return ""
    v, z = meze()
    with _lock:
        _stav["faze"], udalost = dalsi(_stav["faze"], st, v, z)
        if udalost == "zastavit":
            _stav["od"] = time.time()
    if udalost == "varovat":
        _oznam(hub, "nizko", "Baterie je slabá", f"Zbývá {st['procent']} %. Připoj nabíječku. Na {z} % "
               "práci uložím a zastavím.", True)
    elif udalost == "zastavit":
        threading.Thread(target=_zastav, args=(hub, st["procent"]), name="baterie-stop", daemon=True).start()
    elif udalost == "nabiji":
        pozadi.sync()
        n = len(_stav["chaty"])
        _oznam(hub, "nabiji", "Nabíječka je připojená",
               f"Kvůli baterii stojí {_chatu(n)}. Pokračovat můžeš v okně Aladina." if n
               else "Aladin zase může pracovat.")
    return udalost


def hlidej(hub):
    _nacti()
    if stav() is None:
        return                                    # stolní počítač
    while True:
        try:
            krok(hub, stav())
        except Exception as exc:
            core.log_error("hlídač baterie", exc)
        time.sleep(KAZDYCH)


def start(hub):
    if core.on_gateway() or core.TEST_MODE:
        return
    threading.Thread(target=hlidej, args=(hub,), name="baterie", daemon=True).start()
