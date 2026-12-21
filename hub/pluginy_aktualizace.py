"""
„Nová verze“ u pluginů (Nastavení → Napojení a pluginy).

Claude Code ukazuje, co je nainstalované, ale nikde neřekne, že v marketplace čeká novější
verze. Tohle to dopočítá:

* marketplace se na pozadí obnoví (`claude plugin marketplace update`, nejvýš jednou za 6 hodin,
  čas se pamatuje v ~/.claude/hub-pluginy-stav.json),
* každý nainstalovaný plugin se porovná s tím, co o něm marketplace říká:
    1. záznam v marketplace.json má `version` → porovná se s nainstalovanou verzí,
    2. plugin je ve složce marketplace (`source: "./…"`): verze z jeho plugin.json; bez verze
       historie gitu marketplace (`git log <nainstalovaný commit>..HEAD -- cesta`) a jako poslední
       možnost porovnání souborů (zdroj proti nainstalované kopii; navíc soubory v kopii nevadí),
    3. plugin z jiného repozitáře (`source: {…}`): commit ze záznamu, nebo (při obnově, ne při
       každém otevření okna) `git ls-remote` proti commitu, ze kterého se instalovalo.
* Aladin Market (pluginy appky a motivy): verze z katalogu proti verzi v manifestu.

`kontrola()` je rychlá (jen čte disk a cache), síť jen v `obnov()`.
"""
import json
import os
import re
import subprocess
import threading
import time

from . import core, pluginy

TTL = 6 * 3600
_LOCK = threading.Lock()
_BEZI = {"on": False}
_CACHE = {"klic": None, "data": None}


def _cfg():
    return os.environ.get("CLAUDE_CONFIG_DIR") or core.CLAUDE_DIR


def _stav_cesta():
    return os.path.join(_cfg(), "hub-pluginy-stav.json")


def _cti_stav():
    try:
        with open(_stav_cesta(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _uloz_stav(d):
    try:
        tmp = _stav_cesta() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, _stav_cesta())
    except OSError:
        pass


def _json(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _git(args, cwd, timeout=20):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


# ── obnova marketplace ──
def obnov(sila=False):
    """Na pozadí obnoví marketplace a zjistí vzdálené commity. Vrací, jestli se obnova rozběhla."""
    with _LOCK:
        if _BEZI["on"]:
            return False
        st = _cti_stav()
        if not sila and time.time() - float(st.get("obnoveno") or 0) < TTL:
            return False
        _BEZI["on"] = True
    threading.Thread(target=_obnov_vlakno, daemon=True).start()
    return True


def _obnov_vlakno():
    try:
        pluginy._cli(["marketplace", "update"], timeout=300)
        try:
            from . import market
            market.katalog(True)
        except Exception:
            pass
        vzd = {}
        for pid, inst in _nainstalovane().items():
            src = (_zaznam(pid) or {}).get("source")
            sha = inst.get("gitCommitSha") or ""
            if isinstance(src, dict) and not src.get("sha") and sha:
                url = src.get("url") or ("https://github.com/%s.git" % src["repo"] if src.get("repo") else "")
                if url.startswith("https://"):
                    rc, out = _git(["ls-remote", url, src.get("ref") or "HEAD"], core.HOME, timeout=25)
                    if rc == 0 and out:
                        vzd[pid] = out.split()[0]
        st = _cti_stav()
        st.update(obnoveno=time.time(), vzdalene=vzd)
        _uloz_stav(st)
        pluginy._zapomen_katalog()
    finally:
        with _LOCK:
            _BEZI["on"] = False
            _CACHE["klic"] = None


# ── porovnání ──
def _nainstalovane():
    d = _json(os.path.join(_cfg(), "plugins", "installed_plugins.json")) or {}
    out = {}
    for pid, zaznamy in (d.get("plugins") or {}).items():
        if pid.endswith("@builtin") or not isinstance(zaznamy, list) or not zaznamy:
            continue
        z = sorted(zaznamy, key=lambda x: x.get("scope") != "user")[0]
        out[pid] = z
    return out


def _trhy():
    return _json(os.path.join(_cfg(), "plugins", "known_marketplaces.json")) or {}


_ZAZNAMY = {}


def _zaznam(pid):
    jm, _, trh = pid.partition("@")
    loc = (_trhy().get(trh) or {}).get("installLocation")
    if not loc:
        return None
    mj = _json(os.path.join(loc, ".claude-plugin", "marketplace.json")) or {}
    for p in mj.get("plugins") or []:
        if isinstance(p, dict) and p.get("name") == jm:
            return {**p, "_loc": loc}
    return None


def _jako_sha(v):
    return bool(re.fullmatch(r"[0-9a-f]{7,40}", str(v or "")))


def _soubory_se_lisi(zdroj, kopie):
    """Aspoň jeden soubor zdroje chybí v nainstalované kopii nebo má jiný obsah."""
    for koren, dirs, files in os.walk(zdroj):
        dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            a = os.path.join(koren, f)
            b = os.path.join(kopie, os.path.relpath(a, zdroj))
            try:
                if os.path.getsize(a) != os.path.getsize(b):
                    return True
                with open(a, "rb") as fa, open(b, "rb") as fb:
                    if fa.read() != fb.read():
                        return True
            except OSError:
                return True
    return False


def _jedno(pid, inst, vzd):
    """{"nova": štítek, "stara": text} nebo None."""
    z = _zaznam(pid)
    if not z:
        return None
    verze = str(inst.get("version") or "")
    sha = str(inst.get("gitCommitSha") or "")
    ev = z.get("version")
    if ev:
        ev = str(ev)
        return {"nova": ev, "stara": verze} if ev != verze else None
    src = z.get("source")
    if isinstance(src, str):
        pdir = os.path.normpath(os.path.join(z["_loc"], src))
        if not pdir.startswith(os.path.normpath(z["_loc"])) or not os.path.isdir(pdir):
            return None
        pj = _json(os.path.join(pdir, ".claude-plugin", "plugin.json")) or {}
        if pj.get("version"):
            return {"nova": str(pj["version"]), "stara": verze} if str(pj["version"]) != verze else None
        if os.path.isdir(os.path.join(z["_loc"], ".git")):
            od = verze if _jako_sha(verze) else sha
            rel = os.path.relpath(pdir, z["_loc"])
            if _jako_sha(od):
                rc, zmeny = _git(["log", "--oneline", od + "..HEAD", "--", rel], z["_loc"])
                if rc == 0:
                    if zmeny:
                        rc2, h = _git(["rev-parse", "--short=7", "HEAD"], z["_loc"])
                        return {"nova": h or "novější", "stara": verze[:7]}
                    return None
        ip = inst.get("installPath") or ""
        if ip and os.path.isdir(ip) and _soubory_se_lisi(pdir, ip):
            return {"nova": "novější", "stara": verze[:12]}
        return None
    if isinstance(src, dict):
        nov = str(src.get("sha") or vzd.get(pid) or "")
        have = sha or (verze if _jako_sha(verze) else "")
        if nov and have and not nov.startswith(have[:12]) and not have.startswith(nov[:12]):
            return {"nova": nov[:7], "stara": have[:7]}
    return None


def _aladin():
    """Pluginy a motivy z Aladin Marketu, ke kterým katalog nabízí novější verzi."""
    out = {"pluginy": {}, "motivy": {}}
    try:
        from . import market, motivy
        with market._KATALOG_LOCK:
            hit = market._KATALOG.get("data")
        if not hit:
            return out
        nainst = {"pluginy": {p["id"]: p for p in pluginy.appka_seznam().get("plugins", [])},
                  "motivy": {m["id"]: m for m in motivy.seznam().get("motivy", [])}}
        for druh in ("pluginy", "motivy"):
            for p in hit.get(druh) or []:
                i = nainst[druh].get(p["id"])
                if i and p.get("version") and i.get("version") and _novejsi(p["version"], i["version"]):
                    out[druh][p["id"]] = {"nova": p["version"], "stara": i["version"]}
    except Exception as exc:                    # katalog je přídavek, kontrola kvůli němu nespadne
        core.log("aktualizace: Aladin Market se nezkontroloval (%s)" % exc, "warn")
    return out


def _cisla(v):
    return [int(x) for x in re.findall(r"\d+", str(v).split("+")[0])]


def _novejsi(a, b):
    try:
        return _cisla(a) > _cisla(b)
    except ValueError:
        return str(a) != str(b)


def kontrola(obnovit=False):
    """{"obnoveno", "bezi", "nove": {id: {nova, stara}}, "aladin": {pluginy, motivy}} — spouští i obnovu na pozadí."""
    spustena = obnov(bool(obnovit))
    st = _cti_stav()
    inst = _nainstalovane()
    klic = (st.get("obnoveno"), tuple(sorted((k, v.get("version"), v.get("lastUpdated")) for k, v in inst.items())))
    with _LOCK:
        if _CACHE["klic"] == klic and _CACHE["data"] and not obnovit:
            data = _CACHE["data"]
        else:
            data = None
    if data is None:
        vzd = st.get("vzdalene") or {}
        nove = {}
        for pid, i in inst.items():
            try:
                r = _jedno(pid, i, vzd)
            except Exception as exc:
                core.log("aktualizace: %s se nezkontroloval (%s)" % (pid, exc), "warn")
                r = None
            if r:
                nove[pid] = {**r, "rozsah": i.get("scope", "")}
        data = {"nove": nove}
        with _LOCK:
            _CACHE.update(klic=klic, data=data)
    return {**data, "aladin": _aladin(), "obnoveno": st.get("obnoveno") or 0, "bezi": _BEZI["on"] or spustena}


def aktualizuj_aladin(druh, pid):
    """Pluginu appky nebo motivu z Aladin Marketu stáhne novou verzi (zapnutí a výběr zůstávají)."""
    import shutil
    from . import market, motivy
    if druh not in ("pluginy", "motivy") or not pluginy.ID_RE.match(str(pid or "")):
        return {"ok": False, "message": "Neplatná položka."}
    base = pluginy.slozka() if druh == "pluginy" else motivy.slozka()
    cil = os.path.join(base, pid)
    if not os.path.isdir(cil):
        return {"ok": False, "message": "Položka není nainstalovaná."}
    stara = cil + ".stary"
    shutil.rmtree(stara, ignore_errors=True)
    os.rename(cil, stara)
    out = market.instaluj(druh, pid)
    if out.get("ok"):
        shutil.rmtree(stara, ignore_errors=True)
        with _LOCK:
            _CACHE["klic"] = None
    else:
        shutil.rmtree(cil, ignore_errors=True)
        os.rename(stara, cil)
    return out


def aktualizuj_vse():
    """Aktualizuje všechny pluginy Claude Code s novou verzí (jen uživatelské) a položky Aladin Marketu."""
    k = kontrola()
    hotovo, chyby = [], []
    for pid, i in k["nove"].items():
        if i.get("rozsah") not in ("user", ""):
            continue
        out = pluginy.akce("update", pid)
        (hotovo if out.get("ok") else chyby).append(pid.split("@")[0] + ("" if out.get("ok") else ": " + out.get("message", "")))
    try:
        for druh, mapa in k["aladin"].items():
            for pid in mapa:
                out = aktualizuj_aladin(druh, pid)
                (hotovo if out.get("ok") else chyby).append(pid + ("" if out.get("ok") else ": " + out.get("message", "")))
    except Exception as exc:
        chyby.append("Aladin Market: %s" % exc)
    with _LOCK:
        _CACHE["klic"] = None
    msg = ("Aktualizováno: %s. " % ", ".join(hotovo) if hotovo else "Nebylo co aktualizovat. ") + \
          ("Nepovedlo se: %s." % "; ".join(chyby) if chyby else "") + (" Projeví se v nově otevřených chatech." if hotovo else "")
    return {"ok": not chyby, "message": msg.strip(), "hotovo": hotovo, "chyby": chyby}
