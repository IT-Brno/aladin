"""
Komunita — „Tohle používají tvoji kolegové“.

Kolegové z téže firmy na serveru (gateway/firmy.py) vidí, které pluginy,
skilly, napojení (MCP) a agenty ostatní používají nebo jim výslovně nasdíleli,
a jedním klikem si je přidají taky. Registr drží brána (gateway/komunita.py);
tenhle modul je strana hubu:

* **inventář** — co mám já, u každé položky instalační **recept** (nebo proč
  sdílet nejde),
* **recept** — jediné, co kdy opustí tenhle počítač/prostor: id z katalogu,
  id pluginu z marketplace, adresa vzdáleného MCP serveru bez přihlášení,
  agent ve tvaru exportu (hub/postavy.py) bez paměti, složky a plánů.
  Nikdy tokeny, API klíče, hesla, OAuth údaje, hlavičky, proměnné prostředí,
  cesty na disku ani paměť. Každý kolega se přihlásí sám.
* **přidání** — recept od kolegy se tu znovu zkontroluje a nainstaluje
  stejnou cestou, jakou by to člověk naklikal sám.

`cisty_recept()` je jediná brána, kterou recept projde — volá ho hub před
odesláním, brána před uložením (importuje tenhle modul) i hub před instalací.
Je to whitelist: z receptu se staví nový slovník jen ze známých polí, která
projdou přísnými vzory; cokoli podezřelého (tajemství, cesta, adresa
s parametry nebo náhodným řetězcem v cestě) recept odmítne celý — nic se
potichu „nevyčistí“, aby kolegovi nepřišel rozbitý.

Bez serveru (appka na počítači nepřihlášená k bráně) komunita není:
`prehled()` vrátí `dostupne: False` s vysvětlením a stránka ukáže jen moje
položky.
"""
import time
import threading
import hashlib
import ipaddress
import json
import math
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

# Lehké na import: brána ho bere kvůli cisty_recept(). Moduly hubu (core,
# connect, pluginy…) se načítají až uvnitř funkcí.

DRUHY = ("plugin", "skill", "napojeni", "agent", "appka")
DRUH_NAZEV = {"plugin": "Plugin", "skill": "Skill", "napojeni": "Napojení",
              "agent": "Agent", "appka": "Plugin Aladina"}
TYPY_NAPOJENI = ("sluzba", "katalog", "url", "claudeai")
# Služby z hub/connect.py (bez „vlastni“ — to je adresa, typ url).
SLUZBY = ("freelo", "canva", "ecomail", "clockify", "facebook", "reklamy", "github",
          "whatsapp", "google")
# Kopie z hub/postavy.py (test hlídá, že sedí) — ať brána nemusí tahat postavy.
STYLY = ("", "strucny", "pratelsky", "formalni", "ucitel", "kriticky")
EFFORTY = ("", "low", "medium", "high", "xhigh", "max")
# Režim „bypassPermissions“ se od kolegy nepřebírá — o tom, že Claude smí
# všechno bez ptaní, rozhoduje každý sám.
REZIMY_SDILENE = ("", "default", "acceptEdits", "auto")
MAX_POKYNY = 20_000
MAX_STARTERU = 6

PLUGIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
GH_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._][A-Za-z0-9._-]{0,99}$")
SKILL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
APPKA_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
KATALOG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
NAZEV_URL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")
CLAUDEAI_RE = re.compile(r"^[\w][\w .&+()'-]{0,59}$", re.U)
MODEL_RE = re.compile(r"^[A-Za-z0-9._\[\]-]{0,60}$")
HOST_RE = re.compile(r"^(?=.{4,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
SEGMENT_RE = re.compile(r"^[A-Za-z0-9._~-]{0,80}$")
# Domény, které z jiného počítače nikam nevedou (nebo prozradí vnitřní síť).
NEVEREJNE = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet",
             ".test", ".invalid", ".example", ".arpa", ".localdomain", ".home.arpa")


class Odmitnuto(ValueError):
    """Recept nejde sdílet; text je věta pro člověka."""


# ── hledání tajemství a cest ─────────────────────────────────────────────────
_TAJNE = [
    ("klíč API", r"\bsk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_\-]{16,}"),
    ("token GitHubu", r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("token Slacku", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    ("klíč AWS", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("klíč Googlu", r"\bAIza[0-9A-Za-z_\-]{30,}"),
    ("token Googlu", r"\bya29\.[0-9A-Za-z_\-]{20,}"),
    ("token Mety", r"\bEAA[A-Za-z0-9]{30,}"),
    ("token GitLabu", r"\bglpat-[A-Za-z0-9_\-]{16,}"),
    ("klíč Stripe", r"\b[rsp]k_(?:live|test)_[A-Za-z0-9]{16,}"),
    ("token npm", r"\bnpm_[A-Za-z0-9]{30,}"),
    ("token Hugging Face", r"\bhf_[A-Za-z0-9]{30,}"),
    ("soukromý klíč", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY"),
    ("JWT token", r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    ("přihlášení v hlavičce", r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=\-]{16,}"),
    ("heslo nebo klíč", r"(?i)(?<![A-Za-z])(?:pass(?:word|wd)?|pwd|hesl[oaeu]m?|secret|tajn\w*|"
                        r"token|api[_\- ]?key|apikey|access[_\- ]?key|client[_\- ]?secret|"
                        r"private[_\- ]?key|kl[ií]č\w*)\s*[:=]\s*[\"'`]?[^\s\"'`]{4,}"),
    ("adresa s přihlášením", r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s/:@]+:[^\s/@]*@"),
    ("klíč v adrese", r"(?i)[?&;](?:api[_\-]?key|key|token|access_token|auth|secret|"
                      r"password|pass|pwd|sig|signature|code|client_secret)=[^&\s]{4,}"),
]
_TAJNE = [(popis, re.compile(vzor)) for popis, vzor in _TAJNE]
_DLOUHY = re.compile(r"[A-Za-z0-9_\-+=]{32,}")
_HEX = re.compile(r"\b[0-9a-fA-F]{32,}\b")
_CESTY = re.compile(
    r"(?:(?<![\w.~])~[/\\]"                                              # ~/…
    r"|(?<![\w:/.~-])/(?:home|Users|root|opt|var|etc|srv|mnt|media|tmp|private|Volumes|usr|run)/"
    r"|(?<![\w])[A-Za-z]:[\\/](?=\S)"                                    # C:\… / C:/…
    r"|\bfile:/"                                                        # file://…
    r"|\\\\[A-Za-z0-9._-]+\\"                                           # \\server\share
    r"|%(?:USERPROFILE|APPDATA|LOCALAPPDATA|HOMEPATH)%"
    r"|\$(?:HOME|USER)\b)")


def _entropie(text):
    if not text:
        return 0.0
    pocty = {}
    for ch in text:
        pocty[ch] = pocty.get(ch, 0) + 1
    n = len(text)
    return -sum(c / n * math.log2(c / n) for c in pocty.values())


def _nahodny(s):
    """Vypadá řetězec jako vygenerovaný klíč (ne slovo, ne cesta)?"""
    pismena = any(c.isalpha() for c in s)
    cislice = any(c.isdigit() for c in s)
    if len(s) >= 32 and pismena and cislice and _entropie(s) >= 3.5:
        return True
    if len(s) >= 40 and _entropie(s) >= 4.0:
        return True
    return False


def najdi_problemy(text):
    """Seznam druhů problémů v textu (tajemství, cesty) — prázdný = čisté."""
    # Neviditelné znaky a široké tvary písmen by klíč před vzory schovaly.
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = re.sub(r"[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]", "", text)
    out = []
    for popis, vzor in _TAJNE:
        if vzor.search(text) and popis not in out:
            out.append(popis)
    if any(_nahodny(m.group(0)) for m in _DLOUHY.finditer(text)) or _HEX.search(text):
        if "dlouhý náhodný řetězec (vypadá jako klíč)" not in out:
            out.append("dlouhý náhodný řetězec (vypadá jako klíč)")
    if _CESTY.search(text):
        out.append("cesta na tvém počítači")
    return out


def _segment_tajny(seg):
    """Kus cesty v adrese, který vypadá jako přihlášení (Zapier a spol. dávají
    klíč přímo do cesty: /mcp/sk-ak-…/sse, /s/<uuid>/mcp)."""
    if not seg:
        return False
    if najdi_problemy(seg):
        return True
    if re.fullmatch(r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}", seg):
        return True                                       # UUID
    if re.fullmatch(r"[0-9a-fA-F]{16,}", seg):
        return True
    pismena = any(c.isalpha() for c in seg)
    cislice = sum(c.isdigit() for c in seg)
    if len(seg) >= 20 and pismena and cislice:
        return True
    if len(seg) >= 16 and cislice >= 4 and pismena and _entropie(seg) >= 3.3:
        return True
    if len(seg) >= 24 and _entropie(seg) >= 3.6:
        return True
    return False


def cista_url(raw):
    """Adresa vzdáleného MCP serveru, kterou jde poslat kolegům, nebo Odmitnuto.

    Jen https na veřejné doméně, bez jména/hesla, bez ?parametrů a #kotvy,
    bez neobvyklého portu a bez čehokoli v cestě, co vypadá jako klíč."""
    url = str(raw or "").strip()
    if not url or len(url) > 300:
        raise Odmitnuto("Chybí adresa serveru, nebo je moc dlouhá.")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise Odmitnuto("Adresa obsahuje neplatné znaky.")
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError:
        raise Odmitnuto("Tohle nevypadá jako adresa serveru.") from None
    if p.scheme.lower() != "https":
        raise Odmitnuto("Sdílet jde jen adresa začínající https:// — jiná by kolegům nefungovala.")
    if "@" in p.netloc or p.username is not None or p.password is not None:
        raise Odmitnuto("Adresa obsahuje přihlašovací údaje — ty se nesdílí.")
    if p.query or p.fragment or "?" in url or "#" in url:
        raise Odmitnuto("Adresa má parametry (?…), ve kterých bývá klíč — sdílet jde jen adresa bez nich.")
    if port not in (None, 443):
        raise Odmitnuto("Adresa s vlastním portem se nesdílí.")
    host = (p.hostname or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(host.strip("[]"))
        je_ip = True
    except ValueError:
        je_ip = False
    if je_ip or re.fullmatch(r"[0-9.]+", host):
        raise Odmitnuto("Adresa je IP adresa — sdílet jde jen veřejná doména.")
    if not HOST_RE.match(host) or host.endswith(NEVEREJNE) or host in ("localhost",):
        raise Odmitnuto("Adresa nevede na veřejný server — kolegům by nefungovala.")
    path = p.path or "/"
    for seg in path.split("/"):
        dec = urllib.parse.unquote(seg)
        if not SEGMENT_RE.match(dec) or dec in (".", "..") or _segment_tajny(dec):
            raise Odmitnuto("V cestě adresy je něco, co vypadá jako klíč nebo přihlášení — "
                            "taková adresa se nesdílí.")
    return "https://" + host + path


# ── recept ───────────────────────────────────────────────────────────────────
def _radek(v, n):
    return " ".join(str(v or "").split())[:n]


def _bez_problemu(pole, co):
    """pole = [(popis pole, text)] → Odmitnuto, když něco z nich nesmí ven."""
    nalez = []
    for nazev, text in pole:
        for p in najdi_problemy(text):
            nalez.append(f"{nazev}: {p}")
    if nalez:
        raise Odmitnuto(f"{co} nejde sdílet — obsahuje {', '.join(nalez)}. "
                        "Uprav to a zkus to znovu (tajné údaje patří do napojení, ne do textu).")


def _cisty_agent(a):
    if not isinstance(a, dict):
        raise Odmitnuto("Chybí agent.")
    nazev = _radek(a.get("nazev"), 60)
    if not nazev:
        raise Odmitnuto("Agent potřebuje jméno.")
    barva = str(a.get("barva") or "").strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", barva):
        barva = ""
    styl = str(a.get("styl") or "")
    model = str(a.get("model") or "").strip()
    effort = str(a.get("effort") or "")
    rezim = str(a.get("rezim") or "")
    startery = a.get("startery") if isinstance(a.get("startery"), list) else []
    out = {
        "nazev": nazev,
        "popis": str(a.get("popis") or "").strip()[:300],
        "ikona": "".join(ch for ch in str(a.get("ikona") or "").strip()[:8] if ch not in "<>&\"'`"),
        "barva": barva,
        "pokyny": str(a.get("pokyny") or "").strip()[:MAX_POKYNY],
        "styl": styl if styl in STYLY else "",
        "startery": [s for s in (_radek(x, 200) for x in startery[:MAX_STARTERU * 2]) if s][:MAX_STARTERU],
        "model": model if MODEL_RE.match(model) else "",
        "effort": effort if effort in EFFORTY else "",
        "rezim": rezim if rezim in REZIMY_SDILENE else "",
    }
    # Hledá se v tom, co přišlo, ne až v oříznutém: useknutý klíč je pořád kus klíče.
    _bez_problemu([("jméno", str(a.get("nazev") or "")), ("popis", str(a.get("popis") or "")),
                   ("ikona", str(a.get("ikona") or "")), ("pokyny", str(a.get("pokyny") or ""))] +
                  [("úvodní zpráva", str(s or "")) for s in startery[:MAX_STARTERU * 2]],
                  f"Agent „{nazev}“")
    _bez_problemu([("jméno", out["nazev"]), ("popis", out["popis"]), ("pokyny", out["pokyny"])] +
                  [("úvodní zpráva", s) for s in out["startery"]], f"Agent „{nazev}“")
    return out


def cisty_recept(r):
    """Instalační recept jen ze známých polí, nebo Odmitnuto. Viz docstring modulu."""
    if not isinstance(r, dict):
        raise Odmitnuto("Chybí recept.")
    druh = str(r.get("druh") or "")
    if druh == "plugin":
        pid = str(r.get("id") or "")
        if not PLUGIN_RE.match(pid):
            raise Odmitnuto("Neplatné id pluginu (čekám název@marketplace).")
        zdroj = str(r.get("marketplace") or "").strip()
        if zdroj:
            if GH_REPO_RE.match(zdroj) and ".." not in zdroj:
                if najdi_problemy(zdroj):
                    raise Odmitnuto("Zdroj marketplace vypadá jako klíč.")
            else:
                zdroj = cista_url(zdroj)
        return {"druh": "plugin", "id": pid, "marketplace": zdroj}
    if druh == "skill":
        name = str(r.get("name") or "")
        if str(r.get("zdroj") or "aladin") != "aladin" or not SKILL_RE.match(name):
            raise Odmitnuto("Sdílet jde jen skill z katalogu Aladina.")
        return {"druh": "skill", "zdroj": "aladin", "name": name}
    if druh == "appka":
        pid = str(r.get("id") or "")
        if not APPKA_RE.match(pid):
            raise Odmitnuto("Neplatné id pluginu Aladina.")
        return {"druh": "appka", "id": pid}
    if druh == "napojeni":
        typ = str(r.get("typ") or "")
        if typ == "sluzba":
            sid = str(r.get("id") or "")
            if sid not in SLUZBY:
                raise Odmitnuto("Takovou službu Aladin nezná.")
            return {"druh": "napojeni", "typ": "sluzba", "id": sid}
        if typ == "katalog":
            kid = str(r.get("id") or "")
            if not KATALOG_RE.match(kid):
                raise Odmitnuto("Neplatné id napojení z katalogu.")
            return {"druh": "napojeni", "typ": "katalog", "id": kid}
        if typ == "url":
            nazev = str(r.get("nazev") or "").strip().lower()
            if not NAZEV_URL_RE.match(nazev) or _segment_tajny(nazev):
                raise Odmitnuto("Neplatný název napojení (malá písmena, číslice a pomlčky).")
            return {"druh": "napojeni", "typ": "url", "nazev": nazev, "url": cista_url(r.get("url"))}
        if typ == "claudeai":
            nazev = _radek(r.get("nazev"), 60)
            if not CLAUDEAI_RE.match(nazev) or najdi_problemy(nazev):
                raise Odmitnuto("Neplatný název konektoru.")
            return {"druh": "napojeni", "typ": "claudeai", "nazev": nazev}
        raise Odmitnuto("Neznámý druh napojení.")
    if druh == "agent":
        return {"druh": "agent", "agent": _cisty_agent(r.get("agent"))}
    raise Odmitnuto("Neznámý druh položky.")


def klic(recept):
    """Stálý klíč receptu — podle něj se sčítá, kolik kolegů co používá."""
    d = recept["druh"]
    if d == "plugin":
        return "plugin:" + recept["id"].lower()
    if d == "skill":
        return "skill:aladin:" + recept["name"]
    if d == "appka":
        return "appka:" + recept["id"]
    if d == "napojeni":
        t = recept["typ"]
        if t in ("sluzba", "katalog"):
            return f"napojeni:{t}:{recept['id']}"
        if t == "url":
            return "napojeni:url:" + recept["url"].rstrip("/").lower()
        return "napojeni:claudeai:" + recept["nazev"].lower()
    a = recept["agent"]
    otisk = json.dumps({k: a.get(k) for k in ("nazev", "pokyny", "styl", "startery", "model", "effort")},
                       ensure_ascii=False, sort_keys=True)
    return "agent:" + hashlib.sha256(otisk.encode("utf-8")).hexdigest()[:16]


def nazev(recept):
    d = recept["druh"]
    if d == "plugin":
        return recept["id"].split("@")[0]
    if d == "skill":
        return "/" + recept["name"]
    if d == "appka":
        return recept["id"]
    if d == "napojeni":
        t = recept["typ"]
        if t == "sluzba":
            return {"freelo": "Freelo", "canva": "Canva", "ecomail": "Ecomail", "clockify": "Clockify",
                    "facebook": "Facebook a Instagram", "reklamy": "Meta reklamy", "github": "GitHub",
                    "whatsapp": "WhatsApp", "google": "Google"}.get(recept["id"], recept["id"])
        if t == "url":
            return recept["nazev"]
        if t == "claudeai":
            return recept["nazev"]
        return recept["id"]
    return recept["agent"]["nazev"]


def popis_receptu(recept):
    """Krátký popis pro kartu (bez čehokoli z mého počítače)."""
    d = recept["druh"]
    if d == "plugin":
        mkt = recept["id"].split("@", 1)[1]
        return f"Plugin Claude Code z marketplace {mkt}"
    if d == "skill":
        return "Skill z katalogu Aladina"
    if d == "appka":
        return "Plugin samotné appky z Aladin Marketu"
    if d == "napojeni":
        t = recept["typ"]
        if t == "sluzba":
            return "Napojení na službu — přihlásíš se svým účtem"
        if t == "katalog":
            return "Napojení z katalogu Aladina"
        if t == "url":
            return "Vzdálený MCP server " + urllib.parse.urlsplit(recept["url"]).hostname
        return "Konektor z účtu claude.ai"
    return recept["agent"].get("popis") or "Vlastní agent"


# ── můj inventář ─────────────────────────────────────────────────────────────
def _polozka(recept=None, druh="", jmeno="", popis="", auto=False, proc_ne="", zdroj=""):
    if recept is not None:
        return {"klic": klic(recept), "druh": recept["druh"], "nazev": nazev(recept),
                "popis": popis or popis_receptu(recept), "recept": recept, "sdilet": True,
                "auto": auto, "proc_ne": "", "zdroj": zdroj}
    return {"klic": "", "druh": druh, "nazev": jmeno, "popis": popis, "recept": None,
            "sdilet": False, "auto": False, "proc_ne": proc_ne, "zdroj": zdroj}


def _zkus(recept, **kw):
    """Položka s receptem, nebo bez něj s důvodem (Odmitnuto)."""
    try:
        return _polozka(cisty_recept(recept), **kw)
    except Odmitnuto as exc:
        druh = recept.get("druh", "")
        jmeno = kw.get("zdroj") or recept.get("id") or recept.get("name") or recept.get("nazev") or ""
        return _polozka(None, druh=druh, jmeno=jmeno, popis=kw.get("popis", ""), proc_ne=str(exc))


def _marketplaces():
    from . import pluginy
    rc, out, _ = pluginy._cli(["marketplace", "list", "--json"], timeout=60)
    data = pluginy._json_z(out) if rc == 0 else None
    return data if isinstance(data, list) else []


def _zdroj_marketplace(m):
    """Odkud si marketplace přidá kolega: GitHub owner/repo nebo veřejná adresa."""
    if not isinstance(m, dict):
        return None
    if m.get("source") == "github" and GH_REPO_RE.match(str(m.get("repo") or "")):
        return m["repo"]
    url = str(m.get("url") or m.get("repo") or "")
    if m.get("source") in ("git", "url") and url:
        try:
            return cista_url(url)
        except Odmitnuto:
            return None
    return None


_PLUGINY = {"otisk": None, "do": 0.0, "data": None}
_PLUGINY_ZAMEK = threading.Lock()


def _pluginy_cli():
    """(nainstalované pluginy, marketplaces) z `claude plugin …`. Každé spuštění
    CLI trvá přes půl vteřiny a Komunita ho chtěla při každém otevření — platí,
    dokud se nezmění soubory pluginů, nejvýš pět minut."""
    from . import core, pluginy
    otisk = []
    for cesta in ("plugins/installed_plugins.json", "plugins/known_marketplaces.json", "settings.json"):
        try:
            otisk.append(os.stat(os.path.join(core.CLAUDE_DIR, cesta)).st_mtime_ns)
        except OSError:
            otisk.append(0)
    with _PLUGINY_ZAMEK:
        if _PLUGINY["otisk"] == otisk and time.monotonic() < _PLUGINY["do"]:
            return _PLUGINY["data"]
        trhy = []
        vlakno = threading.Thread(target=lambda: trhy.extend(_marketplaces()), daemon=True)
        vlakno.start()                      # obě volání běží naráz
        rc, out, _ = pluginy._cli(["list", "--json"], timeout=60)
        vlakno.join()
        data = pluginy._json_z(out) if rc == 0 else None
        if not isinstance(data, list):
            return [], trhy                 # nepovedené si nepamatujeme
        if trhy or not data:                # bez seznamu marketplaces taky ne
            _PLUGINY.update(otisk=otisk, do=time.monotonic() + 300, data=(data, trhy))
        return data, trhy


def _pluginy_inventar():
    data, seznam = _pluginy_cli()
    trhy = {str(m.get("name")): m for m in seznam if isinstance(m, dict)}
    videne, out = set(), []
    for p in data:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "")
        # Jen to, co mám opravdu zapnuté (uživatelsky, nebo v některém projektu).
        if pid in videne or not (p.get("enabled") or p.get("projectEnabled")):
            continue
        videne.add(pid)
        mkt = pid.split("@", 1)[1] if "@" in pid else ""
        zdroj = _zdroj_marketplace(trhy.get(mkt))
        if zdroj is None:
            out.append(_polozka(None, "plugin", pid.split("@")[0],
                                proc_ne="Marketplace tohohle pluginu je jen na tvém počítači (složka) — "
                                        "kolegové k němu nedosáhnou."))
            continue
        out.append(_zkus({"druh": "plugin", "id": pid, "marketplace": zdroj}, auto=True))
    return out


def _skilly_inventar():
    from . import core, market
    try:
        paluba = {s["name"] for s in market.skilly_paluby().get("skills") or [] if s.get("installed")}
    except Exception:            # bez zdroje appky (~/.claude/hub-src)
        paluba = set()
    out = []
    try:
        names = sorted(os.listdir(core.SKILLS_DIR))
    except OSError:
        names = []
    for n in names:
        if not os.path.isfile(os.path.join(core.SKILLS_DIR, n, "SKILL.md")):
            continue
        if n in paluba:
            out.append(_zkus({"druh": "skill", "zdroj": "aladin", "name": n}, auto=True))
        else:
            out.append(_polozka(None, "skill", "/" + n,
                                proc_ne="Vlastní skill nemá instalační recept — jeho text může obsahovat "
                                        "cesty a údaje z tvého počítače. Sdílet ho jde přes Aladin Market."))
    return out


def _appka_inventar():
    from . import market, pluginy
    try:
        kat = market._KATALOG.get("data") or market.katalog()
    except Exception:
        kat = None
    znam = {p["id"] for p in (kat or {}).get("pluginy") or []} if isinstance(kat, dict) else set()
    out = []
    for p in pluginy.appka_seznam().get("plugins") or []:
        if p.get("id") in znam:
            out.append(_zkus({"druh": "appka", "id": p["id"]}, auto=True, popis=p.get("description") or ""))
        else:
            out.append(_polozka(None, "appka", p.get("name") or p.get("id") or "",
                                proc_ne="Plugin není z Aladin Marketu — kolegové by ho neměli odkud vzít."))
    return out


def _napojeni_inventar():
    from . import connect, core
    servers = connect._user_servers()
    out, claimed = [], set()
    for sid, spec in connect.SERVICES.items():
        kind = spec["kind"]
        if kind == "custom":
            continue
        if kind in ("mcp", "apikey", "github"):
            ucty = connect._mcp_accounts(sid, spec, {})
        elif kind == "token":
            ucty = connect._cmd_accounts(sid, spec, {})
        elif kind == "google":
            ucty = connect._google_accounts()
            if ucty:
                claimed.add(connect.GOOGLE_MCP_NAME)
        elif kind == "whatsapp":
            ucty = [{"name": "whatsapp"}] if "whatsapp" in servers else []
        else:
            ucty = []
        if kind != "google":
            claimed.update(a["name"] for a in ucty)
        if ucty:
            out.append(_zkus({"druh": "napojeni", "typ": "sluzba", "id": sid}, auto=True))
    # Napojení z katalogu Aladina (context7, fetch…) — i když je to adresa.
    for name in sorted(servers):
        kat = next((k for k in core.MCP_CATALOG if name == k or name.startswith(k + "-")), "")
        if name not in claimed and kat and not core.MCP_CATALOG[kat].get("service"):
            claimed.add(name)
            out.append(_zkus({"druh": "napojeni", "typ": "katalog", "id": kat}, auto=True))
    for a in connect._custom_accounts({}, claimed):
        entry = servers.get(a["name"]) or {}
        claimed.add(a["name"])
        url_nazev = connect._slug(a["name"]) or "napojeni"
        out.append(_zkus({"druh": "napojeni", "typ": "url", "nazev": url_nazev, "url": entry.get("url")},
                         zdroj=a["name"]))
    for name, entry in sorted(servers.items()):
        if name in claimed or name.startswith(connect.SHARED_PREFIX) or not isinstance(entry, dict):
            continue
        target = core._mcp_target(entry)
        if name in ("playwright", "pocitac", "server") or re.search(
                r"(server_napojeni_mcp|server_mcp|pocitac_mcp|gemini_mcp|pomocnici_mcp|playwright_bridge)\.py", target):
            continue                                   # součást appky
        kat = next((k for k in core.MCP_CATALOG if name == k or name.startswith(k + "-")), "")
        if kat and not core.MCP_CATALOG[kat].get("service"):
            out.append(_zkus({"druh": "napojeni", "typ": "katalog", "id": kat}, auto=True))
        else:
            out.append(_polozka(None, "napojeni", name,
                                proc_ne="Spouští se příkazem na tvém počítači a nese tvoje nastavení — "
                                        "sdílet jde jen napojení z katalogu nebo vzdálená adresa."))
    # Konektory z účtu claude.ai (jen jména z poslední kontroly, nic se nespouští).
    done = core.job_state("mcp").get("result") or {}
    for s in done.get("servers") or []:
        if str(s.get("name") or "").startswith("claude.ai "):
            out.append(_zkus({"druh": "napojeni", "typ": "claudeai", "nazev": s["name"][len("claude.ai "):]},
                             auto=True))
    return out


def _agenti_inventar():
    from . import postavy
    out = []
    for a in postavy.seznam():
        try:
            data = postavy.export(a["id"])
        except Exception:
            continue
        out.append(_zkus({"druh": "agent", "agent": data}, zdroj=a.get("nazev") or "",
                         popis=a.get("popis") or ""))
    return out


def inventar():
    """Všechno moje, co jde (nebo nejde) sdílet. Pomalé části (CLI) nesmí shodit ostatní."""
    from . import core
    out = []
    for cast in (_pluginy_inventar, _skilly_inventar, _napojeni_inventar, _agenti_inventar, _appka_inventar):
        try:
            out += cast()
        except Exception as exc:          # noqa: BLE001 — jedna část nesmí shodit seznam
            core.log_error(f"komunita: inventář {cast.__name__}", exc)
    # Duplicitní klíče (dva účty Clockify) jen jednou.
    videne, cisty = set(), []
    for p in out:
        if p["klic"] and p["klic"] in videne:
            continue
        videne.add(p["klic"])
        cisty.append(p)
    return cisty


# ── spojení s bránou ─────────────────────────────────────────────────────────
def _kde():
    """('prostor', url, žeton) | ('pc', base, token) | (None, důvod, '')."""
    url = os.environ.get("HUB_POCITAC_URL", "").rstrip("/")
    token = os.environ.get("HUB_POCITAC_TOKEN", "")
    if url and token:
        return "prostor", url, token
    # Vývoj: zkušební brána na loopbacku (HUB_POCITAC_URL by hub v --test
    # bral jako prostor na serveru a sahal na napojení).
    url = os.environ.get("HUB_KOMUNITA_BRANA", "").rstrip("/")
    token = os.environ.get("HUB_KOMUNITA_ZETON", "")
    if url.startswith(("http://127.0.0.1:", "http://localhost:")) and token:
        return "prostor", url, token
    from . import core
    if core.TEST_MODE:
        # Zkušební kopie (--test) se ostrého serveru neptá — nic by na něj nepsala.
        return None, "Zkušební kopie appky se k serveru nepřipojuje, takže komunitu neukáže.", ""
    if core.CONFIG.get("gw_server") and core.CONFIG.get("gw_token"):
        return "pc", core.CONFIG["gw_server"], core.CONFIG["gw_token"]
    return None, ("Komunita žije na serveru firmy: ukazuje, co používají kolegové z téže firmy. "
                  "Appka na tomhle počítači k serveru přihlášená není — přihlas se v Nastavení → Účet."), ""


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _brana(akce, **data):
    """Zavolá registr na bráně. Vrací odpověď, nebo vyhodí ValueError s větou."""
    kde, base, token = _kde()
    if not kde:
        raise LookupError(base)
    body = dict(data, akce=akce)
    if kde == "prostor":
        req = urllib.request.Request(base + "/gw/komunita/prostor", data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json",
                                                             "X-Hub-Pocitac": token})
        try:
            with _OPENER.open(req, timeout=20) as res:
                return json.loads(res.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read().decode("utf-8") or "{}").get("error")
            except ValueError:
                err = ""
            if exc.code == 404 and not err:
                raise ValueError("Komunita bude fungovat, až se server aktualizuje.") from None
            raise ValueError(err or f"Server odpověděl {exc.code}.") from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ValueError(f"Server teď neodpovídá: {getattr(exc, 'reason', exc)}") from None
    from . import account
    out, err, _druh = account._call("/gw/komunita/pc", token=token, payload=body, timeout=20)
    if err:
        raise ValueError(err)
    return out or {}


# ── API pro stránku ──────────────────────────────────────────────────────────
def _pouzivam(inv):
    return [p["recept"] for p in inv if p["recept"] and p["auto"]]


def _ven(p):
    """Moje položka pro stránku — recept u agenta jen jako jméno (pokyny nejdou zpátky do DOM zbytečně)."""
    out = {k: p[k] for k in ("klic", "druh", "nazev", "popis", "sdilet", "auto", "proc_ne", "zdroj")}
    out["druh_nazev"] = DRUH_NAZEV.get(p["druh"], p["druh"])
    if p["recept"] and p["druh"] != "agent":
        out["recept"] = p["recept"]          # jen kvůli ikonce; je to už prosátý recept
    return out


def prehled():
    inv = inventar()
    moje = [_ven(p) for p in inv]
    kde, duvod, _ = _kde()
    if not kde:
        return {"ok": True, "dostupne": False, "duvod": duvod, "moje": moje, "polozky": []}
    try:
        data = _brana("prehled", pouzivam=_pouzivam(inv))
    except (ValueError, LookupError) as exc:
        return {"ok": True, "dostupne": False, "duvod": str(exc), "moje": moje, "polozky": []}
    mam = {p["klic"] for p in inv if p["klic"]}
    polozky = []
    for it in data.get("polozky") or []:
        try:
            r = cisty_recept(it.get("recept"))
        except Odmitnuto:
            continue                       # brána by nic takového neměla poslat
        polozky.append({"klic": klic(r), "druh": r["druh"], "druh_nazev": DRUH_NAZEV.get(r["druh"], r["druh"]),
                        "nazev": nazev(r), "popis": popis_receptu(r), "recept": r,
                        "pouziva": int(it.get("pouziva") or 0),
                        "sdileli": [_radek(x, 60) for x in it.get("sdileli") or []][:20],
                        "poznamka": _radek(it.get("poznamka"), 200),
                        "mam": klic(r) in mam})
    sdilim = set(data.get("sdilim") or [])
    for p in moje:
        p["sdileno"] = p["klic"] in sdilim
    return {"ok": True, "dostupne": True, "moje": moje, "polozky": polozky,
            "firmy": data.get("firmy") or [], "ukazovat": data.get("ukazovat", True),
            "muzu_sdilet": bool(data.get("muzu_sdilet"))}


def sdilet(k, poznamka=""):
    inv = inventar()
    p = next((x for x in inv if x["klic"] and x["klic"] == k), None)
    if not p:
        raise ValueError("Tuhle položku tu nemáš.")
    if not p["recept"]:
        raise ValueError(p["proc_ne"] or "Tohle sdílet nejde.")
    poznamka = _radek(poznamka, 200)
    _bez_problemu([("poznámka", poznamka)], "Poznámka")
    out = _brana("sdilet", recept=cisty_recept(p["recept"]), poznamka=poznamka)
    return {"ok": True, "message": out.get("message") or f"{p['nazev']} teď uvidí kolegové."}


def zrusit(k):
    out = _brana("zrusit", klic=str(k or "")[:300])
    return {"ok": True, "message": out.get("message") or "Už nesdílíš."}


def nastavit(ukazovat):
    out = _brana("nastaveni", ukazovat=bool(ukazovat))
    return {"ok": True, "ukazovat": out.get("ukazovat", bool(ukazovat))}


def pridat(recept):
    """Přidá položku od kolegy mně. {ok, message, [login], [otevrit], [odkaz]}."""
    r = cisty_recept(recept)
    d = r["druh"]
    if d == "plugin":
        from . import pluginy
        mkt = r["id"].split("@", 1)[1]
        if mkt not in {str(m.get("name")) for m in _marketplaces() if isinstance(m, dict)}:
            if not r["marketplace"]:
                return {"ok": False, "message": f"Marketplace {mkt} tu není a kolega neposlal, odkud ho přidat."}
            res = pluginy.akce("marketplace-add", zdroj=r["marketplace"])
            if not res.get("ok"):
                return {"ok": False, "message": "Marketplace se nepřidal: " + str(res.get("message") or "")}
        res = pluginy.akce("install", r["id"])
        if res.get("potvrdit"):
            return {"ok": False, "otevrit": "pluginy",
                    "message": "Plugin se instaluje spuštěním příkazu, který musíš vidět a potvrdit — "
                               "dokonči to v Napojení a pluginy → Pluginy → Objevit."}
        return {"ok": bool(res.get("ok")), "message": res.get("message") or ""}
    if d == "skill":
        from . import market
        return market.skill_instaluj(r["name"])
    if d == "appka":
        from . import market
        res = market.instaluj("pluginy", r["id"])
        if res.get("ok"):
            res["message"] = (res.get("message") or "Nainstalováno.") + \
                " Pluginy appky začínají vypnuté — zapni ho v Aladin Market → Pluginy."
        return res
    if d == "napojeni":
        from . import connect, core
        t = r["typ"]
        if t == "sluzba":
            return {"ok": True, "otevrit": "napojeni", "sluzba": r["id"],
                    "message": "Přihlas se svým účtem — otevírám Napojení."}
        if t == "katalog":
            spec = core.MCP_CATALOG.get(r["id"])
            if not spec:
                return {"ok": False, "message": "Tohle napojení tahle verze Aladina nezná — aktualizuj appku."}
            if spec.get("fields"):
                return {"ok": True, "otevrit": "napojeni",
                        "message": f"{spec.get('label') or r['id']} potřebuje tvůj vlastní klíč — přidej ho v Napojení."}
            res = core.mcp_add(r["id"], {}, "user")
            connect._recheck()
            return {"ok": bool(res.get("ok")), "message": (res.get("detail") or "") +
                    (" Funguje v nově otevřených chatech." if res.get("ok") else "")}
        if t == "url":
            res = connect.add_custom(r["nazev"], r["url"])
            if not res.get("ok"):
                return {"ok": False, "message": res.get("detail") or "Napojení se nepřidalo."}
            login = res.get("login") or {}
            if login.get("done"):
                return {"ok": True, "message": (login.get("message") or "Napojeno.") +
                        " Funguje v nově otevřených chatech."}
            return {"ok": True, "login": {"id": login.get("id", ""), "url": login.get("url", "")},
                    "na_serveru": core.on_gateway(),
                    "message": "Přihlas se svým účtem — přihlášení se otevře v novém okně."}
        return {"ok": False, "odkaz": "https://claude.ai/settings/connectors",
                "message": "Konektory z claude.ai si každý přidává na claude.ai pod svým účtem "
                           "(Nastavení → Konektory). V Aladinovi se pak objeví samy."}
    if d == "agent":
        from . import postavy
        a = postavy.importuj({"aladin_agent": 1, **r["agent"]})
        return {"ok": True, "message": f"Agent „{a['nazev']}“ je tvůj — najdeš ho v panelu vlevo pod Agenti."}
    return {"ok": False, "message": "Neznámý druh položky."}


def api(payload):
    """Jedno místo pro /api/komunita (hub/server.py). Vrací (data, http kód)."""
    akce = str(payload.get("akce") or "")
    try:
        if akce in ("", "prehled"):
            return prehled(), 200
        if akce == "sdilet":
            return sdilet(payload.get("klic"), payload.get("poznamka") or ""), 200
        if akce == "zrusit":
            return zrusit(payload.get("klic")), 200
        if akce == "nastaveni":
            return nastavit(payload.get("ukazovat") is not False), 200
        if akce == "pridat":
            out = pridat(payload.get("recept"))
            # Kolegové hned vidí, že to používám i já.
            if out.get("ok"):
                try:
                    _brana("prehled", pouzivam=_pouzivam(inventar()))
                except (ValueError, LookupError):
                    pass
            return out, 200 if out.get("ok") or out.get("otevrit") or out.get("odkaz") else 400
    except Odmitnuto as exc:
        return {"ok": False, "error": str(exc)}, 400
    except LookupError as exc:
        return {"ok": False, "error": str(exc)}, 400
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 400
    return {"ok": False, "error": "Neznámá akce."}, 400
