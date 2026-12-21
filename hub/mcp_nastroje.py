"""
Nástroje napojení (MCP) a jejich oprávnění — podklad pro záložku „Oprávnění“
v Nastavení → Napojení a pluginy (hub/static/pluginy-plocha.js).

* `nastroje(jmeno)` — které nástroje napojení má. Bere z mezipaměti líného
  zástupce (~/.claude/hub-mcp-lazy/<jméno>.json), jinak se zeptá serveru
  samotného (lokální příkaz přes stdio, adresa bez přihlášení přes HTTP).
  Server za přihlášením se nástrojů nedoptá — vrátí poznámku, ne chybu.
* `povoleni(jmeno)` / `nastav(jmeno, nastroj, rezim)` — pravidla v
  ~/.claude/settings.json → permissions.allow / deny. Pravidlo `mcp__server`
  platí pro celé napojení, `mcp__server__nastroj` pro jeden nástroj.
  Režimy: `allow` (vždy povolit), `ask` (ptát se — výchozí chování Claude Code,
  bez pravidla), `deny` (zakázat). Ostatní klíče settings.json se nemění.
* `obsah_pluginu(id)` — co plugin obsahuje (skilly, příkazy, agenti, MCP).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from . import core

REZIMY = ("allow", "ask", "deny")
_JMENO = re.compile(r"^[^\x00-\x1f\"]{1,120}$")
_NASTROJ = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
_LOCK = threading.Lock()
_LOCK_PROBE = threading.Lock()


def _cfg():
    return os.environ.get("CLAUDE_CONFIG_DIR") or core.CLAUDE_DIR


def pravidlo(server, nastroj=None):
    """Zápis pravidla tak, jak ho Claude Code normalizuje (nealfanumerické → _)."""
    base = "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server)
    return base + ("__" + nastroj if nastroj else "")


# ── settings.json ──
def _settings_cesta():
    return os.path.join(_cfg(), "settings.json")


def _cti_settings():
    try:
        with open(_settings_cesta(), encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None          # nečitelný (např. s komentáři) — nesahat
    return data if isinstance(data, dict) else None


def _zapis_settings(data):
    """Atomic write of settings.json: unique temp file in the same folder,
    fsync, the original file's mode (0600 when new — it may hold env secrets),
    and a symlinked settings.json (dotfiles) keeps its link: the target is written."""
    os.makedirs(_cfg(), exist_ok=True)
    cesta = os.path.realpath(_settings_cesta())
    try:
        mode = os.stat(cesta).st_mode & 0o777
    except OSError:
        mode = 0o600
    fd, tmp = tempfile.mkstemp(prefix=".settings.", suffix=".tmp", dir=os.path.dirname(cesta))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, cesta)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def povoleni(server):
    """{"server": režim, "nastroje": {nástroj: režim}} — jen to, co má pravidlo."""
    data = _cti_settings()
    if data is None:
        return {"ok": False, "detail": "settings.json nejde přečíst (je v něm chyba?).",
                "server": "ask", "nastroje": {}}
    perm = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    zaklad = pravidlo(server)
    out = {"server": "ask", "nastroje": {}}
    for rezim in ("allow", "deny"):          # deny je silnější, píše se jako druhé
        for r in perm.get(rezim) or []:
            if not isinstance(r, str):
                continue
            if r == zaklad or r == zaklad + "__*":
                out["server"] = rezim
            elif r.startswith(zaklad + "__"):
                out["nastroje"][r[len(zaklad) + 2:]] = rezim
    out["ok"] = True
    return out


def vse():
    """Všechna pravidla `mcp__…` naráz: {"allow": [...], "deny": [...]} (seznam „Vypnuto“)."""
    data = _cti_settings() or {}
    perm = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
    return {"ok": data is not None, **{k: [r for r in perm.get(k) or [] if isinstance(r, str) and r.startswith("mcp__")]
                                       for k in ("allow", "deny")}}


def nastav(server, nastroj, rezim):
    """Nastaví režim jednomu nástroji (nebo celému napojení, když `nastroj` je prázdný)."""
    if rezim not in REZIMY:
        return {"ok": False, "detail": "Neznámý režim."}
    if not _JMENO.match(str(server or "")):
        return {"ok": False, "detail": "Neplatný název napojení."}
    if nastroj and not _NASTROJ.match(str(nastroj)):
        return {"ok": False, "detail": "Neplatný název nástroje."}
    cil = pravidlo(server, nastroj or None)
    chyba = []

    def zmen(data):
        perm = data.get("permissions")
        if perm is None:
            perm = data["permissions"] = {}
        if not isinstance(perm, dict):
            chyba.append("V settings.json je permissions v jiném tvaru.")
            return False
        novy = {}
        for klic in ("allow", "deny"):
            seznam = perm.get(klic)
            if seznam is None:
                seznam = []
            if not isinstance(seznam, list):
                chyba.append("V settings.json je permissions.%s v jiném tvaru." % klic)
                return False
            seznam = [r for r in seznam if r != cil]
            if rezim == klic:
                seznam.append(cil)
            novy[klic] = seznam
        for klic, seznam in novy.items():
            if seznam:
                perm[klic] = seznam
            else:
                perm.pop(klic, None)
    r = _uprav_settings(zmen)
    if not r["ok"] or chyba:
        return {"ok": False, "detail": chyba[0] if chyba else r["detail"]}
    core.log("oprávnění: %s → %s" % (cil, rezim))
    return {"ok": True, "pravidlo": cil, **povoleni(server)}


# ── vypnutí napojení ──
# Claude Code zná `deniedMcpServers` (seznam {"serverName": …}) — napojení z něj se nespustí
# a v žádném chatu není vidět, ani z účtu claude.ai. Platí v každém rozsahu nastavení; hub
# píše do uživatelského ~/.claude/settings.json, takže se vypne všude. `disableClaudeAiConnectors`
# vypne všechny konektory z účtu claude.ai najednou.
def _uprav_settings(zmen):
    """Přečte settings.json, nechá `zmen(data)` upravit a zapíše (zámek, atomický zápis viz _zapis_settings)."""
    with _LOCK:
        data = _cti_settings()
        if data is None:
            return {"ok": False, "detail": "settings.json nejde přečíst, nechávám ho být."}
        if zmen(data) is False:             # zmen() řekla, že settings.json nemá tvar, se kterým umí pracovat
            return {"ok": True, "nezapsano": True}
        _zapis_settings(data)
    return {"ok": True}


def vypnuta():
    data = _cti_settings() or {}
    seznam = data.get("deniedMcpServers") if isinstance(data.get("deniedMcpServers"), list) else []
    return {"ok": True, "servery": [x["serverName"] for x in seznam if isinstance(x, dict) and isinstance(x.get("serverName"), str)],
            "claudeai_vse": data.get("disableClaudeAiConnectors") is True}


def vypni(server, vypnout):
    if not _JMENO.match(str(server or "")):
        return {"ok": False, "detail": "Neplatný název napojení."}

    def zmen(data):
        seznam = data.get("deniedMcpServers")
        seznam = [x for x in seznam if not (isinstance(x, dict) and x.get("serverName") == server)] if isinstance(seznam, list) else []
        if vypnout:
            seznam.append({"serverName": server})
        if seznam:
            data["deniedMcpServers"] = seznam
        else:
            data.pop("deniedMcpServers", None)
    r = _uprav_settings(zmen)
    if r["ok"]:
        core.log("napojení %s: %s" % (server, "vypnuto" if vypnout else "zapnuto"))
        r.update(vypnuta())
    return r


def claudeai_vse(vypnout):
    def zmen(data):
        if vypnout:
            data["disableClaudeAiConnectors"] = True
        else:
            data.pop("disableClaudeAiConnectors", None)
    r = _uprav_settings(zmen)
    if r["ok"]:
        r.update(vypnuta())
    return r


# ── nástroje konektorů z účtu claude.ai ──
# Claude Code je dostává sám z claude.ai a nikde je nevypisuje. Jediné, co je zná, je start
# chatu: zpráva `init` v `claude -p --output-format stream-json` nese jména všech nástrojů
# (mcp__claude_ai_<Název>__<nástroj>). Krátký dotaz (~6 s) se spustí jen na požádání
# a výsledek se na den pamatuje.
_PROBE_TTL = 24 * 3600


def _cache_cesta():
    return os.path.join(_cfg(), "hub-mcp-nastroje.json")


def _cache():
    try:
        with open(_cache_cesta(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _probe_claudeai(timeout=90):
    """{zobrazované jméno: [nástroje]} pro konektory, které se při startu připojily; None při chybě."""
    claude = shutil.which("claude")
    if not claude:
        return None
    cwd = os.path.join(tempfile.gettempdir(), "aladin-probe")
    os.makedirs(cwd, exist_ok=True)
    try:
        r = subprocess.run([claude, "-p", "ok", "--output-format", "stream-json", "--verbose", "--max-turns", "1",
                            "--model", "haiku"], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=getattr(core, "_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    for radek in (r.stdout or "").splitlines():
        try:
            m = json.loads(radek)
        except ValueError:
            continue
        if m.get("type") == "system" and m.get("subtype") == "init":
            nastroje = [t for t in m.get("tools") or [] if isinstance(t, str)]
            out = {}
            for sv in m.get("mcp_servers") or []:
                jm = sv.get("name") or ""
                if not jm.startswith("claude.ai ") or sv.get("status") != "connected":
                    continue
                pref = pravidlo(jm) + "__"
                out[jm] = [t[len(pref):] for t in nastroje if t.startswith(pref)]
            return out
    return None


def nastroje_claudeai(jmeno, obnovit=False):
    cache = _cache()
    zaz = cache.get(jmeno) or {}
    if zaz.get("tools") and not obnovit and time.time() - float(zaz.get("at") or 0) < _PROBE_TTL:
        return zaz["tools"], ""
    with _LOCK_PROBE:
        zaz = _cache().get(jmeno) or {}
        if zaz.get("tools") and not obnovit and time.time() - float(zaz.get("at") or 0) < _PROBE_TTL:
            return zaz["tools"], ""
        vyp = vypnuta()
        if vyp["claudeai_vse"] or jmeno in vyp["servery"]:
            return zaz.get("tools") or [], ("Napojení je vypnuté — zapni ho a nástroje se načtou." if not zaz.get("tools") else "")
        nalez = _probe_claudeai()
        if nalez is None:
            return zaz.get("tools") or [], "Nástroje se nepodařilo zjistit (Claude Code neodpověděl)."
        cache = _cache()
        for jm, tools in nalez.items():
            if tools:
                cache[jm] = {"at": time.time(), "tools": tools}
        try:
            tmp = _cache_cesta() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(cache, fh)
            os.replace(tmp, _cache_cesta())
        except OSError:
            pass
        if nalez.get(jmeno):
            return nalez[jmeno], ""
        return [], "Napojení se při zjišťování nestihlo připojit — zkus to za chvíli."


# ── nástroje serveru ──
def _definice(jmeno):
    """Registrace serveru z ~/.claude.json (uživatelská, pak projektové)."""
    data = core._claude_json() or {}
    s = (data.get("mcpServers") or {}).get(jmeno)
    if s:
        return s
    for meta in (data.get("projects") or {}).values():
        if isinstance(meta, dict) and jmeno in (meta.get("mcpServers") or {}):
            return meta["mcpServers"][jmeno]
    return None


def _z_cache(jmeno):
    nazev = "".join(c if c.isalnum() or c in "-_." else "_" for c in jmeno) + ".json"
    try:
        with open(os.path.join(_cfg(), "hub-mcp-lazy", nazev), encoding="utf-8") as fh:
            return (json.load(fh).get("tools/list") or {}).get("tools")
    except (OSError, ValueError, AttributeError):
        return None


def _rpc_cti(proc, cekej_id, do):
    while time.time() < do:
        radek = proc.stdout.readline()
        if not radek:
            return None
        try:
            msg = json.loads(radek)
        except ValueError:
            continue
        if msg.get("id") == cekej_id:
            return msg
    return None


def _zivy_stdio(sp, timeout=25):
    cmd = sp.get("command")
    if not cmd:
        return None
    args = [str(a) for a in sp.get("args") or []]
    if os.path.basename(str(cmd)) == "mcp_lazy.py" or "mcp_lazy.py" in args[:1]:
        if "--" not in args:
            return None
        args = args[args.index("--") + 1:]
        cmd, args = args[0], args[1:]
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (sp.get("env") or {}).items()})
    try:
        proc = subprocess.Popen([str(cmd)] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, env=env, cwd=core.HOME)
    except OSError:
        return None
    vysl = {}

    def beh():
        do = time.time() + timeout

        def posli(m):
            proc.stdin.write(json.dumps(m) + "\n")
            proc.stdin.flush()
        try:
            posli({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {},
                "clientInfo": {"name": "aladin-opravneni", "version": "1"}}})
            if not _rpc_cti(proc, 1, do):
                return
            posli({"jsonrpc": "2.0", "method": "notifications/initialized"})
            posli({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            r = _rpc_cti(proc, 2, do)
            vysl["tools"] = ((r or {}).get("result") or {}).get("tools")
        except (OSError, ValueError):
            pass
    t = threading.Thread(target=beh, daemon=True)
    t.start()
    t.join(timeout + 2)
    try:
        proc.kill()
    except OSError:
        pass
    return vysl.get("tools")


def _zivy_http(sp, timeout=12):
    url = sp.get("url")
    if not url or not str(url).startswith(("http://", "https://")):
        return None, "Adresa napojení chybí."
    hlavicky = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    hlavicky.update({str(k): str(v) for k, v in (sp.get("headers") or {}).items()})

    def post(body, extra=None):
        req = urllib.request.Request(url, json.dumps(body).encode(), {**hlavicky, **(extra or {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read(2_000_000).decode("utf-8", "replace")
            sid = r.headers.get("Mcp-Session-Id")
        for blok in (text.split("\n") if text.lstrip().startswith(("event", "data")) else [text]):
            blok = blok.strip()
            if blok.startswith("data:"):
                blok = blok[5:].strip()
            if blok.startswith("{"):
                try:
                    return json.loads(blok), sid
                except ValueError:
                    pass
        return {}, sid
    try:
        _, sid = post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "aladin-opravneni", "version": "1"}}})
        extra = {"Mcp-Session-Id": sid} if sid else {}
        r, _ = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, extra)
        return (r.get("result") or {}).get("tools"), ""
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return None, "Napojení chce přihlášení — nástroje se ukážou, až se přihlásíš."
        return None, "Server odpověděl chybou %s." % exc.code
    except Exception:
        return None, "Server neodpověděl."


def nastroje(jmeno, obnovit=False):
    """{"ok", "nastroje": [{name, popis, cteni}], "zdroj", "poznamka"}."""
    if not _JMENO.match(str(jmeno or "")):
        return {"ok": False, "nastroje": [], "poznamka": "Neplatný název napojení."}
    tools, zdroj, pozn = _z_cache(jmeno), "cache", ""
    if not tools and jmeno.startswith("claude.ai "):
        jmena, pozn = nastroje_claudeai(jmeno, bool(obnovit))
        tools, zdroj = [{"name": n} for n in jmena if _NASTROJ.match(n)], "claude.ai"
    elif not tools:
        sp = _definice(jmeno)
        if not sp:
            pozn = "Napojení není zapsané v ~/.claude.json."
        elif sp.get("type") in ("http", "sse") or sp.get("url"):
            tools, pozn = _zivy_http(sp)
            zdroj = "server"
        else:
            tools = _zivy_stdio(sp)
            zdroj = "server"
            if not tools:
                pozn = "Server nástroje nevypsal (nespustil se, nebo to trvalo moc dlouho)."
    out = []
    for t in tools or []:
        if not isinstance(t, dict) or not _NASTROJ.match(str(t.get("name") or "")):
            continue
        ann = t.get("annotations") or {}
        popis = str(t.get("description") or "").strip().split("\n\n")[0]
        popis = " ".join(popis.split())[:240]
        out.append({"name": t["name"], "title": str(t.get("title") or ann.get("title") or "")[:80],
                    "popis": popis, "cteni": bool(ann.get("readOnlyHint"))})
    return {"ok": True, "nastroje": out, "zdroj": zdroj if out else "", "poznamka": "" if out else pozn}


# ── obsah pluginu ──
def _cesta_pluginu(pid):
    try:
        with open(os.path.join(_cfg(), "plugins", "installed_plugins.json"), encoding="utf-8") as fh:
            zaznamy = (json.load(fh).get("plugins") or {}).get(pid) or []
    except (OSError, ValueError):
        return ""
    zaznamy = sorted(zaznamy, key=lambda z: z.get("scope") != "user")
    for z in zaznamy:
        if z.get("installPath") and os.path.isdir(z["installPath"]):
            return z["installPath"]
    return ""


def _popis_md(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(4000)
    except OSError:
        return ""
    m = re.search(r"^description:\s*(.+)$", text, re.M)
    return (m.group(1).strip().strip("\"'") if m else "")[:240]


def obsah_pluginu(pid):
    """{"skilly": [...], "prikazy": [...], "agenti": [...], "mcp": [...]} z instalační složky."""
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,120}", str(pid or "")):
        return {"ok": False}
    root = _cesta_pluginu(pid)
    out = obsah_slozky(root) if root else {"ok": True, "skilly": [], "prikazy": [], "agenti": [], "mcp": []}
    out["slozka"] = bool(root)
    return out


def obsah_slozky(root):
    """Co je ve složce pluginu (skilly, příkazy, agenti, MCP, hooks)."""
    out = {"ok": True, "skilly": [], "prikazy": [], "agenti": [], "mcp": [], "hooks": False}

    def md(podslozka, hluboko=False):
        res = []
        base = os.path.join(root, podslozka)
        if not os.path.isdir(base):
            return res
        for nm in sorted(os.listdir(base))[:200]:
            p = os.path.join(base, nm)
            if hluboko and os.path.isdir(p) and os.path.isfile(os.path.join(p, "SKILL.md")):
                res.append({"name": nm, "popis": _popis_md(os.path.join(p, "SKILL.md"))})
            elif not hluboko and nm.endswith(".md") and os.path.isfile(p):
                res.append({"name": nm[:-3], "popis": _popis_md(p)})
        return res
    out["skilly"] = md("skills", True)
    out["prikazy"] = md("commands")
    out["agenti"] = md("agents")
    serv = {}
    for rel in (".mcp.json", os.path.join(".claude-plugin", "plugin.json")):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            s = d.get("mcpServers") if isinstance(d.get("mcpServers"), dict) else (d if rel == ".mcp.json" else {})
            for k, v in (s or {}).items():
                if isinstance(v, dict):
                    serv[k] = v.get("url") or v.get("command") or ""
    out["mcp"] = [{"name": k, "cil": str(v)[:160]} for k, v in serv.items()]
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), encoding="utf-8-sig") as fh:
            out["hooks"] = bool((json.load(fh) or {}).get("hooks"))
    except (OSError, ValueError, AttributeError):
        pass
    out["hooks"] = out["hooks"] or os.path.isfile(os.path.join(root, "hooks", "hooks.json"))
    return out
