#!/usr/bin/env python3
"""
Hook UserPromptSubmit v chatu na počítači: ke každé zprávě přidá Claudovi stav
počítače právě teď (čas, baterie a nabíječka, disk, paměť). Bez toho si Claude
bere čísla, která v chatu zazněla dřív, a vydává je za současná.

Zapojuje ho hub jen do chatů, které sám spouští (hub/kontext_soubory.py), a jen
na počítači člověka — na serveru by popisoval server. Chyba nikdy nesmí zastavit
zprávu: co nejde zjistit, to se prostě neřekne.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time


def _cti(cesta):
    try:
        with open(cesta, encoding="utf-8") as fh:
            return fh.read().strip()
    except (OSError, UnicodeError):
        return ""


def napajeni_linux(koren="/sys/class/power_supply"):
    baterie, sit = [], None
    stavy = {"Charging": "nabíjí se", "Discharging": "vybíjí se", "Full": "plná", "Not charging": "nenabíjí se"}
    for d in sorted(glob.glob(os.path.join(koren, "*"))):
        typ = _cti(os.path.join(d, "type"))
        if typ == "Mains":
            sit = sit or _cti(os.path.join(d, "online")) == "1"
        # scope=Device je baterie myši nebo sluchátek, ne počítače.
        elif typ == "Battery" and _cti(os.path.join(d, "scope")) != "Device":
            kolik = _cti(os.path.join(d, "capacity"))
            if kolik:
                stav = stavy.get(_cti(os.path.join(d, "status")))
                baterie.append(f"{kolik} %" + (f" ({stav})" if stav else ""))
    return baterie, sit


def napajeni():
    """(baterie, v síti True/False/None)."""
    if sys.platform == "win32":
        import ctypes

        class Stav(ctypes.Structure):
            _fields_ = [("sit", ctypes.c_ubyte), ("priznak", ctypes.c_ubyte), ("procent", ctypes.c_ubyte),
                        ("x", ctypes.c_ubyte), ("zbyva", ctypes.c_ulong), ("plna", ctypes.c_ulong)]
        s = Stav()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return [], None
        return ([f"{s.procent} %"] if s.procent <= 100 else []), {0: False, 1: True}.get(s.sit)
    if sys.platform == "darwin":
        text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3).stdout
        kolik = [c.split("\t")[-1].split("%")[0] + " %" for c in text.splitlines() if "%" in c]
        return kolik, True if "'AC Power'" in text else False if "'Battery Power'" in text else None
    return napajeni_linux()


def stav():
    radky = ["Čas: " + time.strftime("%-d. %-m. %Y %H:%M" if os.name != "nt" else "%#d. %#m. %Y %H:%M")]
    try:
        baterie, sit = napajeni()
        if sit is not None:
            radky.append("Nabíječka: " + ("připojená" if sit else "NEPŘIPOJENÁ"))
        if baterie:
            radky.append("Baterie: " + ", ".join(baterie))
    except Exception:
        pass
    try:
        d = shutil.disk_usage(os.path.expanduser("~"))
        radky.append(f"Disk: volných {d.free / 1e9:.0f} z {d.total / 1e9:.0f} GB")
    except OSError:
        pass
    try:
        m = {r.split(":")[0]: int(r.split()[1]) for r in _cti("/proc/meminfo").splitlines()}
        radky.append(f"Paměť: volných {m['MemAvailable'] / 1048576:.1f} z {m['MemTotal'] / 1048576:.1f} GB")
    except (KeyError, ValueError, IndexError):
        pass
    return "\n".join(radky)


def main():
    try:
        sys.stdin.read()             # událost od Claude Code; obsah zprávy nás nezajímá
    except (OSError, ValueError):
        pass
    text = ("[Stav počítače právě teď, změřený při odeslání téhle zprávy]\n" + stav() +
            "\nStarší údaje o počítači z tohoto chatu už neplatí. Co tu není (běžící programy, tisk, "
            "stahování, síť), před tvrzením ověř nástrojem; když ověřit nejde, řekni, odkdy údaj je.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
