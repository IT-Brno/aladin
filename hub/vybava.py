"""
Výbava počítače: co Aladin na tomhle PC potřebuje a jak to doinstalovat.

Do 2.153.0 to všechno stahovala instalačka ke stažení hned po spuštění — Git,
Claude Code, Node, Obsidian, gh, prohlížeč pro Clauda i další AI agenty. Klidně
45 minut výpisu, a to dřív, než si člověk vybral, jestli Aladina chce vůbec na
počítači, nebo jen jako okno do serveru. Teď instalačka nainstaluje jen appku
(`install.sh --core`, `install.ps1 -Core`) a tohle je krok „Počítač“ v průvodci
a v Nastavení:

* seznam toho, co appka potřebuje, a u každé věci jestli tu je,
* tlačítko Nainstalovat (běží na pozadí, průběh je vidět),
* a když to samo nejde (chce heslo správce, chybí winget, brew…), příkaz ke
  zkopírování s návodem, kam ho vložit.

Co je „povinné“ (bez čeho se neotevře chat), se počítá podle systému: Claude
Code všude, na Windows i Git for Windows (dodává bash, na kterém tab běží).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import agents, core

PLATFORM = agents.platform_key()          # windows | mac | linux
_NO_WINDOW = 0x08000000 if core.IS_WINDOWS else 0
TIMEOUT = 30 * 60
MAX_LINES = 300

_LOCK = threading.Lock()
# Jedna instalace naráz: winget i apt drží zámek a dvě vedle sebe by si šláply.
JOB = {"id": "", "running": False, "ok": None, "lines": [], "error": "", "start": 0.0, "konec": 0.0}

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


# ── kde co hledat ────────────────────────────────────────────────────────────
def _env(name, default=""):
    return os.environ.get(name) or default


def _first_file(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return ""


def _which(name, extra=()):
    found = shutil.which(name)
    if found:
        return found
    dirs = list(extra) + agents.extra_bin_dirs()
    names = (name + ".exe", name + ".cmd", name) if core.IS_WINDOWS else (name,)
    return _first_file(os.path.join(d, n) for d in dirs for n in names)


def _node_dirs():
    if core.IS_WINDOWS:
        return [os.path.join(_env("ProgramFiles", r"C:\Program Files"), "nodejs"),
                os.path.join(_env("LOCALAPPDATA"), "Programs", "nodejs"),
                os.path.join(_env("APPDATA"), "npm")]
    return [os.path.join(core.HOME, ".local", "bin"), "/opt/homebrew/bin", "/usr/local/bin"]


def node_path():
    return _which("node", _node_dirs())


def node_major(path=None):
    path = path or node_path()
    if not path:
        return 0
    try:
        r = subprocess.run([path, "-v"], capture_output=True, text=True, timeout=8,
                           creationflags=_NO_WINDOW)
        m = re.match(r"v(\d+)", (r.stdout or "").strip())
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def gh_path():
    extra = []
    if core.IS_WINDOWS:
        extra = [os.path.join(_env("ProgramFiles", r"C:\Program Files"), "GitHub CLI")]
    return _which("gh", extra)


def claude_path():
    spec = agents.resolve("claude", core._agents_extra()) or agents.CATALOG["claude"]
    return agents.which(spec)


def mac_git_ok():
    """Na Macu je /usr/bin/git jen zástupce, který bez Command Line Tools
    vyskočí s dialogem. Skutečný git = nástroje Xcode nebo git z brew."""
    if _first_file(["/opt/homebrew/bin/git", "/usr/local/bin/git"]):
        return True
    try:
        return subprocess.run(["xcode-select", "-p"], capture_output=True,
                              timeout=5).returncode == 0
    except Exception:
        return False


def prohlizec_ok():
    """Prohlížeč pro Clauda = Playwright MCP zaregistrovaný přes náš most."""
    for path in (core.CLAUDE_DIR.rstrip("/\\") + ".json",
                 os.path.join(core.CLAUDE_DIR, ".claude.json")):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                entry = (json.load(fh).get("mcpServers") or {}).get("playwright")
        except (OSError, ValueError):
            continue
        if not entry:
            return False
        args = " ".join(str(a) for a in (entry.get("args") or []))
        return "playwright_bridge" in args or "--user-data-dir" in args
    return False


def schranka_ok():
    return any(shutil.which(n) for n in ("wl-copy", "xclip", "xsel"))


def _pkg_manager():
    for name in ("apt", "dnf", "pacman", "zypper"):
        if shutil.which(name):
            return name
    return ""


def _sudo_install(pkgs):
    """Příkaz k ručnímu vložení do terminálu (chce heslo, proto ne tlačítkem)."""
    pm = _pkg_manager()
    if pm == "apt":
        return "sudo apt install -y " + pkgs
    if pm == "dnf":
        return "sudo dnf install -y " + pkgs
    if pm == "pacman":
        return "sudo pacman -S --noconfirm " + pkgs.replace(" gh", " github-cli")
    if pm == "zypper":
        return "sudo zypper install -y " + pkgs
    return ""


def _winget(pkg_id):
    return (f"winget install --id {pkg_id} -e --source winget "
            "--accept-package-agreements --accept-source-agreements")


# ── seznam ───────────────────────────────────────────────────────────────────
KDE = {
    "windows": {
        "kde": "PowerShell",
        "kroky": ["Klikni na Start (logo Windows) a napiš PowerShell.",
                  "Otevři Windows PowerShell (správce není potřeba).",
                  "Vlož příkaz pravým tlačítkem myši a stiskni Enter.",
                  "Až doběhne, vrať se sem a klikni na Zkontrolovat znovu."],
    },
    "mac": {
        "kde": "Terminál",
        "kroky": ["Stiskni ⌘ + mezerník, napiš Terminál a stiskni Enter.",
                  "Vlož příkaz (⌘ + V) a stiskni Enter. Když se zeptá na heslo, "
                  "napiš heslo k Macu (při psaní není vidět) a Enter.",
                  "Až doběhne, vrať se sem a klikni na Zkontrolovat znovu."],
    },
    "linux": {
        "kde": "Terminál",
        "kroky": ["Otevři Terminál (Ctrl + Alt + T).",
                  "Vlož příkaz (Ctrl + Shift + V) a stiskni Enter. Když se zeptá "
                  "na heslo, napiš svoje heslo k počítači (při psaní není vidět) a Enter.",
                  "Až doběhne, vrať se sem a klikni na Zkontrolovat znovu."],
    },
}


def _polozka(id_, nazev, proc, ok, povinne=False, auto="", rucne="", odkaz="",
             detail="", potrebuje=None, dev=False):
    """Jeden řádek seznamu. `auto` = příkaz pro tlačítko Nainstalovat (běží
    bez okna, bez hesla), `rucne` = příkaz pro člověka do terminálu."""
    # Cesta k souboru člověku nic neřekne — ukáže se jen po najetí myší.
    cesta = detail if detail and (os.sep in detail or "/" in detail) else ""
    if cesta:
        detail = "nainstalovaný"
    return {"id": id_, "nazev": nazev, "proc": proc, "ok": bool(ok),
            "povinne": povinne, "detail": detail if ok else "", "cesta": cesta if ok else "",
            "auto": auto, "rucne": rucne, "odkaz": odkaz,
            "potrebuje": potrebuje or [], "dev": dev}


def seznam():
    """Všechno, co appka na tomhle počítači umí využít, i se stavem."""
    win, mac = PLATFORM == "windows", PLATFORM == "mac"
    winget = bool(shutil.which("winget")) if win else False
    brew = _first_file(["/opt/homebrew/bin/brew", "/usr/local/bin/brew"]) if mac else ""
    out = []

    # Git — na Windows povinný (bash pro taby), jinde kvůli skillům a projektům.
    if win:
        bash = core.find_bash()
        out.append(_polozka(
            "git", "Git for Windows",
            "Bez něj se neotevře žádný chat — dodává příkazovou řádku, na které Claude běží.",
            bash, povinne=True, auto=_winget("Git.Git") + " --silent" if winget else "",
            rucne=_winget("Git.Git"), odkaz="https://git-scm.com/download/win", detail=bash))
    elif mac:
        out.append(_polozka(
            "git", "Git (nástroje Xcode)",
            "Stahování skillů a verze projektů. Otevře se okno od Applu, klikni na Instalovat.",
            mac_git_ok(), auto=f"{brew} install git" if brew else "",
            rucne="xcode-select --install", odkaz="https://git-scm.com/download/mac",
            detail=shutil.which("git") or "", dev=True))
    else:
        out.append(_polozka(
            "git", "Git", "Stahování skillů a verze projektů.",
            shutil.which("git"), rucne=_sudo_install("git"),
            odkaz="https://git-scm.com/download/linux", detail=shutil.which("git") or "", dev=True))

    # Claude Code — povinný všude, instalátor od Anthropicu jde bez správce.
    cp = claude_path()
    if win:
        cc = "irm https://claude.ai/install.ps1 | iex"
    else:
        cc = "curl -fsSL https://claude.ai/install.sh | bash"
    out.append(_polozka(
        "claude", "Claude Code", "Samotný Claude, se kterým v chatu mluvíš.",
        cp, povinne=True, auto=cc, rucne=cc, detail=cp))

    # Node.js — prohlížeč pro Clauda a napojení přes npx.
    np_ = node_path()
    major = node_major(np_) if np_ else 0
    if win:
        n_auto = _winget("OpenJS.NodeJS.LTS") + " --silent" if winget else ""
        n_ruc = _winget("OpenJS.NodeJS.LTS")
    elif mac:
        n_auto = f"{brew} install node" if brew else ""
        n_ruc = "brew install node" if brew else ""
    else:
        script = _tool("node_user.sh")
        n_auto = f'bash "{script}"' if script else ""
        n_ruc = ""
    out.append(_polozka(
        "node", "Node.js",
        "Potřebuje ho prohlížeč pro Clauda a část napojení na služby.",
        major >= 20, auto=n_auto, rucne=n_ruc, odkaz="https://nodejs.org/cs/download",
        detail=f"verze {major}" if np_ else ""))

    # Prohlížeč pro Clauda — Playwright MCP přes most, ~190 MB poprvé.
    out.append(_polozka(
        "prohlizec", "Prohlížeč pro Clauda",
        "Claude si sám otevře web, klikne, vyplní formulář nebo udělá snímek. Stáhne ~190 MB.",
        prohlizec_ok(), auto="(vestavěné)", potrebuje=["claude", "node"],
        detail="zaregistrovaný"))

    # Obsidian — paměť (vývojářský režim).
    has_obs = core._has_obsidian()
    core._HAS_OBSIDIAN[0], core._HAS_OBSIDIAN[1] = time.monotonic(), has_obs
    if win:
        o_auto = _winget("Obsidian.Obsidian") + " --silent" if winget else ""
        o_ruc = _winget("Obsidian.Obsidian")
    elif mac:
        o_auto = f"{brew} install --cask obsidian" if brew else ""
        o_ruc = "brew install --cask obsidian" if brew else ""
    else:
        fp = "flatpak install -y --user flathub md.obsidian.Obsidian"
        o_auto = ("flatpak remote-add --if-not-exists --user flathub "
                  "https://flathub.org/repo/flathub.flatpakrepo && " + fp) if shutil.which("flatpak") else ""
        o_ruc = ""
    out.append(_polozka(
        "obsidian", "Obsidian", "Poznámky, ve kterých žije paměť (/save, /learn, /project).",
        has_obs, auto=o_auto, rucne=o_ruc, odkaz="https://obsidian.md/download",
        detail="nainstalovaný", dev=True))

    # GitHub CLI — klonování a push (vývojářský režim).
    gp = gh_path()
    if win:
        g_auto, g_ruc = (_winget("GitHub.cli") + " --silent" if winget else ""), _winget("GitHub.cli")
    elif mac:
        g_auto, g_ruc = (f"{brew} install gh" if brew else ""), ("brew install gh" if brew else "")
    else:
        g_auto, g_ruc = "", _sudo_install("gh")
    out.append(_polozka(
        "gh", "GitHub CLI", "Stahování a nahrávání projektů na GitHub (/push).",
        gp, auto=g_auto, rucne=g_ruc, odkaz="https://cli.github.com", detail=gp, dev=True))

    # Linux: nástroj na schránku — bez něj v chatu nejde kopírovat.
    if PLATFORM == "linux":
        out.append(_polozka(
            "schranka", "Schránka (wl-clipboard / xclip)",
            "Kopírování a vkládání v chatu.", schranka_ok(),
            rucne=_sudo_install("wl-clipboard xclip"), detail="nainstalovaná"))

    for p in out:
        # Tlačítko jen když jde nainstalovat i to, na čem položka stojí.
        chybi = [q for q in p["potrebuje"] if not next((x["ok"] for x in out if x["id"] == q), True)]
        p["ceka_na"] = chybi
    return out


def stav():
    with _LOCK:
        job = dict(JOB, lines=list(JOB["lines"]))
    job["trva"] = int((job["konec"] or time.time()) - job["start"]) if job["start"] else 0
    return {"polozky": seznam(), "platforma": PLATFORM, "job": job,
            "kde": KDE[PLATFORM]["kde"], "kroky": KDE[PLATFORM]["kroky"]}


# ── instalace ────────────────────────────────────────────────────────────────
def _tool(name):
    """Skript z tools/: z nainstalované appky, jinak vedle tohohle zdroje."""
    for base in (os.path.join(core.CLAUDE_DIR, "tools"),
                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")):
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return path
    return ""


def _python():
    """Python pro most prohlížeče: na Windows python.exe, ne pythonw.exe."""
    exe = sys.executable or "python3"
    folder, name = os.path.split(exe)
    if name.lower() == "pythonw.exe" and os.path.isfile(os.path.join(folder, "python.exe")):
        return os.path.join(folder, "python.exe")
    return exe


def _add(line):
    line = _ANSI.sub("", line).rstrip()
    if not line.strip():
        return
    with _LOCK:
        JOB["lines"].append(line[:500])
        if len(JOB["lines"]) > MAX_LINES:
            del JOB["lines"][:len(JOB["lines"]) - MAX_LINES]


def _shell(command):
    if core.IS_WINDOWS:
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
    return ["bash", "-lc", command]


def _spust(argv, deadline):
    """Pustí příkaz, výstup po řádcích do JOB. Vrací návratový kód."""
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
              "stderr": subprocess.STDOUT, "env": _env_pro_instalaci(), "cwd": core.HOME}
    if core.IS_WINDOWS:
        kwargs["creationflags"] = _NO_WINDOW
    else:
        # Bez terminálu: sudo se nemá kde ptát a skončí hned, místo aby viselo.
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(argv, **kwargs)
    for raw in iter(proc.stdout.readline, b""):
        _add(raw.decode("utf-8", "replace"))
        if time.time() > deadline:
            proc.kill()
            raise TimeoutError("Instalace trvala moc dlouho.")
    return proc.wait()


def _env_pro_instalaci():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    return env


def obnov_path():
    """Po instalaci najít nové programy bez restartu appky.

    winget zapíše novou cestu do registru, ale běžící proces ji nevidí; na
    Linuxu a Macu přibude ~/.local/bin nebo brew. Pak se přepočítá bash a git
    (taby je čtou z core.BASH)."""
    parts = []
    if core.IS_WINDOWS:
        try:
            import winreg
            for root, key in ((winreg.HKEY_LOCAL_MACHINE,
                               r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                              (winreg.HKEY_CURRENT_USER, "Environment")):
                try:
                    with winreg.OpenKey(root, key) as k:
                        value, _ = winreg.QueryValueEx(k, "Path")
                        parts += [os.path.expandvars(p) for p in str(value).split(";") if p]
                except OSError:
                    continue
        except ImportError:
            pass
    parts += agents.extra_bin_dirs()
    current = os.environ.get("PATH", "").split(os.pathsep)
    for p in parts:
        if p and p not in current and os.path.isdir(p):
            current.append(p)
    os.environ["PATH"] = os.pathsep.join(current)
    core.BASH = core.find_bash()
    core.GIT = core.find_git()


def zapis_do_path(slozka):
    """Windows: složku natrvalo do PATH člověka, ať program najde i PowerShell.

    Instalátor Claude Code uloží claude.exe do ~/.local/bin a PATH jen doporučí
    upravit ručně — příkaz `claude` pak v žádném terminálu nejde, i když Aladin
    hlásí, že je nainstalovaný. Typ hodnoty (%PROMĚNNÉ%) zůstává, nic se nemaže."""
    try:
        import winreg
    except ImportError:
        return False
    cil = os.path.normcase(os.path.normpath(slozka))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                value, typ = winreg.QueryValueEx(k, "Path")
            except FileNotFoundError:
                value, typ = "", winreg.REG_EXPAND_SZ
            casti = [p for p in str(value).split(";") if p.strip()]
            if any(os.path.normcase(os.path.normpath(os.path.expandvars(p))) == cil for p in casti):
                return False
            winreg.SetValueEx(k, "Path", 0, typ, ";".join(casti + [slozka]))
    except OSError as exc:
        core.log_error("PATH se nepodařilo doplnit", exc)
        return False
    try:                                  # nové terminály ať změnu vidí hned, ne až po odhlášení
        import ctypes
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 2000, None)
    except (AttributeError, OSError):
        pass
    return True


def _prohlizec(deadline):
    """Playwright MCP přes most — totéž, co dřív dělala instalačka (sekce 8/11)."""
    claude = claude_path()
    if not claude:
        raise RuntimeError("Nejdřív je potřeba Claude Code.")
    if node_major() < 20:
        raise RuntimeError("Nejdřív je potřeba Node.js 20 nebo novější.")
    py = _python()
    bridge, profil = _tool("playwright_bridge.py"), _tool("playwright_profile.py")
    if not bridge or not profil:
        raise RuntimeError("V appce chybí most prohlížeče — přeinstaluj Aladina.")
    _add("připravuju profil prohlížeče…")
    _spust([py, profil, "--claude-dir", core.CLAUDE_DIR], deadline)
    _add("registruju prohlížeč v Claude Code…")
    _spust([claude, "mcp", "remove", "playwright", "-s", "user"], deadline)
    if _spust([claude, "mcp", "add", "playwright", "-s", "user", "--", py, bridge], deadline) != 0:
        raise RuntimeError("Claude Code prohlížeč nezaregistroval.")
    _add("stahuju prohlížeč (~190 MB poprvé)…")
    if _spust([py, bridge, "--install"], deadline) != 0:
        raise RuntimeError("Prohlížeč se nestáhl — zkus to znovu, nebo zkontroluj připojení.")
    return 0


def _job(pid, command):
    deadline = time.time() + TIMEOUT
    ok, error = False, ""
    try:
        if pid == "prohlizec":
            code = _prohlizec(deadline)
        else:
            _add("$ " + command)
            code = _spust(_shell(command), deadline)
        obnov_path()
        hotovo = next((p for p in seznam() if p["id"] == pid), None)
        ok = code == 0 and bool(hotovo and hotovo["ok"])
        if ok and pid == "claude" and core.IS_WINDOWS:
            zapis_do_path(os.path.dirname(claude_path()))
        if not ok:
            error = ("Instalace doběhla, ale program zatím nevidím." if code == 0
                     else f"Instalace skončila chybou (kód {code}).")
    except Exception as exc:
        error = str(exc) or exc.__class__.__name__
    with _LOCK:
        JOB.update(running=False, ok=ok, error=error, konec=time.time())
    core.log(f"výbava: {pid} {'ok' if ok else error}")


def instaluj(pid):
    polozka = next((p for p in seznam() if p["id"] == pid), None)
    if not polozka:
        return {"error": "Tohle neznám."}
    if polozka["ok"]:
        return stav()
    if not polozka["auto"]:
        return {"error": "Tohle se samo nainstalovat nedá — použij příkaz níž."}
    if polozka["ceka_na"]:
        return {"error": "Nejdřív nainstaluj: " + ", ".join(polozka["ceka_na"]) + "."}
    with _LOCK:
        if JOB["running"]:
            return {"error": "Už se instaluje " + JOB["id"] + " — počkej, až doběhne."}
        JOB.update(id=pid, running=True, ok=None, lines=[], error="", start=time.time(), konec=0.0)
    threading.Thread(target=_job, args=(pid, polozka["auto"]), daemon=True).start()
    return stav()
