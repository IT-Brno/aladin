"""
Nahrát plugin (Nastavení → Napojení a pluginy → Přidat → Nahrát plugin).

Plugin přijde jako archiv .zip / .plugin (složku si okno před odesláním samo zabalí).
Nejdřív se archiv jen **ověří a rozbalí do odkládací složky** — člověk uvidí, co
v něm je (skilly, hooks, napojení), a teprve po potvrzení se nainstaluje:

  ~/.claude/hub-pluginy-nahrane/             místní marketplace „nahrane“
      .claude-plugin/marketplace.json        generuje hub z plugin.json každého pluginu
      plugins/<jméno>/…                      rozbalené pluginy
      .stage/<žeton>/                        čeká na potvrzení (maže se po hodině)

a `claude plugin install <jméno>@nahrane`. Nahrání novější verze téhož pluginu = aktualizace
(verze v marketplace nese i otisk obsahu, takže se pozná i opravený archiv bez zvýšené verze).

Archiv je cizí vstup, proto: velikostní limity, žádné absolutní cesty ani `..`, žádné
symlinky a zařízení, žádné šifrované položky, rozbaluje se po kouscích s počítadlem
(zip bomba), cíl se ověřuje i přes realpath. Bez `.claude-plugin/plugin.json`
(nebo marketplace.json) se nic nenainstaluje.
"""
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
import zipfile

from . import core, mcp_nastroje, pluginy

MAX_ARCHIV = 50 * 1024 * 1024
MAX_ROZBALENO = 200 * 1024 * 1024
MAX_SOUBORU = 5000
MAX_CESTA = 240
TRH = "nahrane"
ID_RE = pluginy.ID_RE
_LOCK = threading.Lock()


class Chyba(Exception):
    """Věta pro člověka."""


def slozka():
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or core.CLAUDE_DIR, "hub-pluginy-nahrane")


def _stage():
    return os.path.join(slozka(), ".stage")


def _uklid_stage():
    try:
        for n in os.listdir(_stage()):
            p = os.path.join(_stage(), n)
            if time.time() - os.path.getmtime(p) > 3600:
                shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


# ── ověření archivu ──
def _cista_cesta(name):
    if not name or len(name) > MAX_CESTA or "\x00" in name or "\\" in name or name.startswith("/"):
        raise Chyba("Archiv obsahuje neplatnou cestu: %r." % name[:80])
    if re.match(r"^[A-Za-z]:", name):
        raise Chyba("Archiv obsahuje absolutní cestu: %r." % name[:80])
    casti = [c for c in name.split("/") if c not in ("", ".")]
    if any(c == ".." for c in casti):
        raise Chyba("Archiv obsahuje cestu mimo svou složku (..): %r." % name[:80])
    return casti


def _polozky(zf):
    """[(info, [části cesty])] jen skutečné soubory; ostatní zakázané věci vyhodí Chyba."""
    infos = zf.infolist()
    if len(infos) > MAX_SOUBORU:
        raise Chyba("Archiv má moc položek (víc než %d)." % MAX_SOUBORU)
    out, celkem = [], 0
    for info in infos:
        casti = _cista_cesta(info.filename)
        if not casti:
            continue
        if casti[0] == "__MACOSX" or casti[-1] in (".DS_Store", "Thumbs.db"):
            continue
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise Chyba("Archiv obsahuje symbolický odkaz (%s) — ten se nepřijímá." % info.filename[:80])
        if mode and (stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
            raise Chyba("Archiv obsahuje zvláštní soubor (%s)." % info.filename[:80])
        if info.flag_bits & 0x1:
            raise Chyba("Archiv je zašifrovaný heslem — takový se nepřijímá.")
        if info.is_dir():
            continue
        celkem += info.file_size
        if celkem > MAX_ROZBALENO:
            raise Chyba("Rozbalený plugin by měl přes %d MB." % (MAX_ROZBALENO // (1024 * 1024)))
        out.append((info, casti))
    if not out:
        raise Chyba("Archiv je prázdný.")
    return out


def _koren(polozky):
    """Předpona (části cesty), pod kterou leží .claude-plugin — archiv smí mít jednu složku navíc."""
    mnozina = {tuple(c) for _, c in polozky}
    for predpona in ((), (polozky[0][1][0],)):
        n = len(predpona)
        if any(c[:n] == predpona and len(c) > n + 1 and c[n] == ".claude-plugin" and c[n + 1] in ("plugin.json", "marketplace.json")
               for c in mnozina):
            if n and not all(c[:n] == predpona for c in mnozina):
                continue
            return predpona
    raise Chyba("V archivu chybí .claude-plugin/plugin.json (ani marketplace.json) — tohle není plugin Claude Code.")


def _rozbal(zf, polozky, predpona, cil):
    n, celkem = len(predpona), 0
    real_cil = os.path.realpath(cil)
    for info, casti in polozky:
        rel = casti[n:]
        if not rel:
            continue
        dest = os.path.join(cil, *rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        rd = os.path.realpath(os.path.dirname(dest))
        if rd != real_cil and not rd.startswith(real_cil + os.sep):
            raise Chyba("Archiv by zapsal mimo svou složku.")
        with zf.open(info) as src, open(dest, "wb") as out:
            while True:
                kus = src.read(65536)
                if not kus:
                    break
                celkem += len(kus)
                if celkem > MAX_ROZBALENO:
                    raise Chyba("Rozbalený plugin je větší než povolený limit.")
                out.write(kus)
        mode = info.external_attr >> 16
        os.chmod(dest, 0o755 if mode & 0o111 else 0o644)


def otisk(slozka_pluginu):
    """Krátký otisk obsahu složky (jména + obsah souborů)."""
    h = hashlib.sha256()
    for koren, dirs, files in os.walk(slozka_pluginu):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        for f in sorted(files):
            p = os.path.join(koren, f)
            h.update(os.path.relpath(p, slozka_pluginu).encode())
            try:
                with open(p, "rb") as fh:
                    for kus in iter(lambda: fh.read(65536), b""):
                        h.update(kus)
            except OSError:
                pass
    return h.hexdigest()[:8]


def _manifest(slozka_pluginu):
    try:
        with open(os.path.join(slozka_pluginu, ".claude-plugin", "plugin.json"), encoding="utf-8-sig") as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        raise Chyba("plugin.json se nedá přečíst (není to platný JSON).")
    if not isinstance(m, dict):
        raise Chyba("plugin.json má neplatný tvar.")
    return m


# ── krok 1: ověřit a odložit ──
def priprav(nazev_souboru, data):
    """Ověří archiv a rozbalí ho do odkládací složky. {ok, token, nazev, verze, obsah…} nebo {ok: False, detail}."""
    try:
        if not data:
            raise Chyba("Soubor je prázdný.")
        if len(data) > MAX_ARCHIV:
            raise Chyba("Archiv je větší než %d MB." % (MAX_ARCHIV // (1024 * 1024)))
        if not zipfile.is_zipfile(io.BytesIO(data)):
            raise Chyba("Tohle není archiv .zip (ani .plugin). Složku přetáhni celou, zabalí se sama.")
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise Chyba("Archiv je poškozený.")
        with zf:
            polozky = _polozky(zf)
            predpona = _koren(polozky)
            token = secrets.token_hex(12)
            os.makedirs(_stage(), exist_ok=True)
            _uklid_stage()
            cil = os.path.join(_stage(), token, "obsah")
            os.makedirs(cil)
            try:
                _rozbal(zf, polozky, predpona, cil)
            except Exception:
                shutil.rmtree(os.path.join(_stage(), token), ignore_errors=True)
                raise
        if os.path.isfile(os.path.join(cil, ".claude-plugin", "plugin.json")):
            m = _manifest(cil)
            jmeno = str(m.get("name") or "")
            if not ID_RE.match(jmeno):
                shutil.rmtree(os.path.join(_stage(), token), ignore_errors=True)
                raise Chyba("Název pluginu v plugin.json (%r) musí být malými písmeny, čísly a pomlčkami." % jmeno[:60])
            druh = "plugin"
        else:
            m, jmeno, druh = {}, "", "marketplace"
            try:
                with open(os.path.join(cil, ".claude-plugin", "marketplace.json"), encoding="utf-8-sig") as fh:
                    mj = json.load(fh)
                jmeno = str(mj.get("name") or "")
            except (OSError, ValueError, AttributeError):
                pass
            if not ID_RE.match(jmeno):
                shutil.rmtree(os.path.join(_stage(), token), ignore_errors=True)
                raise Chyba("marketplace.json nemá platný název.")
        with open(os.path.join(_stage(), token, "meta.json"), "w", encoding="utf-8") as fh:
            json.dump({"druh": druh, "jmeno": jmeno, "soubor": os.path.basename(str(nazev_souboru))[:120]}, fh)
        obsah = mcp_nastroje.obsah_slozky(cil)
        existuje = os.path.isdir(os.path.join(slozka(), "plugins", jmeno)) if druh == "plugin" else False
        return {"ok": True, "token": token, "druh": druh, "nazev": jmeno, "verze": str(m.get("version") or ""),
                "popis": str(m.get("description") or "")[:300], "existuje": existuje, "obsah": obsah}
    except Chyba as exc:
        return {"ok": False, "detail": str(exc)}
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        return {"ok": False, "detail": "Archiv se nepodařilo přečíst: %s" % str(exc)[:120]}


# ── krok 2: nainstalovat ──
def _marketplace_json():
    plugins = []
    base = os.path.join(slozka(), "plugins")
    for n in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        d = os.path.join(base, n)
        if not (ID_RE.match(n) and os.path.isfile(os.path.join(d, ".claude-plugin", "plugin.json"))):
            continue
        try:
            m = _manifest(d)
        except Chyba:
            continue
        ver = str(m.get("version") or "")      # u pluginů s verzí ji potvrd() už doplnila o otisk
        plugins.append({"name": n, "source": "./plugins/" + n, "description": str(m.get("description") or "")[:300],
                        "version": ver or otisk(d)})
    dest = os.path.join(slozka(), ".claude-plugin")
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "marketplace.json"), "w", encoding="utf-8") as fh:
        json.dump({"name": TRH, "owner": {"name": "Aladin (nahrané pluginy)"},
                   "description": "Pluginy nahrané v Aladinovi ze souboru.", "plugins": plugins}, fh, ensure_ascii=False, indent=2)


def _oznac_verzi(slozka_pluginu):
    """Claude Code bere verzi z plugin.json a podle ní pozná, že je co aktualizovat. Opravený
    archiv se stejnou verzí by se proto nenahrál — verze v naší kopii dostane otisk obsahu
    (1.0.0 → 1.0.0+ab12cd34). Původní archiv se nemění."""
    cesta = os.path.join(slozka_pluginu, ".claude-plugin", "plugin.json")
    m = _manifest(slozka_pluginu)
    ver = str(m.get("version") or "")
    if not ver:
        return
    m["version"] = ver.split("+")[0] + "+" + otisk(slozka_pluginu)
    with open(cesta, "w", encoding="utf-8") as fh:
        json.dump(m, fh, ensure_ascii=False, indent=2)


def _trhy():
    rc, out, _ = pluginy._cli(["marketplace", "list", "--json"], timeout=60)
    data = pluginy._json_z(out) if rc == 0 else None
    return data if isinstance(data, list) else []


def _vymen(zdroj, cil):
    """Atomicky nahradí složku (stará se na chvíli odloží, při chybě se vrátí)."""
    stara = None
    if os.path.lexists(cil):
        stara = cil + ".stary-" + secrets.token_hex(3)
        os.rename(cil, stara)
    try:
        os.makedirs(os.path.dirname(cil), exist_ok=True)
        shutil.move(zdroj, cil)
    except Exception:
        if stara:
            os.rename(stara, cil)
        raise
    if stara:
        shutil.rmtree(stara, ignore_errors=True)


def potvrd(token):
    """Nainstaluje (nebo aktualizuje) odložený plugin. {ok, message, id}."""
    if not re.fullmatch(r"[0-9a-f]{24}", str(token or "")):
        return {"ok": False, "message": "Neplatný žeton nahrání."}
    sd = os.path.join(_stage(), token)
    try:
        with open(os.path.join(sd, "meta.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        return {"ok": False, "message": "Nahrání vypršelo — nahraj soubor znovu."}
    jmeno = meta["jmeno"]
    with _LOCK:
        try:
            if meta["druh"] == "marketplace":
                cil = os.path.join(slozka(), "trhy", jmeno)
                _vymen(os.path.join(sd, "obsah"), cil)
                shutil.rmtree(sd, ignore_errors=True)
                if any(t.get("name") == jmeno for t in _trhy()):
                    out = pluginy.akce("marketplace-update", jmeno)
                else:
                    out = pluginy.akce("marketplace-add", zdroj=cil)
                if out.get("ok"):
                    out["message"] = "Marketplace „%s“ je přidaný — plugin z něj nainstaluješ v katalogu." % jmeno
                return out
            cil = os.path.join(slozka(), "plugins", jmeno)
            _vymen(os.path.join(sd, "obsah"), cil)
            shutil.rmtree(sd, ignore_errors=True)
            _oznac_verzi(cil)
            _marketplace_json()
        except OSError as exc:
            return {"ok": False, "message": "Plugin se nepodařilo uložit: %s" % str(exc)[:120]}
        pid = "%s@%s" % (jmeno, TRH)
        if any(t.get("name") == TRH for t in _trhy()):
            pluginy._cli(["marketplace", "update", TRH], timeout=120)
        else:
            out = pluginy.akce("marketplace-add", zdroj=slozka())
            if not out.get("ok"):
                return out
        nainstalovano = any(p.get("id") == pid for p in (pluginy.katalog(True).get("installed") or []))
        out = pluginy.akce("update" if nainstalovano else "install", pid)
        if out.get("ok"):
            out["message"] = ("Plugin „%s“ je aktualizovaný." if nainstalovano else "Plugin „%s“ je nainstalovaný.") % jmeno \
                + " Projeví se v nově otevřených chatech."
            out["id"] = pid
        return out


def zrus(token):
    if re.fullmatch(r"[0-9a-f]{24}", str(token or "")):
        shutil.rmtree(os.path.join(_stage(), token), ignore_errors=True)
    return {"ok": True}
