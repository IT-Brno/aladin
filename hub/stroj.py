"""
Ovládání počítače pro okamžité povely (hub/povely.py): zvuk, přehrávač, jas, zámek,
programy a stav. Linux, Windows i Mac; každá funkce vrací větu pro člověka, nebo
None, když to tenhle počítač neumí (povel pak dostane Claude jako obyčejnou zprávu).

Do příkazů nikdy nejde nic, co napsal člověk: program se vybírá ze seznamu
nainstalovaných a texty jdou jako parametry, ne přes shell.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import time

from . import core
from .cas_reci import holy

LINUX = not (core.IS_WINDOWS or core.IS_MAC)
_programy = {"cas": 0.0, "seznam": []}


def _spust(argv, limit=8):
    """(kód, výstup); 127 = program tu není."""
    try:
        vys = subprocess.run(argv, capture_output=True, text=True, timeout=limit, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return vys.returncode, vys.stdout.strip()
    except FileNotFoundError:
        return 127, ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _ps(skript, limit=12):
    return _spust(["powershell", "-NoProfile", "-NonInteractive", "-Command", skript], limit)


def _klavesy(*kody):
    """Multimediální klávesy na Windows."""
    import ctypes
    for kod in kody:
        ctypes.windll.user32.keybd_event(kod, 0, 0, 0)
        ctypes.windll.user32.keybd_event(kod, 0, 2, 0)
    return True


# ── zvuk ─────────────────────────────────────────────────────────────────
VK = {"ticho": 0xAD, "dolu": 0xAE, "nahoru": 0xAF, "dalsi": 0xB0, "predchozi": 0xB1, "prepni": 0xB3}


def hlasitost(na=None, o=None, ticho=None):
    """Nastaví hlasitost na `na` %, změní ji o `o`, nebo ztlumí (`ticho`)."""
    if na is not None:
        na = max(0, min(100, int(na)))
    if core.IS_WINDOWS:
        if ticho is not None:
            # Klávesa ztlumení jen přepíná; změna hlasitosti ale ztlumení zruší vždycky.
            _klavesy(VK["nahoru"], VK["dolu"], *([VK["ticho"]] if ticho else []))
        elif na is not None:
            _klavesy(*[VK["dolu"]] * 50, *[VK["nahoru"]] * round(na / 2))
        else:
            _klavesy(*[VK["nahoru" if o > 0 else "dolu"]] * max(1, abs(o) // 2))
    elif core.IS_MAC:
        if ticho is not None:
            prikaz = f"set volume output muted {'true' if ticho else 'false'}"
        elif na is not None:
            prikaz = f"set volume output volume {na} without output muted"
        else:
            prikaz = f"set volume output volume ((output volume of (get volume settings)) + ({int(o)}))"
        if _spust(["osascript", "-e", prikaz])[0]:
            return None
    else:
        if ticho is not None:
            pokusy = (["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int(ticho))], ["pactl", "set-sink-mute", "@DEFAULT_SINK@", str(int(ticho))])
        elif na is not None:
            pokusy = (["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{na}%"], ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{na}%"])
        else:
            pokusy = (["wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@", f"{abs(o)}%{'+' if o > 0 else '-'}"],
                      ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{'+' if o > 0 else '-'}{abs(o)}%"])
        if not any(_spust(p)[0] == 0 for p in pokusy):
            return None
        if na or (o or 0) > 0:                          # kdo chce slyšet, nechce mít ztlumeno
            _spust(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
    if ticho is not None:
        return "Zvuk je ztlumený." if ticho else "Zvuk je zapnutý."
    return f"Hlasitost je na {na} %." if na is not None else ("Zesíleno." if o > 0 else "Ztišeno.")


# ── přehrávač ────────────────────────────────────────────────────────────
VETY = {"pauza": "Pozastaveno.", "hraj": "Hraje.", "dalsi": "Další skladba.", "predchozi": "Předchozí skladba."}


def _mpris():
    """[(jméno, stav)] přehrávačů na sběrnici D-Bus, hrající napřed."""
    kod, text = _spust(["busctl", "--user", "--json=short", "list"])
    if kod:
        return []
    try:
        jmena = [r["name"] for r in json.loads(text) if str(r.get("name", "")).startswith("org.mpris.MediaPlayer2.")]
    except (ValueError, TypeError, KeyError):
        return []
    out = []
    for jmeno in jmena:
        kod, stav = _spust(["busctl", "--user", "get-property", jmeno, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "PlaybackStatus"], 3)
        if not kod:
            out.append((jmeno, stav.split('"')[1] if '"' in stav else ""))
    return sorted(out, key=lambda p: {"Playing": 0, "Paused": 1}.get(p[1], 2))


def prehravac(akce):
    if core.IS_WINDOWS:
        if akce in ("pauza", "hraj"):
            # Klávesa jen přepíná a stav Windows neřekne levně — proto se zeptat systému.
            kod, stav = _ps("Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
                            "$t=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime];"
                            "$g=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
                            "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
                            "$k=$g.MakeGenericMethod($t).Invoke($null,@($t::RequestAsync()));$k.Wait(4000)|Out-Null;"
                            "$s=$k.Result.GetCurrentSession();if($s){[string]$s.GetPlaybackInfo().PlaybackStatus}")
            if kod or not stav:
                return None
            if (stav == "Playing") == (akce == "hraj"):
                return "Už to hraje." if akce == "hraj" else "Nic nehraje."
            _klavesy(VK["prepni"])
        else:
            _klavesy(VK[akce])
        return VETY[akce]
    if core.IS_MAC:
        slovo = {"pauza": "pause", "hraj": "play", "dalsi": "next track", "predchozi": "previous track"}[akce]
        for program in ("Spotify", "Music"):
            if _spust(["pgrep", "-x", program])[0] == 0:
                return VETY[akce] if _spust(["osascript", "-e", f'tell application "{program}" to {slovo}'])[0] == 0 else None
        return None
    hraci = _mpris()
    if not hraci:
        return None
    if akce == "pauza" and hraci[0][1] != "Playing":
        return "Nic nehraje."
    if akce == "hraj" and hraci[0][1] == "Playing":
        return "Už to hraje."
    metoda = {"pauza": "Pause", "hraj": "Play", "dalsi": "Next", "predchozi": "Previous"}[akce]
    kod, _ = _spust(["busctl", "--user", "call", hraci[0][0], "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", metoda])
    return VETY[akce] if kod == 0 else None


# ── obrazovka ────────────────────────────────────────────────────────────
def jas(na):
    na = max(5, min(100, int(na)))                      # nula by na notebooku zhasla obraz
    if core.IS_WINDOWS:
        kod, _ = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop|"
                     f"Select-Object -First 1)|Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={na}}} -ErrorAction Stop")
        return f"Jas je na {na} %." if kod == 0 else None
    if core.IS_MAC:
        return None
    for cesta in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            with open(os.path.join(cesta, "max_brightness"), encoding="ascii") as fh:
                nejvic = int(fh.read())
        except (OSError, ValueError):
            continue
        kod, _ = _spust(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session",
                         "SetBrightness", "ssu", "backlight", os.path.basename(cesta), str(max(1, nejvic * na // 100))])
        if kod == 0:
            return f"Jas je na {na} %."
    return None


def zamkni():
    if core.IS_WINDOWS:
        import ctypes
        return "Zamykám." if ctypes.windll.user32.LockWorkStation() else None
    pokusy = (["pmset", "displaysleepnow"],) if core.IS_MAC else (["xflock4"], ["loginctl", "lock-session"], ["xdg-screensaver", "lock"])
    return "Zamykám." if any(_spust(p)[0] == 0 for p in pokusy) else None


def zhasni():
    if core.IS_WINDOWS:
        import ctypes
        ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
        return "Zhasínám obrazovku."
    pokusy = (["pmset", "displaysleepnow"],) if core.IS_MAC else (["xset", "dpms", "force", "off"],)
    return "Zhasínám obrazovku." if any(_spust(p)[0] == 0 for p in pokusy) else None


# ── programy ─────────────────────────────────────────────────────────────
def _linux_programy():
    domov = os.environ.get("XDG_DATA_HOME") or os.path.join(core.HOME, ".local/share")
    slozky = [domov, *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"),
              "/var/lib/flatpak/exports/share", os.path.join(domov, "flatpak/exports/share"), "/var/lib/snapd/desktop"]
    videne, out = set(), []
    for slozka in dict.fromkeys(slozky):
        for cesta in glob.glob(os.path.join(slozka, "applications", "**", "*.desktop"), recursive=True):
            ident = os.path.relpath(cesta, os.path.join(slozka, "applications")).replace(os.sep, "-")
            if ident in videne:
                continue
            videne.add(ident)                            # soubor uživatele přebije systémový
            try:
                with open(cesta, encoding="utf-8", errors="replace") as fh:
                    cast = re.split(r"^\[(?!Desktop Entry)", fh.read(), maxsplit=1, flags=re.M)[0]
            except OSError:
                continue
            pole = dict(re.findall(r"^([A-Za-z\-]+(?:\[cs\])?)\s*=\s*(.*)$", cast, re.M))
            if pole.get("Type", "Application") != "Application" or "true" in (pole.get("NoDisplay"), pole.get("Hidden")):
                continue
            jmena = [j for j in (pole.get("Name[cs]"), pole.get("Name")) if j]
            if jmena:
                exe = re.sub(r'^"?([^" ]+)"?.*', r"\1", re.sub(r"^env (?:\S+=\S* )+", "", pole.get("Exec", "")))
                out.append({"jmeno": jmena[0], "jmena": jmena, "id": ident, "exe": os.path.basename(exe), "trida": pole.get("StartupWMClass", "")})
    return out


def programy():
    """Nainstalované programy: [{jmeno, jmena, id}]. Drží se pět minut."""
    if _programy["seznam"] and time.time() - _programy["cas"] < 300:
        return _programy["seznam"]
    if core.IS_WINDOWS:
        kod, text = _ps("[Console]::OutputEncoding=[Text.Encoding]::UTF8;Get-StartApps|ConvertTo-Json -Compress", 20)
        try:
            vse = json.loads(text) if not kod and text else []
        except ValueError:
            vse = []
        out = [{"jmeno": p["Name"], "jmena": [p["Name"]], "id": p["AppID"]} for p in (vse if isinstance(vse, list) else [vse])
               if isinstance(p, dict) and p.get("Name") and p.get("AppID")]
    elif core.IS_MAC:
        out = []
        for slozka in ("/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities", os.path.join(core.HOME, "Applications")):
            for cesta in glob.glob(os.path.join(slozka, "*.app")):
                jmeno = os.path.basename(cesta)[:-4]
                out.append({"jmeno": jmeno, "jmena": [jmeno], "id": cesta})
    else:
        out = _linux_programy()
    _programy.update(cas=time.time(), seznam=out)
    return out


ZKRATKY = {"chrome": "google chrome", "word": "microsoft word", "excel": "microsoft excel", "powerpoint": "microsoft powerpoint", "vscode": "visual studio code",
           "vs code": "visual studio code", "code": "visual studio code", "edge": "microsoft edge", "bambu": "bambu studio", "kalkulacka": "calculator",
           "poznamkovy blok": "notepad", "outlook": "microsoft outlook", "teams": "microsoft teams"}


def _kmen(text):
    """„kalkulačku“ a „kalkulačka“ → totéž: pryč koncové samohlásky a mezery navíc."""
    slova = re.findall(r"[a-z0-9+#.]+", holy(text))
    return " ".join(re.sub(r"(?:[aeiouy]|em|ou)$", "", s) if len(s) > 4 else s for s in slova)


def najdi_program(jmeno):
    """Program přesně toho jména (i v jiném pádu) nebo jediný, který tak začíná. Jinak None."""
    hledam = _kmen(jmeno)
    if len(hledam) < 2:
        return None
    vse = [(_kmen(j), p) for p in programy() for j in p["jmena"]]
    presne = [p for k, p in vse if k == hledam]
    if presne:
        return presne[0]
    dlouhe = next((v for k, v in ZKRATKY.items() if _kmen(k) == hledam), "")
    presne = [p for k, p in vse if dlouhe and k == _kmen(dlouhe)]
    if presne:
        return presne[0]
    zacina = {p["id"]: p for k, p in vse if k.startswith(hledam + " ")}
    return next(iter(zacina.values())) if len(zacina) == 1 else None


def otevri(program):
    if core.IS_WINDOWS:
        kod = _spust(["explorer.exe", "shell:AppsFolder\\" + program["id"]])[0]
        return None if kod == 127 else f"Otevírám {program['jmeno']}."        # explorer vrací 1 i při úspěchu
    if core.IS_MAC:
        return f"Otevírám {program['jmeno']}." if _spust(["open", "-a", program["id"]])[0] == 0 else None
    if not shutil.which("gtk-launch"):
        return None
    try:
        subprocess.Popen(["gtk-launch", program["id"]], cwd=core.HOME, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    return f"Otevírám {program['jmeno']}."


def zavri(program):
    """Slušně požádá okna programu o zavření, takže se zeptá na neuloženou práci. Nikdy nezabíjí."""
    jmeno = program["jmeno"]
    if core.IS_MAC:
        if _spust(["pgrep", "-xi", jmeno])[0]:
            return f"{jmeno} neběží."
        return f"Zavírám {jmeno}." if _spust(["osascript", "-e", "on run a", "-e", "tell application (item 1 of a) to quit", "-e", "end run", jmeno])[0] == 0 else None
    if core.IS_WINDOWS:
        os.environ["ALADIN_ZAVRI"] = jmeno
        kod, pocet = _ps("$j=$env:ALADIN_ZAVRI;$p=@(Get-Process|?{$_.MainWindowHandle -ne 0 -and ($_.MainWindowTitle -like \"*$j\" -or $_.Description -eq $j -or $_.ProcessName -eq $j)});"
                         "$p|%{$_.CloseMainWindow()|Out-Null};$p.Count")
        return None if kod else f"Zavírám {jmeno}." if pocet not in ("", "0") else f"{jmeno} neběží."
    kod, okna = _spust(["wmctrl", "-lx"])
    if kod:
        return None
    znaky = {holy(z).replace(" ", "") for z in (program.get("trida"), program.get("exe"), *program["jmena"], program["id"][:-8]) if z}
    moje = [r.split()[0] for r in okna.splitlines() if len(r.split()) > 2 and any(c in znaky for c in _tridy(r.split(None, 3)[2]))]
    for okno in moje:
        _spust(["wmctrl", "-ic", okno])
    return f"Zavírám {jmeno}." if moje else f"{jmeno} neběží."


def _tridy(text):
    cele = holy(text)
    pul = len(cele) // 2
    return {cele, *cele.split("."), cele[:pul], cele[pul + 1:]}


# ── stav ─────────────────────────────────────────────────────────────────
def gb(bajtu):
    v = bajtu / 1e9
    return (f"{v:.0f}" if v >= 10 else f"{v:.1f}".replace(".", ",")) + " GB"


def misto():
    d = shutil.disk_usage(core.HOME)
    return f"Na disku je volných {gb(d.free)} z {gb(d.total)}."


def pamet():
    """(použito, celkem) v bajtech, nebo None."""
    try:
        if core.IS_WINDOWS:
            import ctypes

            class Stav(ctypes.Structure):
                _fields_ = [("n", ctypes.c_ulong), ("p", ctypes.c_ulong), *[(k, ctypes.c_ulonglong) for k in ("celkem", "volno", "a", "b", "c", "d", "e")]]
            s = Stav(n=ctypes.sizeof(Stav))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.celkem - s.volno, s.celkem
        if core.IS_MAC:
            celkem = int(_spust(["sysctl", "-n", "hw.memsize"])[1])
            text = _spust(["vm_stat"])[1]
            strana = int(re.search(r"page size of (\d+)", text)[1])
            volne = sum(int(re.search(k + r":\s+(\d+)", text)[1]) for k in ("Pages free", "Pages inactive", "Pages speculative"))
            return celkem - volne * strana, celkem
        with open("/proc/meminfo", encoding="ascii") as fh:
            m = {r.split(":")[0]: int(r.split()[1]) * 1024 for r in fh}
        return m["MemTotal"] - m["MemAvailable"], m["MemTotal"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def zrouti(kolik=3):
    """Programy s největší spotřebou paměti: [(jméno, bajtů)], procesy jednoho programu dohromady."""
    if core.IS_WINDOWS:
        kod, text = _ps("Get-Process|Group-Object ProcessName|%{[pscustomobject]@{n=$_.Name;b=($_.Group|Measure-Object WorkingSet64 -Sum).Sum}}|"
                        f"Sort-Object b -Descending|Select-Object -First {kolik}|%{{\"$($_.b) $($_.n)\"}}")
        radky = [r.split(" ", 1) for r in text.splitlines()] if not kod else []
        return [(r[1], int(float(r[0]))) for r in radky if len(r) == 2]
    kod, text = _spust(["ps", "-axo", "rss=,comm="])
    if kod:
        return []
    soucet = {}
    for radek in text.splitlines():
        rss, _, jmeno = radek.strip().partition(" ")
        if rss.isdigit():
            jmeno = os.path.basename(jmeno.strip())
            soucet[jmeno] = soucet.get(jmeno, 0) + int(rss) * 1024
    return sorted(soucet.items(), key=lambda p: -p[1])[:kolik]
