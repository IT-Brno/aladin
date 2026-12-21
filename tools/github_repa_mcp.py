#!/usr/bin/env python3
"""
Most na GitHub jen do vybraných repozitářů — stdio MCP server pro Claude Code.

    github_repa_mcp.py --ucet github-<login> [--agent <id agenta>]

Zaregistruje ho hub místo přímého napojení na MCP server GitHubu, když je
v Nastavení → Napojení → GitHub zapnuté „jen vybraná repa“ (hub/github_repa.py,
srovnej). Zprávy JSON-RPC přeposílá na vzdálený server GitHubu
(Streamable HTTP, adresa a token v proměnných GITHUB_REPA_URL/TOKEN — nebo,
u agenta, z registrace účtu v ~/.claude.json), ale každou nejdřív prožene
hub.github_repa.Filtr:

* volání nástroje do repozitáře mimo seznam se neodešle — Claude dostane
  chybu s tím, kam smí,
* do repa „jen čtení“ neprojde nástroj, který něco mění,
* hledání se zúží na povolená repa, výsledky se ještě jednou procedí,
* nástroje, které by se vždycky odmítly (gisty, organizace…), Claude nevidí.

Seznam rep se čte z ~/.claude/hub-github-repa.json při každém volání, takže
změna v nastavení platí hned. Bez seznamu (smazaný soubor, vypnuté omezení
u agenta s vlastním seznamem…) se nepustí nic — most je zavřený, ne otevřený.

Jen standardní knihovna. Každý požadavek ve vlastním vlákně.
"""
import argparse
import http.client
import json
import os
import ssl
import sys
import threading
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import github_repa as G  # noqa: E402

TIMEOUT = 180
MAX_MESSAGE = 8 * 1024 * 1024
_out = threading.Lock()


def emit(msg):
    with _out:
        sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _claude_json():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    for path in (base.rstrip("/\\") + ".json", os.path.join(base, ".claude.json")):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            continue
    return {}


def _lina_puvodni(entry):
    """Záznam zabalený do mcp_lazy.py → původní (bez importu hubu)."""
    args = [str(a) for a in (entry.get("args") or [])] if isinstance(entry, dict) else []
    if args and os.path.basename(args[0]) == "mcp_lazy.py" and "--" in args:
        rest = args[args.index("--") + 1:]
        if rest:
            return dict(entry, command=rest[0], args=rest[1:])
    return entry


def upstream_udaje(ucet):
    token, url = os.environ.get(G._TOKEN_ENV, ""), os.environ.get(G._URL_ENV, "")
    if token:
        return token, url or G.VYCHOZI_URL
    entry = _lina_puvodni((_claude_json().get("mcpServers") or {}).get(ucet) or {})
    return G.token_a_url(entry)


class Pravidla:
    """Seznam rep ze souboru, znovu načtený, když se soubor změní."""

    def __init__(self, ucet, agent):
        self.ucet, self.agent = ucet, agent
        self._klic, self._p = None, G.Pravidla()

    def __call__(self):
        try:
            st = os.stat(G.soubor())
            klic = (st.st_mtime_ns, st.st_size)
        except OSError:
            klic = None
        if klic != self._klic:
            data = G.nacti()
            p = G.pravidla_agenta(self.agent, self.ucet, data) if self.agent \
                else G.pravidla_uctu(self.ucet, data)
            self._p, self._klic = p or G.Pravidla(), klic
        return self._p


class Upstream:
    """Vzdálený MCP server GitHubu (Streamable HTTP) za jedno sezení."""

    def __init__(self, url, token):
        self.url = urllib.parse.urlparse(url)
        self.token = token
        self.session = ""
        self.init = None
        self.lock = threading.Lock()

    def send(self, msg, znovu=True):
        if msg.get("method") == "initialize":
            self.init = msg
        body = json.dumps(msg).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "claude-code-hub-repa/1",
                   "Accept": "application/json, text/event-stream"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        path = (self.url.path or "/") + ("?" + self.url.query if self.url.query else "")
        if self.url.scheme == "https":
            conn = http.client.HTTPSConnection(self.url.hostname, self.url.port or 443,
                                               timeout=TIMEOUT, context=ssl.create_default_context())
        elif self.url.hostname in ("127.0.0.1", "localhost", "::1"):
            conn = http.client.HTTPConnection(self.url.hostname, self.url.port or 80, timeout=TIMEOUT)
        else:
            raise RuntimeError("MCP server GitHubu musí být na https.")
        try:
            conn.request("POST", path, body=body, headers=headers)
            resp = conn.getresponse()
            if msg.get("method") == "initialize" and resp.getheader("Mcp-Session-Id"):
                self.session = resp.getheader("Mcp-Session-Id")
            if resp.status == 404 and self.session and znovu and self.init and msg is not self.init:
                resp.read(64 * 1024)
                self.session = ""               # server sezení zapomněl → znovu
                self.send(self.init, znovu=False)
                self.send({"jsonrpc": "2.0", "method": "notifications/initialized"}, znovu=False)
                return self.send(msg, znovu=False)
            if resp.status == 202 or "id" not in msg or "method" not in msg:
                resp.read(64 * 1024)
                return []
            if resp.status in (401, 403):
                raise RuntimeError(f"GitHub odmítl přihlášení ({resp.status}) — přihlas GitHub "
                                   "v Nastavení → Napojení znovu.")
            if resp.status >= 400:
                raise RuntimeError(f"MCP server GitHubu odpověděl {resp.status}.")
            ctype = (resp.getheader("Content-Type") or "").lower()
            if "text/event-stream" in ctype:
                return self._events(resp, msg.get("id"))
            data = json.loads(resp.read(MAX_MESSAGE).decode("utf-8") or "null")
            return data if isinstance(data, list) else [data] if data else []
        finally:
            conn.close()

    @staticmethod
    def _events(resp, want):
        out, data = [], []
        while True:
            line = resp.readline(MAX_MESSAGE)
            if not line:
                break
            line = line.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
                continue
            if line or not data:
                continue
            try:
                msg = json.loads("\n".join(data))
            except ValueError:
                msg = None
            data = []
            if isinstance(msg, dict):
                out.append(msg)
                if "method" not in msg and msg.get("id") == want:
                    break
        if data:
            try:
                msg = json.loads("\n".join(data))
                if isinstance(msg, dict):
                    out.append(msg)
            except ValueError:
                pass
        return out


def handle(msg, filtr, up):
    ven, hned = filtr.pred(msg)
    if hned is not None:
        emit(hned)
        return
    if ven is None:
        return                              # dropped by the filter (request without id)
    try:
        odpovedi = up.send(ven)
    except Exception as exc:
        if isinstance(msg, dict) and msg.get("id") is not None and "method" in msg:
            emit({"jsonrpc": "2.0", "id": msg["id"],
                  "error": {"code": -32000, "message": f"GitHub: {exc}"}})
        return
    for r in filtr.po(ven, odpovedi):
        emit(r)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ucet", required=True)
    ap.add_argument("--agent", default="")
    a = ap.parse_args(argv)
    token, url = upstream_udaje(a.ucet)
    filtr = G.Filtr(Pravidla(a.ucet, a.agent))
    up = Upstream(url, token)
    init_hotovo = threading.Event()
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("method") == "initialize":
            # Sezení vzniká initialize — ostatní požadavky počkají, až doběhne.
            handle(msg, filtr, up)
            init_hotovo.set()
            continue
        if "id" not in msg or "method" not in msg:
            handle(msg, filtr, up)          # notifikace: po pořádku, na hlavním vlákně
            continue
        _, hned = filtr.pred(msg)
        if hned is not None:
            # Odmítnuté hned — i `server/discover`, kterým se Claude Code ptá
            # PŘED initialize (a čeká na odpověď, než initialize pošle).
            emit(hned)
            continue

        def po_initu(m=msg):
            init_hotovo.wait(30)
            handle(m, filtr, up)
        threading.Thread(target=po_initu, daemon=True).start()


if __name__ == "__main__":
    main()
