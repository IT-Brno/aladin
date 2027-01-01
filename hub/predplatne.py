"""
Claude v prostoru na serveru na vlastním předplatném — bez klíče API a bez
nastavování.

Kdo pracuje v prostoru na serveru, potřebuje tam mít Clauda přihlášeného. Klíč
API platí firma podle spotřeby; tohle je druhá cesta: **vlastní předplatné toho
člověka** (Pro, Max, Team, Enterprise), stejné, na kterém jede Claude Code
u něj na počítači.

* **Na počítači** (`start` a spol.): appka spustí `claude setup-token`. Ten
  otevře prohlížeč, člověk klikne *Authorize* a Claude Code vypíše token na rok
  (jen na používání Clauda, ne na správu účtu). Appka ho z výstupu vezme, pošle
  bráně (`/gw/claude`, tokenem zařízení) a nikde ho neukládá — brána ho dá jen
  prostoru tohohle účtu jako `CLAUDE_CODE_OAUTH_TOKEN`. Když se prohlížeč
  neotevře, appka ukáže odkaz a pole na kód ze stránky.
* **V prostoru na serveru** (`prepare_space`): hub při startu předvyplní
  v `~/.claude.json`, že je Claude Code nastavený a klíč API schválený — jinak
  by se i s tokenem v prostředí ptal na motiv a způsob přihlášení.

Vedle vlastních předplatných má server svoje (přidávají je administrátoři);
účet si v Nastavení → Předplatné vybere „Předplatné serveru“, nebo „Moje osobní“.
Token pro server vzniká tady stejně, brána si ho z prostoru vyzvedne.

**Víc předplatných jednoho člověka** (Max v práci, Pro doma) jde: když
jednomu dojde týdenní limit, přepne se na druhé a po obnovení zpátky.
* V prostoru je drží brána (gateway/predplatna.py); appka jen přidává
  (`start`, cil „server“) a posílá přepnutí, přejmenování a odebrání.
* **Na počítači** (`lokal_*`): běžné přihlášení Claude Code (/login) zůstává
  výchozí a nic se kvůli němu neukládá. Kdo si přidá další předplatné, tomu se
  jeho token z `claude setup-token` uloží do ~/.claude/hub-predplatna.json
  (0600) a vybrané předplatné dostanou nové taby jako CLAUDE_CODE_OAUTH_TOKEN
  (core.cmd_agent). Proč soubor a ne klíčenka: Python ji bez cizího balíčku
  neumí a Claude Code sám drží své (silnější, obnovitelné) přihlášení na
  Linuxu i Windows stejně — v ~/.claude/.credentials.json s 0600.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

from . import account, core, pty_backend, ucet_claude

TOKEN_RE = re.compile(r"sk-ant-oat01-[A-Za-z0-9_-]{40,400}")
# Odkaz pro ruční přihlášení (přesměruje na stránku s kódem). Druhý, s návratem
# na localhost, otevírá Claude Code v prohlížeči sám.
URL_RE = re.compile(rb"https://claude\.(?:com|ai)/[^\s\x07\x1b\]]*oauth/authorize\?[^\s\x07\x1b\]]+")
_ESC = re.compile(rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b[@-_]")
WAIT = 10 * 60

STATE = {"state": "idle", "url": "", "error": "", "restarted": False, "since": 0.0,
         "cil": "server", "id": ""}
_LOCK = threading.Lock()
_RUN = {"pty": None, "id": ""}


# ── na počítači ──────────────────────────────────────────────────────────────
def claude_bin():
    return shutil.which("claude") or ""


def server_state(timeout=10, limity=False, obnovit=False):
    """Na čem Claude v prostoru jede, podle brány. {"mode", …} nebo {"error", "kind"}.
    `limity` = i skutečný limit každého předplatného (počítá brána)."""
    token = core.CONFIG.get("gw_token") or ""
    if not token or not account._base():
        return {"error": "Appka není přihlášená k serveru.", "kind": account.AUTH}
    path = "/gw/claude"
    if limity:
        path += "?limity=1&cekat=6" + ("&obnovit=1" if obnovit else "")
    data, err, kind = account._call(path, token=token, timeout=max(timeout, 20) if limity else timeout)
    if data is not None and limity:
        _server_dopln(token, data)
    if data is None:
        if kind == account.AUTH:
            # Starší brána /gw/claude nezná a odpoví jako na cizí token.
            info, _e, _k = account._call("/gw/info", timeout=timeout)
            if info and "predplatne" not in (info.get("features") or []):
                return {"error": "Server tohle ještě neumí.", "kind": "unsupported"}
        return {"error": err, "kind": kind}
    return data


def _server_dopln(token, data):
    """Předplatné v prostoru bez e-mailu: poznat ho podle přihlášení, které zná
    tenhle počítač, a zapsat ho k němu i na serveru. `org` ven nepustí."""
    for it in data.get("predplatna") or []:
        kdo = ucet_claude.zname().get(it.pop("org", "") or "-") if isinstance(it, dict) else None
        if kdo and not it.get("email"):
            out, _err, _kind = account._call("/gw/claude", token=token, timeout=10, payload={
                "rename": it.get("id"), "label": it.get("label"), "email": kdo["email"], "tarif": kdo["tarif"]})
            if out is not None and not out.get("error"):
                it.update(email=kdo["email"], tarif=kdo["tarif"],
                          tarif_nazev=ucet_claude.TARIFY.get(kdo["tarif"], ""))


def status(timeout=10, limity=False, obnovit=False):
    with _LOCK:
        run = dict(STATE)
    return {"claude": bool(claude_bin()), "skip": bool(core.CONFIG.get("predplatne_skip")),
            "connect": run, "server": server_state(timeout, limity, obnovit)}


def should_offer(timeout=6):
    """Má appka před vstupem do prostoru sama připojit předplatné?

    Jen když v prostoru Claude nemá na čem jet (žádné předplatné, klíč API ani
    přihlášení), na počítači je Claude Code a člověk to jednou neodmítl."""
    if core.CONFIG.get("predplatne_skip") or not claude_bin() or core.on_gateway():
        return False
    st = server_state(timeout)
    # Když chybí předplatné serveru, je to na administrátorovi — vlastní se
    # samo nenabízí.
    return st.get("mode") == "zadne" and not st.get("server_chybi")


def skip(value=True):
    core.save_config({"predplatne_skip": bool(value)})


def _set(**changes):
    with _LOCK:
        STATE.update(changes)


def start(cil="server", replace="", prenacti=None):
    """Spustí `claude setup-token` na pozadí. Vrací stav; sleduje se přes status().

    `cil`: „server“ = token jde bráně (předplatné pro prostor), „lokal“ =
    další předplatné pro Claude Code na tomhle počítači. `replace` = id
    předplatného, kterému se token obnovuje (Připojit znovu), jinak přibude nové."""
    exe = claude_bin()
    cil = "lokal" if cil == "lokal" else "server"
    if not exe:
        _set(state="error", url="", error="Na tomhle počítači není Claude Code (příkaz claude).")
        return dict(STATE)
    with _LOCK:
        if STATE["state"] in ("starting", "waiting", "saving"):
            return dict(STATE)
        run_id = secrets.token_hex(4)
        _RUN.pop("token", None)
        _RUN.pop("host_run", None)
        _RUN.update(id=run_id, cil=cil, replace=str(replace or "")[:16], prenacti=prenacti)
        STATE.update(state="starting", url="", error="", restarted=False, since=time.time(),
                     cil=cil, id="")
    argv = [exe, "setup-token"]
    if core.IS_WINDOWS and exe.lower().endswith((".cmd", ".bat")):
        argv = [os.environ.get("COMSPEC") or "cmd.exe", "/c", exe, "setup-token"]
    env = core.child_env()
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    try:
        # Široký terminál: token ani odkaz se nesmí zalomit do dvou řádků.
        pty = pty_backend.spawn(argv, cwd=core.HOME, env=env, cols=600, rows=40)
    except Exception as exc:
        _set(state="error", error=f"Claude Code nejde spustit: {exc}")
        return dict(STATE)
    _RUN["pty"] = pty
    threading.Thread(target=_watch, args=(pty, run_id), daemon=True).start()
    core.log("předplatné: spouštím claude setup-token")
    return dict(STATE)


def _current(run_id):
    return _RUN["id"] == run_id


def _watch(pty, run_id):
    buf = bytearray()
    deadline = time.time() + WAIT
    reader = threading.Thread(target=_read_into, args=(pty, buf), daemon=True)
    reader.start()
    token = ""
    while time.time() < deadline and _current(run_id):
        time.sleep(0.25)
        raw = bytes(buf)
        if not STATE["url"]:
            urls = [u.decode("ascii", "replace") for u in URL_RE.findall(raw)]
            manual = [u for u in urls if "platform.claude.com" in u or "console.anthropic.com" in u]
            if urls:
                _set(state="waiting", url=(manual or urls)[-1])
        text = _ESC.sub(b" ", raw).decode("utf-8", "replace")
        found = TOKEN_RE.findall(text)
        if found:
            time.sleep(0.5)             # dokreslit, kdyby řádek přišel po kouscích
            text = _ESC.sub(b" ", bytes(buf)).decode("utf-8", "replace")
            token = TOKEN_RE.findall(text)[-1]
            break
        if not reader.is_alive():
            break
        if "does not permit" in text:
            _set(state="error", error="Firemní nastavení Claude Code dlouhodobý token nepovoluje.")
            break
    try:
        pty.close()
    except Exception:
        pass
    if not _current(run_id):
        return
    if not token:
        if STATE["state"] != "error":
            _set(state="error", error="Přihlášení se nedokončilo." if time.time() < deadline
                 else "Přihlášení vypršelo — zkus to znovu.")
        return
    _deliver(token, run_id)


def _read_into(pty, buf):
    while True:
        data = pty.read()
        if not data:
            return
        buf.extend(data)
        if len(buf) > 2 * 1024 * 1024:
            del buf[:len(buf) - 1024 * 1024]


def _deliver(token, run_id):
    if core.on_gateway():
        # Spuštěno bránou pro Správu předplatného (host_action): token si
        # brána vyzvedne sama a uloží ho stejně, jako když ho pošle appka.
        _RUN["token"] = token
        _set(state="token")
        return
    _set(state="saving")
    if _RUN.get("cil") == "lokal":
        try:
            sid = lokal_pridej(token, replace=_RUN.get("replace") or "")
        except (OSError, ValueError) as exc:
            _set(state="error", error=str(exc) if isinstance(exc, ValueError)
                 else "Uložit předplatné na tenhle počítač se nepovedlo.")
            core.log_error("předplatné: uložení na počítači", exc)
            return
        finally:
            del token
        _set(state="done", error="", restarted=True, id=sid)
        core.log("předplatné: na počítači přibylo další předplatné — nové taby jedou na něm")
        if _RUN.get("prenacti"):
            _RUN["prenacti"]()
        return
    gw = core.CONFIG.get("gw_token") or ""
    # `source` říká bráně, že appka umí víc předplatných: přidá nové (nebo
    # obnoví `replace`), místo aby přepsala to jediné.
    data, err, _kind = account._call("/gw/claude", token=gw, timeout=30,
                                     payload={"token": token, "source": _machine(), "label": "",
                                              "replace": _RUN.get("replace") or ""})
    del token
    if not _current(run_id):
        return
    if data is None or data.get("error"):
        _set(state="error", error=(data or {}).get("error") or err or "Server token nepřijal.")
        core.log("předplatné: server token nepřijal", "warn")
        return
    _set(state="done", error="", restarted=not data.get("needs_restart"), id=data.get("pridano") or "")
    core.log("předplatné: připojeno — Claude v prostoru jede na vlastním předplatném")


def _machine():
    import platform
    return "appka na " + ((platform.node() or "počítači").split(".")[0][:40])


def send_code(code):
    """Kód ze stránky po ručním přihlášení (když se prohlížeč neotevřel sám)."""
    code = str(code or "").strip()
    pty = _RUN["pty"]
    if not code or not pty or STATE["state"] not in ("starting", "waiting"):
        return dict(STATE)
    pty.write(code.encode("utf-8"))
    time.sleep(0.2)
    pty.write(b"\r")
    return dict(STATE)


def cancel():
    _RUN["id"] = ""
    _RUN.pop("token", None)
    _RUN.pop("host_run", None)
    pty = _RUN["pty"]
    if pty:
        try:
            pty.close()
        except Exception:
            pass
    _set(state="idle", url="", error="")
    return dict(STATE)


def disconnect():
    """„Odpojit“ v appce: odebere to osobní předplatné, na kterém se jede."""
    gw = core.CONFIG.get("gw_token") or ""
    data, err, _kind = account._call("/gw/claude", token=gw, timeout=20)
    if data is None:
        return {"error": err}
    data, err, _kind = account._call("/gw/claude", token=gw, timeout=20,
                                     payload={"remove": True, "id": data.get("aktivni") or ""})
    return data if data is not None else {"error": err}


def _server_post(payload):
    gw = core.CONFIG.get("gw_token") or ""
    data, err, _kind = account._call("/gw/claude", token=gw, timeout=20, payload=payload)
    return data if data is not None else {"error": err}


# ── víc předplatných pro Claude Code na tomhle počítači ─────────────────────
LOKAL_SOUBOR = "hub-predplatna.json"
LOKAL_MAX = 10
_LOKAL_LOCK = threading.Lock()
_LIMITY = {}


def _limity():
    if "x" not in _LIMITY:
        from . import limity
        _LIMITY["x"] = limity.Limity()
    return _LIMITY["x"]


def _lokal_path():
    return os.path.join(core.CLAUDE_DIR, LOKAL_SOUBOR)


def _lokal_nacti():
    """(předplatná s tokeny, id vybraného — "" = běžné přihlášení Claude Code)."""
    try:
        with open(_lokal_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return [], ""
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return [], ""
    items = []
    for it in data["items"]:
        if (isinstance(it, dict) and re.fullmatch(r"[a-z0-9]{1,16}", str(it.get("id") or ""))
                and TOKEN_RE.fullmatch(str(it.get("token") or ""))):
            items.append({"id": it["id"], "token": it["token"], "created": int(it.get("created") or 0),
                          "label": str(it.get("label") or "")[:80],
                          "email": str(it.get("email") or "")[:120],
                          "tarif": it.get("tarif") if it.get("tarif") in ucet_claude.TARIFY else ""})
    active = str(data.get("active") or "")
    return items, (active if active in {it["id"] for it in items} else "")


def _lokal_uloz(items, active):
    path = _lokal_path()
    if not items:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return
    os.makedirs(core.CLAUDE_DIR, exist_ok=True)
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "active": active, "items": items}, fh, ensure_ascii=False)
    os.replace(tmp, path)


def _nazev(label):
    return re.sub(r"\s+", " ", str(label or "")).strip()[:80]


def lokal_pridej(token, label="", replace=""):
    """Další předplatné pro Claude Code na počítači; rovnou se vybere. Vrací id."""
    token = str(token or "").strip()
    if not TOKEN_RE.fullmatch(token):
        raise ValueError("Tohle nevypadá jako token předplatného Claude (sk-ant-oat01-…).")
    with _LOKAL_LOCK:
        items, _active = _lokal_nacti()
        same = next((it for it in items if it["token"] == token), None)
        old = next((it for it in items if it["id"] == replace), None) if replace else None
        if same or old:
            item = same or old
            item.update(token=token, created=item["created"] if same else int(time.time()))
        else:
            if len(items) >= LOKAL_MAX:
                raise ValueError("Víc než %d předplatných mít nejde — nejdřív nějaké odeber." % LOKAL_MAX)
            used = {it["label"].lower() for it in items}
            n = len(items) + 2                 # 1 = běžné přihlášení
            while f"předplatné {n}" in used:
                n += 1
            item = {"id": secrets.token_hex(4), "token": token, "created": int(time.time()),
                    "label": f"Předplatné {n}"}
            items.append(item)
        if _nazev(label):
            item["label"] = _nazev(label)
        _lokal_uloz(items, item["id"])
    return item["id"]


def lokal_token():
    """Token předplatného, na kterém mají jet nové taby s Claude Code.
    "" = běžné přihlášení Claude Code (/login) — výchozí, nic se neukládá."""
    if core.on_gateway():
        return ""
    items, active = _lokal_nacti()
    return next((it["token"] for it in items if it["id"] == active), "")


def lokal_stav(limity=False, cekat=0.0, obnovit=False):
    """Předplatná pro Claude Code na počítači bez tokenů (do stránky).
    Limity: "" = běžné přihlášení, jinak podle id."""
    items, active = _lokal_nacti()
    lim = {}
    if limity:
        from . import usage
        tokeny = {it["id"]: it["token"] for it in items}
        own = usage.own_token()
        if own:
            tokeny[""] = own
        lim["limity"], lim["limity_pocita"] = _limity().zjisti(tokeny, cekat=cekat, obnovit=obnovit)
        items, active = _lokal_dopln()
    out = {"ucet": core.claude_account(), "aktivni": active,
           "predplatna": [{"id": it["id"], "label": it["label"] or "Předplatné", "since": it["created"],
                           "email": it["email"], "tarif": it["tarif"],
                           "tarif_nazev": ucet_claude.TARIFY.get(it["tarif"], ""),
                           "expires": it["created"] + 365 * 86400 if it["created"] else 0,
                           "expiring": bool(it["created"]) and it["created"] + 335 * 86400 < time.time(),
                           "active": it["id"] == active} for it in items]}
    out.update(lim)
    return out


def _lokal_dopln():
    """E-mail a tarif k předplatným, u kterých chybí a jde je poznat podle
    přihlášení, které tu kdy bylo (hub/ucet_claude.py). Vrací (položky, aktivní)."""
    zname = ucet_claude.zname()

    def zmen(items, active):
        nove = False
        for it in items:
            kdo = zname.get(_limity().org(it["token"])) if not it["email"] else None
            if kdo:
                it.update(email=kdo["email"], tarif=it["tarif"] or kdo["tarif"])
                nove = True
        if nove:
            _lokal_uloz(items, active)
        return items, active
    return _lokal_zmen(zmen)


def lokal_limit_aktivni(refresh=False):
    """Limit vybraného předplatného pro Statistiky (plan-usage), nebo None,
    když se jede na běžném přihlášení (to umí usage.own)."""
    tok = lokal_token()
    if not tok:
        return None
    data, _pocita = _limity().zjisti({"a": tok}, cekat=12.0, obnovit=refresh)
    return data.get("a") or {"ok": False, "druh": "chyba", "chyba": "Limit se teď nepodařilo zjistit."}


def _lokal_zmen(fn):
    with _LOKAL_LOCK:
        items, active = _lokal_nacti()
        out = fn(items, active)
    return out


def lokal_aktivni(sid):
    """Přepne, na kterém předplatném jedou nové taby ("" = běžné přihlášení).
    Vrací, jestli se změnilo."""
    sid = str(sid or "")

    def zmen(items, active):
        if sid and sid not in {it["id"] for it in items}:
            raise ValueError("Tohle předplatné už neexistuje — otevři nastavení znovu.")
        if sid == active:
            return False
        _lokal_uloz(items, sid)
        return True
    return _lokal_zmen(zmen)


EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]+")


def lokal_prejmenuj(sid, label, email=None):
    """Název a (když přijde) e-mail účtu Claude."""
    label = _nazev(label)
    if not label:
        raise ValueError("Napiš název, třeba „Max — práce“.")
    if email is not None:
        email = str(email).strip()[:120]
        if email and not EMAIL_RE.fullmatch(email):
            raise ValueError("Tohle nevypadá jako e-mail.")

    def zmen(items, active):
        item = next((it for it in items if it["id"] == sid), None)
        if not item:
            raise ValueError("Tohle předplatné už neexistuje — otevři nastavení znovu.")
        item["label"] = label
        if email is not None:
            item["email"] = email
        _lokal_uloz(items, active)
    return _lokal_zmen(zmen)


def lokal_odeber(sid):
    """Odebere předplatné z počítače (token se smaže). Vrací, jestli se tím
    změnilo, na čem jedou taby — pak na běžné přihlášení, a když v počítači
    nikdo přihlášený není, na první zbylé předplatné."""
    def zmen(items, active):
        left = [it for it in items if it["id"] != sid]
        if not sid or len(left) == len(items):
            raise ValueError("Tohle předplatné už neexistuje — otevři nastavení znovu.")
        dalsi = left[0]["id"] if left and not core.claude_account().get("email") else ""
        _lokal_uloz(left, active if active != sid else dalsi)
        return active == sid
    return _lokal_zmen(zmen)


def lokal_odhlas(dalsi=""):
    """Odhlásí běžné přihlášení Claude Code (`claude auth logout`). Jelo-li se na
    něm, pojede se na `dalsi` (nebo prvním přidaném předplatném). Vrací, jestli
    se změnilo, na čem jedou taby."""
    exe = claude_bin()
    if not exe:
        raise ValueError("Na tomhle počítači není Claude Code (příkaz claude).")
    path = os.path.join(core.CLAUDE_DIR, ".credentials.json")
    try:
        with open(path, encoding="utf-8") as fh:
            zbytek = {k: v for k, v in json.load(fh).items() if k != "claudeAiOauth"}
    except (OSError, ValueError, AttributeError):
        zbytek = {}
    argv = [exe, "auth", "logout"]
    if core.IS_WINDOWS and exe.lower().endswith((".cmd", ".bat")):
        argv = [os.environ.get("COMSPEC") or "cmd.exe", "/c", *argv]
    env = core.child_env()
    for k in AUTH_KLICE:
        env.pop(k, None)
    try:
        subprocess.run(argv, env=env, cwd=core.HOME, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        core.log_error("předplatné: odhlášení Claude Code", exc)
    if core.claude_account():
        raise ValueError("Claude Code se odhlásit nepodařilo. Zkus to za chvíli znovu.")
    # Odhlášení smaže celý soubor, i přihlášení napojení (mcpOAuth) — ta zůstávají.
    if zbytek and not os.path.exists(path):
        _zapsat(path, zbytek)

    def zmen(items, active):
        if active or not items:
            return not items
        znama = {it["id"] for it in items}
        _lokal_uloz(items, dalsi if dalsi in znama else items[0]["id"])
        return True
    core.log("předplatné: běžné přihlášení Claude Code odhlášené")
    return _lokal_zmen(zmen)


def akce(action, payload, query, prenacti=None):
    """Víc předplatných z Nastavení → Předplatné (/api/predplatne). Vrací odpověď,
    nebo None, když akci řeší server.py po staru."""
    def q(k):
        return (query.get(k) or [""])[0]
    sid = str(payload.get("id") or "")
    try:
        if action == "start":
            return start(payload.get("cil") or "server", payload.get("replace") or "", prenacti)
        if action == "server-aktivni":
            return _server_post({"activate": sid})
        if action == "server-prejmenovat":
            return _server_post({"rename": sid, "label": str(payload.get("label") or ""),
                                 **({"email": str(payload["email"] or "")} if "email" in payload else {})})
        if action == "server-odpojit":            # klíč API nebo přihlášení v prostoru
            return _server_post({"odpojit_klic" if payload.get("co") == "klic" else "odhlasit_ucet": True})
        if action == "server-zdroj":
            return _server_post({"zdroj": str(payload.get("zdroj") or "")})
        if action == "server-odebrat":
            return _server_post({"remove": True, "id": sid, "dalsi": str(payload.get("dalsi") or "")})
        if action == "lokal-aktivni":
            if lokal_aktivni(sid):
                core.log("předplatné: nové taby na počítači jedou na "
                         + ("vybraném předplatném" if sid else "běžném přihlášení Claude Code"))
                if prenacti:
                    prenacti()
            return lokal_stav()
        if action == "lokal-prejmenovat":
            lokal_prejmenuj(sid, payload.get("label"), payload.get("email"))
            return lokal_stav()
        if action == "lokal-odhlasit":
            if lokal_odhlas(str(payload.get("dalsi") or "")) and prenacti:
                prenacti()
            return lokal_stav()
        if action == "lokal-odebrat":
            if lokal_odeber(sid) and prenacti:
                prenacti()
            return lokal_stav()
    except ValueError as exc:
        return {"error": str(exc)}
    except OSError as exc:
        core.log_error("předplatné na počítači", exc)
        return {"error": "Uložit to na tenhle počítač se nepovedlo."}
    if not action and q("lokal"):
        return lokal_stav(limity=q("limity") == "1", cekat=6.0 if q("limity") == "1" else 0.0,
                          obnovit=q("obnovit") == "1")
    if not action and q("limity"):
        return status(limity=True, obnovit=q("obnovit") == "1")
    return None


# ── Správa předplatného hostem (gateway/pristup.py) ─────────────────────────
def _public():
    with _LOCK:
        return {k: STATE[k] for k in ("state", "url", "error")}


# Přihlášení Clauda, které brána předává prostoru (gateway/workspace.session_env).
AUTH_KLICE = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")


def _prihlaseni(env, prenacti=None):
    """Brána poslala nové přihlášení (připojené / odpojené předplatné): platí
    hned pro každý nový tab — taby berou prostředí z hubu (core.child_env) —
    a běžící chaty se nad toutéž konverzací spustí znovu, až nepracují."""
    env = env if isinstance(env, dict) else {}
    pred = {k: os.environ.get(k, "") for k in AUTH_KLICE}
    for k in AUTH_KLICE:
        os.environ.pop(k, None)
        v = env.get(k)
        if isinstance(v, str) and v.strip():
            os.environ[k] = v.strip()
    if core.on_gateway():
        try:
            prihlaseni_do_souboru(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or "")
        except Exception as exc:
            core.log_error("předplatné: zápis přihlášení do ~/.claude", exc)
    # Běžící chaty se přepnou taky (Hub.prenacti_chaty) — jen když se něco změnilo.
    if prenacti and pred != {k: os.environ.get(k, "") for k in AUTH_KLICE}:
        prenacti()
    return {"ok": True}


def host_action(action, payload, broadcast=None, prenacti=None):
    """Volá jen brána. Host vidí jen stav, odkaz a výsledek — token ani výstup
    terminálu ven nejdou (kromě `vyzvednout`, to bere brána pro sebe)."""
    if action == "stav":
        return {**_public(), "run": _RUN.get("host_run", ""), "account": core.claude_account()}
    if action == "start":
        if not claude_bin():
            return {"state": "error", "url": "", "error": "V prostoru není Claude Code."}
        pred = _RUN["id"]
        start()
        if _RUN["id"] != pred:           # číslo běhu brány: token se vydá jen s ním
            _RUN["host_run"] = str(payload.get("run") or "")[:32]
        time.sleep(1.5)                  # ať se stihne objevit odkaz
        return _public()
    if action == "kod":
        send_code(payload.get("code"))
        return _public()
    if action == "zrusit":
        cancel()
        return _public()
    if action == "vyzvednout":
        token = _RUN.pop("token", "")
        if token:
            _set(state="done", url="")
        return {"token": token, "run": _RUN.get("host_run", "")}
    if action == "prihlaseni":
        return _prihlaseni(payload.get("env"), prenacti)
    if action == "stopka":                # změnila se brzda: neplatí, co si hub pamatuje
        from . import fronta, stopka
        stopka.zapomen()
        fronta.probud()
        return {"ok": True}
    if action == "oznam":
        if broadcast:
            broadcast({"t": "host-oznameni", "text": str(payload.get("text") or "")[:300]})
        return {"ok": True}
    return {"error": "Neznámá akce."}


# ── v prostoru na serveru ────────────────────────────────────────────────────
ZALOHA_CREDENTIALS = ".credentials.json.pred-predplatnym"


def _zapsat(path, data):
    """Atomický zápis JSONu s právy 0600 (soubor s přihlášením)."""
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def prihlaseni_do_souboru(token):
    """Token předplatného i do ~/.claude/.credentials.json.

    Claude Code token z prostředí (CLAUDE_CODE_OAUTH_TOKEN) nedává dál
    procesům, které sám pouští — hookům a příkazům. Ukládání paměti
    (memory-autosave) i appky, které si Claude v prostoru napíše a pouští
    `claude -p`, pak sáhly po starém prošlém přihlášení a padaly na „OAuth
    session expired" (Adam, 21. 10. 2026). Se souborem je přihlášený každý
    Claude v prostoru. Původní soubor (vlastní přihlášení) se jednou zazálohuje
    a po odpojení předplatného se vrátí.

    Mění se jen `claudeAiOauth`. Ostatní klíče souboru (hlavně `mcpOAuth` =
    přihlášení napojení Freelo, PrintFlow, Wispr…) zůstávají: dřív je zápis
    zahodil a napojení po zapnutí předplatného hlásila „Needs authentication"
    (Tomáš, 3.–6. 11. 2026)."""
    path = os.path.join(core.CLAUDE_DIR, ".credentials.json")
    zaloha = os.path.join(core.CLAUDE_DIR, ZALOHA_CREDENTIALS)
    try:
        with open(path, encoding="utf-8") as fh:
            stary = json.load(fh)
    except (OSError, ValueError):
        stary = None
    oauth = (stary or {}).get("claudeAiOauth") if isinstance(stary, dict) else None
    nas = isinstance(oauth, dict) and oauth.get("hubPredplatne") is True
    if not token:
        if nas:                           # předplatné odpojené: náš zápis pryč
            # Napojení přihlášená mezitím (mcpOAuth…) se přenesou do vráceného souboru.
            zbytek = {k: v for k, v in stary.items() if k != "claudeAiOauth"}
            if os.path.exists(zaloha):
                try:
                    with open(zaloha, encoding="utf-8") as fh:
                        puvodni = json.load(fh)
                except (OSError, ValueError):
                    puvodni = None
                if isinstance(puvodni, dict) and zbytek:
                    _zapsat(path, {**puvodni, **zbytek})
                    os.remove(zaloha)
                else:
                    os.replace(zaloha, path)
            elif zbytek:
                _zapsat(path, zbytek)
            else:
                os.remove(path)
            core.log("předplatné: přihlášení v ~/.claude vrácené zpět")
        return
    if nas and oauth.get("accessToken") == token:
        return
    if stary is not None and not nas and not os.path.exists(zaloha):
        os.replace(path, zaloha)
    os.makedirs(core.CLAUDE_DIR, exist_ok=True)
    data = dict(stary) if isinstance(stary, dict) else {}
    data["claudeAiOauth"] = {"accessToken": token, "refreshToken": None,
                             # Token z `claude setup-token` platí rok a neobnovuje se.
                             "expiresAt": int((time.time() + 365 * 86400) * 1000),
                             "scopes": ["user:inference"], "subscriptionType": None,
                             "hubPredplatne": True}
    _zapsat(path, data)
    core.log("předplatné: přihlášení zapsané i do ~/.claude (pro hooky a skripty)")


def prepare_space():
    """Předvyplní ~/.claude.json, aby Claude Code s přihlášením z prostředí
    nechtěl nic nastavovat.

    Bez `hasCompletedOnboarding` se Claude Code i s tokenem předplatného nebo
    klíčem API napoprvé ptá na motiv a způsob přihlášení (ověřeno na 2.1.273).
    Klíč API navíc chce potvrdit — zapíše se, jak by to udělal on sám:
    posledních 20 znaků v customApiKeyResponses.approved.

    Běží v sandboxu prostoru, ne v bráně: soubor patří session a brána do něj
    sahat nemá (viz gateway/safefs.py). Hub startuje dřív než kterýkoli Claude
    v prostoru, takže se nikomu pod rukama nic nemění.
    """
    if not core.on_gateway():
        return
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or ""
    key = os.environ.get("ANTHROPIC_API_KEY") or ""
    try:
        prihlaseni_do_souboru(token)
    except Exception as exc:
        core.log_error("předplatné: zápis přihlášení do ~/.claude", exc)
    if not token and not key:
        return
    path = os.path.join(core.HOME, ".claude.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        return                            # rozbitý nechat být, než smazat nastavení
    if not isinstance(data, dict):
        return
    before = json.dumps(data, sort_keys=True)
    data["hasCompletedOnboarding"] = True
    # Zbytek dřívějšího přihlášení vlastním účtem: token je pryč, údaje o účtu
    # zůstaly. Claude Code by podle nich ukazoval cizí e-mail.
    if "oauthAccount" in data and not os.path.exists(
            os.path.join(core.CLAUDE_DIR, ".credentials.json")):
        data.pop("oauthAccount", None)
    if key and not token:
        tail = key.strip()[-20:]
        resp = data.get("customApiKeyResponses")
        resp = resp if isinstance(resp, dict) else {}
        approved = [k for k in (resp.get("approved") or []) if isinstance(k, str)]
        rejected = [k for k in (resp.get("rejected") or []) if isinstance(k, str) and k != tail]
        data["customApiKeyResponses"] = {**resp, "rejected": rejected,
                                         "approved": approved if tail in approved else approved + [tail]}
    if json.dumps(data, sort_keys=True) == before:
        return
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    core.log("prostor: Claude Code připravený na přihlášení z prostředí ("
             + ("předplatné" if token else "klíč API") + ")")
