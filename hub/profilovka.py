"""
Profilovka — kolečko vlevo dole a v Nastavení → Účet.

Odkud se bere (první, co je):
  1. vlastní, vybraná v Aladinovi (`~/.claude/hub-profilovka`),
  2. na počítači obrázek uživatele ze systému (Linux ~/.face a AccountsService,
     macOS účet, Windows obrázek účtu),
  3. nic — ukážou se iniciály.

V prostoru na serveru žádný systémový obrázek není. Tam platí profilovka
uložená na bráně (gateway/profilovky.py): nastaví se buď přímo v prostoru, nebo
z počítače tlačítkem „Použít i na serveru“. Sama se nikam neposílá.

Obrázek ořezává a zmenšuje prohlížeč (hub/static/profilovka.js), sem dojde
hotový čtverec. Typ se pozná z obsahu, ne podle jména, a SVG se nebere.
"""
import base64
import binascii
import hashlib
import os
import shutil
import subprocess
import threading
import time

from . import core

MAX = 700 * 1024                 # vlastní obrázek (čtverec 512 px)
MAX_SYSTEM = 8 * 1024 * 1024     # obrázek ze systému se jen čte
SERVER_KAZDYCH = 60              # jak často se prostor zeptá brány na novější

_zamek = threading.Lock()
_system_cache = {"cas": 0.0, "data": None}
_server = {"cas": 0.0, "verze": None}


def typ(data):
    """MIME podle obsahu; None = není to obrázek, který bereme."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def verze(data):
    return hashlib.sha256(data).hexdigest()[:16] if data else ""


def z_base64(text):
    """Obrázek z požadavku. ValueError s větou pro člověka."""
    if not isinstance(text, str) or not text:
        raise ValueError("Chybí obrázek.")
    if text.startswith("data:"):
        text = text.partition(",")[2]
    if len(text) > MAX * 4 // 3 + 8:
        raise ValueError("Obrázek je moc velký.")
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Obrázek se nepovedlo přečíst.") from None
    if not typ(data):
        raise ValueError("Tohle není obrázek PNG, JPG ani WebP.")
    return data


def _prostor():
    return bool(core.CONFIG.get("gateway_user"))


def _soubor():
    return os.path.join(core.CLAUDE_DIR, "hub-profilovka")


def _cti(cesta, limit):
    try:
        if os.path.isfile(cesta) and 0 < os.path.getsize(cesta) <= limit:
            with open(cesta, "rb") as fh:
                data = fh.read()
            return data if typ(data) else None
    except OSError:
        pass
    return None


def _zapis(cesta, data, prava=0o600):
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    tmp = f"{cesta}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, prava)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, prava)
    os.replace(tmp, cesta)


# ── obrázek ze systému ────────────────────────────────────────────────────────
def _uzivatel():
    import getpass
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return ""


def _prikaz(*argv):
    kw = {"creationflags": 0x08000000} if core.IS_WINDOWS else {}
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=5, **kw)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def _system_linux():
    for cesta in (os.path.join(core.HOME, ".face"), os.path.join(core.HOME, ".face.icon"),
                  "/var/lib/AccountsService/icons/" + (_uzivatel() or "-")):
        data = _cti(cesta, MAX_SYSTEM)
        if data:
            return data
    return None


def _system_mac():
    kdo = "/Users/" + _uzivatel()
    out = _prikaz("dscl", ".", "-read", kdo, "JPEGPhoto").partition(":")[2]
    try:
        data = bytes.fromhex("".join(out.split()))
    except ValueError:
        data = b""
    if data and len(data) <= MAX_SYSTEM and typ(data):
        return data
    cesta = _prikaz("dscl", ".", "-read", kdo, "Picture").partition(":")[2].strip()
    return _cti(cesta, MAX_SYSTEM) if cesta else None


def _system_windows():
    sid = _prikaz("whoami", "/user", "/fo", "csv", "/nh").strip().rpartition(",")[2].strip('" \r\n')
    if not sid.startswith("S-1-"):
        return None
    try:
        import winreg
        klic = r"SOFTWARE\Microsoft\Windows\CurrentVersion\AccountPicture\Users" + "\\" + sid
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, klic) as k:
            for jmeno in ("Image448", "Image240", "Image192", "Image96"):
                try:
                    data = _cti(winreg.QueryValueEx(k, jmeno)[0], MAX_SYSTEM)
                except OSError:
                    continue
                if data:
                    return data
    except (ImportError, OSError):
        pass
    return None


def systemova():
    """Obrázek uživatele ze systému (bytes) nebo None. Pamatuje se 30 s."""
    if _prostor():
        return None
    with _zamek:
        if time.monotonic() - _system_cache["cas"] < 30 and _system_cache["cas"]:
            return _system_cache["data"]
    data = (_system_windows if core.IS_WINDOWS else _system_mac if core.IS_MAC else _system_linux)()
    with _zamek:
        _system_cache.update(cas=time.monotonic(), data=data)
    return data


def do_systemu():
    """Vlastní profilovku nastaví i v systému (přihlášení, plocha). Jen Linux."""
    if _prostor() or core.IS_WINDOWS or core.IS_MAC:
        raise ValueError("Tohle umím jen na Linuxu. Jinde ji změň v nastavení systému.")
    data = _cti(_soubor(), MAX)
    if not data:
        raise ValueError("Nejdřív si vyber vlastní profilovku.")
    face = os.path.join(core.HOME, ".face")
    zaloha = os.path.join(core.CLAUDE_DIR, "hub-profilovka-puvodni")
    if os.path.isfile(face) and not os.path.exists(zaloha):
        shutil.copyfile(face, zaloha)
    _zapis(face, data, 0o644)
    # Přihlašovací obrazovka čte AccountsService; změnit svůj obrázek smí každý.
    if not core.TEST_MODE and shutil.which("busctl"):
        _prikaz("busctl", "call", "org.freedesktop.Accounts", f"/org/freedesktop/Accounts/User{os.getuid()}",
                "org.freedesktop.Accounts.User", "SetIconFile", "s", face)
    with _zamek:
        _system_cache["cas"] = 0.0


# ── server ────────────────────────────────────────────────────────────────────
def _brana(payload=None, od=""):
    from . import synchronizace
    return synchronizace._volat("/gw/profilovka" + (f"?od={od}" if od else ""), payload)


def _dotahni():
    """V prostoru: vezme si z brány novější profilovku (nejvýš jednou za minutu)."""
    with _zamek:
        if _server["cas"] and time.monotonic() - _server["cas"] < SERVER_KAZDYCH:
            return
        _server["cas"] = time.monotonic()
    moje = _cti(_soubor(), MAX)
    odpoved, _err, _kod = _brana(od=verze(moje))
    if not isinstance(odpoved, dict) or "verze" not in odpoved:
        return                                    # starší brána — platí, co je v prostoru
    if odpoved.get("obr"):
        try:
            _zapis(_soubor(), z_base64(odpoved["obr"]))
        except ValueError:
            pass
    elif not odpoved["verze"] and moje:
        _smaz_soubor()


def na_server(data):
    """Pošle obrázek (nebo None = smazat) na bránu. Vrací chybu, nebo ""."""
    odpoved, err, _kod = _brana({"obr": base64.b64encode(data).decode("ascii") if data else ""})
    return "" if odpoved is not None and not odpoved.get("error") else (err or "Server obrázek nevzal.")


# ── co volá hub ───────────────────────────────────────────────────────────────
def _smaz_soubor():
    try:
        os.remove(_soubor())
    except FileNotFoundError:
        pass


def obrazek():
    """(bytes, zdroj) — zdroj „vlastni“, „system“ nebo "" (iniciály)."""
    data = _cti(_soubor(), MAX)
    if data:
        return data, "vlastni"
    data = systemova()
    return (data, "system") if data else (None, "")


def nastav(data):
    _zapis(_soubor(), data)
    if _prostor():
        na_server(data)


def smaz():
    _smaz_soubor()
    if _prostor():
        na_server(None)


def stav():
    if _prostor():
        try:
            _dotahni()
        except Exception as exc:                  # brána neodpovídá — platí, co tu je
            core.log_error("profilovka: brána", exc)
    data, zdroj = obrazek()
    prihlasen = bool(core.CONFIG.get("gw_token") and core.CONFIG.get("gw_server")) and not _prostor()
    return {"ok": True, "verze": verze(data), "zdroj": zdroj, "prostor": _prostor(),
            "system": bool(systemova()), "server": prihlasen,
            "umi_system": not (_prostor() or core.IS_WINDOWS or core.IS_MAC)}
