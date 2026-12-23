"""
Napojení (MCP) se spouštějí až při použití — tools/mcp_lazy.py jako zástupce.

Každý chat s Claude Code si pouští všechna napojení z ~/.claude.json. Na počítači
se sedmi chaty to dělalo ~800 MB na chat (Roblox, Blender, Google, prohlížeč…),
i když je skoro žádný chat nepoužil. Hub proto napojení spouštěná příkazem
zabalí do zástupce: ten v chatu odpoví seznamem nástrojů z mezipaměti a skutečný
server pustí, až když ho Claude opravdu zavolá.

* Balí se jen napojení spouštěná příkazem (stdio). Vzdálená (http/sse) nic
  nespouštějí. Naše vlastní lehké mosty (server_mcp, server_napojeni_mcp,
  pomocníci…) se nechávají — kromě prohlížeče, který pod sebou pouští Node
  a ~200 MB.
* Mění se přes `claude mcp remove` + `claude mcp add-json` — Claude Code si
  ~/.claude.json zapisuje sám a souběžný ruční zápis by se mohl ztratit.
* Vypnout jde v Nastavení → O Aladinovi (`mcp_lina` v hub-config.json); pak se
  všechno vrátí, jak bylo.
* Jen na počítači. V prostoru na serveru napojení spravuje brána.

Kód, který porovnává registraci napojení s tím, co chce (connect.py), čte
přes `puvodni()` — obal pro něj není změna.
"""
import json
import os
import subprocess
import sys
import threading
import time

from . import core

ZASTUPCE = "mcp_lazy.py"
# Naše mosty, které jsou malé samy (Python bez závislostí) — obal by nic neušetřil.
VLASTNI_NECHAT = ("server_mcp.py", "server_napojeni_mcp.py", "pomocnici_mcp.py",
                  "pocitac_mcp.py", "sdilene_mcp.py", "gemini_mcp.py", "ecomail_mcp.py",
                  "github_repa_mcp.py")
KAZDYCH = 600
_LOCK = threading.Lock()
STAV = {"kdy": 0.0, "zabaleno": [], "chyba": ""}


def zapnuto():
    return core.CONFIG.get("mcp_lina", True) is not False


def _skript():
    for base in (os.path.join(core.CLAUDE_DIR, "tools"),
                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")):
        path = os.path.join(base, ZASTUPCE)
        if os.path.isfile(path):
            return path
    return ""


def je_zabalene(entry):
    args = [str(a) for a in (entry.get("args") or [])] if isinstance(entry, dict) else []
    return bool(args) and os.path.basename(args[0]) == ZASTUPCE and "--" in args


def puvodni(entry):
    """Záznam napojení bez zástupce — jak ho zaregistroval člověk nebo hub."""
    if not je_zabalene(entry):
        return entry
    args = [str(a) for a in entry.get("args") or []]
    rest = args[args.index("--") + 1:]
    if not rest:
        return entry
    out = dict(entry)
    out["command"], out["args"] = rest[0], rest[1:]
    return out


def _stdio(entry):
    return isinstance(entry, dict) and not entry.get("url") and \
        (entry.get("type") or "stdio") == "stdio" and bool(entry.get("command"))


def ma_zabalit(name, entry):
    if not _stdio(entry) or je_zabalene(entry):
        return False
    argv = [str(entry.get("command") or "")] + [str(a) for a in entry.get("args") or []]
    return not any(os.path.basename(a) in VLASTNI_NECHAT for a in argv)


def zabalit(name, entry, python, skript):
    out = {k: v for k, v in entry.items() if k not in ("command", "args")}
    out["type"] = "stdio"
    out["command"] = python
    out["args"] = [skript, "--name", name, "--", str(entry["command"]),
                   *[str(a) for a in entry.get("args") or []]]
    return out


def _claude():
    from . import agents
    spec = agents.resolve("claude", core._agents_extra()) or agents.CATALOG["claude"]
    return agents.which(spec)


def _prepis(claude, name, nove):
    """Vymění registraci napojení. Když add-json selže, vrátí původní."""
    stare = (core._claude_json().get("mcpServers") or {}).get(name)
    kw = {"capture_output": True, "text": True, "timeout": 60}
    if core.IS_WINDOWS:
        kw["creationflags"] = 0x08000000
    # JSON přes stdin („-“), ne v argumentech — v env bývají klíče a seznam
    # procesů vidí každý.
    subprocess.run([claude, "mcp", "remove", name, "-s", "user"], **kw)
    r = subprocess.run([claude, "mcp", "add-json", name, "-", "-s", "user"], input=json.dumps(nove), **kw)
    if r.returncode != 0 and stare:
        subprocess.run([claude, "mcp", "add-json", name, "-", "-s", "user"], input=json.dumps(stare), **kw)
        return (r.stderr or r.stdout or "").strip()[:200] or "add-json selhal"
    return ""


def srovnej():
    """Zabalí, co zabalit má (nebo při vypnutí rozbalí). → STAV"""
    if core.on_gateway() or core.TEST_MODE:
        return dict(STAV)
    with _LOCK:
        servery = core._claude_json().get("mcpServers") or {}
        claude = _claude()
        if not claude or not servery:
            STAV.update(kdy=time.time())
            return dict(STAV)
        chyby, zabaleno = [], []
        if zapnuto():
            skript = _skript()
            python = sys.executable or "python3"
            if not skript:
                STAV.update(kdy=time.time(), chyba="chybí tools/mcp_lazy.py")
                return dict(STAV)
            for name, entry in servery.items():
                if je_zabalene(entry):
                    zabaleno.append(name)
                    continue
                if not ma_zabalit(name, entry):
                    continue
                err = _prepis(claude, name, zabalit(name, entry, python, skript))
                if err:
                    chyby.append(f"{name}: {err}")
                else:
                    zabaleno.append(name)
                    core.log(f"napojení {name}: spouští se až při použití (tools/mcp_lazy.py)")
        else:
            for name, entry in servery.items():
                if je_zabalene(entry):
                    err = _prepis(claude, name, puvodni(entry))
                    if err:
                        chyby.append(f"{name}: {err}")
                    else:
                        core.log(f"napojení {name}: zase se spouští hned v každém chatu")
        STAV.update(kdy=time.time(), zabaleno=sorted(zabaleno), chyba="; ".join(chyby))
        return dict(STAV)


def hlidej():
    """Na pozadí: při startu a pak občas (přibylo napojení?)."""
    time.sleep(15)
    while True:
        try:
            srovnej()
        except Exception as exc:
            core.log_error("líné spouštění napojení", exc)
        time.sleep(KAZDYCH)


def start():
    if core.on_gateway() or core.TEST_MODE:
        return
    threading.Thread(target=hlidej, daemon=True).start()
