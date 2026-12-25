"""
Okamžité povely: „ztlum“, „hlasitost 40“, „otevři Spotify“, „připomeň mi za 20 minut
pečení“. Aladin je udělá hned a bez modelu, takže nestojí limit a nezaloží se chat.

Bere je pole na úvodu a widget — v rozepsaném chatu platí každá
zpráva Claudovi. Povel je jen celá věta, která přesně sedí; cokoli navíc („ztlum
barvy na webu“) jde Claudovi jako dřív. Stejně tak, když to počítač neumí.

`rozpoznej(text)` je čistá funkce (testy: tools/test_povely.py), `proved` ji vykoná.
Vypínač: Nastavení → Počítač → Okamžité povely (config `povely`).
"""
import collections
import datetime
import json
import re
import time
import urllib.parse
import urllib.request

from . import cas_reci, core, pripominky, stroj
from .cas_reci import cislo, holy

HISTORIE = collections.deque(maxlen=50)          # co povely udělaly (jen v paměti, do restartu)
_OSLOVENI = re.compile(r"^(?:(?:hej|ahoj|hele|ok|okej)[ ,]+)?aladin(?:e|ku)?\b[ ,.!:]*")
_ZDVORILE = re.compile(r"^(?:prosim(?: te)?|muzes|mohl bys)[ ,]+|[ ,]+(?:prosim(?: te)?|diky|dekuju)$")
_N = r"(\d{1,3}|" + "|".join(sorted(cas_reci.CISLA, key=len, reverse=True)) + r")(?: ?%| procent[a]?)?"

# (vzor celé věty bez diakritiky, akce, co z ní)
VZORY = [(re.compile(v), a, f) for v, a, f in (
    (rf"(?:nastav |dej )?(?:hlasitost|zvuk)(?: na)? {_N}", "hlasitost", lambda m: {"na": cislo(m[1])}),
    (r"(?:ztlum|vypni zvuk|ztis uplne)(?: zvuk| to| pocitac)?|ticho", "hlasitost", lambda m: {"ticho": True}),
    (r"(?:zapni|vrat) zvuk|zrus ztlumeni|odtlum(?: zvuk| to)?", "hlasitost", lambda m: {"ticho": False}),
    (r"(?:hlasiteji|zesil(?: zvuk| to| hudbu)?|pridej (?:zvuk|hlasitost))", "hlasitost", lambda m: {"o": 10}),
    (r"(?:tiseji|zeslab(?: zvuk| to| hudbu)?|ztis(?: zvuk| to| hudbu)?|uber (?:zvuk|hlasitost))", "hlasitost", lambda m: {"o": -10}),
    (r"pauza|(?:pozastav|zastav|stopni|vypni)(?: (?:hudbu|pisnicku|skladbu|prehravani|spotify))", "prehravac", lambda m: {"co": "pauza"}),
    (r"(?:pust|zapni|spust) hudbu|hraj(?: hudbu| dal)?|pokracuj v (?:hudbe|hrani|prehravani)", "prehravac", lambda m: {"co": "hraj"}),
    (r"(?:pust |dej )?(?:dalsi|nasledujici) (?:pisnick[au]|skladb[au]|pisen|song)|preskoc(?: pisnicku| skladbu)", "prehravac", lambda m: {"co": "dalsi"}),
    (r"(?:pust |dej )?(?:predchozi|minul[ae]|minulou) (?:pisnick[au]|skladb[au]|pisen|song)", "prehravac", lambda m: {"co": "predchozi"}),
    (rf"(?:nastav |dej )?jas(?: obrazovky)?(?: na)? {_N}", "jas", lambda m: {"na": cislo(m[1])}),
    (r"(?:zamkni|uzamkni)(?: (?:pocitac|obrazovku|se|to))?", "zamkni", None),
    (r"(?:zhasni|vypni) (?:obrazovku|monitor|displej)", "zhasni", None),
    (r"kolik je(?: ted)? hodin|kolik je|jaky je cas", "cas", None),
    (r"(?:kolikateho|co|jaky den|jaky) (?:je|mame)(?: dnes| dneska)?(?: za)?(?: den| datum)?|kolikateho je|jake je(?: dnes| dneska)? datum", "datum", None),
    (r"kolik (?:mam|je|zbyva) (?:baterky|baterie|procent baterky)|(?:stav|jak je na tom) bateri[ei]", "baterie", None),
    (r"kolik (?:mam|je|zbyva) (?:volneho )?mista(?: na disku)?", "misto", None),
    (r"(?:stav|jak je na tom|jak se ma)(?: muj)? pocitac[e]?", "stav", None),
    (r"co (?:mi )?(?:zere|zabira|bere)(?: nejvic)? (?:pamet|ramku|ram)", "zrouti", None),
    (r"(?:co|jake|ktere) mam pripominky|(?:ukaz|vypis)(?: mi)? pripominky", "pripominky", None),
    (r"(?:zrus|smaz) (?:vsechny )?(?:pripominky|minutky|budiky)", "zrus", lambda m: {"co": "vse"}),
    (r"(?:zrus|smaz|vypni) (minutku|budik|casovac|pripominku)", "zrus", lambda m: {"co": {"budik": "budik", "pripominku": "pripominka"}.get(m[1], "minutka")}),
)]
_MINUTKA = re.compile(r"(?:nastav |dej |zapni |spust )?(?:mi )?(?:minutku|minutka|casovac|timer|odpocet|odpocitavani|odpocitej|stopni)(?: mi)?(?: na)? (.+)")
_BUDIK = re.compile(r"(?:nastav |dej )?(?:mi )?budik (?:na )?(.+)|(?:vzbud|probud) me (.+)")
_PRIPOMEN = re.compile(r"(?:pripomen|upozorni|pripomenout)(?: mi| me)?\b[ ,:]*(.+)")
_OTEVRI = re.compile(r"(?:otevri|spust|zapni|pust)(?: mi)? (?:program |aplikaci |appku )?(.{2,40})")
_ZAVRI = re.compile(r"(?:zavri|ukonci|vypni)(?: mi)? (?:program |aplikaci |appku )?(.{2,40})")
_POCASI = re.compile(r"(?:jak[ea] )?(?:je |bude |ma byt )?(?:(dnes|dneska|zitra) )?(?:je |bude )?(?:pocasi|predpoved(?: pocasi)?)(?: (dnes|dneska|zitra))?(?: (?:v|ve|na|pro) (.{2,40}?))?(?: (dnes|dneska|zitra))?")
# Co se programem jen tváří — otevřít to má Claude, ne systém.
_NEOTVIRAT = {"nastaveni", "aladin", "aladina", "web", "stranku", "soubor", "slozku", "chat", "projekt", "terminal v projektu", "hudbu", "zvuk", "dvere"}


def rozpoznej(text):
    """{"akce": …, …} nebo None. `text` je zpráva, jak ji člověk napsal nebo řekl."""
    puvodni = " ".join(str(text or "").split()).strip()
    if not puvodni or len(puvodni) > 200 or "\n" in str(text).strip():
        return None
    puvodni = re.sub(r"[.!?…]+$", "", puvodni).strip()
    veta = holy(puvodni)
    for vzor in (_OSLOVENI, _ZDVORILE, _ZDVORILE):
        m = vzor.search(veta)
        if m and m.start() == 0:
            puvodni, veta = puvodni[m.end():], veta[m.end():]
        elif m:
            puvodni, veta = puvodni[:m.start()], veta[:m.start()]
    if not veta:
        return None
    for vzor, akce, z in VZORY:
        m = vzor.fullmatch(veta)
        if m:
            return {"akce": akce, **(z(m) if z else {})}
    return _cas_povel(puvodni, veta) or _pocasi(puvodni, veta) or _program(puvodni, veta)


def _cas_povel(puvodni, veta):
    m = _MINUTKA.fullmatch(veta)
    if m:
        v = cas_reci.delka(re.sub(r"^za ", "", m[1]))
        return {"akce": "pripomen", "druh": "minutka", "text": "", "kdy": time.time() + v} if v else None
    m = _BUDIK.fullmatch(veta)
    if m:
        co = m[1] or m[2]
        najito = cas_reci.najdi(co if re.match(r"(?:v|ve|na|za|zitra|dnes|rano)\b", co) else "v " + co)
        return {"akce": "pripomen", "druh": "budik", "text": "", "kdy": najito[0].timestamp()} if najito else None
    m = _PRIPOMEN.fullmatch(veta)
    if not m:
        return None
    zbytek, od = m[1], m.start(1)
    najito = cas_reci.najdi(zbytek)
    if not najito:
        return None
    kdy, a, b = najito
    co = (puvodni[od:od + a].rstrip(" ,") + " " + puvodni[od + b:].lstrip(" ,:")).strip()
    co = re.sub(r"^(?:,? ?(?:že|ať|abych|aby) |, )", "", co, flags=re.I).strip(" ,.")
    return {"akce": "pripomen", "druh": "pripominka", "text": co[:1].upper() + co[1:], "kdy": kdy.timestamp()}


def _pocasi(puvodni, veta):
    m = _POCASI.fullmatch(veta)
    if not m or not veta.strip():
        return None
    mesto = puvodni[m.start(3):m.end(3)].strip() if m[3] else ""
    return {"akce": "pocasi", "mesto": mesto, "zitra": "zitra" in (m[1], m[2], m[4])}


def _program(puvodni, veta):
    for vzor, akce in ((_OTEVRI, "otevri"), (_ZAVRI, "zavri")):
        m = vzor.fullmatch(veta)
        if m and m[1] not in _NEOTVIRAT:
            program = stroj.najdi_program(m[1])
            if program:
                return {"akce": akce, "program": program}
    return None


# ── vykonání ─────────────────────────────────────────────────────────────
def proved(povel, hub=None):
    """{"zprava": …} nebo None, když to tady nejde a má to dostat Claude."""
    akce = povel["akce"]
    delej = {
        "hlasitost": lambda: stroj.hlasitost(povel.get("na"), povel.get("o"), povel.get("ticho")),
        "prehravac": lambda: stroj.prehravac(povel["co"]),
        "jas": lambda: stroj.jas(povel["na"]),
        "zamkni": stroj.zamkni, "zhasni": stroj.zhasni, "misto": stroj.misto,
        "cas": lambda: f"Je {datetime.datetime.now():%-H:%M}." if not core.IS_WINDOWS else f"Je {datetime.datetime.now():%#H:%M}.",
        "datum": _datum, "baterie": _baterie, "stav": _stav, "zrouti": _zrouti,
        "pripomen": lambda: _pripomen(povel), "pripominky": _pripominky, "zrus": lambda: _zrus(povel["co"]),
        "otevri": lambda: stroj.otevri(povel["program"]), "zavri": lambda: stroj.zavri(povel["program"]),
        "pocasi": lambda: pocasi(povel["mesto"], povel["zitra"]),
    }.get(akce)
    try:
        zprava = delej() if delej else None
    except Exception as exc:                          # povel nesmí shodit odeslání zprávy
        core.log(f"povely: {akce}: {type(exc).__name__}: {exc}")
        zprava = None
    if zprava:
        HISTORIE.appendleft({"kdy": time.time(), "akce": akce, "zprava": zprava})
        return {"akce": akce, "zprava": zprava}
    return None


def _datum():
    d = datetime.date.today()
    den = ("pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle")[d.weekday()]
    mesic = ("ledna", "února", "března", "dubna", "května", "června", "července", "srpna", "září", "října", "listopadu", "prosince")[d.month - 1]
    return f"Dnes je {den} {d.day}. {mesic} {d.year}."


def _baterie():
    from . import baterie
    s = baterie.stav()
    if not s:
        return "Tenhle počítač baterii nemá."
    return f"Baterie má {s['procent']} %, " + ("jede z ní." if s.get("vybiji") else "nabíječka je připojená.")


def _stav():
    casti, m = [], stroj.pamet()
    if m:
        casti.append(f"Paměť {stroj.gb(m[0])} z {stroj.gb(m[1])}.")
    casti.append(stroj.misto())
    b = _baterie()
    if "nemá" not in b:
        casti.append(b)
    return " ".join(casti)


def _zrouti():
    nej = stroj.zrouti()
    return "Nejvíc paměti berou " + ", ".join(f"{j} ({stroj.gb(b)})" for j, b in nej) + "." if nej else None


def _pripomen(povel):
    p = pripominky.pridej(povel["text"], povel["kdy"], povel["druh"])
    if not p:
        return "Připomínek je už moc. Zruš napřed některé, stačí napsat „zruš připomínky“."
    kdy = datetime.datetime.fromtimestamp(povel["kdy"])
    if povel["druh"] == "minutka":
        zprava = f"Minutka běží, ozvu se {cas_reci.rekni(kdy)}."
    elif povel["druh"] == "budik":
        zprava = f"Budík zazvoní {cas_reci.rekni(kdy)}."
    else:
        zprava = f"Připomenu ti to {cas_reci.rekni(kdy)}" + (f": {p['text']}." if p["text"] else ".")
    if not (core.CONFIG.get("na_pozadi") or core.CONFIG.get("widget")):
        zprava += " Nech Aladina zapnutého."
    return zprava


def _pripominky():
    vse = pripominky.seznam()
    if not vse:
        return "Žádné připomínky nemáš."
    return "Čeká: " + "; ".join(cas_reci.rekni(datetime.datetime.fromtimestamp(p["kdy"])) + " " +
                                (p["text"] or pripominky.titulek(p).split()[0].lower()) for p in vse[:6]) + "."


def _zrus(co):
    ids = None if co == "vse" else {p["id"] for p in pripominky.seznam() if p.get("druh") == co}
    n = pripominky.zrus(ids)
    return "Zrušeno." if n else "Není co rušit."


# ── počasí (Open-Meteo, bez účtu a klíče; odchází jen jméno města) ────────
POPIS = {0: "jasno", 1: "skoro jasno", 2: "polojasno", 3: "zataženo", 45: "mlha", 48: "mrznoucí mlha", 51: "slabé mrholení", 53: "mrholení", 55: "silné mrholení",
         56: "mrznoucí mrholení", 57: "mrznoucí mrholení", 61: "slabý déšť", 63: "déšť", 65: "silný déšť", 66: "mrznoucí déšť", 67: "mrznoucí déšť",
         71: "slabé sněžení", 73: "sněžení", 75: "husté sněžení", 77: "sněhová zrna", 80: "přeháňky", 81: "přeháňky", 82: "prudké přeháňky",
         85: "sněhové přeháňky", 86: "husté sněhové přeháňky", 95: "bouřky", 96: "bouřky s kroupami", 99: "bouřky s kroupami"}


def prvni_pad(mesto):
    """„Brně“ → [Brně, Brno, …]: jména, která po šestém pádu zkusit v seznamu měst."""
    out = [mesto]
    for konec, nahrady in (("cku", ("cko",)), ("sku", ("sko",)), ("zi", ("ha",)), ("ze", ("ha", "z")), ("ici", ("ice",)), ("ci", ("c", "ce", "ec")), ("ni", ("ň", "eň", "ně")),
                           ("ně", ("n", "no", "na", "ň")), ("vě", ("v", "va", "ov", "ev")), ("dě", ("d", "da")), ("tě", ("t", "ta", "tí")), ("bě", ("ba", "b")), ("mi", ("ma", "m")),
                           ("ře", ("ra", "r")), ("le", ("l", "la")), ("li", ("l", "le")), ("ji", ("je", "j")), ("ově", ("ov", "ova")), ("ovech", ("ovy",)),
                           ("ách", ("y",)), ("ích", ("e", "y")), ("ech", ("y",)), ("ku", ("k", "ko")), ("u", ("", "o")), ("i", ("e",)), ("ě", ("", "a", "o"))):
        if mesto.lower().endswith(konec):
            out += [mesto[:len(mesto) - len(konec)] + n for n in nahrady]
    m = re.fullmatch(r"(.+?)(?:ém|ých|é) (.+)", mesto)
    if m:                                             # „Hradci Králové“ se neskloňuje celé, „Českém Krumlově“ ano
        out += [f"{m[1]}ý {k}" for k in prvni_pad(m[2])] + [f"{m[1]}é {k}" for k in prvni_pad(m[2])]
    elif " " in mesto:
        prvni, dal = mesto.split(" ", 1)
        out += [f"{k} {dal}" for k in prvni_pad(prvni)[1:]]
    return list(dict.fromkeys(o for o in out if len(o) > 1))[:14]


def _dotaz(url, **parametry):
    zadost = urllib.request.Request(url + "?" + urllib.parse.urlencode(parametry), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(zadost, timeout=6) as r:
        return json.load(r)


def _najdi_mesto(mesto):
    from concurrent.futures import ThreadPoolExecutor

    def zkus(jmeno):
        vysledky = []
        for _ in range(2):                            # pár dotazů najednou server občas odmítne
            try:
                vysledky = _dotaz("https://geocoding-api.open-meteo.com/v1/search", name=jmeno, count=5, language="cs").get("results") or []
                break
            except (OSError, ValueError):
                time.sleep(.4)
        return [v for v in vysledky if holy(str(v.get("name", ""))) == holy(jmeno)]
    jmena = prvni_pad(mesto[:1].upper() + mesto[1:])
    with ThreadPoolExecutor(4) as pool:
        nalezena = [v for seznam in pool.map(zkus, jmena) for v in seznam]
    # Napřed Česko a Slovensko a větší města, „Praze“ nemá skončit ve vsi Praz.
    nalezena.sort(key=lambda v: (v.get("country_code") not in ("CZ", "SK"), -(v.get("population") or 0)))
    return nalezena[0] if nalezena else None


def pocasi(mesto, zitra=False):
    mesto = mesto or str(core.CONFIG.get("povely_mesto") or "")
    if not mesto:
        return None                                   # kde člověk je, ví spíš Claude z paměti
    m = _najdi_mesto(mesto)
    if not m:
        return None
    if m["name"] != core.CONFIG.get("povely_mesto"):
        core.save_config({"povely_mesto": m["name"]})
    d = _dotaz("https://api.open-meteo.com/v1/forecast", latitude=m["latitude"], longitude=m["longitude"], timezone="auto", forecast_days=2,
               current="temperature_2m,weather_code", daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    i, den = int(zitra), d["daily"]
    st = lambda v: str(round(v)).replace("-", "−")
    rozsah = f"{st(den['temperature_2m_min'][i])} až {st(den['temperature_2m_max'][i])} °C, {POPIS.get(den['weather_code'][i], 'proměnlivo')}"
    dest = den["precipitation_probability_max"][i]
    konec = f", srážky na {dest} %." if dest is not None and dest >= 20 else "."
    if zitra:
        return f"{m['name']} zítra: {rozsah}{konec}"
    ted = d["current"]
    return f"{m['name']}: teď {st(ted['temperature_2m'])} °C a {POPIS.get(ted['weather_code'], 'proměnlivo')}. Přes den {rozsah}{konec}"
