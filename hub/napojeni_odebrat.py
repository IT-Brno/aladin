"""
Odebrání napojení (MCP) z Nastavení → Napojení — u každého jasně: jde, nebo
odkud napojení pochází a jak se ho zbavit.

Seznam v hub/core.py (`mcp_list`) zná napojení z `claude mcp list` puštěného
v domovské složce: uživatelská (`~/.claude.json` → mcpServers), konektory
z účtu claude.ai, z pluginů a spravovaná správcem. Tenhle modul ho doplní
o napojení zapsaná jen pro jednu složku (`~/.claude.json` → projects →
mcpServers, scope „local“), která by jinak vůbec nebyla vidět, a ke každému
řádku přidá `odebrat`: {lze, kde, jak, odkaz}.

Odebrání = `claude mcp logout` (přihlášení OAuth z úložiště Claude Code)
a `claude mcp remove`. Co by po odhlášení zůstalo osiřelé v
~/.claude/.credentials.json pod jménem serveru (token, registrace klienta
OAuth), se dočistí — ale jen když napojení toho jména už nikde jinde není.
Projeví se v nově otevřených chatech; běžící si napojení drží do zavření.
"""
import json
import os
import re
import shutil
import subprocess

from . import core

APP_JMENA = ("playwright", "pocitac", "server")
APP_SKRIPTY = re.compile(r"(playwright_bridge|pocitac_mcp|gemini_mcp|server_mcp|server_napojeni_mcp|"
                         r"pomocnici_mcp|sdilene_mcp)\.py")
CLAUDEAI_KONEKTORY = "https://claude.ai/settings/connectors"
PLATI_OD = "Projeví se v nově otevřených chatech — v těch, co už běží, zůstane do jejich zavření."


def _projekty_local():
    """[(jméno, složka projektu, záznam)] z ~/.claude.json → projects → mcpServers."""
    out = []
    for proj, meta in (core._claude_json().get("projects") or {}).items():
        if not isinstance(meta, dict):
            continue
        for name, entry in (meta.get("mcpServers") or {}).items():
            out.append((str(name), str(proj), entry))
    return out


def _info(s):
    """{lze, kde, jak, odkaz} pro jeden řádek seznamu."""
    name = str(s.get("name") or "")
    target = str(s.get("target") or "")
    scope = s.get("scope") or ""
    if name.startswith("claude.ai "):
        acct = core.claude_account().get("email") or ""
        return {"lze": False, "kde": "Konektor z účtu claude.ai" + (f" ({acct})" if acct else ""),
                "jak": "Patří tvému účtu na claude.ai, ne tomuhle počítači. Odeber ho na claude.ai → "
                       "Nastavení → Konektory; z Aladina pak zmizí sám (v nových chatech).",
                "odkaz": CLAUDEAI_KONEKTORY}
    if name.startswith("plugin:"):
        plugin = name.split(":")[1] if name.count(":") >= 2 else name[len("plugin:"):]
        return {"lze": False, "kde": f"Součást pluginu {plugin}",
                "jak": f"Přidal ho plugin {plugin}. Odeber nebo vypni plugin v Napojení a pluginy → "
                       "Pluginy → Moje — napojení zmizí s ním.", "odkaz": ""}
    if name.startswith("sdilene-") or "sdilene_mcp" in target:
        return {"lze": False, "kde": "Sdílí ho s tebou kolega",
                "jak": "Přihlášení zůstává u kolegy. Přestat ho sdílet může jen on (u svého účtu "
                       "v Napojení tlačítko Sdílet).", "odkaz": ""}
    if name in ("server",) or "server_napojeni_mcp" in target or "server_mcp.py" in target:
        return {"lze": False, "kde": "Napojení ze serveru",
                "jak": "Aladin ho drží podle přihlášení k serveru. Vypnout jde v Nastavení → Napojení a pluginy → "
                       "Napojení ze serveru, odebrat ho na serveru, kde je nastavené.", "odkaz": ""}
    if name in APP_JMENA or APP_SKRIPTY.search(target):
        return {"lze": False, "kde": "Součást appky",
                "jak": "Spravuje ho Aladin sám — bez něj by nefungoval prohlížeč nebo spojení s počítačem.",
                "odkaz": ""}
    if scope == "user":
        return {"lze": True, "kde": "Všechny projekty (tvoje nastavení Claude Code)", "jak": "", "odkaz": ""}
    if scope in ("local",) or (scope == "project" and s.get("state") != "local"):
        kde = s.get("where") or ""
        if kde and os.path.isdir(kde):
            return {"lze": True, "kde": f"Jen ve složce {kde}", "jak": "", "odkaz": ""}
        return {"lze": False, "kde": f"Jen ve složce {kde}" if kde else "Jen v jedné složce",
                "jak": "Složka projektu už neexistuje, takže se napojení nikde nespustí. Odebrat ho jde "
                       "příkazem `claude mcp remove " + name + " -s local` puštěným v té složce.",
                "odkaz": ""}
    if scope == "project":
        kde = s.get("where") or ""
        return {"lze": False, "kde": f"Soubor .mcp.json ve složce {kde}" if kde else "Soubor .mcp.json v projektu",
                "jak": "Je zapsané v souboru .mcp.json, který patří projektu (a často i repozitáři — "
                       "mají ho tak všichni v týmu). Odeber záznam z toho souboru, nebo si ho jen pro sebe "
                       "vypni v chatu v té složce příkazem /mcp.", "odkaz": ""}
    return {"lze": False, "kde": "Nastavil správce",
            "jak": "Napojení není v tvém nastavení — přidal ho správce (spravovaná nastavení počítače nebo "
                   "serveru). Odebrat ho může jen on.", "odkaz": ""}


def doplnit(data):
    """Kopie výsledku `mcp_list` s napojeními jen pro složku a s `odebrat` u každého."""
    if not isinstance(data, dict):
        return data
    servers = [dict(s) for s in data.get("servers") or [] if isinstance(s, dict)]
    videne = {(s.get("name"), s.get("where") or "") for s in servers}
    for name, proj, entry in _projekty_local():
        if (name, proj) in videne:          # stejné jméno uživatelsky je jiné napojení
            continue
        servers.append({"name": name, "target": core._mcp_target(entry), "state": "local",
                        "status": "jen v téhle složce", "scope": "local", "where": proj,
                        "removable": os.path.isdir(proj)})
        videne.add((name, proj))
    for s in servers:
        if s.get("scope") == "project" and s.get("state") != "local" and \
                any(n == s["name"] and p == s.get("where") for n, p, _ in _projekty_local()):
            s["scope"] = "local"               # ze ~/.claude.json, ne ze souboru .mcp.json
        s["odebrat"] = _info(s)
        s["removable"] = bool(s["odebrat"]["lze"])
    return dict(data, servers=servers)


def _run(argv, cwd):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, cwd=cwd, timeout=45,
                           stdin=subprocess.DEVNULL, creationflags=getattr(core, "_NO_WINDOW", 0))
        return r.returncode, (r.stderr or r.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def _nekde_jinde(name):
    """Je napojení toho jména pořád někde zapsané (uživatelsky, v jiné složce)?"""
    data = core._claude_json()
    if name in (data.get("mcpServers") or {}):
        return True
    return any(n == name for n, _p, _e in _projekty_local())


def _credentials_soubor():
    return os.path.join(core.CLAUDE_DIR, ".credentials.json")


def docistit_prihlaseni(name):
    """Smaže z ~/.claude/.credentials.json to, co patří serveru `name` a po
    `claude mcp logout` tam zůstalo (token, registrace klienta OAuth).
    Klíče jsou `<jméno>|<otisk>`; nic jiného se nemění. Vrací počet smazaných."""
    path = _credentials_soubor()
    try:
        pred = os.stat(path).st_mtime_ns
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return 0
    if not isinstance(data, dict):
        return 0
    smazano = 0
    for sekce in ("mcpOAuth", "mcpOAuthClientConfig"):
        blok = data.get(sekce)
        if not isinstance(blok, dict):
            continue
        for k in list(blok):
            v = blok[k]
            jmeno = k.split("|", 1)[0]
            if jmeno == name or (isinstance(v, dict) and v.get("serverName") == name):
                del blok[k]
                smazano += 1
    if not smazano:
        return 0
    tmp = path + ".hub-tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    # Claude Code soubor mezitím přepsal (obnova přihlášení) — jeho verze
    # vyhrává, osiřelý záznam počká na příště. Nikdy nepřepsat čerstvý token.
    try:
        if os.stat(path).st_mtime_ns != pred:
            os.remove(tmp)
            return 0
    except OSError:
        os.remove(tmp)
        return 0
    os.replace(tmp, path)
    return smazano


def zrusit_prihlasovani(name):
    """Rozdělané `claude mcp login <name>` (hub/connect.py) — po odebrání by jen
    čekalo, a kdyby doběhlo, zapsalo by token napojení, které už není."""
    try:
        from . import connect
        with connect._LOCK:
            ids = [lid for lid, lg in connect._LOGINS.items() if getattr(lg, "name", None) == name]
        for lid in ids:
            connect.login_cancel(lid)
        return len(ids)
    except Exception:  # noqa: BLE001 — úklid navíc
        return 0


def po_odebrani(name):
    """Úklid po odebrání účtu služby (connect.remove_account): osiřelé přihlášení."""
    name = str(name or "")
    if not name or "@" in name or _nekde_jinde(name):    # Google účet = e-mail, ne server
        return 0
    zrusit_prihlasovani(name)
    try:
        return docistit_prihlaseni(name)
    except OSError:
        return 0


def odebrat(name, scope="user", path=""):
    """Odebere napojení i s přihlášením. {ok, detail}."""
    name = str(name or "").strip()
    if not name or len(name) > 200 or name.startswith("-"):
        return {"ok": False, "detail": "Neplatný název napojení."}
    claude = shutil.which("claude")
    if not claude:
        return {"ok": False, "detail": "Claude Code CLI (claude) není v PATH."}
    scope = "local" if scope in ("local", "project") else "user"
    if scope == "user":
        cwd = core.HOME
        if name not in (core._claude_json().get("mcpServers") or {}):
            return {"ok": False, "detail": "Tohle napojení v tvém nastavení není — "
                                           "podívej se u něj, odkud pochází."}
        info = _info({"name": name, "scope": "user",
                      "target": core._mcp_target((core._claude_json().get("mcpServers") or {}).get(name))})
    else:
        cwd = os.path.expanduser(str(path or ""))
        if not any(n == name and p == cwd for n, p, _e in _projekty_local()):
            return {"ok": False, "detail": "Tohle napojení v té složce zapsané není."}
        if not os.path.isdir(cwd):
            return {"ok": False, "detail": "Složka projektu už neexistuje."}
        info = _info({"name": name, "scope": "local", "where": cwd,
                      "target": core._mcp_target(next(e for n, p, e in _projekty_local()
                                                      if n == name and p == cwd))})
    if not info["lze"]:
        return {"ok": False, "detail": info["jak"] or "Tohle napojení odebrat nejde."}
    # Nejdřív odhlásit — po odebrání registrace by token zůstal v úložišti.
    zrusit_prihlasovani(name)
    _run([claude, "mcp", "logout", name], cwd)
    rc, out = _run([claude, "mcp", "remove", name, "-s", scope], cwd)
    if scope == "user":
        zbylo = name in (core._claude_json().get("mcpServers") or {})
    else:
        zbylo = any(n == name and p == cwd for n, p, _e in _projekty_local())
    if zbylo:
        return {"ok": False, "detail": (out or "Claude Code napojení neodebral.")[:300]}
    if not _nekde_jinde(name):
        try:
            docistit_prihlaseni(name)
        except OSError as exc:
            core.log(f"MCP {name}: přihlášení se nepodařilo dočistit: {exc}", "warn")
    core.log(f"MCP {name}: odebráno ({scope}) i s přihlášením")
    try:
        from . import connect
        connect.write_claude_md()
        connect._recheck()
    except Exception as exc:  # noqa: BLE001 — odebrání se povedlo, tohle je jen úklid
        core.log(f"MCP {name}: po odebrání se nepovedl úklid: {exc}", "warn")
    return {"ok": True, "detail": f"Napojení {name} je pryč, i s přihlášením. {PLATI_OD}"}
