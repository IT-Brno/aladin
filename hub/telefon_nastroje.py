"""
Rychlé nástroje napojení (MCP) pro Křemílka v hovoru — bez Clauda.

Otázka přes telefon_zeptej spustí v prostoru celého Clauda (9–47 s). Na „co mám
dnes v Todoistu“ stačí jedno volání napojení, které trvá zlomek vteřiny:

  telefon_nastroje  nástroje napojení v prostoru, které JEN ČTOU
                    (`readOnlyHint` od serveru), s krátkým popisem a parametry
  telefon_nastroj   jedno volání takového nástroje, výsledek jako text

Co něco mění, tudy nejde nikdy — to dělá Claude přes telefon_zeptej až po
nahlas řečeném souhlasu. Napojení a nástroje, které má uživatel vypnuté nebo
zakázané (Nastavení → Napojení, Křemílek → napojení pro hovor), se nenabídnou
ani nezavolají. Přihlášení se bere to, které si u napojení uložil Claude Code
(~/.claude/.credentials.json); když vypršelo, napojení se vynechá — obnovuje ho
jen Claude Code, dvojí obnovení by ho odhlásilo.
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import core, mcp_nastroje

SEZNAM_PLATI_S = 24 * 3600
SEZNAM_S = 12               # nejdéle na zjištění nástrojů jednoho napojení
VOLANI_S = 10
VYSLEDEK_MAX = 8000
NASTROJU_MAX = 40           # z jednoho napojení
# Prohlížeč a ovládání počítače nejsou „zeptat se na data“, i kdyby se tvářily jako čtení.
VYNECHAT = {"playwright", "pocitac"}
_zamek = threading.Lock()


class Chyba(Exception):
    pass


# ── spojení s napojením ──
def _prihlaseni(jmeno, url):
    """Token, který si u napojení uložil Claude Code; None = není, "" = vypršel."""
    try:
        with open(os.path.join(mcp_nastroje._cfg(), ".credentials.json"), encoding="utf-8") as fh:
            ulozene = json.load(fh).get("mcpOAuth") or {}
    except (OSError, ValueError, AttributeError):
        return None
    for v in ulozene.values():
        if isinstance(v, dict) and v.get("serverName") == jmeno and v.get("serverUrl") == url and v.get("accessToken"):
            konci = float(v.get("expiresAt") or 0) / 1000
            return "" if konci and konci < time.time() + 30 else v["accessToken"]
    return None


class _Http:
    def __init__(self, jmeno, sp, timeout):
        self.url, self.do = str(sp.get("url") or ""), time.time() + timeout
        if not self.url.startswith("https://"):
            raise Chyba("Napojení nemá bezpečnou adresu.")
        self.hlavicky = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                         **{str(k): str(v) for k, v in (sp.get("headers") or {}).items()}}
        if not any(k.lower() == "authorization" for k in self.hlavicky):
            token = _prihlaseni(jmeno, self.url)
            if token == "":
                raise Chyba("Přihlášení napojení vypršelo.")
            if token:
                self.hlavicky["Authorization"] = "Bearer " + token
        self.n = 0
        self.zavolej("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "aladin-telefon", "version": "1"}})
        self._posli({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)

    def _posli(self, zprava, cekej):
        req = urllib.request.Request(self.url, json.dumps(zprava).encode(), self.hlavicky)
        try:
            with urllib.request.urlopen(req, timeout=max(0.5, self.do - time.time())) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.hlavicky["Mcp-Session-Id"] = sid
                if cekej is None:
                    return None
                if "event-stream" not in (r.headers.get("Content-Type") or ""):
                    return json.loads(r.read(4_000_000).decode("utf-8", "replace"))
                data = []
                for radek in r:                 # proud nemusí skončit: stačí odpověď na naše id
                    if time.time() > self.do:
                        break
                    radek = radek.decode("utf-8", "replace").rstrip("\r\n")
                    if radek.startswith("data:"):
                        data.append(radek[5:].lstrip())
                    elif not radek and data:
                        try:
                            m = json.loads("\n".join(data))
                        except ValueError:
                            m = {}
                        data = []
                        if isinstance(m, dict) and m.get("id") == cekej:
                            return m
        except urllib.error.HTTPError as exc:
            if cekej is None:
                return None
            raise Chyba("Napojení chce přihlášení." if exc.code in (401, 403) else
                        "Napojení odpovědělo chybou %s." % exc.code) from None
        except (OSError, ValueError):
            if cekej is None:
                return None
            raise Chyba("Napojení neodpovědělo.") from None
        raise Chyba("Napojení neodpovědělo.")

    def zavolej(self, metoda, params):
        self.n += 1
        m = self._posli({"jsonrpc": "2.0", "id": self.n, "method": metoda, "params": params}, self.n)
        return _vysledek(m)

    def zavri(self):
        pass


class _Stdio:
    def __init__(self, jmeno, sp, timeout):
        cmd, args = sp.get("command"), [str(a) for a in sp.get("args") or []]
        if not cmd:
            raise Chyba("Napojení nemá příkaz.")
        env = {**os.environ, **{k: str(v) for k, v in (sp.get("env") or {}).items()}}
        try:
            self.proc = subprocess.Popen([str(cmd)] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, env=env, cwd=core.HOME)
        except OSError:
            raise Chyba("Napojení se nespustilo.") from None
        self.n = 0
        self.hlidac = threading.Timer(timeout, self.zavri)     # zabitý proces ukončí i čekání na řádek
        self.hlidac.daemon = True
        self.hlidac.start()
        try:
            self.zavolej("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                        "clientInfo": {"name": "aladin-telefon", "version": "1"}})
            self._posli({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Chyba:
            self.zavri()
            raise

    def _posli(self, m):
        try:
            self.proc.stdin.write(json.dumps(m) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            raise Chyba("Napojení neodpovědělo.") from None

    def zavolej(self, metoda, params):
        self.n += 1
        self._posli({"jsonrpc": "2.0", "id": self.n, "method": metoda, "params": params})
        while True:
            radek = self.proc.stdout.readline()
            if not radek:
                raise Chyba("Napojení neodpovědělo.")
            try:
                m = json.loads(radek)
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("id") == self.n and "method" not in m:
                return _vysledek(m)

    def zavri(self):
        self.hlidac.cancel()
        try:
            self.proc.kill()
            self.proc.wait(2)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _vysledek(m):
    if not isinstance(m, dict) or m.get("error"):
        raise Chyba(str(((m or {}).get("error") or {}).get("message") or "Napojení vrátilo chybu.")[:300])
    return m.get("result") or {}


def _spoj(jmeno, sp, timeout):
    return (_Http if sp.get("url") else _Stdio)(jmeno, sp, timeout)


# ── která napojení a nástroje ──
def _napojeni(bez):
    """{jméno: registrace} uživatelských napojení, která hovor smí použít."""
    vse = core._claude_json().get("mcpServers") or {}
    bez = {str(x) for x in bez} if isinstance(bez, list) else set()
    vypnuta = set(mcp_nastroje.vypnuta()["servery"])
    return {j: sp for j, sp in vse.items() if isinstance(sp, dict) and j not in bez | vypnuta | VYNECHAT
            and mcp_nastroje.povoleni(j)["server"] != "deny"}


def _parametry(schema):
    """„filter*, limit“ — jména parametrů, hvězdička = povinný; u výčtu i hodnoty."""
    schema = schema if isinstance(schema, dict) else {}
    povinne, out = set(schema.get("required") or []), []
    vlastnosti = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    for jm, p in sorted(vlastnosti.items(), key=lambda x: x[0] not in povinne)[:8]:
        p = p if isinstance(p, dict) else {}
        vycet = "=" + "|".join(str(x) for x in p["enum"][:6]) if isinstance(p.get("enum"), list) else ""
        typ = {"array": "[]", "object": "{}"}.get(p.get("type"), "")
        out.append(jm + typ + ("*" if jm in povinne else "") + vycet)
    return ", ".join(out)


def _zjisti(jmeno, sp):
    s = _spoj(jmeno, sp, SEZNAM_S)
    try:
        tools = s.zavolej("tools/list", {}).get("tools") or []
    finally:
        s.zavri()
    # Seznamy a hledání napřed: na ty se člověk po telefonu ptá, a dlouhý výčet se krátí od konce.
    tools = sorted((t for t in tools if isinstance(t, dict)), key=lambda t: not re.match(
        r"(list|search|find|hledat|seznam|prehled|get[-_]?(tasks|projects|me)\b)", str(t.get("name") or "")))
    return [{"name": t["name"], "popis": " ".join(str(t.get("description") or t.get("title") or "").split())[:200],
             "parametry": _parametry(t.get("inputSchema"))}
            for t in tools if mcp_nastroje._NASTROJ.match(str(t.get("name") or ""))
            and (t.get("annotations") or {}).get("readOnlyHint") is True]


def _soubor():
    return os.path.join(mcp_nastroje._cfg(), "hub-telefon-nastroje.json")


def _seznam():
    try:
        with open(_soubor(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _podpis(sp):
    return json.dumps([sp.get("url"), sp.get("command"), sp.get("args")], sort_keys=True)


def _nacti(chci):
    """Nástroje pro napojení `chci` ({jméno: registrace}); co chybí nebo je staré, zjistí všechna naráz."""
    cache, ted = _seznam(), time.time()
    chybi = [j for j, sp in chci.items() if (cache.get(j) or {}).get("podpis") != _podpis(sp)
             or ted - float((cache.get(j) or {}).get("kdy") or 0) > SEZNAM_PLATI_S]
    nove = {}

    def jedno(j):
        try:
            nove[j] = {"kdy": time.time(), "podpis": _podpis(chci[j]), "nastroje": _zjisti(j, chci[j])}
        except Chyba as exc:
            core.log(f"telefon: nástroje napojení {j}: {exc}")
        except Exception as exc:  # noqa: BLE001 — jedno rozbité napojení nesmí vzít ostatní
            core.log(f"telefon: nástroje napojení {j}: {type(exc).__name__}")
    vlakna = [threading.Thread(target=jedno, args=(j,), daemon=True) for j in chybi]
    for v in vlakna:
        v.start()
    konec = time.time() + SEZNAM_S + 3
    for v in vlakna:
        v.join(max(0.1, konec - time.time()))
    if nove:
        with _zamek:
            cache = {**_seznam(), **nove}
            tmp = _soubor() + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(cache, fh, ensure_ascii=False)
                os.replace(tmp, _soubor())
            except OSError:
                pass
    return {j: (cache.get(j) or {}).get("nastroje") or [] for j in chci
            if (cache.get(j) or {}).get("podpis") == _podpis(chci[j])}


def _povolene(chci):
    out = {}
    for j, tools in _nacti(chci).items():
        zakazane = {n for n, rezim in mcp_nastroje.povoleni(j)["nastroje"].items() if rezim == "deny"}
        out[j] = [t for t in tools if t["name"] not in zakazane]
    return out


def _prihlasene(jmeno, sp):
    """Napojení s vypršelým přihlášením se nenabízí (volání by stejně neprošlo)."""
    return not sp.get("url") or _prihlaseni(jmeno, str(sp["url"])) != ""


# ── nástroje pro Křemílka ──
def nastroje(a):
    chci = {j: sp for j, sp in _napojeni(a.get("bez_napojeni")).items() if _prihlasene(j, sp)}
    return {"napojeni": [{"nazev": j, "nastroje": t[:NASTROJU_MAX]} for j, t in sorted(_povolene(chci).items()) if t]}


def nastroj(a):
    jmeno, nazev = str(a.get("napojeni") or ""), str(a.get("nastroj") or "")
    params = a.get("parametry") if isinstance(a.get("parametry"), dict) else {}
    sp = _napojeni(a.get("bez_napojeni")).get(jmeno)
    if not sp or nazev not in {t["name"] for t in _povolene({jmeno: sp}).get(jmeno) or []}:
        raise Chyba("Tenhle nástroj napřímo použít nejde.")
    t0 = time.time()
    try:
        s = _spoj(jmeno, sp, VOLANI_S)
        try:
            r = s.zavolej("tools/call", {"name": nazev, "arguments": params})
        finally:
            s.zavri()
    except Chyba as exc:
        return {"ok": False, "chyba": str(exc)}
    text = "\n".join(str(c.get("text") or "") for c in r.get("content") or []
                     if isinstance(c, dict) and c.get("type") == "text").strip()
    if not text and r.get("structuredContent"):
        text = json.dumps(r["structuredContent"], ensure_ascii=False)
    core.log(f"telefon: {jmeno}/{nazev} za {time.time() - t0:.1f} s")
    if r.get("isError"):
        return {"ok": False, "chyba": text[:300] or "Nástroj vrátil chybu."}
    return {"ok": True, "vysledek": text[:VYSLEDEK_MAX]}
