"""
Panel vpravo — co v něm člověk vidí a v jakém pořadí (tlačítko „Upravit“ nahoře
v panelu, Nastavení → Vzhled, Nastavení → Odpovědi a paměť).

Drží se v hub-config.json pod klíčem `pravy_panel` (vedle `prizpusobeni`), takže
na počítači platí pro celý hub a v prostoru na serveru má každý své:

    {"sekce": ["akce", "prehled", "stopky"],          # pořadí sekcí
     "skryte_sekce": ["stopky"],
     "poradi_akci": ["vlastni:k3j2ab", "skill:deploy"],  # pořadí rychlých akcí
     "skryte_akce": ["skill:status"],
     "vlastni": [{"id": "k3j2ab", "nazev": "Shrň den", "ikona": "i-note",
                  "typ": "prompt", "text": "Shrň, co jsme dnes udělali."}]}

Sekce jsou `prehled` (Průběh), `akce` (Rychlé akce), `stopky` a sekce pluginů
(`plugin:<id>…`). Akce jsou vestavěné (`skill:deploy`), z pluginů
(`plugin:<id>:<slug>`) a vlastní (`vlastni:<id>`). Neznámé id v pořadí zůstává —
dev akce nebo plugin se může objevit později a má si najít své místo.

Typy vlastních akcí (kreslí a spouští hub/static/pravy-panel.js):
- `prompt` — `text` se pošle do otevřeného chatu (končí-li „:“ nebo „…“, jen se vloží),
- `slash`  — `text` je slash příkaz, `/něco argumenty`,
- `url`    — `text` je adresa http(s), otevře se,
- `agent`  — nový chat s agentem `agent` (hub/postavy.py), `text` je první zpráva (nepovinná).

Nic z toho není tajné.
"""
import re
import secrets
import urllib.parse

from . import core

KLIC = "pravy_panel"

ZAKLADNI_SEKCE = ("prehled", "akce", "stopky")
MAX_SEKCI = 24
MAX_AKCI = 80            # id v pořadí / ve skrytých
MAX_VLASTNICH = 20
MAX_NAZEV = 40
MAX_TEXT = 2000          # prompt / první zpráva agentovi
MAX_SLASH = 300
MAX_URL = 2000

TYPY = ("prompt", "slash", "url", "agent")
# Ikony, které se smí vybrat (symboly v hub/static/index.html). Cokoli jiného → výchozí.
IKONY = ("i-bolt", "i-star", "i-note", "i-bulb", "i-chart", "i-globe", "i-mail", "i-image",
         "i-folder", "i-book", "i-search", "i-deploy", "i-push", "i-status", "i-terminal",
         "i-agent", "i-users", "i-clock", "i-bell", "i-check", "i-compose", "i-download",
         "i-save", "i-play", "i-phone", "i-laptop", "i-hub", "i-plus")
VYCHOZI_IKONA = "i-bolt"

SEKCE_RE = re.compile(r"^(prehled|akce|stopky|plugin:[a-z0-9][a-z0-9._-]{0,63}(:[a-z0-9][a-z0-9._-]{0,63})?)$")
AKCE_RE = re.compile(r"^(skill:[a-z0-9][a-z0-9._-]{0,63}"
                     r"|plugin:[a-z0-9][a-z0-9._-]{0,63}:[a-z0-9][a-z0-9._-]{0,63}"
                     r"|vlastni:[a-z0-9]{1,16})$")
VLASTNI_ID_RE = re.compile(r"^[a-z0-9]{1,16}$")
AGENT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SLASH_RE = re.compile(r"^/[A-Za-z0-9][A-Za-z0-9:._-]{0,63}( .*)?$")

VYCHOZI = {
    "sekce": list(ZAKLADNI_SEKCE),
    "skryte_sekce": [],
    "poradi_akci": [],
    "skryte_akce": [],
    "vlastni": [],
}


def _text(v, limit, jeden_radek=False):
    s = str(v if v is not None else "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Řídicí znaky (kromě nového řádku a tabulátoru) ven; v popisku ani ty.
    s = "".join(ch for ch in s if ch in "\n\t" or ord(ch) >= 32)
    s = "".join(ch for ch in s if not 0x7f <= ord(ch) <= 0x9f and ch not in "\u2028\u2029\u202e\u202d")
    if jeden_radek:
        s = " ".join(s.split())
    else:
        s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s[:limit].strip()


def _seznam_id(v, regex, limit, co):
    if v in (None, ""):
        return []
    if not isinstance(v, list):
        raise ValueError(f"{co} musí být seznam.")
    out = []
    for x in v:
        x = str(x or "").strip().lower() if isinstance(x, str) else ""
        if x and regex.match(x) and x not in out:
            out.append(x)
            if len(out) >= limit:
                break
    return out


def bezpecna_url(v):
    """Adresa http(s) s doménou, jinak ValueError. Mezery a řídicí znaky nebere."""
    s = str(v or "").strip()
    if not s:
        raise ValueError("Chybí adresa.")
    if len(s) > MAX_URL:
        raise ValueError("Adresa je moc dlouhá.")
    if any(ord(ch) < 33 or 0x7f <= ord(ch) <= 0x9f for ch in s):
        raise ValueError("Adresa nesmí obsahovat mezery ani řídicí znaky.")
    if "\\" in s:
        raise ValueError("Adresa nesmí obsahovat zpětné lomítko.")
    try:
        p = urllib.parse.urlsplit(s)
    except ValueError:
        raise ValueError("Tohle není platná adresa.") from None
    if p.scheme.lower() not in ("http", "https"):
        raise ValueError("Odkaz musí začínat http:// nebo https://.")
    host = p.hostname or ""
    if not host or p.netloc.startswith("@"):
        raise ValueError("V adrese chybí doména.")
    return s


def _vlastni_akce(r, pouzita):
    """Jedna vlastní akce, nebo ValueError s větou pro člověka."""
    if not isinstance(r, dict):
        raise ValueError("Vlastní akce musí být objekt.")
    nazev = _text(r.get("nazev"), MAX_NAZEV, jeden_radek=True)
    if not nazev:
        raise ValueError("Vlastní akce potřebuje popisek.")
    typ = str(r.get("typ") or "")
    if typ not in TYPY:
        raise ValueError(f"Neznámý druh akce „{nazev}“.")
    ikona = str(r.get("ikona") or "")
    if ikona not in IKONY:
        ikona = VYCHOZI_IKONA
    aid = str(r.get("id") or "").lower()
    if not VLASTNI_ID_RE.match(aid) or aid in pouzita:
        aid = secrets.token_hex(4)
        while aid in pouzita:
            aid = secrets.token_hex(4)
    out = {"id": aid, "nazev": nazev, "ikona": ikona, "typ": typ}
    if typ == "prompt":
        text = _text(r.get("text"), MAX_TEXT)
        if not text:
            raise ValueError(f"Akce „{nazev}“: napiš, co se má poslat.")
        out["text"] = text
    elif typ == "slash":
        text = _text(r.get("text"), MAX_SLASH, jeden_radek=True)
        if text and not text.startswith("/"):
            text = "/" + text
        if not SLASH_RE.match(text):
            raise ValueError(f"Akce „{nazev}“: příkaz musí vypadat jako /jmeno (a případně argumenty).")
        out["text"] = text
    elif typ == "url":
        try:
            out["text"] = bezpecna_url(r.get("text"))
        except ValueError as exc:
            raise ValueError(f"Akce „{nazev}“: {exc}") from None
    else:  # agent
        agent = str(r.get("agent") or "").strip()
        if not AGENT_RE.match(agent):
            raise ValueError(f"Akce „{nazev}“: vyber agenta.")
        out["agent"] = agent
        out["text"] = _text(r.get("text"), MAX_TEXT)
    return out


def _vlastni(v):
    if v in (None, ""):
        return []
    if not isinstance(v, list):
        raise ValueError("Vlastní akce musí být seznam.")
    if len(v) > MAX_VLASTNICH:
        raise ValueError(f"Vlastních akcí může být nejvýš {MAX_VLASTNICH}.")
    out, pouzita = [], set()
    for r in v:
        a = _vlastni_akce(r, pouzita)
        pouzita.add(a["id"])
        out.append(a)
    return out


def normalizuj(data, zaklad=None):
    """Očištěné nastavení: `zaklad` (nebo výchozí) + známé klíče z `data`.
    Neznámé klíče a id se zahodí, špatná vlastní akce vyhodí ValueError."""
    if not isinstance(data, dict):
        raise ValueError("Nastavení panelu musí být objekt.")
    out = {k: list(v) for k, v in VYCHOZI.items()}
    if isinstance(zaklad, dict):
        out.update({k: zaklad[k] for k in VYCHOZI if k in zaklad})
    if "sekce" in data:
        out["sekce"] = _seznam_id(data["sekce"], SEKCE_RE, MAX_SEKCI, "Pořadí sekcí")
    if "skryte_sekce" in data:
        out["skryte_sekce"] = _seznam_id(data["skryte_sekce"], SEKCE_RE, MAX_SEKCI, "Skryté sekce")
    if "poradi_akci" in data:
        out["poradi_akci"] = _seznam_id(data["poradi_akci"], AKCE_RE, MAX_AKCI, "Pořadí akcí")
    if "skryte_akce" in data:
        out["skryte_akce"] = _seznam_id(data["skryte_akce"], AKCE_RE, MAX_AKCI, "Skryté akce")
    if "vlastni" in data:
        out["vlastni"] = _vlastni(data["vlastni"])
    # Základní sekce jsou v pořadí vždycky (chybějící na konec), ať po ručním
    # zásahu do konfigu nezmizí nadobro — schovat se dají přes skryte_sekce.
    for s in ZAKLADNI_SEKCE:
        if s not in out["sekce"]:
            out["sekce"].append(s)
    # Odkazy na smazané vlastní akce ven.
    ids = {"vlastni:" + a["id"] for a in out["vlastni"]}
    for k in ("poradi_akci", "skryte_akce"):
        out[k] = [x for x in out[k] if not x.startswith("vlastni:") or x in ids]
    return out


def nacti(cfg=None):
    """Uložené nastavení (vždy úplné, s výchozími hodnotami)."""
    raw = (cfg if cfg is not None else core.CONFIG).get(KLIC)
    raw = raw if isinstance(raw, dict) else {}
    try:
        return normalizuj(raw)
    except (ValueError, TypeError):
        # Ručně rozbitý hub-config: co jde přečíst, zůstane; zbytek výchozí.
        out = {k: list(v) for k, v in VYCHOZI.items()}
        for k in VYCHOZI:
            if k in raw:
                try:
                    out[k] = normalizuj({k: raw[k]})[k]
                except (ValueError, TypeError):
                    if k == "vlastni" and isinstance(raw[k], list):
                        dobre, pouzita = [], set()
                        for r in raw[k][:MAX_VLASTNICH]:
                            try:
                                a = _vlastni_akce(r, pouzita)
                            except (ValueError, TypeError):
                                continue
                            pouzita.add(a["id"])
                            dobre.append(a)
                        out[k] = dobre
        return normalizuj(out)


def uloz(data, nahradit=False):
    """Změní předané klíče (`nahradit` = celé nastavení podle `data`) a zapíše."""
    nove = normalizuj(data, None if nahradit else nacti())
    core.save_config({KLIC: nove})
    return nove


def stav():
    """Odpověď pro /api/pravy-panel: nastavení a limity pro formulář."""
    return {"ok": True, "nastaveni": nacti(), "ikony": list(IKONY),
            "limity": {"vlastni": MAX_VLASTNICH, "nazev": MAX_NAZEV, "text": MAX_TEXT,
                       "slash": MAX_SLASH, "url": MAX_URL}}
