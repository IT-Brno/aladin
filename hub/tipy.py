"""
Tipy pro tebe: Aladin se podívá, jak ho člověk používá, a navrhne, co by mu
ušetřilo práci („každé ráno píšeš totéž → agent s plánem“, „Gmail máš napojený,
ale nepoužíváš ho“, „chaty jsou obrovské → nový chat“…).

Dvě části:

* **Pravidla** (`pravidla(fakta)`) — čistá funkce nad souhrnem používání,
  deterministická a rychlá, bez sítě. Každý tip má id, text a jednu akci
  (tlačítko). Snadno se testuje: tools/test_tipy.py jí podstrkuje vlastní fakta.
* **Sběr faktů** (`sber()`) — z toho, co už na disku je: ~/.claude/history.jsonl
  (zprávy, kdy a kde), přepisy sezení (jen jména nástrojů a /compact, čte se
  přírůstkově od místa, kde se skončilo minule), agenti a plány, napojení MCP,
  paměť, hlas. Drží se pár minut v paměti, ať úvodní obrazovka nečeká.

„Už ne“ a „Později“ se pamatují v ~/.claude/hub-tipy.json (i co člověk
v appce už vyzkoušel — mikrofon, telefon). Nic z toho neodchází ven; jen
„Rozbor mého používání“ pošle anonymní souhrn (čísla, žádné texty zpráv
ani cesty) vlastnímu Claudovi uživatele přes `claude -p`.
"""
import collections
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata

from . import core

OKNO_DNI = 60                 # z kolika posledních dnů se berou zprávy
NASTROJE_DNI = 30             # z kolika dnů se počítá používání nástrojů a napojení
TTL = 600                     # fakta se drží 10 minut
NAPOJENI_ZKUSEBNI_DNI = 7     # čerstvě přidané napojení se ještě nevyčítá
DLOUHY_CHAT_MB = 25           # přepis větší než tohle = obří chat
VELKE_VLOZENI = 3000          # znaků vloženého textu, od kdy je „velký“
MAX_TIPU = 12
CACHE_VERZE = 1

_LOCK = threading.RLock()
_FAKTA = {"cas": 0.0, "data": None}

# Pomocné servery appky samotné — ty se jako „nevyužité napojení“ nenabízí.
_VLASTNI_NAPOJENI = re.compile(r"^(playwright|pocitac|server|server-.*|sdilene-.*|aladin.*|plugin_.*|"
                               r"claude_ai_claude.*|hub-.*|pomocnici|prohlizec.*)$", re.I)

# Slova, ze kterých se skládají běžné odpovědi v konverzaci („jak to vypadá“,
# „nech to tak“). Opakovaná zpráva jen z nich není úkol na agenta.
_VATA = set("""a ale ano asi bez by co do dobre dobry diky dik ja jak jako je jeste jo jsem jsi
k kdyz ma mas me mi mne muzes na ne nebo nech neni no ok on pak po pokracuj prosim proc
s se si super tak take takhle taky tedy ten tenhle to toto tohle tu tady uz v vidim
vypada vypadat z za ze zkus""".split())
# Automatické zprávy appky a přílohy — nejsou to pokyny člověka.
_SUM = re.compile(r"^(priloha|hub se mezitim|aladin se mezitim|\[pasted|\[(hub|aladin)\]|<)")

# Ukázkové zadání podle druhu napojení (podřetězec jména → věta do pole).
PRIKLADY_NAPOJENI = [
    ("gmail", "Gmail", "Shrň mi nepřečtené e-maily z posledních dvou dnů a řekni, na které mám odpovědět."),
    ("calendar", "Kalendář", "Co mě tento týden čeká v kalendáři? Najdi mi dvě volná okna na soustředěnou práci."),
    ("kalendar", "Kalendář", "Co mě tento týden čeká v kalendáři? Najdi mi dvě volná okna na soustředěnou práci."),
    ("drive", "Google Disk", "Najdi na mém Disku poslední dokumenty, na kterých se pracovalo, a shrň je."),
    ("google", "Google", "Shrň mi nepřečtené e-maily a dnešní schůzky z kalendáře."),
    ("clockify", "Clockify", "Kolik hodin mám tento měsíc v Clockify a na čem?"),
    ("figma", "Figma", "Podívej se na tenhle návrh ve Figmě a napiš, co v něm chybí: "),
    ("canva", "Canva", "Navrhni v Canvě příspěvek na Instagram o "),
    ("ecomail", "Ecomail", "Jak dopadl poslední newsletter v Ecomailu? Otevření, prokliky a co zlepšit."),
    ("beeper", "Beeper", "Shrň mi, co mi dnes přišlo ve zprávách, a kdo čeká na odpověď."),
    ("whatsapp", "WhatsApp", "Shrň mi dnešní zprávy z WhatsAppu a kdo čeká na odpověď."),
    ("slack", "Slack", "Co důležitého se dnes stalo ve Slacku?"),
    ("notion", "Notion", "Najdi v Notionu moje otevřené úkoly a seřaď je podle důležitosti."),
    ("github", "GitHub", "Jaké pull requesty a issues na mě na GitHubu čekají?"),
    ("elevenlabs", "ElevenLabs", "Namluv mi tenhle text česky: "),
    ("blender", "Blender", "Postav mi v Blenderu jednoduchou scénu: "),
    ("shopify", "Shopify", "Jak se tento týden prodávalo v Shopify? Tržby a nejprodávanější produkty."),
    ("wordpress", "WordPress", "Jaké jsou poslední objednávky a komentáře na webu?"),
    ("freelo", "Freelo", "Jaké úkoly mám ve Freelu po termínu nebo s blížícím se termínem?"),
    ("fiestorage", "fileStorage", "Jaké soubory mám ve fileStorage nahrané naposledy?"),
]


# ── úložiště ────────────────────────────────────────────────────────────────

def soubor_stavu():
    return os.path.join(core.CLAUDE_DIR, "hub-tipy.json")


def soubor_cache():
    return os.path.join(core.CLAUDE_DIR, "hub-tipy-cache.json")


def _cti(cesta):
    try:
        with open(cesta, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _zapis(cesta, data):
    tmp = cesta + ".tmp"
    try:
        # Jen pro majitele, jako ostatní soubory hubu o člověku (hub-agenti.json).
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
                       encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, cesta)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def stav():
    s = _cti(soubor_stavu())
    for k in ("skryte", "pouzito", "napojeni_videno"):
        if not isinstance(s.get(k), dict):
            s[k] = {}
    return s


def _uloz_stav(s):
    with _LOCK:
        _zapis(soubor_stavu(), s)


def skryj(tip_id, dni=0):
    """„Už ne“ (dni=0, napořád) nebo „Později“ (na `dni` dní)."""
    tip_id = str(tip_id or "")[:120]
    if not tip_id:
        raise ValueError("Chybí tip.")
    with _LOCK:
        s = stav()
        s["skryte"][tip_id] = int(time.time() + dni * 86400) if dni else 0
        _uloz_stav(s)
    return {"ok": True}


def obnov_skryte():
    with _LOCK:
        s = stav()
        s["skryte"] = {}
        _uloz_stav(s)
    return {"ok": True}


POUZITO_CO = ("mic", "mobil", "hledani", "prohlizec", "rozbor")


def pouzito(co):
    """Appka hlásí, že člověk něco vyzkoušel (mikrofon, telefon…)."""
    if co not in POUZITO_CO:
        raise ValueError("Neznámá věc.")
    with _LOCK:
        s = stav()
        if co not in s["pouzito"]:
            s["pouzito"][co] = int(time.time())
            _uloz_stav(s)
    return {"ok": True}


def _skryty(s, tip_id, ted):
    if tip_id not in s["skryte"]:
        return False
    do = s["skryte"][tip_id]
    return not do or do > ted


# ── sběr faktů ──────────────────────────────────────────────────────────────

def _bez_diakritiky(text):
    t = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def klic_zpravy(text):
    """Zpráva → klíč pro hledání opakování (malá písmena, bez diakritiky,
    bez čísel a interpunkce, prvních 8 slov). "" = nepočítat."""
    t = _bez_diakritiky(text).strip()
    if not t or t.startswith("/") or _SUM.match(t) or "/home/" in t or ":\\" in t:
        return ""
    t = re.sub(r"\[pasted text #\d+[^\]]*\]", " ", t)
    slova = re.sub(r"[^a-z ]+", " ", t).split()[:8]
    if len(slova) < 3 or len(" ".join(slova)) < 12:
        return ""
    if sum(1 for w in slova if w in _VATA) * 3 >= len(slova) * 2:
        return ""
    return " ".join(slova)


def _historie(ted, plany_zadani=()):
    """Zprávy za OKNO_DNI z history.jsonl → čísla pro pravidla."""
    cesta = os.path.join(core.CLAUDE_DIR, "history.jsonl")
    od = ted - OKNO_DNI * 86400
    skupiny = collections.defaultdict(list)
    projekty = collections.Counter()
    dny = set()
    prvni = 0
    celkem = kratke = zminky = velka = 0
    vlozeni = collections.Counter()
    hodiny = collections.Counter()
    zakazane = {klic_zpravy(z) for z in plany_zadani} - {""}
    try:
        fh = open(cesta, encoding="utf-8", errors="replace")
    except OSError:
        fh = None
    if fh:
        with fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict):
                    continue
                ts = e.get("timestamp")
                if not isinstance(ts, (int, float)):
                    continue
                ts = ts / 1000
                prvni = ts if not prvni else min(prvni, ts)
                if ts < od:
                    continue
                text = str(e.get("display") or "")
                celkem += 1
                kdy = time.localtime(ts)
                hodiny[kdy.tm_hour] += 1
                dny.add(time.strftime("%Y-%m-%d", kdy))
                projekty[str(e.get("project") or "")] += 1
                if len(text.strip()) < 40:
                    kratke += 1
                vlozene = e.get("pastedContents") if isinstance(e.get("pastedContents"), dict) else {}
                if "[Přivolaný agent" in text or any(
                        "[Přivolaný agent" in str((p or {}).get("content") or "")
                        for p in vlozene.values() if isinstance(p, dict)):
                    zminky += 1
                for p in vlozene.values():
                    obsah = str((p or {}).get("content") or "") if isinstance(p, dict) else ""
                    if len(obsah) >= VELKE_VLOZENI and "[Přivolaný agent" not in obsah:
                        velka += 1
                        vlozeni[hashlib.sha1(obsah.encode("utf-8", "replace")).hexdigest()] += 1
                k = klic_zpravy(text)
                if k and k not in zakazane:
                    skupiny[k].append((ts, text.strip()))
    opakovane = []
    for k, vyskyty in skupiny.items():
        dny_k = {time.strftime("%Y-%m-%d", time.localtime(t)) for t, _ in vyskyty}
        if len(vyskyty) < 3 or len(dny_k) < 3:
            continue
        casy = sorted(time.localtime(t).tm_hour * 60 + time.localtime(t).tm_min for t, _ in vyskyty)
        rano = sum(1 for c in casy if 5 * 60 <= c < 11 * 60)
        vsedni = all(time.localtime(t).tm_wday < 5 for t, _ in vyskyty)
        ukazka = collections.Counter(txt for _, txt in vyskyty).most_common(1)[0][0]
        opakovane.append({"klic": k, "text": ukazka[:200], "pocet": len(vyskyty), "dni": len(dny_k),
                          "rano": rano * 10 >= len(vyskyty) * 6, "median_min": casy[len(casy) // 2],
                          "vsedni": vsedni})
    opakovane.sort(key=lambda o: (-o["dni"], -o["pocet"]))
    return {"zprav": celkem, "dni_aktivni": len(dny), "prvni": prvni,
            "kratke_podil": round(kratke / celkem, 3) if celkem else 0.0,
            "projekty": dict(projekty), "zminky": zminky, "velka_vlozeni": velka,
            "opakovana_vlozeni": sum(1 for n in vlozeni.values() if n >= 2),
            "opakovane": opakovane[:10], "hodiny": [hodiny.get(h, 0) for h in range(24)]}


_NASTROJ = re.compile(rb'"type":"tool_use","id":"[^"]*","name":"([^"]{1,120})"')
_COMPACT = re.compile(rb'"subtype":"compact_boundary"')
KUS = 8 * 1024 * 1024


def _skenuj_od(cesta, od):
    """Jména nástrojů a počet /compact v přepisu od bajtu `od` do posledního
    celého řádku. Vrací (nástroje, compact, nový offset)."""
    nastroje = collections.Counter()
    compact = 0
    with open(cesta, "rb") as fh:
        fh.seek(od)
        zbytek = b""
        pozice = od
        while True:
            kus = fh.read(KUS)
            if not kus:
                break
            data = zbytek + kus
            konec = data.rfind(b"\n")
            if konec < 0:
                zbytek = data
                continue
            hotove, zbytek = data[:konec + 1], data[konec + 1:]
            pozice += len(hotove)
            for m in _NASTROJ.finditer(hotove):
                nastroje[m.group(1).decode("utf-8", "replace")] += 1
            compact += len(_COMPACT.findall(hotove))
    return nastroje, compact, pozice


def _prepisy(ted):
    """Nástroje a velikost chatů z přepisů změněných za posledních NASTROJE_DNI
    dnů. Přírůstkově: u každého souboru se pamatuje, kam se dočetlo."""
    koren = os.path.join(core.CLAUDE_DIR, "projects")
    cache = _cti(soubor_cache())
    if cache.get("verze") != CACHE_VERZE or not isinstance(cache.get("soubory"), dict):
        cache = {"verze": CACHE_VERZE, "soubory": {}}
    soubory = cache["soubory"]
    od = ted - NASTROJE_DNI * 86400
    videne = set()
    try:
        slozky = os.listdir(koren)
    except OSError:
        slozky = []
    for slug in slozky:
        d = os.path.join(koren, slug)
        try:
            jmena = os.listdir(d)
        except OSError:
            continue
        for jm in jmena:
            if not jm.endswith(".jsonl"):
                continue
            cesta = os.path.join(d, jm)
            try:
                st = os.stat(cesta)
            except OSError:
                continue
            if st.st_mtime < od:
                continue
            videne.add(cesta)
            c = soubory.get(cesta)
            if c and c.get("size") == st.st_size:
                continue
            start = c["offset"] if c and st.st_size >= c.get("offset", 0) else 0
            if start == 0:
                c = {"nastroje": {}, "compact": 0}
            try:
                nove, comp, offset = _skenuj_od(cesta, start)
            except OSError:
                continue
            n = collections.Counter(c.get("nastroje") or {})
            n.update(nove)
            soubory[cesta] = {"size": st.st_size, "mtime": int(st.st_mtime), "offset": offset,
                              "nastroje": dict(n), "compact": int(c.get("compact") or 0) + comp}
    for pryc in set(soubory) - videne:
        soubory.pop(pryc, None)
    _zapis(soubor_cache(), cache)

    nastroje = collections.Counter()
    napojeni = collections.Counter()
    velke = []
    compact = 0
    for cesta, c in soubory.items():
        for jmeno, n in (c.get("nastroje") or {}).items():
            if jmeno.startswith("mcp__"):
                casti = jmeno.split("__")
                if len(casti) >= 3:
                    napojeni[casti[1]] += n
                    nastroje["mcp"] += n
            else:
                nastroje[jmeno] += n
        compact += int(c.get("compact") or 0)
        if c.get("mtime", 0) >= ted - 14 * 86400 and c.get("size", 0) >= DLOUHY_CHAT_MB * 1024 * 1024:
            velke.append(c["size"])
    return {"nastroje": dict(nastroje), "napojeni_pouziti": dict(napojeni), "compact": compact,
            "dlouhe_chaty": len(velke), "nejvetsi_mb": round(max(velke) / 1048576) if velke else 0,
            "chatu": len(soubory)}


def _modely():
    """Podíl odpovědí podle rodiny modelu z mezipaměti statistik (hub/stats.py)."""
    data = _cti(os.path.join(core.CLAUDE_DIR, "hub-stats.json"))
    pocty = collections.Counter()
    for f in (data.get("files") or {}).values():
        for m, u in ((f or {}).get("models") or {}).items():
            rodina = next((r for r in ("opus", "sonnet", "haiku") if r in str(m).lower()), "")
            if rodina:
                pocty[rodina] += int((u or {}).get("answers") or 0)
    celkem = sum(pocty.values())
    return {k: round(v / celkem, 3) for k, v in pocty.items()} if celkem else {}


def _napojena():
    """Jména napojení, jak je Claude Code dává do jmen nástrojů (mcp__<jméno>__…):
    místní z ~/.claude.json a konektory z účtu claude.ai, pokud už je hub zná."""
    jmena = set()
    try:
        jmena.update((core._claude_json().get("mcpServers") or {}).keys())
    except Exception:
        pass
    vysledek = (core.job_state("mcp").get("result") or {})
    for s in vysledek.get("servers") or []:
        jm = str(s.get("name") or "")
        if jm.startswith("claude.ai "):
            jmena.add("claude_ai_" + re.sub(r"[^A-Za-z0-9_-]", "_", jm[len("claude.ai "):]))
        elif jm:
            jmena.add(jm)
    return sorted(j for j in jmena if j and not _VLASTNI_NAPOJENI.match(j))


def _agenti():
    try:
        from . import naplanovane, postavy
        agenti = postavy.seznam()
        plany = naplanovane.seznam()
    except Exception as exc:
        core.log_error("tipy: agenti", exc)
        return [], []
    return ([{"id": a.get("id"), "nazev": a.get("nazev"), "pouzito": int(a.get("pouzito") or 0),
              "chatu": int(a.get("chatu") or 0)} for a in agenti],
            [{"postava": u.get("postava"), "zadani": u.get("zadani") or ""} for u in plany])


def _projekty():
    try:
        return [{"path": p.get("path"), "name": p.get("label") or p.get("name"), "brief": bool(p.get("brief"))}
                for p in core.get_projects()]
    except Exception as exc:
        core.log_error("tipy: projekty", exc)
        return []


def sber(ted=None):
    """Souhrn používání pro pravidla. Pomalejší jen poprvé (přepisy)."""
    ted = ted or time.time()
    agenti, plany = _agenti()
    hist = _historie(ted, [p["zadani"] for p in plany])
    try:
        prep = _prepisy(ted)
    except Exception as exc:
        core.log_error("tipy: přepisy", exc)
        prep = {"nastroje": {}, "napojeni_pouziti": {}, "compact": 0, "dlouhe_chaty": 0,
                "nejvetsi_mb": 0, "chatu": 0}
    try:
        from . import eleven
        hlas = bool(eleven.aktivni())
    except Exception:
        hlas = False
    try:
        from . import prohlizec
        prohlizec_ok = prohlizec.registrace() != "zadna"
    except Exception:
        prohlizec_ok = False
    skilly = 0
    try:
        skilly = len(core.installed_skills())
    except Exception:
        pass
    return {"ted": ted, "domov": core.HOME, **hist, **prep, "modely": _modely(),
            "agenti": agenti, "plany": plany, "napojena": _napojena(), "projekty_seznam": _projekty(),
            "pamet": bool(core.HAS_BRAIN), "hlas": hlas, "prohlizec": prohlizec_ok,
            "skilly": skilly, "server": bool(core.on_gateway())}


def fakta(obnovit=False):
    """Fakta z mezipaměti; prošlá se přepočítají na pozadí (vrací None,
    dokud nejsou první hotová)."""
    with _LOCK:
        data, cas = _FAKTA["data"], _FAKTA["cas"]
    if data is not None and not obnovit and time.time() - cas < TTL:
        return data

    def prace():
        f = sber()
        with _LOCK:
            _FAKTA.update(data=f, cas=time.time())
        return {"ok": True}
    core.start_job("tipy", prace)
    return data


# ── pravidla ────────────────────────────────────────────────────────────────

def _uvozovky(text, n=90):
    t = " ".join(str(text or "").split())
    return "„" + (t if len(t) <= n else t[:n - 1].rstrip() + "…") + "“"


def _cas_planu(minuty):
    """Typický čas zprávy → čas plánu o čtvrthodinu dřív, zaokrouhlený na 5 minut."""
    m = max(0, int(minuty) - 15)
    m -= m % 5
    return f"{m // 60:02d}:{m % 60:02d}"


def _jmeno_z_textu(text):
    slova = [w for w in re.sub(r"[^\w\s]", " ", str(text or "")).split() if len(w) > 2][:3]
    jm = " ".join(slova).strip() or "Můj pomocník"
    return (jm[:1].upper() + jm[1:])[:40]


def _priklad_napojeni(jmeno):
    j = jmeno.lower()
    for pod, nazev, veta in PRIKLADY_NAPOJENI:
        if pod in j:
            return nazev, veta
    hezke = re.sub(r"^claude_ai_", "", jmeno).replace("_", " ").replace("-", " ").strip()
    return hezke, f"Co všechno umíš přes napojení {hezke}? Ukaž mi tři věci, které mi s ním ušetří čas."


def _tip(tid, vaha, ikona, titulek, text, tlacitko, akce):
    return {"id": tid, "vaha": vaha, "ikona": ikona, "titulek": titulek, "text": text,
            "tlacitko": tlacitko, "akce": akce}


def pravidla(f, s=None, klient=None):
    """Fakta (sber) + stav (hub-tipy.json) + co hlásí okno → seznam tipů
    podle důležitosti. Čistá funkce: nic nečte ani nezapisuje."""
    s = s or {"skryte": {}, "pouzito": {}, "napojeni_videno": {}}
    klient = klient or {}
    ted = f.get("ted") or time.time()
    zprav = f.get("zprav", 0)
    agenti = f.get("agenti") or []
    plany = f.get("plany") or []
    nastroje = f.get("nastroje") or {}
    pouzito_ = s.get("pouzito") or {}
    tipy = []

    # 1) Opakované zprávy: ranní → agent s plánem, jinak → agent na jedno klepnutí.
    ranni = next((o for o in f.get("opakovane") or [] if o.get("rano")), None)
    if ranni:
        cas = _cas_planu(ranni.get("median_min", 480))
        nazev = _jmeno_z_textu(ranni["text"])
        tipy.append(_tip(
            "rano:" + ranni["klic"][:60], 95, "i-clock", "Každé ráno píšeš totéž — ať to Aladin udělá sám",
            f"{_uvozovky(ranni['text'])} píšeš ráno pořád dokola ({ranni['pocet']}× za {ranni['dni']} dní). "
            f"Agent s plánem to může mít hotové v {cas}, ještě než si sedneš k počítači.",
            "Vytvořit agenta s plánem",
            {"typ": "agent-navrh", "navrh": {
                "nazev": nazev, "ikona": "☀️", "popis": "Ranní úkol, který se dřív psal ručně.",
                "pokyny": f"Uživatel ti každé ráno zadává: {_uvozovky(ranni['text'], 400)}. Udělej to rovnou, "
                          "bez doptávání, a výsledek shrň stručně v odrážkách — nejdůležitější nahoře.",
                "styl": "strucny", "startery": [ranni["text"][:200]],
                "plan": {"nazev": nazev, "zadani": ranni["text"][:4000],
                         "kdy": {"typ": "pracovni" if ranni.get("vsedni") else "denne", "cas": cas}}}}))
    for o in (f.get("opakovane") or [])[:3]:
        if o is ranni or o.get("pocet", 0) < 4:
            continue
        nazev = _jmeno_z_textu(o["text"])
        tipy.append(_tip(
            "opakovane:" + o["klic"][:60], 75, "i-agent", "Tohle píšeš pořád dokola",
            f"{_uvozovky(o['text'])} — {o['pocet']}× za {o['dni']} dní. Ulož si to jako agenta: "
            "pak stačí jedno klepnutí nebo @zmínka v chatu a pokyny už psát nemusíš.",
            "Udělat z toho agenta",
            {"typ": "agent-navrh", "navrh": {
                "nazev": nazev, "ikona": "⚡", "popis": "Opakovaný úkol na jedno klepnutí.",
                "pokyny": f"Uživatel ti často zadává: {_uvozovky(o['text'], 400)}. Udělej to rovnou podle "
                          "toho, co je v chatu a ve složce, a stručně shrň výsledek.",
                "startery": [o["text"][:200]]}}))
        break

    # 2) Obří chaty → nový chat (Aladin si předchozí najde sám).
    if f.get("dlouhe_chaty", 0) >= 2:
        tipy.append(_tip(
            "dlouhe-chaty", 80, "i-compose", "Na nové téma nový chat",
            f"{f['dlouhe_chaty']} tvých chatů je obrovských (největší má {f.get('nejvetsi_mb', 0)} MB). "
            "V takovém chatu Aladin víc zapomíná, odpovídá pomaleji a rychleji vyčerpá limit. "
            "Nový chat na každé téma — na předchozí naváže sám, stačí napsat, o co šlo.",
            "Začít nový chat", {"typ": "novy-chat"}))

    # 3) Agenti: žádný → šablony; jsou, ale nevolají se → @zmínka; bez plánů → plán.
    if not agenti and zprav >= 30:
        tipy.append(_tip(
            "agenti-prvni", 60, "i-agent", "Vytvoř si prvního agenta",
            "Agent je Aladin s tvými pokyny na jednu věc — překlady, kontrola kódu, ranní přehled, "
            "faktury. Nemusíš pokaždé vysvětlovat, co chceš; začni ze šablony nebo ho popiš vlastními slovy.",
            "Vybrat šablonu", {"typ": "agenti"}))
    elif agenti:
        if not f.get("zminky") and sum(a.get("pouzito", 0) for a in agenti) < 5:
            a = max(agenti, key=lambda x: (x.get("pouzito", 0), x.get("chatu", 0)))
            tipy.append(_tip(
                "zminka", 45, "i-agent", "Zavolej agenta do běžného chatu",
                f"Agenty máš, ale skoro je nevoláš. Stačí v jakémkoli chatu napsat @{a['nazev']} a zprávu — "
                "odpoví jako tenhle agent, jen na tu jednu zprávu.",
                "Vyzkoušet", {"typ": "prompt", "text": "@" + str(a["nazev"]) + " "}))
        if not plany and not ranni:
            a = max(agenti, key=lambda x: (x.get("pouzito", 0), x.get("chatu", 0)))
            tipy.append(_tip(
                "plany", 30, "i-clock", "Agent může pracovat sám, v daný čas",
                f"Třeba {a['nazev']} každé pondělí ráno: shrnout týden, projít e-maily, zkontrolovat web. "
                "Plán se spustí sám a výsledek najdeš v chatech.",
                "Přidat plán", {"typ": "agent", "id": a["id"]}))

    # 4) Napojení, která se nepoužívají (a nejsou čerstvě přidaná).
    videno = s.get("napojeni_videno") or {}
    pouzite = {k.lower() for k in (f.get("napojeni_pouziti") or {})}
    # Druhý účet téže služby (clockify-osobni vedle používaného clockify-firma) se nevyčítá.
    pouzite_sluzby = {_priklad_napojeni(k)[0] for k in (f.get("napojeni_pouziti") or {})}
    nevyuzita = 0
    for jm in f.get("napojena") or []:
        if jm.lower() in pouzite or ted - videno.get(jm, ted) < NAPOJENI_ZKUSEBNI_DNI * 86400:
            continue
        nazev, veta = _priklad_napojeni(jm)
        if nazev in pouzite_sluzby:
            continue
        ukazka = veta.rstrip(" :") + ("…" if veta.endswith((" ", ":")) else "")
        tipy.append(_tip(
            "napojeni:" + jm, 55 - nevyuzita * 5, "i-hub", f"{nazev} máš napojený, ale nepoužíváš ho",
            f"Za posledních {NASTROJE_DNI} dní na něj Aladin ani jednou nesáhl. Zkus třeba: {_uvozovky(ukazka, 120)}",
            "Vyzkoušet", {"typ": "prompt", "text": veta}))
        nevyuzita += 1
        if nevyuzita >= 3:
            break

    # 5) Paměť.
    if not f.get("pamet") and not f.get("server") and zprav >= 20:
        tipy.append(_tip(
            "pamet", 58, "i-book", "Zapni Aladinovi paměť",
            "S pamětí si Aladin pamatuje projekty, rozhodnutí i to, co se nepovedlo — a nemusíš mu "
            "pořád dokola vysvětlovat souvislosti. Ukládá se sama, nic se nepotvrzuje.",
            "Nastavit paměť", {"typ": "pruvodce"}))

    # 6) Projekty a briefing.
    domov = f.get("domov") or ""
    projekty = f.get("projekty") or {}
    v_domove = sum(n for p, n in projekty.items() if not p or p.rstrip("/\\") == domov.rstrip("/\\"))
    if zprav >= 100 and v_domove / max(1, zprav) >= 0.6 and f.get("projekty_seznam"):
        tipy.append(_tip(
            "projekty", 42, "i-folder", "Pracuj v projektech, ne v domovské složce",
            f"{round(100 * v_domove / zprav)} % zpráv píšeš mimo projekty. Chat otevřený v projektu zná jeho "
            "soubory, briefing i historii, a v panelu ho pak najdeš pohromadě s ostatními.",
            "Otevřít Projekty", {"typ": "projekty"}))
    nejvic = sorted(((n, p) for p, n in projekty.items() if p and p.rstrip("/\\") != domov.rstrip("/\\")),
                    reverse=True)
    zname = {str(p.get("path") or "").rstrip("/\\"): p for p in f.get("projekty_seznam") or []}
    for n, p in nejvic[:3]:
        info = zname.get(p.rstrip("/\\"))
        if n >= 30 and info and not info.get("brief"):
            tipy.append(_tip(
                "briefing:" + p[-80:], 40, "i-folder", f"Napiš briefing k projektu {info.get('name')}",
                f"V projektu {info.get('name')} je {n} zpráv, ale Aladin neví, o co v něm jde. Pár vět "
                "vlastními slovy (pro koho, cíl, co hlídat) si přečte v každém novém chatu sám.",
                "Napsat briefing", {"typ": "projekt", "path": p}))
            break

    # 7) Model: ručně Opus i na drobnosti.
    modely = f.get("modely") or {}
    if (klient.get("auto_model") is False and modely.get("opus", 0) >= 0.7
            and f.get("kratke_podil", 0) >= 0.35 and zprav >= 50):
        tipy.append(_tip(
            "auto-model", 50, "i-bolt", "Na drobnosti stačí rychlejší model",
            f"Skoro všechno jde přes Opus, a přitom {round(100 * f['kratke_podil'])} % zpráv je krátkých "
            "(„díky“, „pushni“, „jak to vypadá“). Automatický výběr dá na drobnosti rychlejší model "
            "a na těžkou práci zase Opus — šetří limit a odpovědi jsou rychlejší.",
            "Zapnout automatický výběr", {"typ": "auto-model"}))

    # 8) Velké vložené texty.
    if f.get("opakovana_vlozeni", 0) >= 1 or f.get("velka_vlozeni", 0) >= 8:
        tipy.append(_tip(
            "vlozeni", 38, "i-book", "Dlouhé texty nevkládej pořád znovu",
            "Do chatu často vkládáš dlouhé texty"
            + (", některé i opakovaně" if f.get("opakovana_vlozeni") else "") +
            ". Ulož je agentovi jako podklady (přečte si je, když je potřeba) nebo do briefingu projektu — "
            "chat zůstane menší a Aladin rychlejší.",
            "Otevřít agenty", {"typ": "agenti"}))

    # 9) Hlas a mikrofon.
    if not f.get("hlas") and f.get("dni_aktivni", 0) >= 5:
        tipy.append(_tip(
            "hlas", 28, "i-mic", "Diktuj místo psaní",
            "Mluvit je třikrát rychlejší než psát. Po napojení hlasu můžeš Aladinovi diktovat česky, "
            "nechat si odpovědi číst nahlas, nebo s ním mluvit jako po telefonu.",
            "Nastavit hlas", {"typ": "nastaveni", "sekce": "hlas"}))
    elif f.get("hlas") and "mic" not in pouzito_ and f.get("dni_aktivni", 0) >= 3:
        tipy.append(_tip(
            "mikrofon", 26, "i-mic", "Mikrofon je hned vedle Odeslat",
            "Hlas máš napojený — klepni na mikrofon, mluv a klepni znovu. Text se napíše sám, "
            "a když chceš, odešle se rovnou.",
            "Zkusit diktovat", {"typ": "mikrofon"}))

    # 10) Vestavěný prohlížeč.
    if f.get("prohlizec") and not (f.get("napojeni_pouziti") or {}).get("playwright") and zprav >= 30:
        tipy.append(_tip(
            "prohlizec", 25, "i-globe", "Aladin umí pracovat na webu za tebe",
            "Má vlastní prohlížeč: otevře stránku, vyplní formulář, porovná ceny, zkontroluje, jestli web "
            "funguje. Na přihlášení nebo captchu se okno ukáže a dokončíš to ty.",
            "Vyzkoušet", {"typ": "prompt", "text": "Otevři v prohlížeči "}))

    # 11) Skilly, které leží ladem.
    if f.get("skilly", 0) >= 3 and not nastroje.get("Skill") and zprav >= 50:
        tipy.append(_tip(
            "skilly", 22, "i-star", f"Máš {f['skilly']} skillů, ale Aladin je nevolá",
            "Skill je hotový postup na jednu věc (audit webu, newsletter, faktury…). Stačí napsat, co chceš, "
            "nebo / a vybrat ze seznamu.",
            "Co umí moje skilly?", {"typ": "prompt", "text": "Jaké skilly mám nainstalované a kdy se mi který hodí?"}))

    # 12) Telefon a hledání ve starých chatech.
    if "mobil" not in pouzito_ and f.get("dni_aktivni", 0) >= 7:
        tipy.append(_tip(
            "telefon", 20, "i-phone", "Aladin i v telefonu",
            "Rozdělanou práci zkontroluješ nebo pošleš další úkol i z mobilu — chaty, agenti i plány "
            "jsou tam stejné. Stačí naskenovat QR kód.",
            "Ukázat jak", {"typ": "nastaveni", "sekce": "stazeni"}))
    if "hledani" not in pouzito_ and f.get("chatu", 0) >= 30:
        tipy.append(_tip(
            "hledani", 15, "i-search", "Hledej ve starých chatech",
            "Co se kdy řešilo, najdeš přes Hledat v panelu vlevo — prohledá názvy i obsah všech konverzací.",
            "Otevřít hledání", {"typ": "hledani"}))

    tipy = [t for t in tipy if not _skryty(s, t["id"], ted)]
    tipy.sort(key=lambda t: -t["vaha"])
    return tipy[:MAX_TIPU]


def _zapamatuj_napojeni(s, f):
    """Kdy bylo které napojení poprvé vidět (ať se nové nevyčítá hned).
    Při úplně prvním běhu tipů jsou napojení už dávno nastavená — berou se
    jako viděná před zkušební dobou, jinak by první týden tipy mlčely."""
    ted = int(f.get("ted") or time.time())
    prvni = not s.get("napojeni_start")
    if prvni:
        s["napojeni_start"] = ted
    zmena = prvni
    for jm in f.get("napojena") or []:
        if jm not in s["napojeni_videno"]:
            s["napojeni_videno"][jm] = ted - (NAPOJENI_ZKUSEBNI_DNI * 86400 if prvni else 0)
            zmena = True
    return zmena


def tipy(klient=None, obnovit=False):
    """Tipy pro okno. {"pocita": True}, dokud nejsou první fakta hotová."""
    klient = klient if isinstance(klient, dict) else {}
    if klient.get("mobil"):
        try:
            pouzito("mobil")
        except ValueError:
            pass
    f = fakta(obnovit)
    if f is None:
        return {"pocita": True, "tipy": []}
    with _LOCK:
        s = stav()
        if _zapamatuj_napojeni(s, f):
            _uloz_stav(s)
    vysledek = pravidla(f, s, klient)
    return {"pocita": bool(core.job_state("tipy").get("running")), "tipy": vysledek,
            "skrytych": len(s["skryte"]), "rozbor": _posledni_rozbor()}


# ── rozbor přes vlastního Clauda ────────────────────────────────────────────

ROZBOR_PROMPT = """Jsi Aladin, asistent v aplikaci Aladin (chaty nad projekty na Claudovi). \
Dostaneš anonymní souhrn toho, jak jeden uživatel Aladina používá (jen čísla, žádné texty zpráv). \
Navrhni mu 3 až 5 konkrétních změn, díky kterým ho bude používat líp a víc: ušetří čas, limit \
předplatného nebo opakovanou práci. Opírej se o čísla ze souhrnu, nic si nevymýšlej.

Co Aladin umí: agenti (vlastní pomocníci s pokyny, podklady a pamětí; v chatu se volají @Jménem; \
mají plány = spouští se sami v daný čas), projekty (chat v projektu zná jeho soubory a briefing), \
paměť v Obsidianu (ukládá se sama), napojení MCP (Gmail, kalendář, Figma, Clockify…), skilly, \
hlas (diktování, předčítání, hovor), vestavěný prohlížeč (Aladin pracuje na webu), statistiky, \
automatický výběr modelu, nový chat naváže na předchozí, hledání ve starých chatech, Aladin v telefonu.

Piš česky, tykej, krátce a lidsky, bez technického žargonu. Pohlaví uživatele neznáš: nikdy \
nepoužívej minulý čas ve 2. osobě („zavolal jsi“, „napsala jsi“, „jsi použil“) — piš v přítomném \
čase („voláš“, „píšeš“, „používáš“) nebo neosobně. Odpověz JEN jedním JSON objektem:
{"shrnuti": "1–2 věty, jak teď Aladina používá",
 "navrhy": [{"titulek": "krátký nadpis", "proc": "proč, s číslem ze souhrnu",
             "jak": "co přesně udělat, krok za krokem v jedné nebo dvou větách",
             "akce": "agenti|agenti-popisem|projekty|novy-chat|hlas|napojeni|stazeni|hledani|auto-model|prohlidka|zadna"}]}

Souhrn používání:
"""

AKCE_ROZBORU = {
    "agenti": {"typ": "agenti"}, "agenti-popisem": {"typ": "agenti-popisem"},
    "projekty": {"typ": "projekty"}, "novy-chat": {"typ": "novy-chat"},
    "hlas": {"typ": "nastaveni", "sekce": "hlas"}, "napojeni": {"typ": "nastaveni", "sekce": "rozsireni"},
    "stazeni": {"typ": "nastaveni", "sekce": "stazeni"}, "hledani": {"typ": "hledani"},
    "auto-model": {"typ": "auto-model"}, "prohlidka": {"typ": "prohlidka"},
}


def anonymni_souhrn(f, klient=None):
    """Jen čísla a druhy věcí — žádné texty zpráv, cesty, jména projektů ani agentů."""
    klient = klient or {}
    domov = (f.get("domov") or "").rstrip("/\\")
    projekty = f.get("projekty") or {}
    zprav = f.get("zprav", 0)
    v_domove = sum(n for p, n in projekty.items() if not p or p.rstrip("/\\") == domov)
    druhy = sorted({_priklad_napojeni(j)[0] for j in f.get("napojena") or []})
    pouzite = sorted({_priklad_napojeni(j)[0] for j in (f.get("napojeni_pouziti") or {})
                      if not _VLASTNI_NAPOJENI.match(j)})
    nastroje = f.get("nastroje") or {}
    return {
        "obdobi_dni": OKNO_DNI, "zprav": zprav, "dni_s_praci": f.get("dni_aktivni", 0),
        "zprav_podle_hodiny": f.get("hodiny") or [],
        "podil_kratkych_zprav": f.get("kratke_podil", 0),
        "podil_zprav_mimo_projekty": round(v_domove / zprav, 2) if zprav else 0,
        "projektu_s_praci": sum(1 for p, n in projekty.items() if p and p.rstrip("/\\") != domov and n >= 5),
        "projektu_s_praci_bez_briefingu": sum(
            1 for p in f.get("projekty_seznam") or []
            if not p.get("brief") and projekty.get(str(p.get("path") or ""), 0) >= 5),
        "opakovane_zpravy": [{"pocet": o["pocet"], "dni": o["dni"], "rano": o["rano"]}
                             for o in (f.get("opakovane") or [])[:5]],
        "agentu": len(f.get("agenti") or []), "planu": len(f.get("plany") or []),
        "pouziti_agentu": sum(a.get("pouzito", 0) for a in f.get("agenti") or []),
        "zminek_agentu": f.get("zminky", 0),
        "napojeni": druhy, "napojeni_pouzivana": pouzite,
        "podil_odpovedi_podle_modelu": f.get("modely") or {},
        "automaticky_model": klient.get("auto_model"),
        "obrich_chatu_14_dni": f.get("dlouhe_chaty", 0), "nejvetsi_chat_mb": f.get("nejvetsi_mb", 0),
        "compact_30_dni": f.get("compact", 0), "chatu_30_dni": f.get("chatu", 0),
        "velkych_vlozenych_textu": f.get("velka_vlozeni", 0),
        "pamet": f.get("pamet"), "hlas": f.get("hlas"), "skillu": f.get("skilly", 0),
        "pouziti_skillu": nastroje.get("Skill", 0), "pouziti_podagentu": nastroje.get("Agent", 0) + nastroje.get("Task", 0),
        "pouziti_webu": nastroje.get("WebFetch", 0) + nastroje.get("WebSearch", 0),
        "na_serveru": f.get("server"),
    }


def _parse_rozbor(text):
    text = str(text or "")
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("Rozbor se nepovedl, zkus to znovu.")
    try:
        d = json.loads(text[a:b + 1])
    except ValueError:
        raise ValueError("Rozbor se nepovedl, zkus to znovu.") from None
    navrhy = []
    for n in d.get("navrhy") or []:
        if not isinstance(n, dict) or not n.get("titulek"):
            continue
        akce = AKCE_ROZBORU.get(str(n.get("akce") or ""))
        navrhy.append({"titulek": str(n["titulek"])[:120], "proc": str(n.get("proc") or "")[:400],
                       "jak": str(n.get("jak") or "")[:500], "akce": akce})
    if not navrhy:
        raise ValueError("Rozbor se nepovedl, zkus to znovu.")
    return {"shrnuti": str(d.get("shrnuti") or "")[:500], "navrhy": navrhy[:6], "cas": int(time.time())}


def soubor_rozboru():
    return os.path.join(core.CLAUDE_DIR, "hub-tipy-rozbor.json")


def _posledni_rozbor():
    r = _cti(soubor_rozboru())
    return r if r.get("navrhy") else None


def rozbor(klient=None, timeout=150):
    """Zeptá se vlastního Clauda uživatele (claude -p, bez nástrojů a MCP)."""
    from . import automodel
    f = fakta()
    if f is None:
        f = sber()
        with _LOCK:
            _FAKTA.update(data=f, cas=time.time())
    binary = automodel._claude()
    if not binary:
        raise ValueError("Claude tu není, rozbor nejde udělat.")
    souhrn = json.dumps(anonymni_souhrn(f, klient), ensure_ascii=False, indent=1)
    args = [binary, "-p", "--model", "sonnet", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "", "--tools", "", "--no-session-persistence"]
    try:
        r = subprocess.run(args, input=ROZBOR_PROMPT + souhrn, capture_output=True, text=True, timeout=timeout,
                           cwd=tempfile.gettempdir(), env=automodel._env(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Rozbor nestihl doběhnout, zkus to znovu.") from None
    vysledek = _parse_rozbor(r.stdout)
    _zapis(soubor_rozboru(), vysledek)
    try:
        pouzito("rozbor")
    except ValueError:
        pass
    return vysledek


def rozbor_start(klient=None):
    def prace():
        try:
            return {"ok": True, **rozbor(klient)}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
    core.start_job("tipy-rozbor", prace)
    return rozbor_stav()


def rozbor_stav():
    j = core.job_state("tipy-rozbor")
    return {"running": bool(j.get("running")), "result": j.get("result")}


def api(payload):
    """/api/tipy: bez `akce` seznam tipů, jinak skryj / obnov / pouzito / rozbor."""
    payload = payload if isinstance(payload, dict) else {}
    akce = str(payload.get("akce") or "")
    klient = payload.get("klient") if isinstance(payload.get("klient"), dict) else {}
    if akce == "skryj":
        return skryj(payload.get("id"), int(payload.get("dni") or 0))
    if akce == "obnov":
        return obnov_skryte()
    if akce == "pouzito":
        return pouzito(str(payload.get("co") or ""))
    if akce == "rozbor":
        return rozbor_start(klient)
    if akce == "rozbor-stav":
        return rozbor_stav()
    return tipy(klient, bool(payload.get("obnovit")))
