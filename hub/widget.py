"""
Widget na ploše: okénko s polem pro nový chat a posledními chaty (Nastavení → Počítač).

Stránku /widget (hub/static/widget.*) ukazuje samostatná appka (desktop/) v okně bez
rámečku a bez položky v liště — na Windows, Macu i Linuxu stejně. Je připojená
websocketem, takže dokud je na ploše, hub běží i bez hlavního okna.
Aby se widget ukázal i po zapnutí počítače, zapíše se `claude-hub.py --widget` mezi
programy spouštěné po přihlášení; vypnutím se zápis smaže.
"""
import os
import plistlib
import re
import shlex
import subprocess
import sys

from . import core

APPKA_OD = (1, 3, 0)            # první verze appky, která okno widgetu umí
JMENO = "aladin-widget"
_url = {"url": ""}


def _verze(text):
    return tuple(int(x) for x in re.findall(r"\d+", text)[:3])


def _pust():
    """Otevře okno widgetu. Vrací '' nebo důvod, proč to nejde."""
    from . import appka
    if not _url["url"]:
        return "Widget je na ploše počítače, zapíná se v aplikaci Aladin."
    if not appka.spustitelny():
        return "Widget potřebuje samostatnou appku Aladin. Na tomhle počítači zatím není."
    if _verze(appka.verze()) < APPKA_OD:
        return "Widget umí až novější appka. Stáhne se sama, zkus to za chvíli znovu."
    try:
        appka.spust(_url["url"], "--widget")
    except OSError as exc:
        return f"Widget se nepodařilo otevřít: {exc}"
    return ""


def start(url):
    """Po startu hubu: zapnutý widget se ukáže sám."""
    _url["url"] = url
    if core.CONFIG.get("widget"):
        chyba = _pust()
        core.log("widget: " + (chyba or "na ploše"), "warn" if chyba else "info")


def nastav(zapnout, hub):
    """Přepínač v nastavení (nebo křížek ve widgetu). Vrací '' nebo chybu pro člověka."""
    if zapnout:
        chyba = _pust()
        if chyba:
            return chyba
    else:
        hub.broadcast({"t": "widget-zavri"})
    try:
        po_prihlaseni(zapnout)
    except Exception as exc:
        core.log(f"widget: spouštění po přihlášení nejde nastavit ({exc})", "warn")
    return ""


def ukaz(hub, chat=""):
    """Chat z widgetu v hlavním okně; když žádné není, otevře se nové."""
    if any(not getattr(c, "widget", False) for c in list(hub.conns)):
        hub.broadcast({"t": "widget-ukaz", "chat": chat})
        return True
    from . import appka
    if not (_url["url"] and appka.spustitelny()):
        return False
    appka.spust(_url["url"] + (f"&chat={chat}" if chat else ""))
    return True


# ── po přihlášení k počítači ─────────────────────────────────────────────────
def _prikaz():
    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "claude-hub.py")
    python = sys.executable
    if core.IS_WINDOWS:                     # bez okna konzole
        w = os.path.join(os.path.dirname(python), "pythonw.exe")
        python = w if os.path.isfile(w) else python
    return [python, launcher, "--widget"]


def po_prihlaseni(zapnout):
    if core.TEST_MODE:
        return
    if core.IS_WINDOWS:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            if zapnout:
                winreg.SetValueEx(k, "AladinWidget", 0, winreg.REG_SZ, subprocess.list2cmdline(_prikaz()))
            else:
                try:
                    winreg.DeleteValue(k, "AladinWidget")
                except FileNotFoundError:
                    pass
        return
    if core.IS_MAC:
        cesta = os.path.join(core.HOME, "Library", "LaunchAgents", f"com.github.itbrno.{JMENO}.plist")
        obsah = plistlib.dumps({"Label": f"com.github.itbrno.{JMENO}", "ProgramArguments": _prikaz(), "RunAtLoad": True})
    else:
        config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(core.HOME, ".config")
        cesta = os.path.join(config, "autostart", f"{JMENO}.desktop")
        obsah = ("[Desktop Entry]\nType=Application\nName=Aladin – widget na ploše\n"
                 f"Exec={shlex.join(_prikaz()).replace('%', '%%')}\nX-GNOME-Autostart-Delay=5\n").encode()
    if zapnout:
        os.makedirs(os.path.dirname(cesta), exist_ok=True)
        with open(cesta, "wb") as fh:
            fh.write(obsah)
    elif os.path.exists(cesta):
        os.remove(cesta)
