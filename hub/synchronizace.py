"""
Synchronizace osobního nastavení přes server (Nastavení → Data a synchronizace).

Kdo má appku přihlášenou k serveru (Nastavení → Účet), má svoje nastavení
uložené i tam (gateway/nastaveni_sync.py): na novém počítači se po přihlášení
stáhne a každá změna se pošle zpátky. Prostor na serveru (appka v telefonu)
si bere totéž přes žeton prostoru.

**Co se synchronizuje — jen tenhle seznam (`_tabulka()`), nic jiného:**

  vzhled      motiv, světlý/tmavý, barva zvýraznění, písmo, velikost textu,
              šířka konverzace, animace, stavový řádek — zvlášť pro počítač
              a pro telefon (`profily_zarizeni`) a přepínač „Stejný vzhled všude“
  osobni      O mně, jak odpovídat, tykání, délka, jazyk, věta na úvodu,
              rychlé zprávy (hub/prizpusobeni.py)
  panel       co je v panelu vlevo a vedle tabů, panel vpravo (sekce, rychlé
              akce — hub/pravy_panel.py), archivované projekty, agent pro nový chat
  hlas        vybraný hlas a model ElevenLabs (bez klíče), předčítání a ladění
              hlasu zvlášť pro počítač a telefon
  agenti      vlastní agenti: jméno, ikona, barva, popis, pokyny, styl,
              úvodní zprávy, model, úsilí, režim (bez složky, paměti, podkladů)
  upozorneni  oznámení z chatů, zvlášť pro počítač a telefon (bez povolení systému)

**Co se nikdy neposílá:** přihlášení a tokeny (gw_*, remote_token, klíče Googlu,
Verxee, ElevenLabs, Clockify…), nic z ~/.claude/.credentials.json ani
settings.json, cesty a složky, poloha a velikost oken, porty, přiblížení
a šířky panelů (patří k obrazovce). Kromě seznamu je tu druhá pojistka:
hodnota, která vypadá jako heslo nebo klíč (`tajne()`), se neodešle vůbec.

Slučování: každý klíč má čas poslední změny; vyhrává novější (last-write-
wins). Změnu na tomhle zařízení pozná appka porovnáním s tím, co bylo
naposledy společné (`zaklad`). Poprvé na novém počítači s vlastním nastavením
se jednou zeptá: Stáhnout ze serveru / Nahrát tyto / Sloučit.

Stav synchronizace je v ~/.claude/hub-synchronizace.json (0600).
"""
import copy
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from . import core

SCHEMA = 1
INTERVAL = 15            # jak často se porovná, jestli se tu něco změnilo
SERVER_KAZDYCH = 60      # jak často se zeptá serveru, i když se tu nic nezměnilo
SKUPINY = {
    "vzhled": ("Vzhled", "Motiv, světlý a tmavý režim, barva, písmo, velikost a šířka textu — pro počítač i telefon."),
    "osobni": ("O mně a odpovědi", "O mně, jak ti má Claude odpovídat, věta na úvodu a rychlé zprávy."),
    "panel": ("Okno a nové chaty", "Co je v panelu vlevo a vedle tabů a v čem se otevírá nový chat."),
    "hlas": ("Hlas", "Vybraný hlas a předčítání. Klíč k ElevenLabs zůstává jen na zařízení."),
    "agenti": ("Agenti", "Tvoji agenti a jejich pokyny. Paměť, podklady a složky zůstávají na zařízení."),
    "upozorneni": ("Oznámení", "Kdy a jak tě Aladin upozorní — zvlášť na počítači a na telefonu."),
}
TRIDY = ("pc", "telefon")
# Klíče v profilu zařízení (hub-config `profily_zarizeni`). Vzhledové se při
# „Stejný vzhled všude“ berou z profilu počítače, ostatní platí vždy pro třídu.
PROFIL_VZHLED = ("motiv", "rezim", "pismo", "velikost", "sirka", "pohyb", "stavradek")
PROFIL_JINE = ("upozorneni", "predcitat", "ladeni")
VOLBY = {"pismo": ("", "sans", "serif"), "velikost": ("", "s", "l", "xl"),
         "sirka": ("", "narrow", "wide"), "pohyb": ("", "off", "on"), "rezim": ("", "dark", "light")}
UPOZORNENI_KLICE = ("aplikace", "zvuk", "hotovo", "otazka", "chyba", "jenPryc")   # `system` = povolení zařízení
LADENI_KLICE = ("stability", "similarity_boost", "style", "speed", "use_speaker_boost")
MOTIV_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
AGENT_RE = re.compile(r"^[a-f0-9]{12}$")
AGENT_POLE = ("nazev", "popis", "ikona", "barva", "pokyny", "styl", "startery", "model", "effort", "rezim")

# Druhá pojistka: co vypadá jako tajemství, neodejde, ani kdyby to někdo do
# seznamu omylem přidal (stejná pravidla jako gateway/nastaveni_sync.py).
TAJNY_KLIC = re.compile(r"(token|secret|password|passwd|heslo|authorization|api[-_]?key|apikey|"
                        r"bearer|cookie|credential|private[-_]?key|session|otp|totp)", re.I)
TAJNA_HODNOTA = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{8,}|\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|\bxox[abposr]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.|\bBearer\s+[A-Za-z0-9._~+/-]{16,}"
    r"|\bAIza[0-9A-Za-z_-]{30,}|\bya29\.[0-9A-Za-z_-]{20,}|\bglpat-[A-Za-z0-9_-]{20,}"
    r"|\b(?:vxd_|ptk_(?:\d{1,9}\.)?)[a-f0-9]{24}\b|\bxi-api-key\b"
    r"|(?i:[?&#](access_token|refresh_token|id_token|token|api_?key|key|secret|password|passwd|sig|signature|auth)"
    r"=[^&#\s]{8,}))")

_LOCK = threading.RLock()
_WAKE = threading.Event()
_STARTED = False
_CHYBI = object()


class Chyba(ValueError):
    pass


def tajne(hodnota, _hloubka=0):
    """Vypadá něco v hodnotě (i vnořeně) jako heslo nebo klíč? Vrací cestu nebo ""."""
    if _hloubka > 12:
        return "příliš hluboko"
    if isinstance(hodnota, str):
        return "hodnota" if TAJNA_HODNOTA.search(hodnota) else ""
    if isinstance(hodnota, dict):
        for k, v in hodnota.items():
            if TAJNY_KLIC.search(str(k)) or TAJNA_HODNOTA.search(str(k)):
                return str(k)
            hit = tajne(v, _hloubka + 1)
            if hit:
                return f"{k}.{hit}"
        return ""
    if isinstance(hodnota, list):
        for i, v in enumerate(hodnota):
            hit = tajne(v, _hloubka + 1)
            if hit:
                return f"{i}.{hit}"
    return ""


# ── profily zařízení (počítač / telefon) ─────────────────────────────────────
def _profily_raw():
    raw = core.CONFIG.get("profily_zarizeni")
    return raw if isinstance(raw, dict) else {}


def _cisty_profil_klic(k, v):
    """Ověřená hodnota jednoho klíče profilu, nebo _CHYBI (neplatná se zahodí)."""
    if k in VOLBY:
        return v if isinstance(v, str) and v in VOLBY[k] else _CHYBI
    if k == "motiv":
        return v if isinstance(v, str) and (v == "" or MOTIV_RE.match(v)) else _CHYBI
    if k in ("stavradek", "predcitat"):
        return v if isinstance(v, bool) else _CHYBI
    if k == "upozorneni":
        if not isinstance(v, dict):
            return _CHYBI
        return {a: bool(b) for a, b in v.items() if a in UPOZORNENI_KLICE and isinstance(b, bool)}
    if k == "ladeni":
        if not isinstance(v, dict):
            return _CHYBI
        return {a: b for a, b in v.items() if a in LADENI_KLICE and isinstance(b, (int, float, bool))
                and (isinstance(b, bool) or -10 <= b <= 10)}
    return _CHYBI


def profily():
    """{"stejny", "pc": {...}, "telefon": {...}} — jen platné klíče. Motiv
    a režim počítače jsou `motiv` a `theme` z hub-config (jako dřív)."""
    raw = _profily_raw()
    out = {"stejny": raw.get("stejny", True) is not False}
    for t in TRIDY:
        src = raw.get(t) if isinstance(raw.get(t), dict) else {}
        p = {}
        for k in PROFIL_VZHLED + PROFIL_JINE:
            if k in ("motiv", "rezim") and t == "pc":
                continue
            if k in src:
                v = _cisty_profil_klic(k, src[k])
                if v is not _CHYBI:
                    p[k] = v
        out[t] = p
    out["pc"]["motiv"] = _pc_motiv()
    out["pc"]["rezim"] = core.CONFIG.get("theme") if core.CONFIG.get("theme") in ("dark", "light") else ""
    return out


def _pc_motiv():
    from . import motivy
    return str(core.CONFIG.get("motiv") or "") if "motiv" in core.CONFIG else motivy.VYCHOZI_MOTIV


def profily_stav():
    """Do /api/state: profily a u telefonu i data jeho motivu (barvy, styl),
    ať ho stránka v telefonu umí zapnout bez dalšího dotazu."""
    from . import motivy
    p = profily()
    tel = p["telefon"]
    if not p["stejny"] and "motiv" in tel and tel["motiv"] != p["pc"]["motiv"]:
        try:
            p["motiv_telefon"] = motivy.data(tel["motiv"])
        except TypeError:          # starší motivy.data bez parametru
            p["motiv_telefon"] = {"id": ""}
    return p


def uloz_profil(trida, zmena):
    """Změní klíče profilu `trida`. Motiv a režim počítače jdou do hub-config
    jako dřív (`motiv`, `theme`). Vrací nové profily."""
    if trida not in TRIDY or not isinstance(zmena, dict):
        raise Chyba("Neznámý profil.")
    updates = {}
    raw = copy.deepcopy(_profily_raw())
    prof = raw.get(trida) if isinstance(raw.get(trida), dict) else {}
    for k, v in zmena.items():
        if k not in PROFIL_VZHLED + PROFIL_JINE:
            raise Chyba(f"Neznámá volba: {k}.")
        v = _cisty_profil_klic(k, v)
        if v is _CHYBI:
            raise Chyba(f"Neplatná hodnota: {k}.")
        if trida == "pc" and k == "motiv":
            _zajisti_motiv(v)
            updates["motiv"] = v
        elif trida == "pc" and k == "rezim":
            updates["theme"] = v
        else:
            prof[k] = v
    raw[trida] = prof
    updates["profily_zarizeni"] = raw
    core.save_config(updates)
    wake()
    return profily_stav()


def nastav_stejny(stejny):
    """„Stejný vzhled všude“. Při vypnutí dostane telefon kopii vzhledu
    počítače (ať začne z toho, co člověk zná), pokud vlastní ještě nemá."""
    raw = copy.deepcopy(_profily_raw())
    raw["stejny"] = bool(stejny)
    if not stejny:
        tel = raw.get("telefon") if isinstance(raw.get("telefon"), dict) else {}
        pc = profily()["pc"]
        for k in PROFIL_VZHLED:
            if k not in tel and k in pc:
                tel[k] = pc[k]
        raw["telefon"] = tel
    core.save_config({"profily_zarizeni": raw})
    wake()
    return profily_stav()


def _zajisti_motiv(mid):
    """Motiv z jiného počítače tu nemusí být nainstalovaný — zkusit ho stáhnout
    z Aladin Marketu na pozadí. Když to nejde, zůstane výchozí vzhled."""
    if not mid:
        return
    from . import motivy
    if motivy._kde(mid):
        return

    def stahni():
        try:
            from . import market
            out = market.instaluj("motivy", mid)
            core.log(f"synchronizace: motiv {mid} " + ("stažen" if out.get("ok") else str(out.get("message"))))
            _oznam_zmenu()
        except Exception as exc:          # síť, katalog… — nesmí nic shodit
            core.log_error(f"synchronizace: motiv {mid}", exc)
    if not core.TEST_MODE:
        threading.Thread(target=stahni, daemon=True).start()


# ── co se synchronizuje: tabulka klíčů ───────────────────────────────────────
def _prizp():
    from . import prizpusobeni
    return prizpusobeni


OSOBNI = ("o_mne", "jak_odpovidat", "osloveni", "delka", "jazyk", "pokyny_zapnute", "veta", "rychle")
PANEL_KLICE = ("projekty", "obsidian", "terminal")
NOVY_CHAT_RE = re.compile(r"^[a-z0-9_-]{0,40}$")


def _staticke():
    """{klíč: (skupina, výchozí)} — klíče, které jsou vždycky."""
    out = {"vzhled.stejny": ("vzhled", True), "vzhled.akcent": ("vzhled", "")}
    from . import motivy
    for k in PROFIL_VZHLED:
        out[f"vzhled.pc.{k}"] = ("vzhled", {"motiv": motivy.VYCHOZI_MOTIV, "stavradek": False}.get(k, ""))
    vych = _prizp().VYCHOZI
    for k in OSOBNI:
        out[f"osobni.{k}"] = ("osobni", vych[k])
    out.update({"panel.panel": ("panel", {}), "panel.newtab": ("panel", {}),
                "panel.archiv": ("panel", False), "panel.novy_chat_agent": ("panel", ""),
                "hlas.hlas": ("hlas", {})})
    pp = _pravy()
    if pp:
        out["panel.pravy"] = ("panel", pp.normalizuj({}))
    return out


def _pravy():
    """Panel vpravo (hub/pravy_panel.py) — ve starší verzi appky není."""
    try:
        from . import pravy_panel
        return pravy_panel
    except ImportError:
        return None


def _hlas_cti():
    try:
        from . import eleven
        cfg = eleven._load()
    except Exception:
        return {}
    out = {}
    if re.fullmatch(r"[A-Za-z0-9]{8,40}", str(cfg.get("voice_id") or "")):
        out["voice_id"] = str(cfg["voice_id"])
        out["voice_name"] = str(cfg.get("voice_name") or "")[:100]
    if re.fullmatch(r"[a-z0-9_]{1,60}", str(cfg.get("model_id") or "")):
        out["model_id"] = str(cfg["model_id"])
    return out


def _agent_cisty(a):
    out = {}
    for k in AGENT_POLE:
        v = a.get(k)
        if k == "startery":
            out[k] = [str(s)[:200] for s in (v or []) if isinstance(s, str)][:6]
        else:
            out[k] = str(v or "")
    return out


def _bool_dict(v, klice):
    return {k: bool(x) for k, x in (v or {}).items() if k in klice and isinstance(x, bool)} if isinstance(v, dict) else {}


def snimek(skupiny=None, filtr=True):
    """Hodnoty všech synchronizovaných klíčů tady a teď: {klíč: hodnota}.
    `skupiny` = které (None = všechny). Tajné hodnoty se vynechají
    (`filtr=False` jen kvůli seznamu, co se kvůli tomu neposlalo)."""
    sk = set(SKUPINY if skupiny is None else skupiny)
    out = {}
    if "vzhled" in sk:
        p = profily()
        out["vzhled.stejny"] = p["stejny"]
        out["vzhled.akcent"] = _prizp().nacti().get("akcent") or ""
        for k in PROFIL_VZHLED:
            out[f"vzhled.pc.{k}"] = p["pc"].get(k, _staticke()[f"vzhled.pc.{k}"][1])
            if k in p["telefon"]:
                out[f"vzhled.telefon.{k}"] = p["telefon"][k]
    if "osobni" in sk:
        n = _prizp().nacti()
        for k in OSOBNI:
            out[f"osobni.{k}"] = n[k]
    if "panel" in sk:
        out["panel.panel"] = _bool_dict(core.CONFIG.get("panel"), PANEL_KLICE)
        nt = core.CONFIG.get("newtab")
        out["panel.newtab"] = {k: v for k, v in nt.items() if isinstance(v, bool) and re.fullmatch(r"[a-z0-9_-]{1,40}", str(k))} \
            if isinstance(nt, dict) else {}
        out["panel.archiv"] = bool(core.CONFIG.get("show_archived"))
        nca = str(core.CONFIG.get("novy_chat_agent") or "")
        out["panel.novy_chat_agent"] = nca if NOVY_CHAT_RE.match(nca) else ""
        if _pravy():
            out["panel.pravy"] = _pravy().nacti()
    if "hlas" in sk:
        out["hlas.hlas"] = _hlas_cti()
        p = profily()
        for t in TRIDY:
            for k in ("predcitat", "ladeni"):
                if k in p[t]:
                    out[f"hlas.{t}.{k}"] = p[t][k]
    if "upozorneni" in sk:
        p = profily()
        for t in TRIDY:
            if "upozorneni" in p[t]:
                out[f"upozorneni.{t}"] = p[t]["upozorneni"]
    if "agenti" in sk:
        try:
            from . import postavy
            for a in postavy._nacti():
                out[f"agenti.{a['id']}"] = _agent_cisty(a)
        except Exception as exc:
            core.log_error("synchronizace: agenti", exc)
    return {k: v for k, v in out.items() if not (filtr and tajne(v))}


def skupina(klic):
    return klic.split(".", 1)[0]


def je_vychozi(snim):
    """Je nastavení tady nedotčené (čerstvá instalace)? Pak se při prvním
    přihlášení nemá na co ptát — stáhne se ze serveru."""
    stat = _staticke()
    for k, v in snim.items():
        if k in stat:
            if v != stat[k][1]:
                return False
        elif k.startswith("agenti.") or v not in (False, "", {}, [], None):
            return False          # agent nebo vlastní volba zařízení = něco si nastavil
        # Prázdné volby zařízení (předčítání vypnuté…) zapíše okno samo, i když
        # na nic nikdo nesáhl — za „vlastní nastavení“ se nepočítají.
    return True


def _aplikuj(zmeny):
    """Zapíše hodnoty ze serveru. Každá se znovu ověří — server může poslat
    jen to, co je v seznamu, a jen v platném tvaru. Vrací počet použitých."""
    if not zmeny:
        return 0
    stat = _staticke()
    cfg = {}
    raw_prof = copy.deepcopy(_profily_raw())
    prof_zmena = False
    osobni = {}
    hlas = None
    agenti = {}
    pouzito = 0
    for klic, v in zmeny.items():
        casti = klic.split(".")
        g = casti[0]
        if tajne(v):
            core.log(f"synchronizace: {klic} vypadá jako tajný údaj — nepoužito")
            continue
        if klic == "vzhled.stejny":
            if isinstance(v, bool):
                raw_prof["stejny"], prof_zmena = v, True
                pouzito += 1
        elif klic == "vzhled.akcent":
            if isinstance(v, str) and (v == "" or re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
                osobni["akcent"] = v
        elif g in ("vzhled", "hlas", "upozorneni") and len(casti) >= 2 and casti[1] in TRIDY:
            t = casti[1]
            k = casti[2] if len(casti) == 3 else ("upozorneni" if g == "upozorneni" else "")
            if g == "vzhled" and k not in PROFIL_VZHLED or g == "hlas" and k not in ("predcitat", "ladeni") \
                    or g == "upozorneni" and len(casti) != 2:
                continue
            if v is None:
                continue
            ok = _cisty_profil_klic(k, v)
            if ok is _CHYBI:
                continue
            if t == "pc" and k == "motiv":
                _zajisti_motiv(ok)
                cfg["motiv"] = ok
            elif t == "pc" and k == "rezim":
                cfg["theme"] = ok
            else:
                p = raw_prof.get(t) if isinstance(raw_prof.get(t), dict) else {}
                p[k] = ok
                raw_prof[t], prof_zmena = p, True
            pouzito += 1
        elif g == "osobni" and len(casti) == 2 and casti[1] in OSOBNI:
            osobni[casti[1]] = v if v is not None else stat[klic][1]
        elif klic == "panel.panel":
            cfg["panel"] = {**(core.CONFIG.get("panel") or {}), **_bool_dict(v, PANEL_KLICE)}
            pouzito += 1
        elif klic == "panel.newtab" and isinstance(v, dict):
            cfg["newtab"] = {k: x for k, x in v.items() if isinstance(x, bool) and re.fullmatch(r"[a-z0-9_-]{1,40}", str(k))}
            pouzito += 1
        elif klic == "panel.archiv" and isinstance(v, bool):
            cfg["show_archived"] = v
            pouzito += 1
        elif klic == "panel.novy_chat_agent" and isinstance(v, str) and NOVY_CHAT_RE.match(v):
            cfg["novy_chat_agent"] = v
            pouzito += 1
        elif klic == "panel.pravy" and isinstance(v, dict) and _pravy():
            try:
                cfg["pravy_panel"] = _pravy().normalizuj(v)
                pouzito += 1
            except (ValueError, TypeError) as exc:
                core.log(f"synchronizace: panel vpravo nepoužit ({exc})")
        elif klic == "hlas.hlas" and isinstance(v, dict):
            hlas = v
        elif g == "agenti" and len(casti) == 2 and AGENT_RE.match(casti[1]):
            agenti[casti[1]] = v if isinstance(v, dict) else None
    if osobni:
        try:
            n = _prizp().normalizuj(osobni, _prizp().nacti())
            cfg["prizpusobeni"] = n
            pouzito += len(osobni)
        except ValueError as exc:
            core.log(f"synchronizace: přizpůsobení nepoužito ({exc})")
    if prof_zmena:
        cfg["profily_zarizeni"] = raw_prof
    if cfg:
        core.save_config(cfg)
    if hlas is not None:
        pouzito += _aplikuj_hlas(hlas)
    if agenti:
        pouzito += _aplikuj_agenty(agenti)
    return pouzito


def _aplikuj_hlas(v):
    vid, model = str(v.get("voice_id") or ""), str(v.get("model_id") or "")
    if vid and not re.fullmatch(r"[A-Za-z0-9]{8,40}", vid) or model and not re.fullmatch(r"[a-z0-9_]{1,60}", model):
        return 0
    try:
        from . import eleven
        cfg = eleven._load()
        if vid:
            cfg["voice_id"], cfg["voice_name"] = vid, " ".join(str(v.get("voice_name") or "").split())[:100]
        if model:
            cfg["model_id"] = model
        if not vid and not model:
            return 0
        eleven._write(cfg)          # klíč (api_key) zůstává, jak byl
        eleven._cache.clear()
        return 1
    except Exception as exc:
        core.log_error("synchronizace: hlas", exc)
        return 0


def _aplikuj_agenty(agenti):
    """Agent ze serveru: založí nebo upraví (stejné id na všech zařízeních),
    `None` = smazaný jinde. U smazaného zůstane na disku jeho paměť a podklady
    (vrátí je obnova z historie); plány se zruší jako při ručním smazání."""
    from . import postavy
    hotovo, smazane = 0, []
    with postavy._LOCK:
        seznam = postavy._nacti()
        for aid, v in agenti.items():
            stary = next((a for a in seznam if a["id"] == aid), None)
            if v is None:
                if stary:
                    seznam = [a for a in seznam if a["id"] != aid]
                    smazane.append(aid)
                    hotovo += 1
                continue
            data = {k: v.get(k) for k in AGENT_POLE}
            data["startery"] = data["startery"] if isinstance(data["startery"], list) else []
            # Složka a napojení jsou na každém počítači jiné — zůstanou místní.
            data["slozka"] = (stary or {}).get("slozka", "")
            data["napojeni"] = (stary or {}).get("napojeni")
            data["pamet"] = (stary or {}).get("pamet", True)
            try:
                a = postavy._cisty(data, stary)
            except (ValueError, OSError) as exc:
                core.log(f"synchronizace: agent {aid} nepoužit ({exc})")
                continue
            if stary:
                seznam = [a if x["id"] == aid else x for x in seznam]
            else:
                if len(seznam) >= postavy.MAX_AGENTU:
                    continue
                a.update({"id": aid, "vytvoreno": int(time.time()), "pouzito": 0})
                seznam.append(a)
            hotovo += 1
        if hotovo:
            postavy._uloz(seznam)
    if smazane:
        try:
            from . import naplanovane
            for u in naplanovane.seznam():
                if u.get("postava") in smazane:
                    naplanovane.smaz(u["id"])
        except Exception as exc:
            core.log_error("synchronizace: plány smazaného agenta", exc)
    return hotovo


# ── stav synchronizace (místní soubor) ───────────────────────────────────────
def _soubor():
    return os.path.join(core.CLAUDE_DIR, "hub-synchronizace.json")


def _vychozi_stav():
    return {"schema": SCHEMA, "zapnuto": None, "skupiny": {g: True for g in SKUPINY}, "ucet": "",
            "zaklad": {}, "casy": {}, "rev": 0, "posun": 0.0, "naposledy": 0, "chyba": "",
            "rozhodnout": False, "prvni_hotovo": "", "zmena": 0, "server_rev": 0, "server_zmeneno": 0,
            "server_zarizeni": "", "vynechano": []}


def _nacti_stav():
    try:
        with open(_soubor(), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    out = _vychozi_stav()
    if isinstance(st, dict) and st.get("schema") == SCHEMA:
        out.update({k: v for k, v in st.items() if k in out})
    if not isinstance(out["skupiny"], dict):
        out["skupiny"] = {g: True for g in SKUPINY}
    for g in SKUPINY:
        out["skupiny"].setdefault(g, True)
    return out


def _uloz_stav(st):
    os.makedirs(core.CLAUDE_DIR, exist_ok=True)
    tmp = f"{_soubor()}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _soubor())


def _oznam_zmenu():
    """Okno si podle počítadla pozná, že má znovu načíst stav (synchronizace.js)."""
    with _LOCK:
        st = _nacti_stav()
        st["zmena"] = int(st.get("zmena") or 0) + 1
        _uloz_stav(st)


# ── spojení se serverem ──────────────────────────────────────────────────────
def _prostor():
    return core.on_gateway()


def _test_server():
    """Zkušební hub (--test) nesmí sahat na opravdový server: jen na ten, který
    mu test výslovně dá (HUB_SYNC_SERVER + HUB_SYNC_TOKEN, lokální brána)."""
    return os.environ.get("HUB_SYNC_SERVER", "").rstrip("/"), os.environ.get("HUB_SYNC_TOKEN", "")


def ucet():
    """Kdo je přihlášený: "adresa#id" nebo "" (nepřihlášeno)."""
    if _prostor():
        u = core.CONFIG.get("gateway_user") or {}
        return "prostor#%s" % (u.get("id") or u.get("email") or "") if os.environ.get("HUB_POCITAC_TOKEN") else ""
    if core.TEST_MODE:
        base, token = _test_server()
        return f"{base}#test" if base and token else ""
    from . import account
    base, token = account._base(), core.CONFIG.get("gw_token") or ""
    if not base or not token:
        return ""
    u = core.CONFIG.get("gw_user") or {}
    return f"{base}#{u.get('id') or u.get('email') or ''}"


def _volat(cesta, payload=None):
    """(data, chyba, kód) — dotaz na bránu tokenem zařízení, v prostoru žetonem."""
    if _prostor() or core.TEST_MODE:
        if _prostor():
            base, hlavicka = os.environ.get("HUB_POCITAC_URL", "").rstrip("/"), \
                {"X-Hub-Pocitac": os.environ.get("HUB_POCITAC_TOKEN", "")}
        else:
            base, token = _test_server()
            hlavicka = {"Authorization": "Bearer " + token}
        if not base:
            return None, "Server není nastavený.", 0
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(base + cesta, data=data, headers={
            "Accept": "application/json", "User-Agent": "claude-code-hub", **hlavicka,
            **({"Content-Type": "application/json"} if data is not None else {})})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=15) as res:
                return json.loads(res.read().decode("utf-8") or "{}"), "", 200
        except urllib.error.HTTPError as exc:
            try:
                d = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                d = {}
            return None, d.get("error") or f"Server odpověděl {exc.code}.", exc.code
        except (OSError, ValueError) as exc:
            return None, f"Server teď neodpovídá ({exc}).", 0
    from . import account
    token = core.CONFIG.get("gw_token") or ""
    data, err, druh = account._call(cesta, token=token, payload=payload, timeout=15)
    kod = 200 if data is not None else (401 if druh == account.AUTH else 0)
    return data, err, kod


def _zarizeni_jmeno():
    if _prostor():
        return "Telefon / server"
    return (str(core.CONFIG.get("muj_jmeno") or "") or socket.gethostname())[:60]


# ── synchronizace ────────────────────────────────────────────────────────────
def zapnuto(st=None):
    st = st or _nacti_stav()
    if st.get("zapnuto") is not None:
        return bool(st["zapnuto"])
    # Výchozí: na počítači zapnuto, jakmile je appka přihlášená. Prostor se
    # přidá sám, až na serveru nějaké nastavení je (zapnul ho počítač).
    return True


def _aktivni_skupiny(st):
    return [g for g in SKUPINY if st["skupiny"].get(g, True)]


def _v_skupinach(klic, skupiny):
    return skupina(klic) in skupiny


def _rozdil_mistni(st, mistni, ted):
    """Co se tu změnilo od posledně (proti `zaklad`) dostane čas `ted`.
    Agent, který tu byl a už není, je smazaný (None)."""
    zaklad = st["zaklad"]
    for k, v in mistni.items():
        if k in zaklad and zaklad[k] != v:
            st["casy"][k] = ted
        elif k not in zaklad:
            st["casy"].setdefault(k, ted)
    for k in list(zaklad):
        if k.startswith("agenti.") and k not in mistni and zaklad[k] is not None \
                and _v_skupinach(k, _aktivni_skupiny(st)):
            mistni[k] = None
            if st["casy"].get(k, 0) < ted and zaklad[k] is not None:
                st["casy"][k] = ted
    return mistni


def _sloucit_hodnoty(klic, mistni, server):
    """„Sloučit“: co je jen na jedné straně, zůstane; kde se liší, platí server,
    jen rychlé zprávy se spojí a výchozí hodnota ustoupí nastavené."""
    stat = _staticke()
    if klic == "osobni.rychle" and isinstance(mistni, list) and isinstance(server, list):
        vidno, out = set(), []
        for r in server + mistni:
            t = (r or {}).get("text") if isinstance(r, dict) else None
            if t and t not in vidno:
                vidno.add(t)
                out.append(r)
        return out[:_prizp().MAX_RYCHLE]
    if klic in stat and server == stat[klic][1] and mistni != stat[klic][1]:
        return mistni
    return server


def _server_data(odpoved, skupiny):
    data = odpoved.get("data") if isinstance(odpoved.get("data"), dict) else {}
    return {k: p for k, p in data.items() if isinstance(p, dict) and _v_skupinach(k, skupiny)}


def _nahrat(st, zmeny, hromadne=False):
    """Pošle změny. Vrací (ok, chyba, kód)."""
    if not zmeny:
        return True, "", 200
    data, err, kod = _volat("/gw/nastaveni", {"zmeny": zmeny, "rev": st["rev"], "zarizeni": _zarizeni_jmeno(),
                                              "hromadne": hromadne})
    if kod == 200 and data and data.get("ok"):
        st["rev"] = int(data.get("rev") or st["rev"])
        return True, "", 200
    if data and data.get("konflikt"):
        return False, "", 409
    return False, err or (data or {}).get("error") or "", kod


def sync(rucne=False, volba=None):
    """Jedno kolo: zjistí změny tady i na serveru, sloučí a pošle. Vrací stav().

    `volba` = odpověď na první otázku ("stahnout" | "nahrat" | "sloucit")."""
    with _LOCK:
        st = _nacti_stav()
        kdo = ucet()
        if not kdo:
            return stav()
        if not zapnuto(st) and not volba:
            return stav()
        if st["ucet"] != kdo:
            # Jiný účet nebo server: dosavadní „společné“ už neplatí.
            st.update(ucet=kdo, zaklad={}, casy={}, rev=0, rozhodnout=False, prvni_hotovo="")
        skupiny = _aktivni_skupiny(st)
        for pokus in range(3):
            odp, err, kod = _volat("/gw/nastaveni")
            if not odp or kod != 200:
                st["chyba"] = err or "Server teď neodpovídá."
                _uloz_stav(st)
                return stav()
            posun = float(odp.get("cas") or time.time()) - time.time()
            st["posun"] = posun
            ted = time.time() + posun
            server = _server_data(odp, skupiny)
            srev = int(odp.get("rev") or 0)
            st.update(server_rev=srev, server_zmeneno=odp.get("zmeneno") or 0,
                      server_zarizeni=odp.get("zarizeni") or "")
            mistni = snimek(skupiny)
            vynechano = [k for k in snimek(skupiny, filtr=False) if k not in mistni]
            st["vynechano"] = vynechano[:20]
            prvni = st["prvni_hotovo"] != kdo
            if prvni:
                hodnoty_serveru = {k: p.get("v") for k, p in server.items() if p.get("v") is not None}
                if not hodnoty_serveru:
                    if _prostor():
                        # Prostor sám od sebe nic nenahrává — čeká, až nastavení pošle počítač.
                        st["chyba"] = ""
                        _uloz_stav(st)
                        return stav()
                    volba = volba or "nahrat"
                elif not volba:
                    stejne = all(mistni.get(k) == v for k, v in hodnoty_serveru.items()) and \
                        all(k in hodnoty_serveru for k in mistni)
                    if _prostor() or je_vychozi(mistni) or stejne:
                        volba = "stahnout"
                    else:
                        st["rozhodnout"] = True
                        st["rev"] = srev
                        st["chyba"] = ""
                        _uloz_stav(st)
                        return stav()
                hotovo = _prvni(st, volba, mistni, server, srev, ted)
                if hotovo == "konflikt":
                    continue
                if hotovo:
                    st["chyba"] = hotovo
                    _uloz_stav(st)
                    return stav()
                st.update(prvni_hotovo=kdo, rozhodnout=False, chyba="", naposledy=time.time())
                _uloz_stav(st)
                return stav()
            # Běžné kolo: last-write-wins podle času změny.
            mistni = _rozdil_mistni(st, mistni, ted)
            nahoru, dolu, zaklad = {}, {}, dict(st["zaklad"])
            for k in set(mistni) | set(server):
                lv = mistni.get(k, _CHYBI)
                sp = server.get(k)
                sv = sp.get("v") if sp else _CHYBI
                if lv is _CHYBI and sv is _CHYBI:
                    continue
                if lv == sv:
                    zaklad[k] = lv
                    continue
                zak = st["zaklad"].get(k, _CHYBI)
                lzmena = lv is not _CHYBI and lv != zak
                szmena = sv is not _CHYBI and sv != zak
                if lzmena and szmena:
                    tady = st["casy"].get(k, 0) >= float(sp.get("t") or 0)
                elif lzmena:
                    tady = True
                elif szmena:
                    tady = False
                else:
                    continue
                if tady:
                    if lv is _CHYBI:
                        continue
                    nahoru[k] = {"v": lv, "t": st["casy"].get(k) or ted}
                    zaklad[k] = lv
                else:
                    if sv is None and lv is _CHYBI:
                        zaklad[k] = None
                        continue
                    dolu[k] = sv
                    zaklad[k] = sv
                    st["casy"][k] = float(sp.get("t") or ted)
            st["rev"] = srev           # sloučeno proti tomu, co je na serveru teď
            ok, err, kod = _nahrat(st, nahoru)
            if not ok and kod == 409:
                continue               # mezitím zapsal někdo jiný — znovu od čtení
            if not ok:
                st["chyba"] = err or "Nastavení se nepodařilo poslat."
                _uloz_stav(st)
                return stav()
            if dolu and _aplikuj(dolu):
                # Základ zůstává hodnota ze serveru: kdyby se tu při zápisu
                # očistila na jinou, příští kolo ji pozná jako místní změnu
                # a pošle očištěnou — obě strany se tak srovnají.
                st["zmena"] = int(st.get("zmena") or 0) + 1
            st.update(zaklad=zaklad, chyba="", naposledy=time.time())
            _uloz_stav(st)
            return stav()
        st["chyba"] = "Nastavení se na serveru pořád mění — zkusím to za chvíli."
        _uloz_stav(st)
        return stav()


def _prvni(st, volba, mistni, server, srev, ted):
    """První synchronizace s účtem. Vrací "" (hotovo), "konflikt" nebo chybu."""
    if volba not in ("stahnout", "nahrat", "sloucit"):
        return "Neznámá volba."
    st["rev"] = srev
    hodnoty = {k: p.get("v") for k, p in server.items()}
    nahoru, dolu = {}, {}
    if volba == "stahnout":
        dolu = {k: v for k, v in hodnoty.items() if v is not None and mistni.get(k, _CHYBI) != v}
        # Co je jen tady (agent navíc), zůstane a pošle se — nic se nemaže.
        nahoru = {k: {"v": v, "t": ted} for k, v in mistni.items() if k not in hodnoty and k.startswith("agenti.")}
    elif volba == "nahrat":
        nahoru = {k: {"v": v, "t": ted} for k, v in mistni.items() if hodnoty.get(k, _CHYBI) != v}
    else:
        for k in set(mistni) | set(hodnoty):
            lv, sv = mistni.get(k, _CHYBI), hodnoty.get(k, _CHYBI)
            if sv is _CHYBI or sv is None and k.startswith("agenti."):
                if lv is not _CHYBI:
                    nahoru[k] = {"v": lv, "t": ted}
                continue
            if lv is _CHYBI:
                if sv is not None:
                    dolu[k] = sv
                continue
            if lv == sv:
                continue
            v = _sloucit_hodnoty(k, lv, sv)
            if v != sv:
                nahoru[k] = {"v": v, "t": ted}
            if v != lv:
                dolu[k] = v
    ok, err, kod = _nahrat(st, nahoru, hromadne=volba != "stahnout")
    if not ok:
        return "konflikt" if kod == 409 else (err or "Nastavení se nepodařilo poslat.")
    if dolu and _aplikuj(dolu):
        st["zmena"] = int(st.get("zmena") or 0) + 1
    po = snimek(_aktivni_skupiny(st))
    st["zaklad"] = dict(po)
    st["casy"] = {k: ted for k in po}
    # Co se stáhlo, má v základu hodnotu ze serveru (viz sync, očištěné hodnoty).
    st["zaklad"].update(dolu)
    for k, v in hodnoty.items():
        if v is None and k not in po:
            st["zaklad"][k] = None
    return ""


# ── pro okno ─────────────────────────────────────────────────────────────────
def stav():
    st = _nacti_stav()
    kdo = ucet()
    return {"ok": True, "zapnuto": zapnuto(st), "prihlaseno": bool(kdo), "prostor": _prostor(),
            "test": core.TEST_MODE and not kdo,
            "rozhodnout": bool(st["rozhodnout"]) and st["ucet"] == kdo, "naposledy": st["naposledy"],
            "chyba": st["chyba"], "zmena": int(st.get("zmena") or 0),
            "skupiny": [{"id": g, "nazev": SKUPINY[g][0], "popis": SKUPINY[g][1], "zapnuto": st["skupiny"].get(g, True)}
                        for g in SKUPINY],
            "server": {"rev": st.get("server_rev") or 0, "zmeneno": st.get("server_zmeneno") or 0,
                       "zarizeni": st.get("server_zarizeni") or ""},
            "vynechano": st.get("vynechano") or [],
            "zarizeni": _zarizeni_jmeno()}


def nastav(zapnout=None, skupiny=None):
    with _LOCK:
        st = _nacti_stav()
        if zapnout is not None:
            st["zapnuto"] = bool(zapnout)
            if zapnout:
                st["chyba"] = ""
        if isinstance(skupiny, dict):
            for g, v in skupiny.items():
                if g in SKUPINY:
                    st["skupiny"][g] = bool(v)
                    if v:
                        # Znovu zapnutá skupina: hodnoty mezitím mohly utéct
                        # oběma směry — vezme se novější podle serveru.
                        for k in [k for k in st["zaklad"] if skupina(k) == g]:
                            st["zaklad"].pop(k, None)
                            st["casy"].pop(k, None)
        _uloz_stav(st)
    wake()
    return stav()


def historie():
    data, err, kod = _volat("/gw/nastaveni/historie")
    if not data or kod != 200:
        return {"ok": False, "error": err or "Historie teď není k dispozici."}
    return {"ok": True, "historie": data.get("historie") or []}


def obnovit(rev_id):
    data, err, kod = _volat("/gw/nastaveni/obnovit", {"id": int(rev_id), "zarizeni": _zarizeni_jmeno()})
    if not data or kod != 200:
        return {"ok": False, "error": err or "Obnova se nepovedla."}
    return sync(rucne=True)


def smazat_ze_serveru():
    data, err, kod = _volat("/gw/nastaveni/smazat", {})
    if not data or kod != 200:
        return {"ok": False, "error": err or "Smazání se nepovedlo."}
    with _LOCK:
        st = _nacti_stav()
        st.update(zapnuto=False, zaklad={}, casy={}, rev=0, prvni_hotovo="", rozhodnout=False)
        _uloz_stav(st)
    return stav()


# ── na pozadí ────────────────────────────────────────────────────────────────
def wake():
    _WAKE.set()


def start():
    global _STARTED
    if _STARTED:
        return
    if core.TEST_MODE and not all(_test_server()):
        return
    _STARTED = True
    threading.Thread(target=_smycka, daemon=True, name="synchronizace").start()


def _smycka():
    _WAKE.wait(20)                       # start hubu má přednost
    posledni_server = 0.0
    posledni_ucet = None
    while True:
        _WAKE.clear()
        try:
            st = _nacti_stav()
            kdo = ucet()
            if kdo and zapnuto(st):
                zmena = kdo != posledni_ucet
                if not zmena and st["prvni_hotovo"] == kdo:
                    sk = _aktivni_skupiny(st)
                    ted = snimek(sk)
                    zmena = any(st["zaklad"].get(k, _CHYBI) != v for k, v in ted.items())
                if zmena or time.time() - posledni_server >= SERVER_KAZDYCH:
                    if not st["rozhodnout"] or kdo != st["ucet"]:
                        sync()
                    posledni_server = time.time()
            posledni_ucet = kdo
        except Exception as exc:          # synchronizace nesmí nikdy shodit hub
            core.log_error("synchronizace", exc)
        _WAKE.wait(INTERVAL)
