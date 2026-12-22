"""
Chyba nebo nápad z WhatsAppu → ticket v Pendulu.

Člen firmy napíše Aladinovi, co nefunguje nebo co by chtěl změnit. Aladin z toho
sepíše ticket, člověk ho potvrdí („zapiš“) a ticket se založí v projektu aplikace
v Pendulu, stejnou cestou jako z tlačítka Chyba / Návrh v horní liště. Odtud si ho
bere do práce tým. Když se stav změní nebo tým odpoví, Aladin to napíše zpátky do
chatu, ze kterého ticket přišel.

Smí to každý, koho WhatsApp podle čísla pozná jako člena firmy, a navíc lidé
přidaní správcem. Klíč projektu (`ptk_…`) je veřejný, chrání ho seznam domén
v Pendulu; tajný je jen klíč k jednotlivému ticketu (tikety-stav.json, 0600).

Nastavení: `claude-hub-admin tikety` (tikety.json). Bez nastavení je tu jen
projekt Aladin s výchozím klíčem.
"""
import contextlib
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import config, whatsapp, workspace

API = "https://pendulum.brnenskaburzoazie.cz/tickets.php"
CONF = "/etc/claude-hub/install.conf"
KLIC = re.compile(r"ptk_(?:\d{1,9}\.)?[a-f0-9]{24}")
NA_DEN = 20                    # výchozí strop ticketů za den z celé brány (Pendulum jich z jedné adresy bere 60)
CEKA_PLATI = 2 * 3600          # jak dlouho čeká sepsaný ticket na „zapiš“
ZPRAVA_PLATI = 24 * 3600       # jak dlouho se drží nedoručená zpráva
PTAT_SE_PO = 600               # jak často se ptát Pendula na stav
SLEDOVAT = 60 * 86400          # starší tickety se už nehlídají
MAX_POPIS = 4000
STAVY = {"nova": "nový", "beru": "řeší se", "dotaz": "čeká na odpověď", "hotovo": "hotovo", "zamitnuto": "zamítnuto"}
KONEC = ("hotovo", "zamitnuto")

ZNACKA = re.compile(r"\[\[\s*ticket\s*:\s*([\w.-]+)\s*\|\s*(chyba|n[aá]vrh)\s*\|\s*(.+?)\s*\|\s*(.+?)\]\]", re.I | re.S)

_LOCK = threading.RLock()
_CEKA = {}                     # (slug, chat, tel) -> sepsaný ticket; jen paměť, bez potvrzení se nikam neuloží
_PTAM_SE = threading.Lock()
_NAPOSLED = 0.0


class Chyba(Exception):
    """Důvod, proč to nešlo (text jde člověku do WhatsAppu)."""


# ── soubory a nastavení ──────────────────────────────────────────────────────
def _cesta(jmeno):
    return os.path.join(config.GATEWAY_DIR, jmeno)


def _nacti(jmeno):
    try:
        with open(_cesta(jmeno), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _uloz(jmeno, obsah):
    os.makedirs(config.GATEWAY_DIR, exist_ok=True)
    cesta = _cesta(jmeno)
    fd = os.open(cesta + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obsah, fh, ensure_ascii=False, indent=1)
    os.replace(cesta + ".tmp", cesta)


def nastaveni():
    d = _nacti("tikety.json")
    projekty = {"aladin": {"klic": workspace.verxee_klic(), "popis": "aplikace Aladin, i tenhle asistent na WhatsAppu"}}
    if isinstance(d.get("projekty"), dict):
        projekty.update(d["projekty"])
    return {"projekty": projekty, "lide": d.get("lide") if isinstance(d.get("lide"), dict) else {},
            "na_den": int(d.get("na_den") or NA_DEN)}


def _zmen_nastaveni(zmena):
    with _LOCK:
        d = _nacti("tikety.json")
        d.setdefault("projekty", {})
        d.setdefault("lide", {})
        zmena(d)
        _uloz("tikety.json", d)


def pridat_projekt(zkratka, klic, popis=""):
    zkratka = str(zkratka or "").lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", zkratka):
        raise ValueError("Zkratka: malá písmena bez háčků, číslice, pomlčka.")
    if not KLIC.fullmatch(str(klic or "")):
        raise ValueError("Klíč vypadá jako ptk_ a 24 znaků (Pendulum → projekt → Tickety → Nasazení na web).")
    _zmen_nastaveni(lambda d: d["projekty"].update({zkratka: {"klic": klic, "popis": str(popis or "")[:200]}}))


def pridat_cloveka(tel, jmeno=""):
    t = whatsapp.telefon(tel)
    if not t:
        raise ValueError("To není telefonní číslo.")
    _zmen_nastaveni(lambda d: d["lide"].update({t: " ".join(str(jmeno or "").split())[:60]}))
    return t


def odebrat(co):
    def zmena(d):
        if d["projekty"].pop(str(co), None) is None and d["lide"].pop(whatsapp.telefon(co) or "", None) is None:
            raise ValueError("Takový projekt ani číslo tu není.")
    _zmen_nastaveni(zmena)


def projekty_pro(slug, tel):
    """{zkratka: popis} pro toho, kdo smí zakládat tickety; jinak {}."""
    d = nastaveni()
    t = whatsapp.telefon(tel)
    if not t or not (t in d["lide"] or whatsapp.ucet_podle_cisla(t, slug)):
        return {}
    return {z: p.get("popis") or z for z, p in d["projekty"].items() if KLIC.fullmatch(str(p.get("klic") or ""))}


# ── Pendulum ─────────────────────────────────────────────────────────────────
def _adresa():
    """Adresa téhle brány: Pendulum bere tickety jen z domén povolených u klíče."""
    try:
        with open(CONF, encoding="utf-8") as fh:
            m = re.search(r"^DOMAIN=['\"]?([A-Za-z0-9.-]+)", fh.read(), re.M)
    except OSError:
        m = None
    return "https://" + (m.group(1) if m else "localhost")


def _api(akce, klic, data=None, moje=None):
    adresa = _adresa()
    h = {"X-Verxee-Chyby": "1", "X-Debug-Klic": klic, "X-Debug-Web": "aladin-whatsapp", "Accept": "application/json",
         "Origin": adresa, "Referer": adresa + "/", "User-Agent": "aladin"}
    if moje:
        h["X-Debug-Moje"] = json.dumps(moje)
    req = urllib.request.Request(f"{API}?a={akce}", urllib.parse.urlencode(data).encode() if data else None, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            odp = json.load(r)
    except urllib.error.HTTPError as exc:
        try:
            duvod = json.load(exc).get("chyba") or ""
        except (ValueError, OSError, AttributeError):
            duvod = ""
        print(f"[tikety] {akce}: HTTP {exc.code} {duvod[:200]}", flush=True)
        raise Chyba("Pendulum to odmítlo" + (f": {duvod[:200]}" if duvod else ".")) from None
    except (urllib.error.URLError, ValueError, OSError) as exc:
        print(f"[tikety] {akce}: {type(exc).__name__}", flush=True)
        raise Chyba("Pendulum teď neodpovídá, zkus to prosím za chvíli.") from None
    if not isinstance(odp, dict) or not odp.get("ok"):
        raise Chyba("Pendulum to odmítlo.")
    return odp


# ── stav a zprávy ven ────────────────────────────────────────────────────────
def _stav():
    d = _nacti("tikety-stav.json")
    d.setdefault("tikety", [])
    d.setdefault("zpravy", [])
    return d


@contextlib.contextmanager
def _zmena():
    with _LOCK:
        d = _stav()
        yield d
        d["tikety"] = d["tikety"][-300:]
        _uloz("tikety-stav.json", d)


def zpravy():
    """Nedoručené zprávy pro bridge. Zmizí, až bridge potvrdí odeslání.
    Bridge se ptá pořád dokola, takže tím se zároveň hlídá stav ticketů."""
    global _NAPOSLED
    nyni = time.time()
    if nyni - _NAPOSLED > PTAT_SE_PO:
        _NAPOSLED = nyni
        threading.Thread(target=zkontroluj, name="tikety", daemon=True).start()
    return [z for z in _stav()["zpravy"] if nyni - z["cas"] < ZPRAVA_PLATI]


def odeslano(zid):
    with _zmena() as d:
        nyni = time.time()
        d["zpravy"] = [z for z in d["zpravy"] if z["id"] != str(zid) and nyni - z["cas"] < ZPRAVA_PLATI]


def prehled(slug, tel):
    if not projekty_pro(slug, tel):
        return "Tickety tu zakládat nemůžeš."
    t = whatsapp.telefon(tel)
    radky = [f"• #{x['id']} {x['nazev']}: {STAVY.get(x['stav'], x['stav'])}"
             for x in _stav()["tikety"] if x["tel"] == t and x["firma"] == slug][-10:][::-1]
    return "\n".join(radky) or "Zatím od tebe žádné tickety nejsou. Napiš mi, co nefunguje nebo co by se mělo změnit."


def zkontroluj():
    """Zeptá se Pendula na otevřené tickety a nové odpovědi zařadí k odeslání."""
    if not _PTAM_SE.acquire(blocking=False):
        return
    try:
        od = time.time() - SLEDOVAT
        podle_klice = {}
        for x in _stav()["tikety"]:
            if x["stav"] not in KONEC and x["cas"] > od:
                podle_klice.setdefault(x["klic"], []).append(x)
        for klic, tikety in podle_klice.items():
            for i in range(0, len(tikety), 50):          # Pendulum bere nejvýš 60 najednou
                try:
                    odp = _api("seznam", klic, moje={str(x["id"]): x["tajne"] for x in tikety[i:i + 50]})
                except Chyba:
                    continue
                for t in odp.get("chyby") or []:
                    if isinstance(t, dict):
                        _novinky(klic, t)
    finally:
        _PTAM_SE.release()


def _novinky(klic, t):
    with _zmena() as d:
        x = next((x for x in d["tikety"] if x["id"] == t.get("id") and x["klic"] == klic), None)
        if not x:
            return
        hist = [h for h in t.get("historie") or [] if isinstance(h, dict)]
        nove = [str(h.get("zprava")) for h in hist[x["videno"]:] if h.get("zprava") and not h.get("reporter")]
        stav = str(t.get("stav") or x["stav"])
        zmena_stavu = stav != x["stav"]
        x["videno"], x["stav"] = len(hist), stav
        if not nove and not (zmena_stavu and stav != "nova"):
            return
        text = f"Ticket #{x['id']} *{x['nazev']}*: {STAVY.get(stav, stav)}."
        if nove:
            text += "\n\n" + "\n\n".join(nove)[:3000]
        if stav == "dotaz":
            text += f"\n\nOdpovíš tak, že napíšeš: /ticket {x['id']} a svoji odpověď."
        d["zpravy"].append({"id": secrets.token_hex(8), "firma": x["firma"], "komu": x["chat"], "text": text,
                            "cas": int(time.time())})


def odpovedet(slug, tel, text):
    """/ticket 12 odpověď → komentář k vlastnímu ticketu."""
    m = re.match(r"#?(\d{1,9})\s+(.+)", str(text or "").strip(), re.S)
    if not m:
        return "Napiš to s číslem ticketu: /ticket 12 tvoje odpověď"
    t = whatsapp.telefon(tel)
    x = next((x for x in _stav()["tikety"] if x["id"] == int(m.group(1)) and x["tel"] == t and x["firma"] == slug), None)
    if not x or not projekty_pro(slug, tel):
        return "Takový ticket od tebe tu nemám."
    try:
        _api("komentar", x["klic"], {"id": x["id"], "zprava": m.group(2).strip()[:MAX_POPIS]}, {str(x["id"]): x["tajne"]})
    except Chyba as exc:
        return str(exc)
    return f"Připsáno k ticketu #{x['id']}."


# ── sepsání a potvrzení ──────────────────────────────────────────────────────
def navrhnout(slug, chat, tel, jmeno, zkratka, druh, nazev, popis):
    """Zapamatuje sepsaný ticket a vrátí otázku pro člověka (None = nesmí, nebo projekt neznáme)."""
    tel = whatsapp.telefon(tel)
    zkratka = str(zkratka).lower()
    if zkratka not in projekty_pro(slug, tel):
        return None
    druh = "chyba" if str(druh).lower() == "chyba" else "navrh"
    nazev, popis = " ".join(str(nazev).split())[:120], str(popis).strip()[:MAX_POPIS]
    if not nazev or not popis:
        return None
    with _LOCK:
        _CEKA[(slug, str(chat), tel)] = {"zkratka": zkratka, "druh": druh, "nazev": nazev, "popis": popis,
                                         "jmeno": " ".join(str(jmeno or "").split())[:80] or "Někdo z WhatsAppu",
                                         "cas": time.time()}
    return (f"{'Chyba' if druh == 'chyba' else 'Návrh'}: *{nazev}*\n\n{popis}\n\n"
            "Mám to zapsat do ticketů? Napiš „zapiš“, nebo „nech to“.")


def _holy(text):
    t = unicodedata.normalize("NFD", str(text).lower())
    return re.sub(r"[^\w\s]", "", "".join(c for c in t if not unicodedata.combining(c))).strip()


def potvrdit(slug, chat, tel, text):
    """Odpověď na „zapiš“ / „nech to“ toho, komu ticket patří; None = jiná zpráva."""
    kdo = (slug, str(chat), whatsapp.telefon(tel))
    with _LOCK:
        n = _CEKA.get(kdo)
        if n and time.time() - n["cas"] > CEKA_PLATI:
            _CEKA.pop(kdo, None)
            n = None
    if not n:
        return None
    slovo = _holy(text)
    if slovo in ("nech to", "nech to byt", "nezapisuj", "nezapisuj to", "ne", "zrus to"):
        with _LOCK:
            _CEKA.pop(kdo, None)
        return "Dobře, nechám to být."
    if slovo not in ("zapis", "zapis to", "ano", "ano zapis", "jo", "jo zapis", "udelej", "udelej to"):
        return None
    with _LOCK:
        if _CEKA.pop(kdo, None) is None:
            return None
    d = nastaveni()
    if n["zkratka"] not in projekty_pro(slug, kdo[2]):
        return "Sem už tickety zakládat nemůžeš."
    den = time.time() - 86400
    if sum(x["cas"] > den for x in _stav()["tikety"]) >= d["na_den"]:
        return "Dnes už odsud přišlo ticketů dost, zkus to prosím zítra."
    klic = d["projekty"][n["zkratka"]]["klic"]
    navrh = n["druh"] == "navrh"
    data = {"druh": n["druh"], "typ": "zlepseni" if navrh else "funkcnost", "priorita": "pomohlo" if navrh else "vadi",
            "titulek": n["nazev"], "popis": f"{n['nazev']}\n\n{n['popis']}", "url": _adresa() + "/", "kde": "web",
            "uzivatel": {"jmeno": n["jmeno"]}, "prostredi": {"zdroj": "WhatsApp"}}
    try:
        odp = _api("nahlasit", klic, {"data": json.dumps(data, ensure_ascii=False)})
        cislo, tajne = int(odp["id"]), str(odp["tajne"])
    except Chyba as exc:
        with _LOCK:
            _CEKA.setdefault(kdo, n)          # ať to jde potvrdit znovu, až Pendulum naběhne
        return f"{exc} Ticket mám pořád sepsaný, stačí pak znovu napsat „zapiš“."
    except (KeyError, TypeError, ValueError):
        return "Pendulum odpovědělo divně, zkontroluj prosím, jestli tam ticket je."
    with _zmena() as s:
        s["tikety"].append({"id": cislo, "tajne": tajne, "klic": klic, "firma": slug, "chat": str(chat), "tel": kdo[2],
                            "nazev": n["nazev"], "stav": "nova", "videno": 0, "cas": int(time.time())})
    return f"Zapsáno jako ticket #{cislo}. Až se s ním něco stane, napíšu sem."
