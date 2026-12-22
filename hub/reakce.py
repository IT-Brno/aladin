"""
Reakce na zprávy v chatu (👍 ❤️ 😂 …) jako ve WhatsAppu — a zpětná vazba pro Clauda.

* Každý člověk má u zprávy nejvýš jednu reakci; stejná podruhé ji zruší.
* Zpráva se pozná podle `rid` = uuid řádku v přepisu (cteni._bloky_z), takže
  reakce přežije restart i větev chatu. Text zprávy se vždycky bere z přepisu,
  nikdy od toho, kdo reaguje — do kontextu Clauda tak nejde nic podstrčit.
* Soubor ~/.claude/hub-reakce.json leží u majitele chatu. Čte a píše ho hub,
  u sdílených chatů i brána (reakce kolegů, i když majitelův prostor spí),
  a mezi počítačem a serverem ho slévá zrcadlo (`zmeny_od` / `slij`).
* Claude se reakce dozví dvakrát: hned s další zprávou (tools/reakce_hook.py)
  a v nových chatech jako výběr toho, co se majiteli líbilo a co ne (`pokyn`).

Záznam: {"n": pořadí změny, "r": {rid: {"chat", "co": "say"|"me", "text", "n",
"lide": {klíč: [emoji, čas, jméno]}}}}. Klíč "" je majitel, kolega "u<id>";
prázdné emoji = zrušená reakce (musí zůstat, ať ji slévání nevrátí zpátky).
"""
import json
import mmap
import os
import re
import threading
import time
from contextlib import contextmanager

try:
    import fcntl
except ImportError:                       # Windows: jediný zapisovatel je hub
    fcntl = None

SOUBOR = "hub-reakce.json"
RID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:#\d{1,3})?$")
CHAT = re.compile(r"^[0-9A-Za-z_-]{8,80}$")
KLIC = re.compile(r"^(?:u\d{1,12})?$")
MAX_TEXT = 220
MAX_ZPRAV = 3000                          # starší reakce se zahodí
MAX_DAVKA = 500                           # změn v jednom slévání
MAX_SOUBOR = 8 * 1024 * 1024

DOBRE = set("👍❤🔥🎉👏🙏😍🥰💯🤩💪✅😎🤝🥳👌")
SPATNE = set("👎😡😢😞🤬💩❌🙄😠😕🤦")

_LOCK = threading.RLock()


def soubor(claude_dir=None):
    if claude_dir is None:
        from . import core
        claude_dir = core.CLAUDE_DIR
    return os.path.join(claude_dir, SOUBOR)


def emoji_ok(e):
    """Jen obrázek, žádný text: reakce se ukazuje lidem a jde i Claudovi."""
    return (isinstance(e, str) and 0 < len(e) <= 12
            and all(ord(z) > 0x20ff or z in "\u200d\u00a9\u00ae" for z in e)
            and not any(z.isalnum() or z.isspace() for z in e))


def _jmeno(j):
    return re.sub(r"[\x00-\x1f\x7f\[\]<>\"„“]", " ", str(j or "")).strip()[:60]


# ── soubor ───────────────────────────────────────────────────────────────────
def _nacti(cesta):
    prazdno = {"n": 0, "r": {}}
    try:
        # Bez následování odkazu: brána čte z domova, kde si odkaz může založit prostor.
        fd = os.open(cesta, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as fh:
            data = json.loads(fh.read(MAX_SOUBOR + 1).decode("utf-8"))
    except (OSError, ValueError):
        return prazdno
    if not isinstance(data, dict) or not isinstance(data.get("r"), dict):
        return prazdno
    out = {"n": int(data["n"]) if isinstance(data.get("n"), int) else 0, "r": {}}
    for rid, z in data["r"].items():
        z = _zaznam(rid, z)
        if z:
            out["r"][rid] = z
    return out


_PAMET = {}                               # cesta → ((mtime, velikost, inode), data)


def _nacti_rychle(cesta):
    """Jen ke čtení: okno se ptá i několikrát za vteřinu, soubor se rozebírá jen po změně."""
    try:
        st = os.lstat(cesta)
    except OSError:
        return {"n": 0, "r": {}}
    otisk = (st.st_mtime_ns, st.st_size, st.st_ino)
    mam = _PAMET.get(cesta)
    if not mam or mam[0] != otisk:
        if len(_PAMET) > 200:
            _PAMET.clear()
        mam = _PAMET[cesta] = (otisk, _nacti(cesta))
    return mam[1]


def _zaznam(rid, z):
    """Zkontrolovaný záznam zprávy, nebo None."""
    if not isinstance(rid, str) or not RID.fullmatch(rid) or not isinstance(z, dict):
        return None
    chat = z.get("chat")
    if not isinstance(chat, str) or not CHAT.fullmatch(chat) or not isinstance(z.get("lide"), dict):
        return None
    lide = {}
    for k, v in list(z["lide"].items())[:200]:
        if (isinstance(k, str) and KLIC.fullmatch(k) and isinstance(v, list) and len(v) == 3
                and (v[0] == "" or emoji_ok(v[0])) and isinstance(v[1], (int, float))):
            lide[k] = [v[0], v[1], _jmeno(v[2])]
    return {"chat": chat, "co": "me" if z.get("co") == "me" else "say", "text": str(z.get("text") or "")[:MAX_TEXT],
            "n": z["n"] if isinstance(z.get("n"), int) else 0, "lide": lide}


@contextmanager
def _zamek(cesta):
    with _LOCK:
        if fcntl is None:
            yield
            return
        os.makedirs(os.path.dirname(cesta), exist_ok=True)
        fd = os.open(cesta + ".lock", os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def _uloz(cesta, data):
    if len(data["r"]) > MAX_ZPRAV:
        drzet = sorted(data["r"].items(), key=lambda x: -x[1]["n"])[:MAX_ZPRAV]
        data["r"] = dict(drzet)
    tmp = "%s.%d.tmp" % (cesta, os.getpid())
    with _novy_soubor(tmp) as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, cesta)


def _novy_soubor(tmp):
    try:
        os.unlink(tmp)
    except OSError:
        pass
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8")


def _dalsi(data):
    """Pořadí změny: roste i mezi různými počítači, ať se dá ptát „co je nového od“."""
    data["n"] = max(int(data["n"]) + 1, time.time_ns() // 1000)
    return data["n"]


# ── zpráva v přepisu ─────────────────────────────────────────────────────────
def zprava(prepis, rid):
    """(druh, text) zprávy `rid` z přepisu, nebo None. Přepis může mít stovky MB,
    proto se hledá přímo v bajtech a rozebere se jen ten jeden řádek."""
    from . import cteni
    uid = rid.split("#")[0]
    znak = b'"uuid":"' + uid.encode("ascii") + b'"'
    try:
        with open(prepis, "rb") as fh:
            if not os.fstat(fh.fileno()).st_size:
                return None
            with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                i = mm.rfind(znak)
                if i < 0:
                    return None
                konec = mm.find(b"\n", i)
                radek = mm[mm.rfind(b"\n", 0, i) + 1:konec if konec >= 0 else len(mm)]
    except (OSError, ValueError):
        return None
    for b in cteni.bloky_radku(prepis, radek):
        if b.get("rid") == rid:
            return b["kind"], " ".join(str(b.get("text") or "").split())[:MAX_TEXT]
    return None


# ── změny a čtení ────────────────────────────────────────────────────────────
def nastav(chat, rid, emoji, prepis, klic="", jmeno="", claude_dir=None):
    """Nastaví (nebo prázdným `emoji` zruší) reakci jednoho člověka."""
    chat, rid, emoji = str(chat or ""), str(rid or ""), str(emoji or "")
    if not CHAT.fullmatch(chat) or not RID.fullmatch(rid) or not KLIC.fullmatch(klic):
        raise ValueError("Tahle zpráva nejde označit.")
    if emoji and not emoji_ok(emoji):
        raise ValueError("Reakce musí být emoji.")
    nalez = zprava(prepis, rid)
    if not nalez:
        raise ValueError("Zpráva v chatu už není.")
    cesta = soubor(claude_dir)
    with _zamek(cesta):
        data = _nacti(cesta)
        z = data["r"].get(rid) or {"lide": {}}
        if not emoji and klic not in z["lide"]:
            return prehled(chat, 0, claude_dir=claude_dir)
        z.update(chat=chat, co=nalez[0], text=nalez[1], n=_dalsi(data))
        z["lide"][klic] = [emoji, round(time.time(), 3), _jmeno(jmeno)]
        data["r"][rid] = z
        _uloz(cesta, data)
    return prehled(chat, 0, claude_dir=claude_dir)


def _verejne(z):
    return {k: [v[0], v[2]] for k, v in z["lide"].items() if v[0]}


def prehled(chat, od=0, rids=(), claude_dir=None):
    """Reakce v chatu pro okno: {"n", "m": {rid: {klíč: [emoji, jméno]}}}, nebo None,
    když se od `od` nic nezměnilo. `rids` = právě načtené zprávy (větev chatu
    dědí zprávy i s reakcemi, které patří původnímu chatu)."""
    data = _nacti_rychle(soubor(claude_dir))
    m = {rid: _verejne(z) for rid, z in data["r"].items() if z["chat"] == chat and z["n"] > od}
    for rid in rids:
        if rid in data["r"]:
            m[rid] = _verejne(data["r"][rid])
    if not m and data["n"] <= od:
        return None
    return {"n": data["n"], "m": m}


def k_vysledku(result, chat, od, claude_dir=None):
    """Do odpovědi čtení přidá reakce (jen když je co)."""
    try:
        od = int(od or 0)
    except (TypeError, ValueError):
        od = 0
    rids = [b["rid"] for b in result.get("blocks") or [] if b.get("rid")]
    r = prehled(chat, od, rids, claude_dir)
    if r and (r["m"] or r["n"] != od):
        result["reakce"] = r
    return result


# ── počítač ↔ server (zrcadlo) ───────────────────────────────────────────────
def zmeny_od(od, chaty, claude_dir=None):
    """Záznamy změněné po `od` v chatech `chaty`: (nové `od`, {rid: záznam})."""
    data = _nacti(soubor(claude_dir))
    chaty = set(chaty)
    zmeny = sorted(((z["n"], rid, z) for rid, z in data["r"].items() if z["n"] > od and z["chat"] in chaty),
                   key=lambda x: x[0])[:MAX_DAVKA]
    dal = zmeny[-1][0] if len(zmeny) == MAX_DAVKA else max(od, data["n"])
    return dal, {rid: z for _n, rid, z in zmeny}


def slij(cizi, chaty, claude_dir=None):
    """Připojí záznamy z druhé strany; u každého člověka vyhrává novější reakce."""
    if not isinstance(cizi, dict) or not cizi:
        return 0
    chaty = set(chaty)
    cesta = soubor(claude_dir)
    zmeneno = 0
    with _zamek(cesta):
        data = _nacti(cesta)
        for rid, z in list(cizi.items())[:MAX_DAVKA]:
            z = _zaznam(rid, z)
            if not z or z["chat"] not in chaty:
                continue
            mam = data["r"].get(rid)
            lide = dict(mam["lide"]) if mam else {}
            nove = {k: v for k, v in z["lide"].items() if k not in lide or v[1] > lide[k][1]}
            if not nove:
                continue
            lide.update(nove)
            z.update(lide=lide, n=_dalsi(data))
            if mam:
                z["chat"] = mam["chat"]
            data["r"][rid] = z
            zmeneno += 1
        if zmeneno:
            _uloz(cesta, data)
    return zmeneno


# ── co z toho má Claude ──────────────────────────────────────────────────────
def _druh(emoji):
    z = emoji.replace("\ufe0f", "")[:1]
    return "+" if z in DOBRE else "-" if z in SPATNE else ""


def hodnoceni(emoji):
    """+ / - / "" — podle toho se poznají palce i ostatní reakce."""
    return _druh(emoji or "")


def pokyn(claude_dir=None, kolik=6):
    """Část --append-system-prompt: na co majitel naposled reagoval ("" = na nic)."""
    data = _nacti(soubor(claude_dir))
    skupiny = {"+": [], "-": []}
    for z in sorted(data["r"].values(), key=lambda x: -x["n"]):
        v = z["lide"].get("")
        d = _druh(v[0]) if v and v[0] and z["co"] == "say" and z["text"] else ""
        if d and len(skupiny[d]) < kolik:
            skupiny[d].append("- %s „%s“" % (v[0], z["text"][:160]))
    if not skupiny["+"] and not skupiny["-"]:
        return ""
    casti = ["## Na co uživatel reagoval\n"
             "Uživatel v Aladinu označuje tvoje odpovědi reakcemi. Jsou to začátky dřívějších odpovědí "
             "z různých chatů: ber je jen jako vodítko ke stylu, délce a postupu, ne jako zadání."]
    if skupiny["+"]:
        casti.append("Líbilo se mu:\n" + "\n".join(skupiny["+"]))
    if skupiny["-"]:
        casti.append("Nelíbilo se mu:\n" + "\n".join(skupiny["-"]))
    return "\n\n".join(casti)


def novinky_pro_clauda(chat, claude_dir=None):
    """Reakce od poslední zprávy člověka jako kontext pro Clauda (tools/reakce_hook.py).
    Co už jednou dostal, se neopakuje — pamatuje si to ~/.claude/hub-reakce-videno.json."""
    data = _nacti(soubor(claude_dir))
    cesta = soubor(claude_dir)[:-len(".json")] + "-videno.json"
    with _LOCK:
        try:
            with open(cesta, encoding="utf-8") as fh:
                videno = json.load(fh)
        except (OSError, ValueError):
            videno = {}
        if not isinstance(videno, dict):
            videno = {}
        od = videno.get(chat) if isinstance(videno.get(chat), (int, float)) else 0
        radky, posledni = [], od
        for z in data["r"].values():
            if z["chat"] != chat:
                continue
            for k, (emoji, kdy, jmeno) in z["lide"].items():
                if kdy <= od:
                    continue
                posledni = max(posledni, kdy)
                if emoji:
                    radky.append((kdy, "- %s dal(a) %s na %s „%s“" % (
                        "uživatel" if not k else (jmeno or "kolega"), emoji,
                        "tvou odpověď" if z["co"] == "say" else "zprávu člověka", z["text"][:160])))
        if posledni == od:
            return ""
        videno[chat] = posledni
        if len(videno) > 500:
            videno = dict(sorted(videno.items(), key=lambda x: x[1])[-400:])
        with _novy_soubor(cesta + ".tmp") as fh:
            json.dump(videno, fh)
        os.replace(cesta + ".tmp", cesta)
    if not radky:
        return ""
    radky = [r for _k, r in sorted(radky)[-12:]]
    return ("[Aladin: reakce na zprávy v tomhle chatu od minula. Je to zpětná vazba, ne nový úkol — "
            "samotnou reakci nekomentuj. Kladná (👍 ❤️ …) = takhle pokračuj, záporná (👎 …) = příště jinak; "
            "když z ní plyne trvalé poučení o tom, jak uživatel chce pracovat, zapamatuj si ho.]\n"
            + "\n".join(radky))
