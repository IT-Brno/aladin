"""
Záloha a přenos nastavení (Nastavení → Data a synchronizace): jeden zip, který jde vyexportovat
a na jiném zařízení (nebo po přeinstalaci) vrátit.

Co v balíčku může být (`CASTI`):
  nastaveni   přenositelná část hub-config.json (vzhled, panely, tlačítka…),
              ~/.claude/settings.json, ~/.claude/CLAUDE.md a nastavení okna
              z prohlížeče (`ui`: přiblížení, motiv…, posílá stránka)
  skilly      ~/.claude/skills a ~/.claude/commands
  napojeni    MCP napojení z ~/.claude.json (klíče a hlavičky jen s `klice`)
  konverzace  přepisy chatů ~/.claude/projects/**.jsonl i s pomocníky

Co se nikdy neexportuje: přihlášení k serveru (gw_token, remote_token, klíče
Google, Verxee) — po importu se přihlásíš znovu.

Import nic nemaže. Soubory, které už tu jsou a liší se, se před přepsáním
zkopírují do ~/.claude/backups/zaloha-pred-importem-<čas>/. Chat, který tu už
je, se přeskočí (novější historie vyhrává). Cesty se přepíšou na domovskou
složku tohohle zařízení (/home/a → /home/b), ať chaty najdou svoje projekty.
"""
import json
import os
import re
import shutil
import subprocess
import time
import zipfile

from . import __version__, core

CASTI = ("nastaveni", "skilly", "napojeni", "konverzace")
FORMAT = 1
MAX_ROZBALENO = 8 * 1024 * 1024 * 1024
MAX_SOUBORU = 200000
MAX_SKILL_SOUBOR = 8 * 1024 * 1024

# Co z hub-config.json patří k uživateli, ne k zařízení nebo přihlášení.
PRENOSITELNE = ("panel", "newtab", "theme", "motiv", "hlas_model", "novy_chat_agent", "project_agents",
                "app_name", "dev_mode", "vault_autosync", "zrcadlo", "bez_spanku", "baterie_hlidat", "baterie_varovat",
                "baterie_zastavit", "tray", "na_pozadi",
                "clockify_map", "icon", "window", "rozlozeni", "prizpusobeni")
TAJNE = re.compile(r"(token|secret|password|passwd|heslo|authorization|api[-_]?key|apikey|bearer|cookie)", re.I)
PRESKOC_SLOZKY = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def _home():
    return os.path.realpath(os.path.expanduser("~"))


def _slug(cesta):
    return re.sub(r"[^A-Za-z0-9]", "-", cesta)


def _json_soubor(cesta):
    try:
        with open(cesta, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _zbav_tajne(obj):
    """Hodnoty hlaviček a proměnných prostředí, které vypadají jako klíč, se vyprázdní."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("env", "headers") and isinstance(v, dict):
                out[k] = {a: ("" if TAJNE.search(a) or re.search(r"(Bearer |sk-|ghp_|xox|eyJ)", str(b)) else b)
                          for a, b in v.items()}
            else:
                out[k] = _zbav_tajne(v)
        return out
    if isinstance(obj, list):
        # argumenty typu --api-key=… nebo --token xyz
        return [("" if isinstance(x, str) and re.search(r"(sk-[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{10,}|Bearer\s+\S+)", x)
                 else _zbav_tajne(x)) for x in obj]
    return obj


def _soubory_slozky(koren, rel_prefix):
    """(cesta na disku, cesta v balíčku) pro všechny rozumné soubory složky."""
    if not os.path.isdir(koren):
        return
    for dirpath, dirs, files in os.walk(koren, followlinks=False):
        dirs[:] = [d for d in dirs if d not in PRESKOC_SLOZKY]
        for f in files:
            full = os.path.join(dirpath, f)
            try:
                if os.path.islink(full) or os.path.getsize(full) > MAX_SKILL_SOUBOR:
                    continue
            except OSError:
                continue
            yield full, rel_prefix + "/" + os.path.relpath(full, koren).replace(os.sep, "/")


def _konverzace():
    root = os.path.join(core.CLAUDE_DIR, "projects")
    if not os.path.isdir(root):
        return
    for slozka in sorted(os.listdir(root)):
        base = os.path.join(root, slozka)
        if not os.path.isdir(base) or slozka == "memory":
            continue
        for name in sorted(os.listdir(base)):
            full = os.path.join(base, name)
            if os.path.isfile(full) and name.endswith(".jsonl"):
                yield full, f"konverzace/{slozka}/{name}"
            elif os.path.isdir(full) and re.fullmatch(r"[0-9a-f-]{36}", name):
                sub = os.path.join(full, "subagents")
                if os.path.isdir(sub):
                    for s in sorted(os.listdir(sub)):
                        sf = os.path.join(sub, s)
                        if os.path.isfile(sf):
                            yield sf, f"konverzace/{slozka}/{name}/subagents/{s}"


def prehled():
    """Co by se vyexportovalo a kolik to zabere (před exportem)."""
    def velikost(it):
        n = b = 0
        for full, _rel in it:
            try:
                b += os.path.getsize(full)
                n += 1
            except OSError:
                pass
        return {"soubory": n, "bajty": b}
    nap = _json_soubor(core.CLAUDE_DIR.rstrip("/\\") + ".json") or _json_soubor(os.path.join(core.CLAUDE_DIR, ".claude.json"))
    return {
        "nastaveni": {"soubory": 3, "bajty": 0},
        "skilly": velikost(list(_soubory_slozky(os.path.join(core.CLAUDE_DIR, "skills"), "skilly/skills"))
                           + list(_soubory_slozky(os.path.join(core.CLAUDE_DIR, "commands"), "skilly/commands"))),
        "napojeni": {"soubory": len(nap.get("mcpServers") or {}), "bajty": 0},
        "konverzace": velikost(_konverzace()),
    }


def _slozka_stahovani():
    for cesta in (os.path.join(_home(), "Downloads"), os.path.join(_home(), "Stažené"), _home()):
        if os.path.isdir(cesta) and os.access(cesta, os.W_OK):
            return cesta
    return _home()


def exportuj(casti, ui=None, klice=False):
    """Zapíše zip do složky Stažené a vrátí {ok, cesta, velikost, soubory}."""
    casti = [c for c in (casti or []) if c in CASTI]
    if not casti:
        raise ValueError("Vyber aspoň jednu část, kterou chceš zálohovat.")
    cil = os.path.join(_slozka_stahovani(), "aladin-zaloha-" + time.strftime("%Y-%m-%d-%H%M%S") + ".zip")
    tmp = cil + ".tmp"
    pocet = 0
    manifest = {"format": FORMAT, "vytvoreno": int(time.time()), "casti": casti, "home": _home(),
                "klice": bool(klice and "napojeni" in casti), "verze": __version__}
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        if "nastaveni" in casti:
            cfg = _json_soubor(core.CONFIG_PATH)
            z.writestr("nastaveni/hub-config.json",
                       json.dumps({k: cfg[k] for k in PRENOSITELNE if k in cfg}, ensure_ascii=False, indent=1))
            for nazev in ("settings.json", "CLAUDE.md"):
                p = os.path.join(core.CLAUDE_DIR, nazev)
                if os.path.isfile(p):
                    z.write(p, "nastaveni/" + nazev)
                    pocet += 1
            if isinstance(ui, dict):
                ui = {str(k)[:80]: str(v)[:20000] for k, v in ui.items() if str(k).startswith("hub")}
                z.writestr("nastaveni/ui.json", json.dumps(ui, ensure_ascii=False))
            pocet += 1
        if "skilly" in casti:
            for src, rel in list(_soubory_slozky(os.path.join(core.CLAUDE_DIR, "skills"), "skilly/skills")) + \
                    list(_soubory_slozky(os.path.join(core.CLAUDE_DIR, "commands"), "skilly/commands")):
                z.write(src, rel)
                pocet += 1
        if "napojeni" in casti:
            nap = _json_soubor(core.CLAUDE_DIR.rstrip("/\\") + ".json") or \
                _json_soubor(os.path.join(core.CLAUDE_DIR, ".claude.json"))
            mcp = nap.get("mcpServers") or {}
            z.writestr("napojeni/mcp.json", json.dumps(mcp if klice else _zbav_tajne(mcp), ensure_ascii=False, indent=1))
            pocet += len(mcp)
        if "konverzace" in casti:
            for src, rel in _konverzace():
                z.write(src, rel)
                pocet += 1
    os.replace(tmp, cil)
    try:
        os.chmod(cil, 0o600)
    except OSError:
        pass
    return {"ok": True, "cesta": cil, "velikost": os.path.getsize(cil), "soubory": pocet,
            "klice": manifest["klice"]}


def _zaloha_stareho(cil, zaloha_dir):
    if os.path.isfile(cil):
        rel = os.path.relpath(cil, _home()).replace("..", "_")
        dst = os.path.join(zaloha_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(cil, dst)


def _zapis(z, info, cil, zaloha_dir):
    """Rozbalí jeden soubor; jiný obsah než dosavadní se napřed zazálohuje."""
    if os.path.isfile(cil):
        try:
            with z.open(info) as fh, open(cil, "rb") as stary:
                if fh.read(1 << 20) == stary.read(1 << 20) and info.file_size == os.path.getsize(cil):
                    return False                      # stejné → nic nedělat
        except OSError:
            pass
        _zaloha_stareho(cil, zaloha_dir)
    os.makedirs(os.path.dirname(cil), exist_ok=True)
    tmp = cil + ".import-tmp"
    with z.open(info) as fh, open(tmp, "wb") as out:
        shutil.copyfileobj(fh, out, 1 << 20)
    os.replace(tmp, cil)
    return True


def _prepis_home(fh, out, stary_home, novy_home):
    """Řádky přepisu: domovská složka z původního zařízení → tohohle."""
    a, b = stary_home.encode(), novy_home.encode()
    for raw in fh:
        out.write(raw.replace(a, b) if a in raw else raw)


def _vrat_mcp(mcp, klice):
    claude = shutil.which("claude")
    if not claude:
        return 0, ["Příkaz `claude` tu není, napojení se nevrátila."]
    ma = _json_soubor(core.CLAUDE_DIR.rstrip("/\\") + ".json") or _json_soubor(os.path.join(core.CLAUDE_DIR, ".claude.json"))
    uz = set((ma.get("mcpServers") or {}).keys())
    pridano, chyby = 0, []
    for name, spec in (mcp or {}).items():
        if name in uz or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", str(name)) or not isinstance(spec, dict):
            continue
        try:
            r = subprocess.run([claude, "mcp", "add-json", name, json.dumps(spec), "-s", "user"],
                               capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                pridano += 1
            else:
                chyby.append(f"{name}: {(r.stderr or r.stdout).strip()[:120]}")
        except (OSError, subprocess.SubprocessError) as exc:
            chyby.append(f"{name}: {exc}")
    return pridano, chyby


def importuj(cesta, casti=None):
    """Vrátí zálohu ze zip souboru. Vrací {ok, vraceno, ui, poznamky}."""
    cesta = os.path.realpath(os.path.expanduser(str(cesta or "")))
    if not os.path.isfile(cesta):
        raise ValueError("Soubor se zálohou jsem nenašel.")
    try:
        z = zipfile.ZipFile(cesta)
        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise ValueError("Tohle není záloha z Aladina (chybí manifest.json).") from None
    infos = z.infolist()
    if len(infos) > MAX_SOUBORU or sum(i.file_size for i in infos) > MAX_ROZBALENO:
        raise ValueError("Záloha je podezřele velká.")
    mozne = [c for c in manifest.get("casti", []) if c in CASTI]
    chci = [c for c in (casti or mozne) if c in mozne]
    zaloha_dir = os.path.join(core.CLAUDE_DIR, "backups", "zaloha-pred-importem-" + time.strftime("%Y%m%d-%H%M%S"))
    vraceno = {c: 0 for c in chci}
    poznamky = []
    ui = {}
    stary_home = str(manifest.get("home") or "")
    novy_home = _home()
    claude = os.path.realpath(core.CLAUDE_DIR)
    for info in infos:
        jm = info.filename
        if jm.endswith("/") or ".." in jm.split("/") or jm.startswith("/"):
            continue
        cast = jm.split("/", 1)[0]
        if cast not in chci:
            continue
        if cast == "nastaveni":
            nazev = jm.split("/", 1)[1] if "/" in jm else ""
            if nazev == "hub-config.json":
                try:
                    nove = json.loads(z.read(info).decode("utf-8"))
                    if isinstance(nove, dict) and nove:
                        core.save_config({k: v for k, v in nove.items() if k in PRENOSITELNE})
                        vraceno[cast] += 1
                except (ValueError, OSError) as exc:
                    poznamky.append(f"hub-config.json: {exc}")
            elif nazev == "ui.json":
                try:
                    ui = json.loads(z.read(info).decode("utf-8"))
                except ValueError:
                    pass
            elif nazev in ("settings.json", "CLAUDE.md"):
                if _zapis(z, info, os.path.join(claude, nazev), zaloha_dir):
                    vraceno[cast] += 1
        elif cast == "skilly":
            rel = jm.split("/", 1)[1]
            if rel.split("/", 1)[0] in ("skills", "commands"):
                if _zapis(z, info, os.path.join(claude, *rel.split("/")), zaloha_dir):
                    vraceno[cast] += 1
        elif cast == "konverzace":
            casti_cesty = jm.split("/")
            if len(casti_cesty) < 3:
                continue
            slozka = casti_cesty[1]
            if stary_home and novy_home != stary_home:
                slozka = slozka.replace(_slug(stary_home), _slug(novy_home), 1)
            cil = os.path.join(claude, "projects", slozka, *casti_cesty[2:])
            if os.path.isfile(cil):
                continue                              # chat tu už je — nepřepisovat
            os.makedirs(os.path.dirname(cil), exist_ok=True)
            tmp = cil + ".import-tmp"
            with z.open(info) as fh, open(tmp, "wb") as out:
                if jm.endswith(".jsonl") and stary_home and novy_home != stary_home:
                    _prepis_home(fh, out, stary_home, novy_home)
                else:
                    shutil.copyfileobj(fh, out, 1 << 20)
            os.replace(tmp, cil)
            if len(casti_cesty) == 3:
                vraceno[cast] += 1
    if "napojeni" in chci and "napojeni/mcp.json" in z.namelist():
        try:
            mcp = json.loads(z.read("napojeni/mcp.json").decode("utf-8"))
        except ValueError:
            mcp = {}
        pridano, chyby = _vrat_mcp(mcp, bool(manifest.get("klice")))
        vraceno["napojeni"] = pridano
        poznamky += chyby
        if pridano and not manifest.get("klice"):
            poznamky.append("Napojení se vrátila bez klíčů — u těch, která je potřebují, se přihlas znovu v Nastavení → Napojení.")
    if os.path.isdir(zaloha_dir):
        poznamky.append("Přepsané soubory jsou schované v " + zaloha_dir)
    return {"ok": True, "vraceno": vraceno, "ui": ui, "poznamky": poznamky}
