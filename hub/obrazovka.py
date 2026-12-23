"""
Vlastní obrazovka pro Aladina: pracuje na ní, i když je počítač zamčený.

Zamčený počítač nepustí na obrazovku nikoho — ani Aladina, a tak to má být.
Aladin proto dostane svoji: neviditelný displej (Xvfb) se správcem oken,
vlastní sběrnicí D-Bus a vlastním profilem prohlížeče. Otevírá na ní odkazy
i programy, kliká, píše a fotí. Zámek člověka se nemění ani neobchází, jeho
myš a okna zůstanou na pokoji.

Co je oddělené a proč:
* **D-Bus** — programy s jednou instancí (textový editor, správce souborů) by se
  přes společnou sběrnici otevřely na displeji člověka.
* **XDG_RUNTIME_DIR** — přístupnost (AT-SPI) a zámky; vedlejší účinek: programy
  na téhle obrazovce nehrají zvuk.
* **Profil prohlížeče** — běžící Chrome by si odkaz přetáhl do svého okna.
  Přihlášení člověka tu proto není; na přihlášené weby je vestavěný prohlížeč.

Spouští se až při prvním použití a po hodině klidu se zavře (`_hlidac`).
Jen Linux: na Windows a macOS nejde druhou obrazovku založit bez ovladače.
Ovládá se z příkazové řádky (`tools/obrazovka.py`) a z prostoru na serveru
(`hub/pocitac.py`, op `obrazovka`).
"""
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time

ROZMER = (1440, 900)
KLID_S = 3600                 # po hodině bez použití se zavře
SPRAVCI = (["xfwm4", "--compositor=off"], ["openbox"], ["metacity"], ["marco"], ["icewm"], ["twm"])
PROHLIZECE = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser",
              "microsoft-edge")
MAX_TEXT = 20000
# Znaky, které základní klávesnice nemá. Dostanou vlastní klávesy hned při startu:
# xdotool by si je mapoval až při psaní a programy by část z nich nestihly.
PISMENA = "áÁčČďĎéÉěĚíÍňŇóÓřŘšŠťŤúÚůŮýÝžŽľĽĺĹŕŔôÔäÄöÖüÜßẞąĄćĆęĘłŁńŃśŚźŹżŻ„“–—…€°§×•‚‘’”"
_KLAVESA = re.compile(r"[A-Za-z0-9_]+(\+[A-Za-z0-9_]+)*")


class ObrazovkaError(Exception):
    """Zpráva pro Clauda i pro člověka, česky."""


def _claude_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def slozka():
    return os.path.join(_claude_dir(), "hub-obrazovka")


def _stav_soubor():
    return os.path.join(slozka(), "stav.json")


def chybi():
    """Co na počítači chybí, aby obrazovka šla spustit (prázdné = nic)."""
    if not sys.platform.startswith("linux"):
        return ["Linux"]
    out = [balik for prog, balik in (("Xvfb", "xvfb"), ("dbus-daemon", "dbus"), ("xdotool", "xdotool"))
           if not shutil.which(prog)]
    if not (shutil.which("ffmpeg") or shutil.which("scrot") or shutil.which("import")):
        out.append("scrot")
    return out


def _over():
    ch = chybi()
    if ch == ["Linux"]:
        raise ObrazovkaError("Vlastní obrazovka pro Aladina jde zatím jen na Linuxu.")
    if ch:
        raise ObrazovkaError("Vlastní obrazovka potřebuje balíčky: sudo apt install " + " ".join(ch))


def _zije(pid):
    try:
        with open(f"/proc/{int(pid)}/stat", encoding="utf-8", errors="replace") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, ValueError, TypeError, IndexError):
        return False


def _je_hlidac(pid):
    """PID ze souboru smí patřit jen našemu hlídači — po restartu ho může mít cizí proces."""
    try:
        with open(f"/proc/{int(pid)}/cmdline", "rb") as fh:
            casti = fh.read().split(b"\0")
    except (OSError, ValueError, TypeError):
        return False
    return b"_hlidac" in casti and any(c.endswith(b"obrazovka.py") for c in casti)


def stav():
    """Údaje běžící obrazovky, nebo None."""
    try:
        with open(_stav_soubor(), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) and _je_hlidac(st.get("pid")) and _zije(st.get("pid")) else None


def prostredi(st):
    """Prostředí programů na obrazovce. Nastavení (HOME, ~/.config) je člověka."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("WAYLAND_DISPLAY", "SESSION_MANAGER", "DBUS_STARTER_ADDRESS", "DBUS_STARTER_BUS_TYPE",
                        "AT_SPI_BUS_ADDRESS", "GIO_LAUNCHED_DESKTOP_FILE", "DESKTOP_STARTUP_ID")}
    env.update(DISPLAY=st["displej"], XAUTHORITY=st["xauth"], XDG_RUNTIME_DIR=st["runtime"],
               DBUS_SESSION_BUS_ADDRESS=st["bus"], XDG_SESSION_TYPE="x11", GDK_BACKEND="x11",
               QT_QPA_PLATFORM="xcb", NO_AT_BRIDGE="0", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1",
               LIBGL_ALWAYS_SOFTWARE="1")
    return env


def _pouzito():
    try:
        os.utime(_stav_soubor())
    except OSError:
        pass


# ── hlídač: drží displej, sběrnici a správce oken ─────────────────────────────
def _xauth_soubor(path, cislo):
    """Zapíše cookie do Xauthority, ať se na displej nedostane jiný účet v počítači."""
    def kus(b):
        return len(b).to_bytes(2, "big") + b
    with open(path, "wb") as fh:
        os.fchmod(fh.fileno(), 0o600)
        cookie = secrets.token_bytes(16)
        for rodina, adresa in ((256, os.uname().nodename.encode()), (65535, b"")):
            fh.write(rodina.to_bytes(2, "big") + kus(adresa) + kus(str(cislo).encode())
                     + kus(b"MIT-MAGIC-COOKIE-1") + kus(cookie))


def _volny_displej():
    for n in range(70, 120):
        if not os.path.exists(f"/tmp/.X{n}-lock") and not os.path.exists(f"/tmp/.X11-unix/X{n}"):
            return n
    raise ObrazovkaError("Není volné číslo displeje.")


def _pridej_pismena(env):
    """PISMENA na volné klávesy (dvojice bez a s Shiftem). Bez xmodmap zůstane pomalejší psaní."""
    if not shutil.which("xmodmap"):
        return
    try:
        out = subprocess.run(["xmodmap", "-pke"], env=env, capture_output=True, text=True, timeout=10).stdout
        # Volných kláves je jen asi dvacet; multimediální (XF86…) tu nikdo nepotřebuje.
        # Co zbyde, zůstane prázdné — z toho si xdotool bere na emoji a cizí písma.
        media = re.findall(r"^keycode\s+(\d+) = XF86\w+", out, re.M)
        volne = media + re.findall(r"^keycode\s+(\d+) =\s*$", out, re.M)
        radky = [f"keycode {k} = U{ord(a):04X} U{ord(b):04X}"
                 for k, a, b in zip(volne, PISMENA[::2], PISMENA[1::2])]
        radky += [f"keycode {k} =" for k in media[len(PISMENA) // 2:]]
        subprocess.run(["xmodmap", "-"], env=env, input="\n".join(radky) + "\n", capture_output=True, text=True,
                       timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def hlidac(sirka, vyska):
    """Běží jako vlastní proces. Skončí po KLID_S bez použití, na SIGTERM, nebo když spadne displej."""
    zaklad = slozka()
    os.makedirs(zaklad, mode=0o700, exist_ok=True)
    behova = os.environ.get("XDG_RUNTIME_DIR") or zaklad
    runtime = os.path.join(behova, "aladin-obrazovka")
    shutil.rmtree(runtime, ignore_errors=True)
    os.makedirs(runtime, mode=0o700)
    n = _volny_displej()
    st = {"pid": os.getpid(), "displej": f":{n}", "xauth": os.path.join(runtime, "xauth"),
          "runtime": runtime, "bus": f"unix:path={runtime}/bus", "rozmer": [sirka, vyska], "od": time.time()}
    _xauth_soubor(st["xauth"], n)
    log = open(os.path.join(zaklad, "log.txt"), "wb")
    deti = []

    def pust(argv, **kw):
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **kw)
        deti.append(p)
        return p

    def uklid(*_):
        for p in reversed(deti):
            try:
                p.terminate()
            except OSError:
                pass
        # Programy otevřené na téhle obrazovce poznáme podle jejího XDG_RUNTIME_DIR.
        znak = f"XDG_RUNTIME_DIR={runtime}\0".encode()
        for pid in filter(str.isdigit, os.listdir("/proc")):
            if int(pid) == os.getpid():
                continue
            try:
                with open(f"/proc/{pid}/environ", "rb") as fh:
                    nas = znak in fh.read() + b"\0"
                if nas:
                    os.kill(int(pid), signal.SIGTERM)
            except OSError:
                continue
        try:
            os.remove(_stav_soubor())
        except OSError:
            pass
        time.sleep(0.5)                           # než programy doběhnou, vracely by složku zpátky
        shutil.rmtree(runtime, ignore_errors=True)
        os._exit(0)

    signal.signal(signal.SIGTERM, uklid)
    signal.signal(signal.SIGINT, uklid)
    x = pust(["Xvfb", st["displej"], "-screen", "0", f"{sirka}x{vyska}x24", "-auth", st["xauth"],
              "-nolisten", "tcp", "-noreset"])
    for _ in range(100):
        if os.path.exists(f"/tmp/.X11-unix/X{n}") or x.poll() is not None:
            break
        time.sleep(0.05)
    # Sběrnice a správce oken mají nastavení stranou: druhý xfconfd nad stejnými
    # soubory by člověku mohl přepsat vzhled. Programy samotné mají jeho nastavení.
    env = prostredi(st)
    env_wm = dict(env, XDG_CONFIG_HOME=os.path.join(zaklad, "config"))
    pust(["dbus-daemon", "--session", "--nofork", "--nopidfile", f"--address={st['bus']}"], env=env_wm)
    for _ in range(100):
        if os.path.exists(f"{runtime}/bus"):
            break
        time.sleep(0.05)
    _pridej_pismena(env)
    for argv in SPRAVCI:
        if shutil.which(argv[0]):
            pust(argv, env=env_wm)
            break
    tmp = _stav_soubor() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, _stav_soubor())
    while x.poll() is None:
        time.sleep(5)
        for p in deti:
            p.poll()                              # ať nezůstávají zombie
        try:
            if time.time() - os.path.getmtime(_stav_soubor()) > KLID_S:
                break
        except OSError:
            break
    uklid()


def _cli():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "obrazovka.py")


def spust(rozmer=ROZMER):
    """Vrátí údaje obrazovky; když neběží, pustí ji (~1 s)."""
    st = stav()
    if st:
        _pouzito()
        return st
    _over()
    os.makedirs(slozka(), mode=0o700, exist_ok=True)
    import fcntl
    with open(os.path.join(slozka(), "zamek"), "w") as zamek:
        fcntl.flock(zamek, fcntl.LOCK_EX)         # dva chaty naráz = jedna obrazovka
        st = stav()
        if st:
            return st
        subprocess.Popen([sys.executable, _cli(), "_hlidac", str(rozmer[0]), str(rozmer[1])],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
        for _ in range(120):
            st = stav()
            if st:
                break
            time.sleep(0.1)
    if not st:
        raise ObrazovkaError(f"Obrazovka se nespustila (záznam: {os.path.join(slozka(), 'log.txt')}).")
    for _ in range(40):                           # než správce oken převezme displej
        if _xdo(st, "getdisplaygeometry", tise=True)[0] == 0:
            break
        time.sleep(0.1)
    return st


def zavri():
    st = stav()
    if not st:
        return False
    os.kill(int(st["pid"]), signal.SIGTERM)
    for _ in range(50):
        if not _zije(st["pid"]):
            break
        time.sleep(0.1)
    return True


# ── práce na obrazovce ────────────────────────────────────────────────────────
def _xdo(st, *argv, tise=False, vstup=None):
    try:
        r = subprocess.run(["xdotool", *map(str, argv)], env=prostredi(st), input=vstup,
                           capture_output=True, text=True, timeout=60 if vstup is None else 60 + len(vstup) * 0.15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if tise:
            return 1, ""
        raise ObrazovkaError(f"Ovládání obrazovky selhalo: {exc}") from None
    if r.returncode and not tise:
        raise ObrazovkaError("Ovládání obrazovky selhalo: " + (r.stderr.strip() or f"kód {r.returncode}"))
    return r.returncode, r.stdout


def _prohlizec():
    for p in PROHLIZECE:
        if shutil.which(p):
            return shutil.which(p)
    raise ObrazovkaError("Na počítači není Chrome ani Chromium.")


def pust_program(argv, st=None):
    st = st or spust()
    if not argv or not shutil.which(argv[0]):
        raise ObrazovkaError(f"Program „{argv[0] if argv else ''}“ na počítači není.")
    env = prostredi(st)
    with open(os.path.join(slozka(), "programy.txt"), "ab") as log:
        p = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             start_new_session=True, cwd=os.path.expanduser("~"))
    return p.pid


def otevri(co):
    """Adresa http(s) nebo HTML → prohlížeč, jiný soubor či složka → výchozí program."""
    co = str(co or "").strip()
    st = spust()
    pred = {o["id"] for o in okna(st)}
    web = bool(re.match(r"^https?://", co, re.I))
    if not web:
        if re.match(r"^[a-z][a-z0-9+.-]*:", co, re.I):
            raise ObrazovkaError("Otevřít jde jen adresa http(s) nebo soubor či složka.")
        co = os.path.abspath(os.path.expanduser(co))
        if not os.path.exists(co):
            raise ObrazovkaError(f"{co} na počítači není.")
    if web or co.lower().endswith((".html", ".htm", ".svg")):
        s, v = st["rozmer"]
        pust_program([_prohlizec(), f"--user-data-dir={os.path.join(slozka(), 'prohlizec')}", "--no-first-run",
                      "--no-default-browser-check", "--force-renderer-accessibility", "--password-store=basic", "--disable-features=Translate",
                      "--disable-session-crashed-bubble", "--window-position=0,0", f"--window-size={s},{v}",
                      co if web else "file://" + co], st)
    else:
        pust_program(["xdg-open", co], st)
    for _ in range(75):                           # nejdéle 15 s na nové okno (nový tab okno nepřidá)
        time.sleep(0.2)
        ted = okna(st)
        if any(o["id"] not in pred for o in ted) or (web and pred and _ > 10):
            break
    time.sleep(0.8)
    return {"opened": co, "okna": okna(st)}


def okna(st=None):
    st = st or stav()
    if not st:
        return []
    kod, out = _xdo(st, "search", "--onlyvisible", "--name", ".+", tise=True)
    ven = []
    for wid in out.split() if kod == 0 else []:
        jmeno = _xdo(st, "getwindowname", wid, tise=True)[1].strip()
        geo = dict(r.split("=", 1) for r in _xdo(st, "getwindowgeometry", "--shell", wid, tise=True)[1].split()
                   if "=" in r)
        if jmeno and int(geo.get("WIDTH", 0)) > 20 and jmeno not in ("xfwm4", "Xfwm4"):
            ven.append({"id": wid, "nazev": jmeno[:120],
                        "box": [int(geo.get(k, 0)) for k in ("X", "Y", "WIDTH", "HEIGHT")]})
    return ven


def snimek(cesta=""):
    """PNG obrazovky (i s kurzorem) → cesta k souboru."""
    st = spust()
    cesta = os.path.abspath(os.path.expanduser(cesta)) if cesta else \
        os.path.join(slozka(), "snimek.png")
    s, v = st["rozmer"]
    pokusy = [["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-video_size", f"{s}x{v}",
               "-i", st["displej"], "-frames:v", "1", cesta],
              ["scrot", "-o", "-p", cesta], ["import", "-window", "root", cesta]]
    chyba = ""
    for argv in pokusy:
        if not shutil.which(argv[0]):
            continue
        r = subprocess.run(argv, env=prostredi(st), capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
        if r.returncode == 0 and os.path.isfile(cesta):
            return cesta
        chyba = r.stderr.strip()
    raise ObrazovkaError("Snímek obrazovky se nepovedl" + (f": {chyba}" if chyba else "."))


def _bod(st, x, y):
    try:
        x, y = int(x), int(y)
    except (TypeError, ValueError):
        raise ObrazovkaError("Chybí souřadnice x a y.") from None
    if not (0 <= x < st["rozmer"][0] and 0 <= y < st["rozmer"][1]):
        raise ObrazovkaError(f"Bod {x},{y} je mimo obrazovku {st['rozmer'][0]}×{st['rozmer'][1]}.")
    return x, y


def klik(x, y, tlacitko=1, krat=1):
    st = spust()
    x, y = _bod(st, x, y)
    _xdo(st, "mousemove", "--sync", x, y, "click", "--repeat", max(1, min(3, int(krat))), "--delay", 80,
         max(1, min(3, int(tlacitko))))
    return {"clicked": f"{x},{y}"}


def rolovat(kolik, x=None, y=None):
    """Kladné číslo dolů, záporné nahoru (zoubky kolečka)."""
    st = spust()
    kolik = max(-50, min(50, int(kolik)))
    if x is not None and y is not None:
        _xdo(st, "mousemove", "--sync", *_bod(st, x, y))
    if kolik:
        _xdo(st, "click", "--repeat", abs(kolik), "--delay", 30, 5 if kolik > 0 else 4)
    return {"scrolled": kolik}


def _zaostri(st):
    """Klávesy jdou oknu, které má zaostření. Nové okno ho od správce oken dostat
    nemusí (čerstvě spuštěná obrazovka) — pak se zaostří to nejnovější."""
    kod, out = _xdo(st, "getactivewindow", tise=True)
    videt = [o["id"] for o in okna(st)]
    if kod == 0 and out.strip() in videt:
        return
    if not videt:
        raise ObrazovkaError("Na obrazovce není žádné okno, do kterého psát.")
    _xdo(st, "windowactivate", "--sync", videt[-1], tise=True)
    time.sleep(0.15)


def psat(text):
    """Napíše text tam, kde je kurzor (nejdřív do pole klikni)."""
    text = str(text if text is not None else "")
    if not text or len(text) > MAX_TEXT:
        raise ObrazovkaError("Chybí text, nebo je moc dlouhý.")
    st = spust()
    _zaostri(st)
    # Emoji a jiná písma si xdotool mapuje za běhu — programům se musí nechat čas.
    cizi = any(ord(z) > 126 and (z not in PISMENA or not shutil.which("xmodmap")) for z in text)
    _xdo(st, "type", "--delay", 60 if cizi else 12, "--file", "-", vstup=text)
    return {"typed": len(text)}


def klavesa(kombinace):
    kombinace = str(kombinace or "").strip()
    if not _KLAVESA.fullmatch(kombinace):
        raise ObrazovkaError("Klávesu zadej jako Return, Tab, ctrl+s, alt+F4…")
    st = spust()
    _zaostri(st)
    _xdo(st, "key", "--clearmodifiers", kombinace)
    return {"key": kombinace}


def ui(fn, args):
    """Prvky podle názvu (hub/atspi.py) na téhle obrazovce: `op_list`, `op_click`, `op_type`.
    Vlastní proces — přístupnost se v procesu připojí jen k jedné sběrnici."""
    st = spust()
    r = subprocess.run([sys.executable, _cli(), "_ui", fn], env=prostredi(st), input=json.dumps(args),
                       capture_output=True, text=True, timeout=90)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise ObrazovkaError("Prvky na obrazovce se nepodařilo přečíst: " + r.stderr.strip()[-300:]) from None
    if out.get("chyba"):
        raise ObrazovkaError(out["chyba"])
    return out


def zamceno():
    """Je obrazovka člověka zamčená? None = nevíme. (LightDM zamyká přepnutím na jinou relaci.)"""
    if not sys.platform.startswith("linux"):
        return None
    try:
        out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True,
                             timeout=5).stdout
        me = str(os.getuid())
        for radek in out.splitlines():
            p = radek.split()
            if len(p) < 2 or p[1] != me:
                continue
            v = dict(r.split("=", 1) for r in subprocess.run(
                ["loginctl", "show-session", p[0], "-p", "Type", "-p", "Class", "-p", "Active", "-p", "LockedHint"],
                capture_output=True, text=True, timeout=5).stdout.splitlines() if "=" in r)
            if v.get("Class") == "user" and v.get("Type") in ("x11", "wayland"):
                return v.get("LockedHint") == "yes" or v.get("Active") == "no"
    except (OSError, subprocess.SubprocessError):
        pass
    return None


# ── okna člověka při zamčeném počítači ────────────────────────────────────────
def prostredi_uzivatele():
    """Prostředí jeho plochy. Chat je v něm mít nemusí (spuštěný ze služby)."""
    env = dict(os.environ)
    if not env.get("DISPLAY") or not env.get("DBUS_SESSION_BUS_ADDRESS"):
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")
        try:
            out = subprocess.run(["systemctl", "--user", "show-environment"], env=env, capture_output=True,
                                 text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for radek in out.splitlines():
            k, _, v = radek.partition("=")
            if k in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY"):
                env.setdefault(k, v)
    return env


def _pomocnik(fn, args, env):
    """Práce s okny přes GTK ve vlastním procesu (jeden proces = jeden displej)."""
    r = subprocess.run([sys.executable, _cli(), "_okna", fn], env=env, input=json.dumps(args),
                       capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise ObrazovkaError("Okna se nepodařilo přečíst: " + r.stderr.strip()[-300:]) from None
    if out.get("chyba"):
        raise ObrazovkaError(out["chyba"])
    return out


def okna_uzivatele():
    """Názvy oken na ploše člověka — jdou přečíst i pod zámkem."""
    return _pomocnik("seznam", {}, prostredi_uzivatele())["okna"]


def snimek_okna(nazev="", cesta=""):
    """Obsah jednoho okna z plochy člověka, i když je zamčená nebo okno zakryté.
    (Pod zámkem je snímek celé obrazovky černý, okna si ale obraz drží.)"""
    cesta = os.path.abspath(os.path.expanduser(cesta)) if cesta else os.path.join(slozka(), "okno.png")
    os.makedirs(slozka(), mode=0o700, exist_ok=True)
    return _pomocnik("snimek", {"nazev": nazev, "cesta": cesta}, prostredi_uzivatele())


def okna_gtk(fn, args):
    """Běží v pomocném procesu (tools/obrazovka.py _okna)."""
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkX11", "3.0")
        from gi.repository import Gdk, GdkX11
    except (ImportError, ValueError):
        return {"chyba": "Chybí balíček python3-gi a gir1.2-gtk-3.0."}
    displej = Gdk.Display.get_default()
    if displej is None or not isinstance(displej, GdkX11.X11Display):
        return {"chyba": "Okna člověka jde číst jen na ploše X11."}

    try:
        for seznam_oken in ("_NET_CLIENT_LIST_STACKING", "_NET_CLIENT_LIST"):
            r = subprocess.run(["xprop", "-root", seznam_oken], capture_output=True, text=True, timeout=5)
            ids = [int(x, 16) for x in re.findall(r"0x[0-9a-f]+", r.stdout)]
            if ids:
                break
    except (OSError, subprocess.SubprocessError):
        return {"chyba": "Chybí program xprop (balíček x11-utils)."}
    seznam = []
    for wid in reversed(ids):                     # nejvýš položené první
        r = subprocess.run(["xprop", "-id", hex(wid), "_NET_WM_NAME", "WM_CLASS"], capture_output=True, text=True,
                           timeout=5).stdout
        m = re.search(r'_NET_WM_NAME.*?= "(.*)"', r)
        t = re.search(r'WM_CLASS.*?= .*"(.*)"', r)
        seznam.append({"id": wid, "nazev": m.group(1) if m else "", "program": t.group(1) if t else ""})
    if fn == "seznam":
        return {"okna": seznam}
    hledane = str(args.get("nazev") or "").strip().lower()
    vyber = [o for o in seznam if not hledane or hledane in o["nazev"].lower() or hledane in o["program"].lower()]
    if not vyber:
        return {"chyba": f"Okno „{args.get('nazev')}“ na ploše není. Otevřená: "
                         + ", ".join(o["nazev"] for o in seznam)[:400]}
    o = vyber[0]
    w = GdkX11.X11Window.foreign_new_for_display(displej, o["id"])
    obraz = w and Gdk.pixbuf_get_from_window(w, 0, 0, w.get_width(), w.get_height())
    if not obraz:
        return {"chyba": f"Okno „{o['nazev']}“ je schované (minimalizované), nemá co ukázat."}
    obraz.savev(args["cesta"], "png", [], [])
    return {"okno": o["nazev"], "snimek": args["cesta"]}


def proved(args):
    """Jedna akce z prostoru na serveru (hub/pocitac.py): {"akce": …} → výsledek."""
    akce = str(args.get("akce") or "")
    if akce == "otevrit":
        out = otevri(args.get("co"))
    elif akce == "klik":
        if args.get("x") is None:
            out = ui("op_click", {"name": args.get("nazev") or "", "role": args.get("role") or "",
                                  "app": args.get("aplikace") or "", "index": args.get("cislo")})
        else:
            out = klik(args.get("x"), args.get("y"), args.get("tlacitko") or 1, args.get("krat") or 1)
    elif akce == "psat":
        out = psat(args.get("text"))
    elif akce == "klavesa":
        out = klavesa(args.get("klavesa"))
    elif akce == "rolovat":
        out = rolovat(args.get("kolik") or 5, args.get("x"), args.get("y"))
    elif akce == "prvky":
        return ui("op_list", {"app": args.get("aplikace") or "", "limit": args.get("limit") or 80})
    elif akce == "okna_uzivatele":
        return {"okna": okna_uzivatele(), "zamceno": zamceno()}
    elif akce == "okno_uzivatele":
        return snimek_okna(args.get("nazev") or "")
    elif akce == "zavrit":
        return {"zavreno": zavri()}
    elif akce == "snimek":
        out = {}
    else:
        raise ObrazovkaError("Neznámá akce obrazovky.")
    time.sleep(0.5)                               # ať je na snímku výsledek
    return {**out, "okna": okna(), "snimek": snimek()}
