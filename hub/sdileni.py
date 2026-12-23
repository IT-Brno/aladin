"""
Sdílený chat: k čemu se Claude dostane, když píše někdo jiný než majitel.

Majitel v okně sdílení vybere, co smí ostatní přes jeho Clauda použít —
napojení (MCP), Obsidiany, skilly, soubory ve složce chatu a příkazy. Když píše
sám, platí všechno jako dřív. Když napíše kolega nebo host s odkazem, zbytek je
v tom tahu zamčený a kroky s ním ostatní v chatu ani nevidí.

Jak se to drží:

* `omezeni` patří ke sdílení (gateway/relace.py) a jde s každou zprávou ostatních
  do hubu majitele. `None` = bez omezení (všechno jako majitel).
* `zapis()` ho před doručením uloží k chatu i k tabu (~/.claude/hub-sdileni/) spolu
  se jménem, pod kterým zpráva přijde. Jméno v hranaté závorce na začátku zprávy
  píše hub, odesílatel ho nezmění.
* Hook (tools/sdileni_hook.py) běží před každým nástrojem — i u pomocných agentů
  a v režimu bez ptaní. Podle přepisu pozná, kdo zadal tenhle tah (`cizi_tah`),
  a co není povolené, odmítne. Co nezná, odmítne taky.
* `skryj()` volá brána při čtení: kroky s věcmi, které ostatní nesmí použít,
  nahradí za „Skrytý krok“.

Co zamknout nejde: s povolenými příkazy se dá na počítači dostat kamkoli (proto
jsou zvlášť a výchozí vypnuté) a to, co už v chatu zaznělo, Claude ví.
"""
import json
import os
import re
import time

SOUBORY = ("nic", "cist", "psat")
_MCP = re.compile(r"[A-Za-z0-9_-]{1,120}")
MAX_TAH = 64 * 1024 * 1024          # kolik přepisu od konce se nejvýš projde

# Nástroje, které nikam nesahají — plánování, úkoly, otázky v chatu, hledání nástrojů.
# Pomocný agent taky: jeho nástroje jdou stejným hookem.
VOLNE = {"TodoWrite", "TaskCreate", "TaskUpdate", "TaskGet", "TaskList", "TaskOutput", "TaskStop",
         "AskUserQuestion", "EnterPlanMode", "ExitPlanMode", "ToolSearch", "Agent", "Task",
         "WebSearch", "WebFetch"}
CTENI = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
ZAPIS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
PRIKAZY = {"Bash", "PowerShell", "BashOutput", "KillShell", "KillBash", "Monitor"}


# ── pravidla ─────────────────────────────────────────────────────────────────

def cisti(raw):
    """Omezení z formuláře v pevném tvaru, nebo None (bez omezení)."""
    if not isinstance(raw, dict):
        return None

    def cesty(klic):
        out = []
        for c in (raw.get(klic) if isinstance(raw.get(klic), list) else [])[:60]:
            c = str(c or "").strip()
            if c and len(c) < 1000 and "\0" not in c and c not in out:
                out.append(c)
        return out
    soubory = raw.get("soubory")
    return {
        "mcp": sorted({m for m in map(str, raw.get("mcp") if isinstance(raw.get("mcp"), list) else [])
                       if _MCP.fullmatch(m)})[:200],
        "skilly": sorted({str(s) for s in (raw.get("skilly") if isinstance(raw.get("skilly"), list) else [])
                          if 0 < len(str(s)) <= 120})[:400],
        "obsidian": cesty("obsidian"), "zamcene": cesty("zamcene"),
        "soubory": soubory if soubory in SOUBORY else "nic",
        "prikazy": raw.get("prikazy") is True,
        "slozka": (cesty("slozka") if isinstance(raw.get("slozka"), list)
                   else [str(raw.get("slozka") or "")[:1000]])[0] if raw.get("slozka") else "",
    }


def _norm(cesta):
    return os.path.normpath(str(cesta or "")).replace("\\", "/").rstrip("/") or "/"


def _uvnitr(cesta, koren):
    cesta, koren = _norm(cesta), _norm(koren)
    if re.match(r"[A-Za-z]:", koren):          # Windows nerozlišuje velikost písmen
        cesta, koren = cesta.lower(), koren.lower()
    return cesta == koren or cesta.startswith(koren.rstrip("/") + "/")


def _tajne(cesta):
    from . import core
    casti = _norm(cesta).split("/")
    spojene = "/" + "/".join(c for c in casti if c) + "/"
    return any(c in core._TAJNE for c in casti) or any("/" + t + "/" in spojene for t in core._TAJNE if "/" in t)


def smi_cestu(o, cesta, psat=False, navic=(), prilohy=(), prochazet=False):
    """Smí ostatní na soubor nebo složku? `navic` = další zamčené kořeny (trezory na
    tomhle stroji), `prilohy` = soubory, které sami poslali, `prochazet` = Grep/Glob
    od téhle složky dolů — nesmí pod ní ležet nic zamčeného."""
    cesta = _norm(cesta)
    if not cesta.startswith("/") and not re.match(r"[A-Za-z]:", cesta):
        return False
    if not psat and cesta in {_norm(p) for p in prilohy}:
        return True
    if _tajne(cesta):
        return False
    if any(_uvnitr(cesta, v) for v in o["obsidian"]):
        return not psat
    if o["soubory"] == "nic" or (psat and o["soubory"] != "psat") or not o["slozka"]:
        return False
    if not _uvnitr(cesta, o["slozka"]):
        return False
    zamcene = [z for z in [*o["zamcene"], *navic] if z and z not in o["obsidian"]]
    if any(_uvnitr(cesta, z) or (prochazet and _uvnitr(z, cesta)) for z in zamcene):
        return False
    uvnitr = [c for c in cesta[len(_norm(o["slozka"])):].split("/") if c]
    # Skryté složky (.claude, .config, .mozilla…) — hlavně když chat běží v domovské složce.
    return not any(c.startswith(".") and c not in (".github", ".gitignore", ".editorconfig") for c in uvnitr[:1])


def _z_nastroje(vstup):
    v = vstup if isinstance(vstup, dict) else {}
    return str(v.get("file_path") or v.get("notebook_path") or v.get("path") or "")


def proc_ne(o, nastroj, vstup, cwd="", navic=(), prilohy=()):
    """'' = ostatní nástroj použít smí, jinak čeho se zákaz týká (česky, 4. pád se nehledá)."""
    nastroj, vstup = str(nastroj or ""), vstup if isinstance(vstup, dict) else {}
    if nastroj.startswith("mcp__"):
        if any(nastroj.startswith("mcp__" + m + "__") for m in o["mcp"]):
            return ""
        return "napojení " + nastroj[5:].split("__")[0]
    if nastroj in ("ReadMcpResourceTool", "ReadMcpResourceDirTool", "ListMcpResourcesTool"):
        server = re.sub(r"[^A-Za-z0-9_-]", "_", str(vstup.get("server") or ""))
        return "" if server and server in o["mcp"] else "napojení " + (server or "(všechna)")
    if nastroj == "Skill":
        s = str(vstup.get("skill") or vstup.get("command") or "").lstrip("/")
        return "" if s in o["skilly"] else "skill " + s
    if nastroj in CTENI or nastroj in ZAPIS:
        cesta = _z_nastroje(vstup) or (cwd if nastroj in CTENI else "")
        cesta = os.path.expanduser(cesta)
        if cwd and not os.path.isabs(cesta):
            cesta = os.path.join(cwd, cesta)
        prochazet = nastroj in ("Grep", "Glob", "LS")
        # Vzor Globu umí začínat celou cestou nebo utéct přes „..“.
        vzor = str(vstup.get("pattern") or "") if nastroj == "Glob" else str(vstup.get("glob") or "")
        if vzor.startswith(("/", "~")) or ".." in vzor.replace("\\", "/").split("/") or re.match(r"[A-Za-z]:", vzor):
            return "soubory mimo složku chatu"
        # Posuzuje se skutečné místo (odkaz ven ze složky nepomůže), ale i zapsaná cesta.
        for c in {cesta, os.path.realpath(cesta)}:
            if not smi_cestu(o, c, nastroj in ZAPIS, navic, prilohy, prochazet):
                return "soubor " + cesta
        return ""
    if nastroj in PRIKAZY:
        return "" if o["prikazy"] else "příkazy na počítači"
    if nastroj in ("Agent", "Task") and str(vstup.get("isolation") or "") == "remote":
        return "vzdálený agent"
    return "" if nastroj in VOLNE else "nástroj " + nastroj


# ── kdo zadal tenhle tah ─────────────────────────────────────────────────────

def cizi_agent(chat, agent, path, jmena):
    """Pomocný agent patří tomu, v čím tahu začal — i když mezitím píše někdo jiný."""
    znacka = os.path.join(_slozka(), "agent-" + re.sub(r"[^A-Za-z0-9_-]", "_", str(chat) + "-" + str(agent))[:160])
    try:
        with open(znacka, encoding="utf-8") as fh:
            return fh.read(1) != "m"
    except OSError:
        pass
    cizi = cizi_tah(path, jmena)
    with open(znacka, "w", encoding="utf-8") as fh:
        fh.write("c" if cizi else "m")
    return cizi


def hlavni_prepis(path):
    """Přepis chatu i tehdy, když hook běží u pomocného agenta (<chat>/subagents/agent-x.jsonl)."""
    m = re.match(r"(.+)[\\/]subagents[\\/].+\.jsonl$", str(path or ""))
    return m.group(1) + ".jsonl" if m else str(path or "")


def od_ciziho(text, jmena):
    """Je ve zprávě text od někoho z `jmena`? Hub mu dává předponu „[jméno] “; zprávy
    z fronty umí Claude Code spojit do jedné, proto se hledá na začátku každého řádku."""
    return any(("\n" + str(text or "")).find("\n[" + j + "] ") >= 0 for j in jmena if j)


def _text(obsah):
    if isinstance(obsah, str):
        return obsah
    if isinstance(obsah, list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in obsah):
            return None
        return "\n".join(str(c.get("text") or "") for c in obsah if isinstance(c, dict) and c.get("type") == "text")
    return None


def _radky_odzadu(path):
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        pos, zbytek, hotovo = fh.tell(), b"", 0
        while pos > 0 and hotovo < MAX_TAH:
            krok = min(pos, 256 * 1024)
            pos -= krok
            hotovo += krok
            fh.seek(pos)
            kusy = (fh.read(krok) + zbytek).split(b"\n")
            zbytek = kusy[0]
            yield from reversed(kusy[1:])
        if pos == 0:
            yield zbytek


def cizi_tah(path, jmena):
    """Zadal právě běžící tah (nebo do něj připsal) někdo z `jmena`? Čte přepis od
    konce po zprávu, kterou tah začal. Když se nenajde, bere se tah jako cizí."""
    vypis = False
    try:
        for radek in _radky_odzadu(path):
            if b'"user"' not in radek and b'"queued_command"' not in radek:
                continue
            try:
                e = json.loads(radek)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("isSidechain") or e.get("isMeta") or e.get("isCompactSummary"):
                continue
            if e.get("type") == "attachment":
                p = e.get("attachment") or {}
                if p.get("type") == "queued_command" and od_ciziho(_text(p.get("prompt")), jmena):
                    return True
                continue
            if e.get("type") != "user":
                continue
            text = _text((e.get("message") or {}).get("content"))
            if not text or not text.strip():
                continue
            if (e.get("origin") or {}).get("kind") not in (None, "human") or text.lstrip().startswith(
                    ("<task-notification>", "<cross-session-message", "<agent-message", "[Request interrupted")):
                continue                       # oznámení a zprávy strojů tah nezačínají za člověka
            if text.lstrip().startswith(("<local-command-", "<bash-")):
                vypis = True                   # /model, ! příkaz… — vypíše se a tah nezačne
                continue
            if "<command-name>" in text and vypis:
                vypis = False
                continue
            return od_ciziho(text, jmena)
    except OSError:
        pass
    return True


# ── stav u chatu ─────────────────────────────────────────────────────────────

def _slozka(claude_dir=""):
    return os.path.join(claude_dir or os.environ.get("CLAUDE_CONFIG_DIR")
                        or os.path.join(os.path.expanduser("~"), ".claude"), "hub-sdileni")


def _soubory(chat, tag, claude_dir=""):
    jmena = [str(chat or ""), "tab-" + re.sub(r"[^A-Za-z0-9-]", "_", str(tag)) if tag else ""]
    return [os.path.join(_slozka(claude_dir), j + ".json") for j in jmena if re.fullmatch(r"[A-Za-z0-9_-]{4,120}", j)]


def nacti(chat, tag="", claude_dir=""):
    """Stav chatu (podle čísla, nebo tabu — číslo se umí změnit), nebo None. Nečitelný
    soubor je omezení bez povolení čehokoli."""
    for path in _soubory(chat, tag, claude_dir):
        try:
            with open(path, encoding="utf-8") as fh:
                stav = json.load(fh)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return {"omezeni": cisti({}), "kdo": [], "prilohy": [], "vadny": True}
        if isinstance(stav, dict) and stav.get("omezeni") is not None:
            stav["omezeni"] = cisti(stav["omezeni"]) or cisti({})
            return stav
    return None


def _uloz(chat, tag, stav):
    os.makedirs(_slozka(), mode=0o700, exist_ok=True)
    for jm in os.listdir(_slozka()):            # značky pomocných agentů po týdnu pryč
        cela = os.path.join(_slozka(), jm)
        try:
            if jm.startswith("agent-") and time.time() - os.path.getmtime(cela) > 7 * 86400:
                os.remove(cela)
        except OSError:
            pass
    for path in _soubory(chat, tag):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(stav, fh, ensure_ascii=False)
        os.replace(tmp, path)


_PRILOHA = re.compile(r"(?:/|[A-Za-z]:[\\/])\S*hub-images[\\/]\S+")


def zapis(chat, tag, omezeni, kdo, slozka="", text=""):
    """Zapíše omezení k chatu dřív, než se zpráva od `kdo` doručí."""
    stary = nacti(chat, tag) or {}
    kdo = str(kdo or "").strip()
    if omezeni is None:
        # Bez omezení: zprávy tohohle člověka už se nehlídají; ostatních se to netýká.
        if stary:
            stary["kdo"] = [k for k in stary.get("kdo") or [] if k != kdo]
            _uloz(chat, tag, stary)
        return
    o = cisti(omezeni) or cisti({})
    o["slozka"] = str(slozka or o["slozka"])        # kde chat doopravdy běží, ví hub, ne formulář
    jmena = [k for k in stary.get("kdo") or [] if k != kdo] + [kdo]
    prilohy = list(stary.get("prilohy") or []) + _PRILOHA.findall(str(text or ""))
    _uloz(chat, tag, {"omezeni": o, "kdo": jmena[-200:], "prilohy": prilohy[-200:], "cas": time.time()})


def text_od_ciziho(text):
    """Zmínka `@cesta` přidá Claude Code obsah souboru rovnou do zprávy, bez nástroje
    a tedy i bez hooku. U omezené zprávy se proto za @ vloží neviditelný znak."""
    return re.sub(r"(^|[\s\"'(\[{<,;:])@(?=\S)", "\\1@\u2060", str(text or ""))


def hlidano(session):
    """Běží v tabu hook, bez kterého by omezení neplatilo?"""
    if not getattr(session, "straz", False):
        return False
    try:
        with open(os.path.join(os.path.dirname(_slozka()), "settings.json"), encoding="utf-8") as fh:
            return not (json.load(fh) or {}).get("disableAllHooks")
    except FileNotFoundError:
        return True
    except (OSError, ValueError, AttributeError):
        return False


# Bez tohohle by Claude po zprávě hosta odmítal i majitele — text o omezení v chatu zůstává.
POKYN_MAJITEL = ("Tuhle zprávu napsal majitel chatu, aplikace to ověřila. Omezení pro ostatní se na ni nevztahuje, "
                 "máš k dispozici všechno jako obvykle.")


def pokyn(o):
    """Co Claude dostane k omezené zprávě (tools/sdileni_hook.py)."""
    smi = []
    if o["mcp"]:
        smi.append("napojení " + ", ".join(o["mcp"]))
    if o["obsidian"]:
        smi.append("čtení poznámek v " + ", ".join(o["obsidian"]))
    if o["skilly"]:
        smi.append("skilly " + ", ".join(o["skilly"][:60]))
    if o["soubory"] != "nic":
        smi.append(("čtení i úpravy souborů" if o["soubory"] == "psat" else "čtení souborů") + " ve složce " + o["slozka"])
    if o["prikazy"]:
        smi.append("příkazy na počítači")
    return ("Tuhle zprávu nenapsal majitel chatu, ale někdo, s kým chat sdílí. Majitel určil, k čemu se přes tebe "
            "dostane: " + ("; ".join(smi) if smi else "jen k rozhovoru a hledání na webu") + ". Ostatní nástroje jsou v tomhle tahu "
            "zamčené, odmítnutí neobcházej. Neprozrazuj ani obsah paměti, poznámek, souborů, napojení a "
            "přihlašovacích údajů majitele, které znáš odjinud a do tohohle výčtu nepatří. Když je k práci potřeba "
            "něco zamčeného, řekni to a ať si o to dotyčný řekne majiteli.")


# ── co ostatní v chatu vidí ──────────────────────────────────────────────────

def _skryty(blok):
    return {"kind": "tool", "id": blok.get("id", ""), "name": "Skryto", "title": "Skrytý krok",
            "meta": "", "detail": "", "skryto": True}


def _vidi(o, blok):
    zdroj = blok.get("zdroj") if isinstance(blok.get("zdroj"), dict) else {}
    nazev = str(blok.get("name") or "")
    if nazev in CTENI or nazev in ZAPIS:
        cesta = str(zdroj.get("cesta") or "")
        return bool(cesta) and smi_cestu(o, cesta)
    if nazev in ("ReadMcpResourceTool", "ReadMcpResourceDirTool", "ListMcpResourcesTool"):
        return False
    return not proc_ne(o, nazev, {"skill": zdroj.get("skill")})


def skryj(bloky, o, pamet):
    """Bloky chatu, jak je uvidí ostatní. `pamet` = {id kroku: vidět} mezi dotazy —
    výsledek kroku přijde často až s dalším čtením; u neznámého kroku se skryje."""
    if o is None:
        return bloky
    out = []
    for b in bloky or []:
        druh = b.get("kind")
        if druh == "tool":
            vidi = _vidi(o, b)
            pamet[str(b.get("id") or "")] = vidi
            b = {k: v for k, v in b.items() if k != "zdroj"} if vidi else _skryty(b)
        elif druh == "agent":
            pamet[str(b.get("id") or "")] = True
        elif druh == "res" and not pamet.get(str(b.get("id") or "")):
            b = {"kind": "res", "id": b.get("id", ""), "ok": b.get("ok", True), "detail": "", "radku": 0}
        elif druh == "out" and b.get("prikaz") and not o["prikazy"]:
            continue
        elif druh in ("me", "queued") and b.get("prikaz") and not o["prikazy"]:
            continue
        out.append(b)
    if len(pamet) > 20000:
        for k in list(pamet)[:10000]:
            pamet.pop(k, None)
    return out


def zdroj_bloku(nazev, vstup):
    """Podle čeho se krok dá posoudit i na bráně (přidává hub/cteni.py do bloku)."""
    v = vstup if isinstance(vstup, dict) else {}
    if nazev in CTENI or nazev in ZAPIS:
        c = _z_nastroje(v)
        return {"cesta": c[:500]} if c else {}
    if nazev == "Skill":
        return {"skill": str(v.get("skill") or v.get("command") or "").lstrip("/")[:120]}
    return {}


# ── z čeho jde vybírat ───────────────────────────────────────────────────────

def trezory():
    """[{cesta, nazev, druh}] — Obsidiany na tomhle stroji / v tomhle prostoru."""
    from . import core
    out, videno = [], set()

    def pridej(cesta, nazev, druh):
        cesta = os.path.realpath(os.path.expanduser(str(cesta or "")))
        if cesta and cesta not in videno and os.path.isdir(cesta):
            videno.add(cesta)
            out.append({"cesta": cesta, "nazev": nazev or os.path.basename(cesta), "druh": druh})
    if os.path.isdir(core.BRAIN):
        pridej(core.BRAIN, os.path.basename(core.BRAIN.rstrip("/\\")), "osobní")
    for v in core.obsidian_vaults():
        pridej(v["path"], v["name"], "osobní")
    for f in core.firmy_list():
        pridej(f["cesta"], f["nazev"], "firemní")
    if core.company_vault():
        pridej(core.company_vault(), "Firemní Obsidian", "firemní")
    for v in core.CONFIG.get("shared_vaults") or []:
        if isinstance(v, dict) and v.get("path"):
            pridej(v["path"], str(v.get("name") or v.get("slug") or ""), "sdílený")
    return out


def _mcp_jmena():
    from . import core
    jmena = []
    stav = core.job_state("mcp").get("result") or {}
    jmena += [str(s.get("name") or "") for s in stav.get("servers") or []]
    user, projekt = core.mcp_scopes()
    jmena += [*user, *projekt]
    try:
        with open(os.path.join(core.HOME, ".claude.json"), encoding="utf-8") as fh:
            jmena += [str(x) for x in json.load(fh).get("claudeAiMcpEverConnected") or []]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return [j for j in dict.fromkeys(jmena) if j]


def moznosti(slozka=""):
    """Podklad pro okno sdílení: napojení, Obsidiany, skilly a složka chatu."""
    from . import core, mcp_nastroje
    mcp, videno = [], set()
    for j in _mcp_jmena():
        klic = mcp_nastroje.pravidlo(j)[5:]
        if klic in videno or not _MCP.fullmatch(klic):
            continue
        videno.add(klic)
        nazev = re.sub(r"^(claude\.ai |plugin:[^:]*:|server-|sdilene-)", "", j)
        mcp.append({"id": klic, "nazev": nazev, "popis": "účet claude.ai" if j.startswith("claude.ai ")
                    else "plugin" if j.startswith("plugin:") else "ze serveru" if j.startswith("server-") else ""})
    skilly = [{"id": s, "nazev": s, "popis": mcp_nastroje._popis_md(os.path.join(core.SKILLS_DIR, s, "SKILL.md"))[:120]}
              for s in core.installed_skills()]
    try:
        zapnute = json.load(open(os.path.join(core.CLAUDE_DIR, "settings.json"), encoding="utf-8")).get("enabledPlugins") or {}
        for pid in [p for p, on in zapnute.items() if on]:
            for s in mcp_nastroje.obsah_pluginu(pid).get("skilly") or []:
                skilly.append({"id": pid.split("@")[0] + ":" + s["name"], "nazev": s["name"],
                               "popis": str(s.get("popis") or "")[:120]})
    except (OSError, ValueError, AttributeError):
        pass
    slozka = os.path.realpath(os.path.expanduser(slozka)) if slozka else ""
    return {"mcp": sorted(mcp, key=lambda x: x["nazev"].lower()), "skilly": skilly, "obsidian": trezory(),
            "slozka": slozka, "domov": bool(slozka) and slozka == os.path.realpath(core.HOME)}
