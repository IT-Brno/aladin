"""
WhatsApp pro firmy — rozhodování, kdo smí botovi psát a co se s tím stane.

Tohle je mozek. Samotné spojení s WhatsAppem (párování, příjem a odesílání
zpráv) dělá wa-bridge (`gateway/wa-bridge/`, Node + Baileys); o právech neví
nic a každou událost předá sem. Tady se rozhodne, jestli se odpoví, komu a
s jakými právy. Návrh: NAVRH-WhatsApp.md.

Pravidla, na kterých to stojí:

* **Jedno číslo bota = jedna firma.** Skupina patří právě jedné firmě.
* **Důvěra jde od lidí z firmy, ne od čísla.** Soukromě odpovídáme jen člověku,
  jehož číslo je ověřené u účtu a kdo je ve firmě (gateway/firmy.py). Neznámé
  číslo = ticho.
* **Skupinu povolí jen člověk z firmy**, který bota přidá (nebo `/povol`).
  Kdo skupinu povolil a přestal být členem, tomu skupina přestane platit.
* **Práva jdou od toho, kdo se ptá.** Ve skupině smí Aladin použít podklady pisatele
  (jeho Obsidian, napojení jen ke čtení, skupiny, kde je). Podklady jiného člověka
  z chatu pošle až po jeho „ano“ (wa_provoz). Skupinu, kde jsou všichni přítomní,
  smí použít volně.
* **Číslo není heslo**: ověřuje se jednorázovým kódem z hubu.

Registr leží mimo trezory (FIRMY_DIR/.whatsapp.json), podle id účtů, a mění ho
jen tenhle modul. Soukromé konverzace drží wa_provoz (souvislost, smaže je /nova) a záznam (whatsapp.jsonl) je bez obsahu. Zprávy z povolených skupin
drží wa_provoz (kvůli dotazům na to, co se v nich psalo), nejdéle 30 dní.
"""
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import unicodedata

from . import config, firmy, shared

KOD_PLATI = 10 * 60          # jak dlouho jde ověřit číslo kódem
KOD_POKUSY = 5               # kolik špatných kódů, než se kód zahodí
LIMIT_HODINA = 30            # zpráv na člověka za hodinu
LIMIT_DEN = 200              # zpráv na číslo bota za den
SAM_HODINA = 12              # kolik neoslovených otázek za hodinu ve skupině Aladin posoudí
SAM_DEN = 80                 # a kolik za den na číslo bota (oslovené zprávy z toho neubírají)
ZADOSTI_STROP = 20           # kolik žádostí od neznámých čísel může čekat
TELEFON = re.compile(r"\d{7,15}")
_LOCK = threading.Lock()
_POUZITI = {}                # (slug, klíč) -> [časy]; jen v paměti, po restartu čisté
_POKUSY = {}                 # uid -> špatných kódů


def _registr():
    return os.path.join(config.FIRMY_DIR, ".whatsapp.json")


def _zaznam():
    return os.path.join(config.FIRMY_DIR, "whatsapp.jsonl")


@contextlib.contextmanager
def _locked():
    with _LOCK:
        os.makedirs(config.FIRMY_DIR, exist_ok=True)
        with open(_registr() + ".lock", "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


def _load():
    try:
        with open(_registr(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {}
    for klic in ("cisla", "propojeni", "skupiny", "blokace", "povoleni", "zadosti"):
        out[klic] = data.get(klic) if isinstance(data.get(klic), dict) else {}
    return out


def _save(data):
    tmp = _registr() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, _registr())


def zaznam(akce, slug="", kdo="", **extra):
    """Řádek do whatsapp.jsonl: co se stalo, bez obsahu zpráv."""
    entry = {"cas": time.strftime("%Y-%m-%d %H:%M:%S"), "akce": akce, "firma": slug,
             "kdo": kdo, **extra}
    try:
        os.makedirs(config.FIRMY_DIR, exist_ok=True)
        with open(_zaznam(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def telefon(text):
    """Číslice telefonu (s předvolbou, bez +), nebo '' když to číslo není."""
    cisla = re.sub(r"\D", "", str(text or ""))
    if len(cisla) == 9 and cisla[0] in "6789":
        # A Czech number typed without +420: WhatsApp always reports it with the
        # prefix, so without it the bridge took the paired number for a stranger.
        cisla = "420" + cisla
    return cisla if TELEFON.fullmatch(cisla) else ""


def _ucty():
    return shared.ACCOUNTS


def _ucet(uid):
    ucty = _ucty()
    return ucty.by_id(int(uid)) if ucty and str(uid).isdigit() else None


def _kapitan(user, slug):
    if not user or firmy.role(user, slug) != "kapitan":
        raise PermissionError("WhatsApp firmy spravuje jen její generál.")


# ── číslo bota firmy ─────────────────────────────────────────────────────────
def cislo_firmy(slug):
    """Záznam čísla bota firmy, nebo None."""
    return _load()["cisla"].get(slug)


def firma_podle_cisla(tel):
    """Zkratka firmy, které patří číslo bota, nebo ''."""
    tel = telefon(tel)
    for slug, entry in _load()["cisla"].items():
        if tel and entry.get("telefon") == tel:
            return slug
    return ""


def nastavit_cislo(user, slug, tel):
    """Generál zapíše číslo bota, které právě spároval. Jedno číslo = jedna firma."""
    _kapitan(user, slug)
    tel = telefon(tel)
    if not tel:
        raise ValueError("To není telefonní číslo (předvolba a číslice).")
    with _locked():
        data = _load()
        for jina, entry in data["cisla"].items():
            if jina != slug and entry.get("telefon") == tel:
                raise ValueError("Tohle číslo už patří jiné firmě.")
        data["cisla"][slug] = {**data["cisla"].get(slug, {}), "telefon": tel,
                               "sparoval": int(user["id"]), "cas": int(time.time())}
        data["cisla"][slug].setdefault("odejit_z_cizich", True)
        data["cisla"][slug].setdefault("skupiny_jen_firma", False)
        _save(data)
    zaznam("sparovano", slug, user.get("email", ""))
    return data["cisla"][slug]


def odpojit_cislo(user, slug):
    """Odpojení: číslo, povolené skupiny a blokace firmy pryč. Propojení lidí zůstává."""
    _kapitan(user, slug)
    with _locked():
        data = _load()
        data["cisla"].pop(slug, None)
        data["skupiny"].pop(slug, None)
        data["blokace"].pop(slug, None)
        _save(data)
    from . import wa_provoz
    wa_provoz.zapomen_soukrome(slug=slug)
    zaznam("odpojeno", slug, user.get("email", ""))


def nastaveni(user, slug, **zmeny):
    """Volby firmy: odejit_z_cizich, skupiny_jen_firma, limit_hodina, limit_den."""
    _kapitan(user, slug)
    povolene = {"odejit_z_cizich": bool, "skupiny_jen_firma": bool,
                "limit_hodina": int, "limit_den": int}
    with _locked():
        data = _load()
        entry = data["cisla"].get(slug)
        if not entry:
            raise ValueError("Firma nemá spárované číslo.")
        for klic, hodnota in zmeny.items():
            if klic not in povolene:
                raise ValueError(f"Neznámá volba {klic}.")
            hodnota = povolene[klic](hodnota)
            if povolene[klic] is int and not 1 <= hodnota <= 100000:
                raise ValueError("Limit musí být kladné číslo.")
            entry[klic] = hodnota
        _save(data)
    return entry


# ── číslo člověka a jeho ověření ─────────────────────────────────────────────
def _hash_kodu(kod, sul):
    return hashlib.sha256((sul + str(kod)).encode()).hexdigest()


def zacit_overeni(user, tel):
    """Vygeneruje kód, který člověk pošle botovi ze svého čísla. Vrací kód
    (jen v odpovědi hubu; uložený je jen otisk)."""
    tel = telefon(tel)
    if not tel:
        raise ValueError("To není telefonní číslo (předvolba a číslice).")
    with _locked():
        data = _load()
        for uid, entry in data["propojeni"].items():
            if entry.get("telefon") == tel and entry.get("overeno") and uid != str(user["id"]):
                raise ValueError("Tohle číslo už je spojené s jiným účtem.")
        kod = f"{secrets.randbelow(10**6):06d}"
        sul = secrets.token_hex(8)
        data["propojeni"][str(int(user["id"]))] = {
            "telefon": tel, "overeno": 0, "sul": sul, "kod": _hash_kodu(kod, sul),
            "plati_do": int(time.time()) + KOD_PLATI}
        _save(data)
    _POKUSY.pop(int(user["id"]), None)
    return kod


def over_kod(slug, tel, kod):
    """Bot dostal ze soukromého čísla kód. Vrací uid, když seděl a člověk je
    členem firmy bota; jinak None (bez rozlišení proč — nic se nesmí prozradit)."""
    tel = telefon(tel)
    kod = re.sub(r"\D", "", str(kod or ""))
    if not tel or len(kod) != 6:
        return None
    with _locked():
        data = _load()
        for uid, entry in data["propojeni"].items():
            if entry.get("telefon") != tel or entry.get("overeno"):
                continue
            if time.time() > entry.get("plati_do", 0):
                return None
            if _POKUSY.get(int(uid), 0) >= KOD_POKUSY:
                return None
            if not hmac.compare_digest(_hash_kodu(kod, entry.get("sul", "")), entry.get("kod", "")):
                _POKUSY[int(uid)] = _POKUSY.get(int(uid), 0) + 1
                return None
            user = _ucet(uid)
            if not user or not firmy.role(user, slug):
                return None
            entry.update({"overeno": int(time.time()), "kod": "", "sul": "", "plati_do": 0})
            _save(data)
            zaznam("overeno", slug, user.get("email", ""))
            return int(uid)
    return None


def zrusit_propojeni(user, uid=None):
    """Člověk si ruší své číslo, nebo generál/admin cizí."""
    uid = int(uid or user["id"])
    if uid != int(user["id"]) and user.get("role") != "admin":
        if not any(firmy.role(user, s) == "kapitan" and firmy.role(_ucet(uid), s)
                   for s in firmy.slugs()):
            raise PermissionError("Cizí propojení smí zrušit jen generál jeho firmy.")
    with _locked():
        data = _load()
        data["propojeni"].pop(str(uid), None)
        _save(data)
    zaznam("propojeni-zruseno", "", user.get("email", ""), komu=uid)


def _bez_2fa(user):
    """Účet, který podle pravidla serveru musí mít 2FA a nemá (gateway/dvafa.py).
    Za číslem v WhatsAppu nestojí přihlášení — bez 2FA se mu neodpovídá."""
    check = getattr(_ucty(), "splnuje_2fa", None)
    return bool(check) and not check(int(user["id"]))


def ucet_podle_cisla(tel, slug, i_bez_2fa=False):
    """Účet s ověřeným číslem, který je členem firmy `slug`; jinak None.
    Účet bez povinného 2FA se nepočítá (leda `i_bez_2fa`)."""
    tel = telefon(tel)
    if not tel:
        return None
    for uid, entry in _load()["propojeni"].items():
        if entry.get("telefon") == tel and entry.get("overeno"):
            user = _ucet(uid)
            if user and firmy.role(user, slug) and (i_bez_2fa or not _bez_2fa(user)):
                return user
    return None


# ── správce a lidé, které pustil ─────────────────────────────────────────────
def ulozit_cislo(user, tel):
    """Telefon v nastavení účtu, bez ověřovacího kódu: podle něj bot pozná, kdo píše, a co smí vidět.
    Zapsat jde jen vlastní účet; prázdné číslo propojení zruší."""
    uid = str(int(user["id"]))
    if not str(tel or "").strip():
        with _locked():
            data = _load()
            data["propojeni"].pop(uid, None)
            _save(data)
        zaznam("propojeni-zruseno", "", user.get("email", ""))
        return ""
    tel = telefon(tel)
    if not tel:
        raise ValueError("To není telefonní číslo (předvolba a číslice).")
    with _locked():
        data = _load()
        if any(e.get("telefon") == tel and e.get("overeno") and u != uid for u, e in data["propojeni"].items()):
            raise ValueError("Tohle číslo už má v nastavení jiný účet.")
        data["propojeni"][uid] = {"telefon": tel, "overeno": int(time.time())}
        for cast in ("povoleni", "zadosti"):
            for lide in data[cast].values():
                lide.pop(tel, None)
        _save(data)
    zaznam("cislo-ulozeno", "", user.get("email", ""))
    return tel


def dalsi_spravci(slug):
    """Další správci vedle generála: {číslo: jméno}. Účet v hubu nepotřebují."""
    return (cislo_firmy(slug) or {}).get("spravci") or {}


def pridat_spravce(user, slug, tel, jmeno=""):
    _kapitan(user, slug)
    tel = telefon(tel)
    if not tel:
        raise ValueError("To není telefonní číslo (předvolba a číslice).")
    with _locked():
        data = _load()
        entry = data["cisla"].get(slug)
        if not entry:
            raise ValueError("Firma nemá spárované číslo.")
        entry.setdefault("spravci", {})[tel] = " ".join(str(jmeno or "").split())[:60]
        data["zadosti"].get(slug, {}).pop(tel, None)
        _save(data)
    zaznam("spravce-pridan", slug, user.get("email", ""))
    return tel


def odebrat_spravce(user, slug, tel):
    _kapitan(user, slug)
    tel = telefon(tel)
    with _locked():
        data = _load()
        data["cisla"].get(slug, {}).get("spravci", {}).pop(tel, None)
        _save(data)
    zaznam("spravce-odebran", slug, user.get("email", ""))


def cisla_spravcu(slug):
    out = list(dalsi_spravci(slug))
    for uid, entry in _load()["propojeni"].items():
        if entry.get("overeno") and firmy.role(_ucet(uid), slug) == "kapitan":
            if entry["telefon"] not in out:
                out.append(entry["telefon"])
    return out


def povoleny_host(tel, slug):
    """Číslo bez účtu, které správce pustil, nebo další správce. Vrací záznam, nebo None."""
    tel = telefon(tel)
    if tel in dalsi_spravci(slug):
        return {"jmeno": dalsi_spravci(slug)[tel]}
    return _load()["povoleni"].get(slug, {}).get(tel)


def zalozit_zadost(slug, tel, jmeno, chat):
    """Neznámé číslo napsalo botovi. Vrací pořadové číslo nové žádosti, nebo
    None (už čeká, byla zamítnuta, nebo je jich moc), aby správce nikdo nezahltil."""
    with _locked():
        data = _load()
        zadosti = data["zadosti"].setdefault(slug, {})
        if tel in zadosti or sum(z.get("stav") == "ceka" for z in zadosti.values()) >= ZADOSTI_STROP:
            return None
        n = max((z.get("n", 0) for z in zadosti.values()), default=0) + 1
        zadosti[tel] = {"n": n, "jmeno": " ".join(str(jmeno or "").split())[:60], "chat": str(chat or "")[:80],
                        "stav": "ceka", "cas": int(time.time())}
        _save(data)
    zaznam("zadost", slug, "")
    return n


def zamitnuta(slug, klic):
    return _load()["zadosti"].get(slug, {}).get(klic, {}).get("stav") == "ne"


def cekajici(slug):
    z = _load()["zadosti"].get(slug, {})
    return sorted(((t, e) for t, e in z.items() if e.get("stav") == "ceka"), key=lambda x: x[1]["n"])


def rozhodnout_zadost(slug, tel, ano, kdo):
    """`kdo`: uid generála, nebo "tel:<číslo>" dalšího správce (ověřeno v rozhodni)."""
    with _locked():
        data = _load()
        e = data["zadosti"].get(slug, {}).get(tel)
        if not e or e.get("stav") != "ceka":
            return None
        if ano and tel.endswith("@g.us"):
            data["zadosti"][slug].pop(tel)
            data["skupiny"].setdefault(slug, {})[tel] = {"povolil": kdo, "cas": int(time.time())}
            vypnute = data["blokace"].get(slug, {}).get("vypnute", [])
            if tel in vypnute:
                vypnute.remove(tel)
        elif ano:
            data["zadosti"][slug].pop(tel)
            data["povoleni"].setdefault(slug, {})[tel] = {"jmeno": e["jmeno"], "schvalil": kdo,
                                                          "cas": int(time.time())}
        else:
            e["stav"] = "ne"
        _save(data)
    zaznam("zadost-schvalena" if ano else "zadost-zamitnuta", slug, "")
    return e


# ── blokace a skupiny ────────────────────────────────────────────────────────
def zablokovat(user, slug, hodnota, typ="cislo"):
    _kapitan(user, slug)
    if typ == "cislo":
        hodnota = telefon(hodnota)
    elif not str(hodnota or "").endswith("@g.us"):
        hodnota = ""
    if not hodnota:
        raise ValueError("Co mám zablokovat? Číslo, nebo skupinu.")
    with _locked():
        data = _load()
        seznam = data["blokace"].setdefault(slug, {"cisla": [], "skupiny": []})[
            "cisla" if typ == "cislo" else "skupiny"]
        if hodnota not in seznam:
            seznam.append(hodnota)
        _save(data)
    zaznam("zablokovano", slug, user.get("email", ""), typ=typ)


def odblokovat(user, slug, hodnota, typ="cislo"):
    _kapitan(user, slug)
    hodnota = telefon(hodnota) if typ == "cislo" else str(hodnota or "")
    with _locked():
        data = _load()
        seznam = data["blokace"].get(slug, {}).get("cisla" if typ == "cislo" else "skupiny", [])
        if hodnota in seznam:
            seznam.remove(hodnota)
        _save(data)
    zaznam("odblokovano", slug, user.get("email", ""), typ=typ)


def zablokovano(slug, hodnota, typ="cislo"):
    seznam = _load()["blokace"].get(slug, {}).get("cisla" if typ == "cislo" else "skupiny", [])
    return (telefon(hodnota) if typ == "cislo" else hodnota) in seznam


def povolit_skupinu(slug, jid, tel_povolujiciho):
    """Skupinu povolí člen firmy (přidal bota, nebo napsal /povol). Vrací uid
    toho, kdo ji povolil, nebo None, když nebyl členem / ověřený."""
    if not str(jid or "").endswith("@g.us") or zablokovano(slug, jid, "skupina"):
        return None
    user = ucet_podle_cisla(tel_povolujiciho, slug)
    host = None if user else povoleny_host(tel_povolujiciho, slug)
    if not user and not host:
        return None
    kdo = int(user["id"]) if user else "tel:" + telefon(tel_povolujiciho)
    with _locked():
        data = _load()
        vypnute = data["blokace"].get(slug, {}).get("vypnute", [])
        if jid in vypnute:
            vypnute.remove(jid)
        data["skupiny"].setdefault(slug, {})[jid] = {"povolil": kdo,
                                                      "cas": int(time.time())}
        _save(data)
    zaznam("skupina-povolena", slug, user.get("email", "") if user else "")
    return kdo


def zakazat_skupinu(slug, jid):
    with _locked():
        data = _load()
        data["skupiny"].get(slug, {}).pop(jid, None)
        # Remember it was switched off on purpose, so a mere tag does not switch it back on.
        vypnute = data["blokace"].setdefault(slug, {"cisla": [], "skupiny": []}).setdefault("vypnute", [])
        if jid and jid not in vypnute:
            vypnute.append(jid)
        _save(data)
    zaznam("skupina-vypnuta", slug)


def skupina_povolena(slug, jid):
    """Platí, jen když ji povolil někdo, kdo je dál členem firmy."""
    entry = _load()["skupiny"].get(slug, {}).get(jid)
    if not entry or zablokovano(slug, jid, "skupina"):
        return False
    kdo = str(entry.get("povolil"))
    if kdo.startswith("tel:"):
        return bool(povoleny_host(kdo[4:], slug)) and not zablokovano(slug, kdo[4:])
    user = _ucet(kdo)
    return bool(user and firmy.role(user, slug))


# ── limity ───────────────────────────────────────────────────────────────────
def smi_odpovedet(slug, klic):
    """Počítadlo zpráv: hodinový limit na člověka/skupinu a denní na číslo.
    Volá se jednou na zprávu, na kterou bot opravdu odpoví."""
    entry = cislo_firmy(slug) or {}
    hodina = int(entry.get("limit_hodina") or LIMIT_HODINA)
    den = int(entry.get("limit_den") or LIMIT_DEN)
    return _pocitadlo(slug, klic, "*", hodina, den)


def smi_sam(slug, jid):
    """Vlastní počítadlo pro otázky, kde Aladina nikdo neoslovil: ať z limitu
    neujídají těm, kdo se ho opravdu ptají."""
    return _pocitadlo(slug, "sam:" + str(jid), "sam:*", SAM_HODINA, SAM_DEN)


def _pocitadlo(slug, klic, celkem, hodina, den):
    nyni = time.time()
    with _LOCK:
        moje = [t for t in _POUZITI.get((slug, klic), []) if nyni - t < 3600]
        vsechny = [t for t in _POUZITI.get((slug, celkem), []) if nyni - t < 86400]
        if len(moje) >= hodina or len(vsechny) >= den:
            _POUZITI[(slug, klic)], _POUZITI[(slug, celkem)] = moje, vsechny
            return False
        _POUZITI[(slug, klic)] = moje + [nyni]
        _POUZITI[(slug, celkem)] = vsechny + [nyni]
    return True


# ── otázka do skupiny, kterou nikdo Aladinovi neadresoval ────────────────────
_TAZACI = re.compile(
    r"^(?:ahoj|cau|zdar|lidi|prosim|hele|hej|a)?[\s,]*"
    r"(?:kdo|kdy|kde|kam|kudy|odkud|jak\w*|proc|kolik\w*|ktery|ktera|ktere|cim|ceho|nevi|nevite|vite|vi nekdo|"
    r"nema nekdo|mate nekdo|netusi|netusite)\b|\bnevi(?:te)? nekdo\b|\bvi nekdo\b")


def otazka_do_skupiny(udalost):
    """Vypadá zpráva jako otázka na všechny? Laciné síto před Claudem: odpověď na zprávu
    jiného člověka a zpráva, kde je někdo označený (@Jméno), na Aladina nemíří."""
    text = str(udalost.get("text") or "").strip()
    if not 8 <= len(text) <= 1500 or text.startswith(("/", "[")) or len(text.split()) < 2:
        return False
    if udalost.get("citovano") or re.search(r"(?:^|\s)@\S", text):
        return False
    bez_odkazu = re.sub(r"https?://\S+", " ", text)
    if "?" in bez_odkazu:
        return True
    holy = "".join(c for c in unicodedata.normalize("NFD", bez_odkazu.lower()) if not unicodedata.combining(c))
    return bool(_TAZACI.search(holy.strip()))


def skupina_sama(slug, jid):
    """Smí se Aladin ve skupině ozvat sám? Ano, dokud to někdo z firmy nevypne (/ticho)."""
    e = _load()["skupiny"].get(slug, {}).get(str(jid))
    return bool(e) and e.get("sama", True) is not False


def nastavit_sama(slug, jid, zapnout):
    with _locked():
        data = _load()
        e = data["skupiny"].get(slug, {}).get(str(jid))
        if not e:
            return False
        e["sama"] = bool(zapnout)
        _save(data)
    zaznam("skupina-sama" if zapnout else "skupina-ticho", slug, "")
    return True


# ── hlavní rozhodnutí ────────────────────────────────────────────────────────
MALA_SKUPINA = 2          # lidí ve skupině (bez Aladina), kdy odpovídá i bez oslovení


def rozhodni(slug, udalost):
    """Co udělat s příchozí zprávou. `udalost`:

        {"typ": "dm" | "skupina", "od": "<číslo odesílatele>", "skupina": "<jid>",
         "text": "...", "oznacen": bool, "odpoved_botovi": bool, "zminen": bool,
         "navazuje": bool}

    `oznacen` = skutečné @označení, `zminen` = jen jméno v textu („Aladine“, „AI“…),
    `navazuje` = zpráva přišla krátce po Aladinově odpovědi ve skupině.

    Vrací {"akce": ...}:
        ticho    — neodpovídat, nic neukládat
        kontext  — zpráva ve skupině; jen si ji zapamatovat
        kod      — soukromá zpráva s kódem pro ověření (zpracuje over_kod)
        prikaz   — příkaz od oprávněného (`prikaz`, `argument`, `uid`)
        clovek   — odpovědět v prostoru člověka (`uid`)
        skupina  — odpovědět ve skupině (`od_uid` když je pisatel člen, `jen_zminka` když
                   padlo jen jméno a bot má sám posoudit, jestli se ho někdo ptá; `sam` když
                   ho nikdo neoslovil a zpráva je otázka do větší skupiny)
        limit    — odpověď by byla, ale limit vyčerpán
    """
    if not cislo_firmy(slug):
        return {"akce": "ticho"}
    od = telefon(udalost.get("od"))
    text = str(udalost.get("text") or "").strip()
    if not od or zablokovano(slug, od):
        return {"akce": "ticho"}
    clen = ucet_podle_cisla(od, slug)
    host = None if clen else povoleny_host(od, slug)
    prikaz = None
    if text.startswith("/"):
        casti = text.split(None, 1)
        prikaz = (casti[0][1:].lower(), casti[1].strip() if len(casti) > 1 else "")

    if udalost.get("typ") == "dm":
        if prikaz and prikaz[0] == "kod":
            return {"akce": "kod", "argument": prikaz[1]}
        if not clen and not host:
            if ucet_podle_cisla(od, slug, i_bez_2fa=True):
                return {"akce": "bez_2fa"}       # člen, jen si nezapnul povinné 2FA
            return {"akce": "zadost"} if cisla_spravcu(slug) else {"akce": "ticho"}
        uid = int(clen["id"]) if clen else 0
        kapitan = bool(clen) and firmy.role(clen, slug) == "kapitan"
        spravce = kapitan or od in dalsi_spravci(slug)
        m = re.fullmatch(r"(ano|ne)(?:\s+(\d{1,4}))?[.!]?", text, re.I)
        if spravce and m and cekajici(slug):
            return {"akce": "rozhodnout", "kdo": uid if kapitan else "tel:" + od,
                    "ano": m[1].lower() == "ano", "n": int(m[2] or 0)}
        if prikaz:
            return {"akce": "prikaz", "prikaz": prikaz[0], "argument": prikaz[1], "uid": uid, "kapitan": kapitan}
        if not smi_odpovedet(slug, f"u{uid}" if clen else f"h{od}"):
            return {"akce": "limit"}
        return {"akce": "clovek", "uid": uid}

    if udalost.get("typ") != "skupina":
        return {"akce": "ticho"}
    jid = str(udalost.get("skupina") or "")
    if prikaz and prikaz[0] == "povol" and clen and not zablokovano(slug, jid, "skupina"):
        return {"akce": "prikaz", "prikaz": "povol", "argument": jid, "uid": int(clen["id"]),
                "kapitan": firmy.role(clen, slug) == "kapitan"}
    if not skupina_povolena(slug, jid):
        # Tagging the bot by a verified member is consent enough: no need to re-add it or type /povol.
        tag = udalost.get("oznacen") or udalost.get("odpoved_botovi")
        tag = tag and jid not in _load()["blokace"].get(slug, {}).get("vypnute", [])
        if not tag or zablokovano(slug, jid, "skupina"):
            return {"akce": "ticho"}
        if not ((clen or host) and povolit_skupinu(slug, jid, od)):
            return {"akce": "zadost_skupina"} if cisla_spravcu(slug) else {"akce": "ticho"}
    if prikaz and prikaz[0] == "zakaz" and clen:
        return {"akce": "prikaz", "prikaz": "zakaz", "argument": jid, "uid": int(clen["id"]),
                "kapitan": firmy.role(clen, slug) == "kapitan"}
    if prikaz and prikaz[0] in ("ticho", "mluv") and clen:
        return {"akce": "prikaz", "prikaz": prikaz[0], "argument": jid, "uid": int(clen["id"]),
                "kapitan": firmy.role(clen, slug) == "kapitan"}
    primo = bool(udalost.get("oznacen") or udalost.get("odpoved_botovi"))
    # Malá skupina (nanejvýš dva lidé + Aladin): čte každou zprávu a sám zváží,
    # jestli se hodí odpovědět (pozdrav, dobrou noc, díky) — jinak [[ticho]].
    mala = 1 <= len(udalost.get("clenove") or []) <= MALA_SKUPINA
    # Right after Aladin's own answer a reply often goes to him without his name
    # („moc mluvíš“, „díky“, „a co termín?“) — he decides himself, like a mention.
    navazuje = bool(udalost.get("navazuje"))
    sam = False
    if not (primo or udalost.get("zminen") or mala or navazuje):
        # Nobody addressed him, but it is a question to everyone: he may answer when he really knows.
        sam = not udalost.get("priloha") and not udalost.get("popis") and otazka_do_skupiny(udalost) and skupina_sama(slug, jid)
        if not sam:
            return {"akce": "kontext"}
    if (cislo_firmy(slug) or {}).get("skupiny_jen_firma") and not clen and not host:
        return {"akce": "kontext"}
    if sam:
        if not smi_sam(slug, jid):
            return {"akce": "kontext"}
        return {"akce": "skupina", "od_uid": int(clen["id"]) if clen else None, "jen_zminka": True,
                "mala": False, "navazuje": False, "sam": True}
    if not smi_odpovedet(slug, jid):
        # Jen zmínka jménem nestojí za upozornění na limit; ve skupině by to rušilo.
        return {"akce": "limit"} if primo else {"akce": "kontext"}
    return {"akce": "skupina", "od_uid": int(clen["id"]) if clen else None, "jen_zminka": not primo,
            "mala": mala and not (primo or udalost.get("zminen") or navazuje),
            "navazuje": navazuje and not (primo or udalost.get("zminen"))}


# Reakce na Aladinovu zprávu, po které se hodí, aby se sám ozval (nesouhlas, nejasnost).
# Ostatní reakce (👍 ❤️ 😂 …) i reakce na zprávy lidí jsou jen kontext — žádný spam.
REAKCE_PROBUDI = {"👎", "❓", "❔", "🤔", "😕", "❌", "⁉️", "⁉"}


def reakce_probudi(udalost):
    """True, když reakce (událost s druh="reakce") má Aladina vyzvat k odpovědi.
    O tom, jestli smí (kdo reaguje, limit), pak rozhoduje `rozhodni` jako u zprávy."""
    emoji = "".join(str(udalost.get("emoji") or "").split())
    return (bool(udalost.get("na_botovo")) and not udalost.get("zruseno")
            and (emoji in REAKCE_PROBUDI or emoji.replace("\ufe0f", "") in REAKCE_PROBUDI))


def pridal_bota(slug, jid, tel_pridavatele):
    """Bota přidal někdo do skupiny. {"akce": "povolit" | "zadost" | "odejit" | "ticho"}."""
    entry = cislo_firmy(slug)
    if not entry:
        return {"akce": "ticho"}
    if povolit_skupinu(slug, jid, tel_pridavatele):
        return {"akce": "povolit"}
    if zablokovano(slug, jid, "skupina") or zamitnuta(slug, jid):
        return {"akce": "odejit"}
    if cisla_spravcu(slug):
        return {"akce": "zadost"}          # the general decides, the bot waits in the group
    # Neznámý nebo cizí přidavatel a není koho se zeptat: nic se nepovolí. Odejít jen když je to
    # jisté (přidavatel známý a není členem), ne když WhatsApp nic neřekl.
    if telefon(tel_pridavatele) and entry.get("odejit_z_cizich", True):
        return {"akce": "odejit"}
    return {"akce": "ticho"}


# ── úklid ────────────────────────────────────────────────────────────────────
def forget_user(uid):
    """Smazaný účet: pryč jeho číslo, soukromé konverzace i skupiny, které povolil."""
    from . import wa_provoz
    wa_provoz.zapomen_soukrome(uid=uid)
    if not os.path.exists(_registr()):
        return
    with _locked():
        data = _load()
        data["propojeni"].pop(str(uid), None)
        for skupiny in data["skupiny"].values():
            for jid in [j for j, e in skupiny.items() if e.get("povolil") == uid]:
                skupiny.pop(jid)
        _save(data)
