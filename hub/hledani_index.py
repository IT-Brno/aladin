"""
Index textu konverzací pro hledání (hub/hledani.py).

Přepisy mají stovky MB (obrázky, výsledky nástrojů, kopie požadavků), text
zpráv z nich je zlomek. Ten se drží v ~/.claude/hub-hledani.db a při dalším
hledání se dočte jen to, co v přepisu přibylo. Index je jen mezipaměť:
chybějící nebo rozbitý se postaví znovu a smazaná konverzace z něj zmizí.
"""
import hashlib
import json
import os
import sqlite3
import threading
import time

from . import core

VERZE = 2                        # jiný tvar tabulek = index postavit znovu
DAVKA = 4 * 1024 * 1024          # po kolika přečtených bajtech uložit

_ZAMEK = threading.RLock()
_DB = [None, ""]                 # spojení, cesta


def cesta():
    return os.path.join(core.CLAUDE_DIR, "hub-hledani.db")


def _otevri():
    path = cesta()
    if _DB[0] is not None and _DB[1] == path and os.path.exists(path):
        return _DB[0]
    zavri()
    # Je v něm text konverzací — jen pro vlastníka, stejně jako přepisy.
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    db = sqlite3.connect(path, timeout=10, check_same_thread=False)
    db.execute("PRAGMA secure_delete = ON")      # smazaný chat nezůstane ani v souboru
    db.execute("PRAGMA synchronous = NORMAL")
    if db.execute("PRAGMA user_version").fetchone()[0] != VERZE:
        db.executescript("""
            DROP TABLE IF EXISTS soubory; DROP TABLE IF EXISTS zpravy;
            CREATE TABLE soubory (path TEXT PRIMARY KEY, pos INTEGER, mtime INTEGER, otisk TEXT);
            CREATE TABLE zpravy (path TEXT, role TEXT, kdy INTEGER, nastroj INTEGER,
                                 text TEXT, slozeny TEXT);
            CREATE INDEX zpravy_path ON zpravy (path);
            PRAGMA user_version = %d;""" % VERZE)
    _DB[0], _DB[1] = db, path
    return db


def zavri():
    with _ZAMEK:
        if _DB[0] is not None:
            try:
                _DB[0].close()
            except sqlite3.Error:
                pass
        _DB[0], _DB[1] = None, ""


def zahod():
    """Rozbitý index smazat; příště se postaví znovu."""
    with _ZAMEK:
        zavri()
        for pripona in ("", "-journal", "-wal", "-shm"):
            try:
                os.remove(cesta() + pripona)
            except OSError:
                pass


def _radky(line, st_mtime):
    """Řádky tabulky `zpravy` (bez cesty) z jednoho řádku přepisu."""
    from . import hledani as h
    if len(line) > h.MAX_RADEK or not line.lstrip().startswith(b"{"):
        return []
    if b'"user"' not in line and b'"assistant"' not in line:
        return []
    # Řádek s výsledkem nástroje se bez přání „i v nástrojích“ nehledá vůbec.
    s_vysledkem = b'"tool_result"' in line
    out = []
    try:
        entry = json.loads(line)
        if not isinstance(entry, dict):
            return []
        for role, text in h._texty(entry, True):
            text = text[:h.MAX_TEXT]
            out.append((role, h._cas(entry, int(st_mtime)),
                        1 if s_vysledkem or role == "nastroj" else 0, text, h.fold(text)))
    except Exception:            # poškozený řádek, nečekaný tvar, hluboké vnoření
        return out
    return out


def _cisty(radek):
    """Osamocené náhradní znaky (useknuté emoji) SQLite neuloží."""
    return tuple(v.encode("utf-8", "replace").decode("utf-8") if isinstance(v, str) else v
                 for v in radek)


def _otisk(fh, pos):
    """Otisk přečtené části (začátek a konec). Přepis nahrazený jiným se podle
    velikosti ani čísla souboru poznat nedá: ext4 číslo smazaného hned použije znovu."""
    h = hashlib.sha1()
    fh.seek(0)
    h.update(fh.read(min(pos, 4096)))
    fh.seek(max(0, pos - 1024))
    h.update(fh.read(min(pos, 1024)))
    return h.hexdigest()


def dopln(path, st, stop=lambda: False):
    """Dočte do indexu, co v přepisu přibylo. Vrací řádky z rozepsaného
    posledního řádku (hledá se i v nich, uloží se až celé)."""
    with _ZAMEK:
        db = _otevri()
        zaznam = db.execute("SELECT pos, mtime, otisk FROM soubory WHERE path=?", (path,)).fetchone()
        pos = zaznam[0] if zaznam else 0
        if zaznam and st.st_size == pos and zaznam[1] == st.st_mtime_ns:
            return []                              # od minula se nic nezměnilo
        rozepsane, nove, od = [], [], pos

        def uloz(fh):
            otisk = _otisk(fh, pos)
            fh.seek(pos)
            with db:
                db.executemany("INSERT INTO zpravy VALUES (?,?,?,?,?,?)",
                               [(path,) + _cisty(r) for r in nove])
                db.execute("INSERT OR REPLACE INTO soubory VALUES (?,?,?,?)", (path, pos, st.st_mtime_ns, otisk))
            nove.clear()

        try:
            with open(path, "rb") as fh:
                if zaznam and (st.st_size < pos or _otisk(fh, pos) != zaznam[2]):   # nahrazený přepis
                    zapomen(path)
                    pos = od = 0
                fh.seek(pos)
                while True:
                    line = fh.readline()
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        rozepsane = _radky(line, st.st_mtime)
                        break
                    nove.extend(_radky(line, st.st_mtime))
                    pos += len(line)
                    if pos - od >= DAVKA:
                        uloz(fh)
                        od = pos
                        if stop():
                            break
                uloz(fh)
        except (OSError, MemoryError):
            pass
        return rozepsane


def zpravy(path, slova, nastroje, rozepsane=()):
    """(role, kdy, text, nalezená slova) zpráv, ve kterých je aspoň jedno ze
    slov, v pořadí chatu."""
    ma = ", ".join("instr(slozeny,?)>0" for _ in slova)
    shoda = " OR ".join("instr(slozeny,?)>0" for _ in slova)
    filtr = "" if nastroje else " AND nastroj=0"
    with _ZAMEK:
        radky = _otevri().execute(
            "SELECT role, kdy, text, %s FROM zpravy WHERE path=?%s AND (%s) ORDER BY rowid"
            % (ma, filtr, shoda), list(slova) + [path] + list(slova)).fetchall()
    out = [(r[0], r[1], r[2], [w for w, je in zip(slova, r[3:]) if je]) for r in radky]
    for role, kdy, nastroj, text, slozeny in rozepsane:
        mam = [w for w in slova if w in slozeny]
        if mam and (nastroje or not nastroj):
            out.append((role, kdy, text, mam))
    return out


def zapomen(path):
    with _ZAMEK:
        db = _otevri()
        with db:
            db.execute("DELETE FROM zpravy WHERE path=?", (path,))
            db.execute("DELETE FROM soubory WHERE path=?", (path,))


def uklid(existujici):
    """Vyhodí z indexu přepisy, které už na disku nejsou."""
    mam = set(existujici)
    with _ZAMEK:
        for (path,) in _otevri().execute("SELECT path FROM soubory").fetchall():
            if path not in mam:
                zapomen(path)


def zahrej(za=30.0):
    """Po startu na pozadí index doplní, ať první hledání nečeká."""
    def beh():
        from . import hledani as h
        time.sleep(za)
        try:
            soubory = h._seznam_prepisu()
            uklid(p for p, _ in soubory)
            for path, st in soubory:
                dopln(path, st)
                time.sleep(0.05)         # ať hledání a okno mezitím dostanou slovo
        except Exception as exc:         # noqa: BLE001 — index nesmí shodit hub
            core.log_error("index hledání", exc)
    threading.Thread(target=beh, name="index-hledani", daemon=True).start()
