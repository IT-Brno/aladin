"""
Připomínky a minutky: „připomeň mi za 20 minut pečení“, „minutka na 10 minut“.

Uložené v ~/.claude/hub-pripominky.json, hlídá je jedno vlákno. V daný čas se ukáže
karta v okně i ve widgetu (websocket `pripominka`) a oznámení systému. Když Aladin
zrovna neběžel, ukáže se hned po startu i s časem, kdy měla zaznít (nejvýš den stará).
"""
import datetime
import json
import os
import shutil
import subprocess
import threading
import time
import uuid

from . import cas_reci, core

NEJVIC = 100
DOHNAT_S = 24 * 3600
_zamek = threading.RLock()
_budik = threading.Event()
_hub = {"hub": None}


def _soubor():
    return os.path.join(core.CLAUDE_DIR, "hub-pripominky.json")


def _nacti():
    try:
        with open(_soubor(), encoding="utf-8") as fh:
            data = json.load(fh)
        return [p for p in data if isinstance(p, dict) and isinstance(p.get("kdy"), (int, float)) and p.get("id")]
    except (OSError, ValueError, TypeError):
        return []


def _uloz(vse):
    os.makedirs(core.CLAUDE_DIR, exist_ok=True)
    docasny = _soubor() + ".tmp"
    with open(os.open(docasny, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(vse, fh, ensure_ascii=False)
    os.replace(docasny, _soubor())


def seznam():
    with _zamek:
        return sorted(_nacti(), key=lambda p: p["kdy"])


def pridej(text, kdy, druh="pripominka"):
    """`kdy` je čas v sekundách. Vrací připomínku, nebo None, když je jich moc."""
    with _zamek:
        vse = _nacti()
        if len(vse) >= NEJVIC:
            return None
        nova = {"id": uuid.uuid4().hex[:12], "text": " ".join(str(text).split())[:300], "kdy": float(kdy), "druh": druh}
        _uloz(vse + [nova])
    _budik.set()
    return nova


def zrus(ids=None):
    """Zruší vybrané, nebo všechny. Vrací kolik."""
    with _zamek:
        vse = _nacti()
        zbyde = [p for p in vse if ids is not None and p["id"] not in ids]
        if len(zbyde) != len(vse):
            _uloz(zbyde)
    _budik.set()
    return len(vse) - len(zbyde)


def titulek(p):
    return {"minutka": "Minutka dozvonila", "budik": "Budík"}.get(p.get("druh"), "Připomínka")


def oznam_systemu(nadpis, text):
    """Oznámení mimo okno Aladina. Text jde parametrem, nikdy do příkazu."""
    if core.TEST_MODE:
        return
    try:
        if core.IS_MAC:
            subprocess.run(["osascript", "-e", "on run a", "-e", "display notification (item 1 of a) with title (item 2 of a) sound name \"Glass\"",
                            "-e", "end run", text, nadpis], timeout=10, capture_output=True)
        elif not core.IS_WINDOWS and shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", "Aladin", "-u", "critical", "-i", "appointment-soon", nadpis, text], timeout=10)
        # Na Windows oznámení ukáže stránka (Notification v okně appky nebo widgetu).
    except (OSError, subprocess.SubprocessError):
        pass


def _zazni(p, ted):
    pozde = ted - p["kdy"] > 90
    text = p["text"] or ("Čas vypršel." if p.get("druh") == "minutka" else "Je čas.")
    if pozde:
        text += " (mělo zaznít " + cas_reci.rekni(datetime.datetime.fromtimestamp(p["kdy"])) + ")"
    hub = _hub["hub"]
    if hub:
        zprava = {"t": "pripominka", "id": p["id"], "druh": p.get("druh", ""), "titulek": titulek(p), "text": text, "puvodni": p["text"]}
        for conn in list(hub.conns):
            if not getattr(conn, "guest", None):        # host nemá vidět, co si majitel připomíná
                try:
                    conn.send_json(zprava)
                except Exception:                       # noqa: BLE001 — zavřené okno
                    pass
    oznam_systemu(titulek(p), text)


def krok(ted=None):
    """Ohlásí, co už nastalo. Vrací za kolik vteřin přijde další (nejvýš minuta)."""
    ted = ted or time.time()
    with _zamek:
        vse = _nacti()
        nastaly = [p for p in vse if p["kdy"] <= ted]
        if nastaly:
            _uloz([p for p in vse if p["kdy"] > ted])
    for p in sorted(nastaly, key=lambda p: p["kdy"]):
        if ted - p["kdy"] <= DOHNAT_S:
            _zazni(p, ted)
    dalsi = min((p["kdy"] for p in vse if p["kdy"] > ted), default=ted + 60)
    return max(.05, min(60, dalsi - ted))


def _hlidej():
    time.sleep(3)                    # po startu ať se stihne připojit okno
    while True:
        try:
            za = krok()
        except OSError as exc:
            core.log(f"pripominky: {exc}")
            za = 60
        _budik.wait(za)
        _budik.clear()


def start(hub):
    if _hub["hub"] is None and not core.on_gateway():
        _hub["hub"] = hub
        threading.Thread(target=_hlidej, name="pripominky", daemon=True).start()
