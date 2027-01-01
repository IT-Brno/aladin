"""
Nahrávání obrazovky na počítači (jako Loom, ale bez serveru): ffmpeg zapisuje
do MP4 ve složce Videa/Aladin, nikam se nic neposílá.

Tlačítko v liště (static/nahravani.js, /api/nahravani) i Claude z chatu
(`python3 -m hub.nahravani start|stop|stav`) sdílejí jeden stavový soubor.
MP4 je po kouscích (fragmentované), takže soubor hraje, i když ffmpeg skončí
natvrdo. Délku nic neomezuje, běží, dokud ho někdo nezastaví.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

from . import core

FPS = 15


def _soubor_stavu():
    return os.path.join(core.CLAUDE_DIR, "hub-nahravani.json")


def slozka():
    """Videa/Aladin podle systému (Linux má jména složek přeložená)."""
    zaklad = ""
    if not (core.IS_WINDOWS or core.IS_MAC) and shutil.which("xdg-user-dir"):
        zaklad = subprocess.run(["xdg-user-dir", "VIDEOS"], capture_output=True, text=True, timeout=5).stdout.strip()
    if not zaklad or os.path.abspath(zaklad) == os.path.abspath(core.HOME):
        zaklad = os.path.join(core.HOME, "Movies" if core.IS_MAC else "Videos")
    return os.path.join(zaklad, "Aladin")


def lze():
    """Proč nahrávat nejde; prázdné = jde to."""
    if core.on_gateway():
        return "Na serveru žádná obrazovka není."
    if not shutil.which("ffmpeg"):
        return "Chybí program ffmpeg."
    if not (core.IS_WINDOWS or core.IS_MAC) and not os.environ.get("DISPLAY"):
        return "Nahrávání zatím umí jen plochu X11."
    return ""


def prikaz(cil, zvuk):
    out = ["ffmpeg", "-loglevel", "error", "-nostdin", "-y"]
    if core.IS_WINDOWS:
        out += ["-f", "gdigrab", "-framerate", str(FPS), "-i", "desktop"]
        zvuk = False
    elif core.IS_MAC:
        out += ["-f", "avfoundation", "-framerate", str(FPS), "-i", "Capture screen 0:default" if zvuk else "Capture screen 0"]
    else:
        out += ["-f", "x11grab", "-framerate", str(FPS), "-i", os.environ.get("DISPLAY", ":0")]
        if zvuk:
            out += ["-f", "pulse", "-i", "default"]
    out += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "ultrafast",
            "-crf", "28", "-pix_fmt", "yuv420p"]
    if zvuk:
        out += ["-c:a", "aac", "-b:a", "96k"]
    return out + ["-movflags", "frag_keyframe+empty_moov+default_base_moof",
                  "-frag_duration", "1000000", cil]


def _zije(pid, cil):
    if core.IS_WINDOWS:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                           creationflags=0x08000000)
        return "ffmpeg" in r.stdout.lower()
    try:
        os.waitpid(pid, os.WNOHANG)              # doběhlý potomek by zůstal jako zombie
    except (ChildProcessError, OSError):
        pass
    try:
        # Stejné číslo mohl mezitím dostat cizí proces.
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            return os.fsencode(cil) in fh.read()
    except FileNotFoundError:
        if os.path.isdir("/proc/self"):
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _nacti():
    try:
        with open(_soubor_stavu(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and d.get("pid") and d.get("soubor") else None
    except (OSError, ValueError):
        return None


def stav():
    d = _nacti()
    bezi = bool(d) and _zije(d["pid"], d["soubor"])
    return {"ok": True, "lze": not lze(), "duvod": lze(), "bezi": bezi, "od": d["od"] if bezi else 0,
            "soubor": d["soubor"] if d else "", "slozka": slozka(), "zvuk": bool(d and d.get("zvuk"))}


def start():
    duvod = lze()
    if duvod:
        return {"ok": False, "error": duvod}
    if stav()["bezi"]:
        return stav()
    os.makedirs(slozka(), exist_ok=True)
    cil = os.path.join(slozka(), time.strftime("obrazovka-%Y%m%d-%H%M%S.mp4"))
    chyba = ""
    for zvuk in (True, False):                   # bez mikrofonu se nahraje aspoň obraz
        with open(cil + ".log", "wb") as log:       # ffmpeg si drží vlastní kopii
            proc = subprocess.Popen(prikaz(cil, zvuk), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=log, start_new_session=True,
                                    creationflags=0x08000000 if core.IS_WINDOWS else 0)
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            # Na Windows nejde smazat log, do kterého běžící ffmpeg píše. Stav se
            # proto uloží vždy, jinak zůstane nahrávání, které nejde zastavit.
            try:
                os.remove(cil + ".log")
            except OSError:
                pass
            with open(_soubor_stavu(), "w", encoding="utf-8") as fh:
                json.dump({"pid": proc.pid, "soubor": cil, "od": time.time(),
                           "zvuk": zvuk and not core.IS_WINDOWS}, fh)
            return stav()
        with open(cil + ".log", encoding="utf-8", errors="replace") as fh:
            chyba = fh.read().strip()[-300:]
        os.remove(cil + ".log")
    core.log(f"nahrávání obrazovky se nespustilo: {chyba}", "warn")
    return {"ok": False, "error": "Nahrávání se nespustilo. " + chyba}


def stop():
    d = _nacti()
    if not d:
        return {"ok": False, "error": "Nic se nenahrává."}
    if _zije(d["pid"], d["soubor"]):
        os.kill(d["pid"], signal.SIGTERM if core.IS_WINDOWS else signal.SIGINT)
        for _ in range(50):
            if not _zije(d["pid"], d["soubor"]):
                break
            time.sleep(0.1)
        else:
            os.kill(d["pid"], signal.SIGTERM if core.IS_WINDOWS else signal.SIGKILL)
    for cesta in (_soubor_stavu(), d["soubor"] + ".log"):
        try:
            os.remove(cesta)
        except OSError:
            pass
    if not os.path.isfile(d["soubor"]) or not os.path.getsize(d["soubor"]):
        return {"ok": False, "error": "Nahrávka je prázdná."}
    return {**stav(), "soubor": d["soubor"], "velikost": os.path.getsize(d["soubor"])}


def main(argv):
    akce = {"start": start, "stop": stop, "stav": stav}.get(argv[0] if argv else "stav")
    if not akce:
        print("použití: python3 -m hub.nahravani start|stop|stav")
        return 2
    out = akce()
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
