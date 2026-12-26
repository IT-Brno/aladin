"""
Týdenní úklid klikáním — „co z tohohle ještě potřebuješ?"

Rozbor (uloziste.py) ví, co komu zabírá místo, ale oznámení ve zvonku lidi
zavírali a prostory rostly dál. Tady se z nálezů stane krátký seznam, ve kterém
člověk jen zaškrtne, co může pryč. Jednou za TYDEN dní se mu okno samo ukáže
(hub/static/uklid.js), kdykoli jindy ho otevře v Nastavení → Úložiště.

* **Maže jen člověk.** Server smí smazat jen to, co sám nabídl (`nabidka`) a co
  přišlo zaškrtnuté — cestu od klienta nikdy nebere jako cestu, jen jako číslo
  položky v nabídce.
* **Dočasné věci** (nepoužité mezipaměti, node_modules a prostředí Pythonu ve
  starých projektech, snímky z prohlížeče) jdou pryč hned: stáhnou se nebo
  nainstalují znovu.
* **Všechno ostatní** (složky, archivy, velké soubory, stejné kopie, dlouhé
  chaty) jde na KOS_DNI dní do koše `~/.aladin-kos` a jde vrátit.
* **Odklikané se nevrací.** „Nechat" položku z nabídky vyřadí natrvalo,
  „Neukazovat" vypne celé okno; obojí jde vrátit v Nastavení → Úložiště.

Přesun do koše je přejmenování ve stejném domově, takže trvá okamžik i u
desítek GB. Skutečné mazání běží v samostatném procesu s nejnižší prioritou.
Domov patří prostoru, proto se složky otevírají bez následování odkazů
(safefs) — jinak by si prostor mohl nechat smazat něco cizího.
"""
import argparse
import contextlib
import fcntl
import hashlib
import os
import secrets
import shutil
import stat
import subprocess
import sys
import time

from . import safefs, uloziste, workspace

MB = uloziste.MB
STAV = os.path.join(uloziste.DIR, "uklid_tydne.json")
ZAPNUTO = os.environ.get("HUB_GW_TYDENNI_UKLID", "1") != "0"
TYDEN = float(os.environ.get("HUB_GW_TYDENNI_UKLID_DNI", "7"))
KOS = ".aladin-kos"
KOS_DNI = 7
MAZANI = "_mazani-"
MIN_UKAZAT = 300 * MB        # kvůli menšímu se člověk nevyrušuje
MIN_SLOZKA = 100 * MB
MIN_SOUBOR = 50 * MB
KLID_DNI = 14                # složka, na kterou se tak dlouho nesáhlo, stojí za otázku
KLID_SOUBOR = 7
MAX_POLOZEK = 25
SKEN_PLATI = 3 * 86400       # ze starého rozboru se nenabízí

# Složky, ve kterých lidé mají víc projektů: nabízí se jednotlivě, ne celé.
_SBERNE = {"projects", "projekty", "projekt", "tools", "opt", "src", "work", "prace", "práce", "desktop", "plocha",
           "documents", "dokumenty", "stažené", "downloads"}
_DOCASNE = ("mezipamet", "odkladiste", "node_modules", "venv", "obrazky")
# Z jednotlivých souborů se nabízí jen to, co si dělají lidé. Velký soubor
# uvnitř databáze nebo programu by po smazání rozbil celek (ibdata1, .pack, .so).
_LIDSKE = uloziste.ARCHIVY + (
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".mp3", ".wav", ".flac", ".m4a",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".tif", ".tiff", ".psd", ".psb", ".ai", ".eps",
    ".pdf", ".ppt", ".pptx", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".sql", ".blend", ".stl", ".3mf",
    ".exe", ".msi", ".apk", ".deb", ".appimage")


# ── stav ─────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def _upravit(uid):
    """Záznam jednoho člověka ke změně. Zapisuje brána i noční běh, proto zámek."""
    os.makedirs(uloziste.DIR, exist_ok=True)
    with open(STAV + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = uloziste._nacti(STAV)
        zaz = data.setdefault(str(uid), {})
        yield zaz
        uloziste._ulozit(STAV, data)


def _zaznam(uid):
    return uloziste._nacti(STAV).get(str(uid)) or {}


# ── nabídka ──────────────────────────────────────────────────────────────────
def _id(druh, cesta):
    return hashlib.sha256(f"{druh}\n{cesta}".encode("utf-8", "surrogatepass")).hexdigest()[:16]


def _polozka(druh, cesta, bajtu, nazev, popis, hned=False, cesty=None):
    return {"id": _id(druh, cesta), "druh": druh, "cesta": cesta, "cesty": cesty or [cesta],
            "bajtu": int(bajtu), "nazev": nazev, "popis": popis, "hned": hned, "vybrano": hned}


def _z_nalezu(n):
    """Nález z rozboru jako položka k zaškrtnutí, nebo None (nenabízet)."""
    from .rozbor import dni_text, pred
    druh, cesta, b, dni = n.get("druh"), n.get("cesta") or "", n.get("bajtu") or 0, n.get("dni")
    jmeno = os.path.basename(cesta)
    if druh == "mezipamet":
        if n.get("uvolnit"):
            return _polozka(druh, cesta, b, f"Dočasné soubory ({jmeno.lstrip('.')})",
                            f"Naposledy použité {pred(dni)}. Co bude potřeba, stáhne se samo znovu.", True)
    elif druh == "odkladiste":
        return _polozka(druh, cesta, b, "Odkladiště po starých chatech",
                        f"Pracovní soubory z chatů, na které se {dni_text(dni)} nesáhlo. Chaty samotné zůstanou.",
                        True, [str(c) for c in n.get("cesty") or []])
    elif druh in ("node_modules", "venv"):
        # Program, který jen běží (služba, plánovaná úloha), se nemění, ale čte.
        if dni is not None and dni >= KLID_SOUBOR and (n.get("pouzito_dni") or 0) >= KLID_SOUBOR:
            projekt = os.path.basename(n.get("projekt") or ".")
            co = "Doplňky projektu" if druh == "node_modules" else "Prostředí Pythonu v projektu"
            p = _polozka(druh, cesta, b, f"{co} {'~' if projekt == '.' else projekt}",
                         f"V projektu se nepracovalo {dni_text(dni)}. Kód zůstane, tohle jde nainstalovat znovu.", True)
            p["vybrano"] = bool(n.get("uvolnit"))
            return p
    elif druh == "obrazky":
        if n.get("uvolnit"):
            return _polozka(druh, cesta, b, "Snímky z prohlížeče",
                            f"{n.get('pocet') or 0} obrázků, které si Aladin dělal při práci.", True)
    elif druh == "duplicity":
        kopie = [str(k) for k in n.get("kopie") or []]
        if len(kopie) > 1 and b >= MIN_SOUBOR and cesta.lower().endswith(_LIDSKE):
            navic = kopie[1:]
            # rozbor počítá všechny kopie, ale jmenuje jich nejvýš šest
            b = b // max(1, (n.get("pocet") or len(kopie)) - 1) * len(navic)
            return _polozka(druh, cesta, b, f"Stejný soubor víckrát: {jmeno}",
                            f"Zůstane ~/{kopie[0]}, pryč půjde ~/" + ", ~/".join(navic) + ".", cesty=navic)
    elif druh in ("archiv", "velky") and b >= MIN_SOUBOR and dni is not None and dni >= KLID_SOUBOR:
        if cesta.startswith(".claude/projects/") and cesta.endswith(".jsonl"):
            return _polozka("chat", cesta, b, "Hodně dlouhý chat",
                            f"Naposledy se v něm psalo {pred(dni)}. Zmizí z historie chatů.")
        if cesta.lower().endswith(_LIDSKE):
            return _polozka(druh, cesta, b, f"{'Archiv' if druh == 'archiv' else 'Velký soubor'} {jmeno}",
                            f"~/{cesta}, naposledy změněný {pred(dni)}.")
    return None


def _skryte(cesta):
    """Nastavení, klíče, paměť a koš se nenabízejí; dočasné věci a chaty mají vlastní druh."""
    return any(c.startswith(".") for c in cesta.split("/")) or cesta.split("/")[0] in ("Obsidian", "Cloud")


def nabidka(user, rec=None, zaz=None, now=None):
    """Co člověku nabídnout: dočasné věci první, pak největší."""
    from .rozbor import pred
    now = now or time.time()
    rec = rec if rec is not None else (uloziste.posledni_sken().get("lide") or {}).get(str(user["id"]))
    zaz = _zaznam(user["id"]) if zaz is None else zaz
    if not rec or now - float(rec.get("cas") or 0) > SKEN_PLATI:
        return []
    nechat, hotove = zaz.get("nechat") or {}, zaz.get("hotove") or {}
    home = workspace.home_for(user)
    out = [p for p in map(_z_nalezu, rec.get("nalezy") or [])
           if p and (p["druh"] in (*_DOCASNE, "chat") or not _skryte(p["cesta"]))]
    slozky = []
    for s in rec.get("slozky") or []:
        if s.get("kat") in ("projekty", "stazene"):
            slozky += (s.get("pod") or []) if s["cesta"].lower() in _SBERNE else [s]
    bezi = [n.get("projekt") or "." for n in rec.get("nalezy") or []
            if n.get("druh") in ("node_modules", "venv") and (n.get("pouzito_dni") or 0) < KLID_SOUBOR]
    slozky = [s for s in slozky if not _skryte(s["cesta"]) and s["bajtu"] >= MIN_SLOZKA
              and s.get("dni") is not None and s["dni"] >= KLID_DNI
              and not any((b + "/").startswith(s["cesta"] + "/") for b in bezi)]
    # Soubory z nabízené složky by seznam jen opakovaly.
    out = [p for p in out if p["druh"] not in ("velky", "archiv")
           or not any(p["cesta"].startswith(s["cesta"] + "/") for s in slozky)]
    out += [_polozka("slozka", s["cesta"], s["bajtu"], f"Celá složka {s['cesta']}",
                     f"Naposledy se v ní něco změnilo {pred(s['dni'])}.") for s in slozky]
    videno, vysledek = set(), []
    for p in sorted(out, key=lambda p: (not p["vybrano"], not p["hned"], -p["bajtu"])):
        if p["id"] in nechat or p["id"] in videno or float(hotove.get(p["id"]) or 0) >= float(rec["cas"]):
            continue
        p["cesty"] = [c for c in p["cesty"] if _jde(home, c)]
        if p["cesty"]:
            videno.add(p["id"])
            vysledek.append(p)
    return vysledek[:MAX_POLOZEK]


def _jde(home, cesta):
    try:
        st = safefs.lstat(home, cesta)
    except ValueError:
        return False
    return bool(st) and (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))


def soucet(polozky, hned=None):
    """Součet bez toho, co leží uvnitř jiné vybrané položky. `hned` = jen dočasné / jen do koše."""
    cesty = {c for p in polozky for c in p["cesty"]}

    def uvnitr(c):
        casti = c.split("/")
        return any("/".join(casti[:i]) in cesty for i in range(1, len(casti)))
    return sum(p["bajtu"] for p in polozky
               if (hned is None or p["hned"] == hned) and not all(uvnitr(c) for c in p["cesty"]))


def prehled(user, now=None):
    """Data pro okno a pro Nastavení → Úložiště. `ukazat` = otevřít samo."""
    now = now or time.time()
    rec = (uloziste.posledni_sken().get("lide") or {}).get(str(user["id"]))
    zaz = _zaznam(user["id"])
    polozky = nabidka(user, rec, zaz, now)
    pouzito, kvota = int((rec or {}).get("celkem") or 0), uloziste.kvota_pro(user["email"])
    stav = uloziste.stav_kvoty(pouzito, kvota) if rec else ""
    celkem = soucet(polozky)
    zapnuto = ZAPNUTO and not zaz.get("vypnuto")
    return {"ukazat": bool(zapnuto and polozky and (celkem >= MIN_UKAZAT or stav == "nad")
                           and now - float(zaz.get("videno") or 0) >= TYDEN * 86400),
            "zapnuto": zapnuto, "server": ZAPNUTO, "polozky": [{k: v for k, v in p.items() if k != "cesta"} for p in polozky],
            "celkem": celkem, "pouzito": pouzito, "kvota": kvota, "stav": stav, "cas": (rec or {}).get("cas"),
            "nechano": len(zaz.get("nechat") or {}), "kos_dni": KOS_DNI,
            "kos": sorted(zaz.get("kos") or [], key=lambda k: -k["kdy"])}


# ── co člověk udělal ─────────────────────────────────────────────────────────
def videno(user):
    with _upravit(user["id"]) as z:
        z["videno"] = int(time.time())


def nastavit(user, zapnout):
    with _upravit(user["id"]) as z:
        z["vypnuto"] = not zapnout


def nechat(user, ident):
    """Tuhle položku už nenabízet."""
    if ident not in {p["id"] for p in nabidka(user)}:
        raise ValueError("Tahle položka už v nabídce není.")
    with _upravit(user["id"]) as z:
        z.setdefault("nechat", {})[ident] = int(time.time())


def ukazat_nechane(user):
    with _upravit(user["id"]) as z:
        z["nechat"] = {}


def _presun(home, cesta, kam):
    """Přejmenuje ~/cesta na ~/kam/<jméno>. Žádná část cesty nesmí být odkaz."""
    parts = safefs._parts(cesta)
    sfd = safefs.open_dir(home, parts[:-1])
    try:
        st = os.stat(parts[-1], dir_fd=sfd, follow_symlinks=False)
        if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            raise OSError("není to soubor ani složka")
        dfd = safefs.open_dir(home, safefs._parts(kam), create=True, heal=True, mode=0o700)
        try:
            if stat.S_ISDIR(st.st_mode) and not st.st_mode & stat.S_IWUSR:
                # Složku jen pro čtení nejde přesunout jinam, přesun mění její „..".
                fd = safefs.open_dir(home, parts)
                try:
                    os.fchmod(fd, stat.S_IMODE(st.st_mode) | 0o700)
                finally:
                    os.close(fd)
            os.rename(parts[-1], parts[-1], src_dir_fd=sfd, dst_dir_fd=dfd)
        finally:
            os.close(dfd)
        return st, sfd
    except BaseException:
        os.close(sfd)
        raise


def smazat(user, idents, spustit=True):
    """Zaškrtnuté položky z nabídky: dočasné pryč, ostatní do koše."""
    chci = {str(i) for i in idents or []}
    vybrane = [p for p in nabidka(user) if p["id"] in chci]
    if not vybrane:
        raise ValueError("Tohle už v nabídce není. Zavři okno a otevři ho znovu.")
    home = workspace.home_for(user)
    hotove, kos, chyby, pryc = [], [], [], []
    ted = int(time.time())
    for p in sorted(vybrane, key=lambda p: min(len(c) for c in p["cesty"])):
        ok = True
        for c in p["cesty"]:
            if any(c.startswith(d + "/") for d in pryc):
                continue                           # odešlo i s nadřazenou složkou
            ident = f"{ted}-{secrets.token_hex(4)}"
            try:
                st, sfd = _presun(home, c, f"{KOS}/{MAZANI if p['hned'] else ''}{ident}")
            except (OSError, ValueError):
                ok = False
                continue
            try:
                if p["druh"] == "mezipamet":       # programy svou složku čekají
                    os.mkdir(os.path.basename(c), stat.S_IMODE(st.st_mode) | 0o700, dir_fd=sfd)
            except OSError:
                pass
            finally:
                os.close(sfd)
            pryc.append(c)
            if not p["hned"]:
                kos.append({"id": ident, "cesta": c, "bajtu": p["bajtu"] // len(p["cesty"]), "kdy": ted,
                            "nazev": p["nazev"]})
        if ok:
            hotove.append(p)
        else:
            chyby.append(p["nazev"])
    with _upravit(user["id"]) as z:
        z.setdefault("hotove", {}).update({p["id"]: ted for p in hotove})
        z["hotove"] = {k: v for k, v in z["hotove"].items() if ted - v < 30 * 86400}
        z["kos"] = (z.get("kos") or []) + kos
        z["videno"] = ted
    if spustit:
        _na_pozadi(user["id"])
    return {"hotovo": len(hotove), "uvolneno": soucet(hotove, True), "do_kose": soucet(hotove, False), "chyby": chyby}


def vratit(user, ident):
    """Věc z koše zpátky na původní místo."""
    zaz = next((k for k in _zaznam(user["id"]).get("kos") or [] if k["id"] == str(ident)), None)
    if not zaz:
        raise ValueError("Tohle už v koši není.")
    home = workspace.home_for(user)
    parts = safefs._parts(zaz["cesta"])
    try:
        sfd = safefs.open_dir(home, (KOS, zaz["id"]))
    except OSError:
        raise ValueError("Tohle už v koši není.") from None
    try:
        dfd = safefs.open_dir(home, parts[:-1], create=True)
        try:
            if safefs.lstat(home, zaz["cesta"]):
                raise ValueError(f"Na místě ~/{zaz['cesta']} už je něco nového. Přejmenuj to a zkus to znovu.")
            os.rename(parts[-1], parts[-1], src_dir_fd=sfd, dst_dir_fd=dfd)
        finally:
            os.close(dfd)
    except OSError as exc:
        raise ValueError(f"Vrátit se to nepovedlo: {exc.strerror or exc}") from None
    finally:
        os.close(sfd)
    kfd = safefs.open_dir(home, (KOS,))
    try:
        os.rmdir(zaz["id"], dir_fd=kfd)
    except OSError:
        pass
    finally:
        os.close(kfd)
    with _upravit(user["id"]) as z:
        z["kos"] = [k for k in z.get("kos") or [] if k["id"] != zaz["id"]]
        z["hotove"] = {}
    return zaz["cesta"]


# ── skutečné mazání (samostatný proces) ──────────────────────────────────────
def _smaz_strom(name, dfd):
    # Některé nástroje si složky zamknou jen pro čtení (Go) a rmtree by skončil chybou.
    for _root, _dirs, _files, fd in os.fwalk(name, dir_fd=dfd, follow_symlinks=False):
        try:
            os.fchmod(fd, 0o700)
        except OSError:
            pass
    # Přes /proc, ne přes dir_fd: ten umí rmtree až od Pythonu 3.11 (Ubuntu 22.04 má 3.10).
    shutil.rmtree(f"/proc/self/fd/{dfd}/{name}")


def vysypat(user, now=None, log=print):
    """Smaže odložené dočasné věci a z koše to, co v něm leží přes KOS_DNI."""
    now = now or time.time()
    home = workspace.home_for(user)
    try:
        kfd = safefs.open_dir(home, (KOS,))
    except OSError:
        kfd = -1
    zbylo = set()
    if kfd >= 0:
        try:
            for name in os.listdir(kfd):
                cislo = name.split("-", 1)[0]
                stare = cislo.isdigit() and now - int(cislo) >= KOS_DNI * 86400
                if not (name.startswith(MAZANI) or stare):
                    zbylo.add(name)
                    continue
                try:
                    _smaz_strom(name, kfd)
                except OSError as exc:
                    log(f"úklid: {user['email']}: {name}: {exc}")
                    zbylo.add(name)
        finally:
            os.close(kfd)
    if any(k["id"] not in zbylo for k in _zaznam(user["id"]).get("kos") or []):
        with _upravit(user["id"]) as z:
            z["kos"] = [k for k in z.get("kos") or [] if k["id"] in zbylo]


_procesy = []


def _na_pozadi(uid):
    argv = [sys.executable, "-m", "gateway.uklid_tydne", "--uid", str(int(uid))]
    for prefix in (["ionice", "-c", "3"], ["nice", "-n", "19"]):
        if shutil.which(prefix[0]):
            argv = prefix + argv
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(uloziste.DIR, "beh.log"), "a", encoding="utf-8") as log:
        p = subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    _procesy[:] = [x for x in _procesy if x.poll() is None] + [p]


def main(argv=None):
    p = argparse.ArgumentParser(prog="gateway.uklid_tydne")
    p.add_argument("--uid", type=int, default=None, help="jen tenhle účet (jinak všichni)")
    a = p.parse_args(argv)
    for u in uloziste._users():
        if a.uid is None or u["id"] == a.uid:
            vysypat(u)
    return 0


if __name__ == "__main__":
    sys.exit(main())
