#!/usr/bin/env python3
"""Líné spouštění MCP serveru: skutečný server naběhne, až ho Claude použije.

    mcp_lazy.py --name JMÉNO -- <příkaz serveru> [argumenty…]

Každý chat (tab) s Claude Code si pouští všechna napojení znovu. Server přes
npx je dva procesy po ~100 MB, a když je otevřených sedm chatů, běží každé
napojení sedmkrát — i když ho skoro žádný chat nepoužije (naměřeno 28. 11. 2026:
~800 MB napojení na chat). Tenhle zástupce se v chatu tváří jako ten server:

* `initialize` a seznamy (tools/list, prompts/list, resources/list…) odpoví
  z mezipaměti (~/.claude/hub-mcp-lazy/<jméno>.json), bez spuštění serveru,
* první skutečné volání (tools/call, resources/read…) server pustí, předá mu
  `initialize` od klienta a od té chvíle jen přeposílá zprávy oběma směry,
* po spuštění si seznam nástrojů obnoví; když se změnil, řekne to klientovi
  (notifications/tools/list_changed),
* mezipaměť ještě není (první běh)? Server se pustí hned a seznam se uloží.

Jen standardní knihovna a co nejméně importů — zástupce běží v každém chatu
pro každé napojení, takže má být malý (~10 MB). Hub ho zapojuje do
~/.claude.json sám (hub/mcp_lina.py) a umí ho zase sundat.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading

VERZE = 1
LISTY = ("tools/list", "prompts/list", "resources/list", "resources/templates/list")
ZMENA = {"tools/list": "notifications/tools/list_changed",
         "prompts/list": "notifications/prompts/list_changed",
         "resources/list": "notifications/resources/list_changed"}


def _cache_dir():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(base, "hub-mcp-lazy")


class Zastupce:
    def __init__(self, name, argv):
        self.name = name
        self.argv = argv
        self.podpis = hashlib.sha1(json.dumps([VERZE, argv]).encode()).hexdigest()[:16]
        self.cesta = os.path.join(_cache_dir(), "".join(
            c if c.isalnum() or c in "-_." else "_" for c in name) + ".json")
        self.cache = self._nacti()
        self.out_lock = threading.Lock()
        self.proc = None
        self.init_params = None
        self.cekaji = {}                 # id požadavku → metoda (u seznamů kvůli mezipaměti)
        self.vnitrni = {}                # naše vlastní id → metoda
        self.n = 0
        self.ctenar = None

    # ── mezipaměť ──
    def _nacti(self):
        try:
            with open(self.cesta, encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("podpis") == self.podpis and data.get("initialize"):
                return data
        except (OSError, ValueError):
            pass
        return {"podpis": self.podpis}

    def _uloz(self):
        try:
            os.makedirs(os.path.dirname(self.cesta), exist_ok=True)
            tmp = self.cesta + f".{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.cache, fh)
            os.replace(tmp, self.cesta)
        except OSError:
            pass

    # ── komunikace ──
    def klientovi(self, msg):
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self.out_lock:
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

    def serveru(self, msg):
        self.proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def chyba(self, mid, text):
        self.klientovi({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": text}})

    # ── skutečný server ──
    def _argv(self):
        cmd = self.argv[0]
        found = shutil.which(cmd)
        return [found or cmd] + self.argv[1:]

    def spust(self):
        """Pustí server a udělá s ním initialize. Vrací chybu nebo ''."""
        if self.proc is not None:
            return ""
        kw = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "bufsize": 0}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000           # bez černého okna
        try:
            self.proc = subprocess.Popen(self._argv(), **kw)
        except OSError as exc:
            self.proc = None
            return f"Napojení {self.name} se nepodařilo spustit: {exc}"
        params = self.init_params or {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "aladin-mcp-lazy", "version": str(VERZE)}}
        try:
            self.serveru({"jsonrpc": "2.0", "id": "lazy-init", "method": "initialize", "params": params})
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    raise OSError("server skončil hned po startu")
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") == "lazy-init":
                    if "error" in msg:
                        raise OSError((msg["error"] or {}).get("message") or "initialize selhal")
                    self.cache["initialize"] = msg.get("result") or {}
                    self._uloz()
                    break
                if "method" in msg and "id" not in msg:
                    self.klientovi(msg)              # logy a podobně klidně dál
            self.serveru({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except (OSError, ValueError) as exc:
            try:
                self.proc.kill()
            except Exception:
                pass
            self.proc = None
            return f"Napojení {self.name} nenaběhlo: {exc}"
        self.ctenar = threading.Thread(target=self._cti_server, daemon=True)
        self.ctenar.start()
        return ""

    def _obnov_seznamy(self):
        """Po spuštění si znovu načíst seznamy, ať mezipaměť nezastará."""
        caps = (self.cache.get("initialize") or {}).get("capabilities") or {}
        for metoda in LISTY:
            klic = metoda.split("/")[0]
            if klic not in caps:
                continue
            self.n += 1
            mid = f"lazy-{self.n}"
            self.vnitrni[mid] = metoda
            try:
                self.serveru({"jsonrpc": "2.0", "id": mid, "method": metoda, "params": {}})
            except OSError:
                return

    def _cti_server(self):
        for line in iter(self.proc.stdout.readline, b""):
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            mid = msg.get("id")
            if mid in self.vnitrni:
                metoda = self.vnitrni.pop(mid)
                res = msg.get("result")
                if isinstance(res, dict) and not res.get("nextCursor"):
                    stare = self.cache.get(metoda)
                    self.cache[metoda] = res
                    self._uloz()
                    if stare is not None and stare != res and metoda in ZMENA:
                        self.klientovi({"jsonrpc": "2.0", "method": ZMENA[metoda]})
                continue
            if mid is not None and "method" not in msg and mid in self.cekaji:
                metoda = self.cekaji.pop(mid)
                res = msg.get("result")
                chyba = msg.get("error")
                if isinstance(res, dict) and not res.get("nextCursor"):
                    self.cache[metoda] = res
                    self._uloz()
                elif isinstance(chyba, dict) and chyba.get("code") == -32601:
                    self.cache[metoda] = {"__chyba": chyba}     # „tohle neumím“ platí i příště
                    self._uloz()
            if msg.get("method") in ZMENA.values():
                # Server sám ohlásil změnu — mezipaměť zahodit, klient si řekne znovu.
                for metoda, notif in ZMENA.items():
                    if notif == msg["method"]:
                        self.cache.pop(metoda, None)
                self._uloz()
            self.klientovi(msg)
        # Server skončil: příště se pustí znovu.
        self.proc = None

    # ── zprávy od klienta (Claude Code) ──
    def zprava(self, msg):
        metoda = msg.get("method")
        mid = msg.get("id")
        if metoda is None:
            # Odpověď klienta na požadavek serveru (sampling, roots…).
            if self.proc is not None:
                self.serveru(msg)
            return
        if metoda == "initialize":
            self.init_params = msg.get("params") or None
            if not self.cache.get("initialize"):
                err = self.spust()
                if err:
                    return self.chyba(mid, err)
            return self.klientovi({"jsonrpc": "2.0", "id": mid, "result": self.cache["initialize"]})
        if metoda == "notifications/initialized":
            return                             # serveru ho pošle spust()
        if metoda == "ping" and self.proc is None:
            return self.klientovi({"jsonrpc": "2.0", "id": mid, "result": {}})
        params = msg.get("params") or {}
        if metoda in LISTY and self.proc is None and not params.get("cursor"):
            ulozene = self.cache.get(metoda)
            if isinstance(ulozene, dict) and "__chyba" in ulozene:
                # Server tenhle seznam neumí (Method not found) — odpověď je
                # uložená taky. Dřív se kvůli ní pouštěl celý server v každém
                # chatu (prompts/list u Robloxu, Playwrightu…) a už běžel dál.
                return self.klientovi({"jsonrpc": "2.0", "id": mid, "error": ulozene["__chyba"]})
            if isinstance(ulozene, dict):
                return self.klientovi({"jsonrpc": "2.0", "id": mid, "result": ulozene})
            caps = (self.cache.get("initialize") or {}).get("capabilities")
            if isinstance(caps, dict) and metoda.split("/")[0] not in caps:
                # Schopnost server v initialize neohlásil: prázdný seznam bez spuštění.
                prazdne = {"tools/list": "tools", "prompts/list": "prompts", "resources/list": "resources",
                           "resources/templates/list": "resourceTemplates"}[metoda]
                return self.klientovi({"jsonrpc": "2.0", "id": mid, "result": {prazdne: []}})
        if self.proc is None:
            byl = bool(self.cache.get("initialize"))
            err = self.spust()
            if err:
                if mid is not None:
                    self.chyba(mid, err)
                return
            if byl:
                self._obnov_seznamy()
        if mid is not None and metoda in LISTY and not params.get("cursor"):
            self.cekaji[mid] = metoda
        try:
            self.serveru(msg)
        except OSError as exc:
            self.proc = None
            if mid is not None:
                self.chyba(mid, f"Napojení {self.name} spadlo: {exc}")

    def bez(self):
        for line in iter(sys.stdin.buffer.readline, b""):
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict):
                self.zprava(msg)
        # Klient zavřel vstup: serveru taky, ať dopoví, co má rozdělané.
        proc = self.proc
        if proc is not None:
            try:
                proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
            if self.ctenar is not None:
                self.ctenar.join(timeout=2)


def main(argv):
    if "--" not in argv or "--name" not in argv:
        sys.stderr.write(__doc__)
        return 2
    i = argv.index("--")
    name = argv[argv.index("--name") + 1]
    prikaz = argv[i + 1:]
    if not prikaz:
        sys.stderr.write("chybí příkaz serveru\n")
        return 2
    Zastupce(name, prikaz).bez()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
