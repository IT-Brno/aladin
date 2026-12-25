"""Uspávání nečinných tabů — ať prostor nedrží paměť za chaty, na které se nikdo nedívá.

Každý tab s Claudem je jeden proces `claude` (~300 MB) a k němu MCP servery
(~25 MB každý). Na serveru jich člověk mívá otevřených pět až sedm, většina
z nich hodiny jen stojí. Tenhle modul takový tab po čase bez práce „uspí":
proces ukončí a konverzaci si zapamatuje. Jakmile člověk tab otevře nebo do
něj napíše (i přes bublinu, most z počítače nebo MCP), hub pustí Clauda znovu
s `--resume` téže konverzace (server.Session.probud) a co mezitím přišlo,
doručí, až Claude naběhne.

Uspává se jen tab, u kterého to nic nerozbije:
  - běží v něm Claude Code (ne jiný agent, ne holý shell po /exit),
  - nepracuje (přepis nekončí uprostřed tahu, nečeká na souhlas ani odpověď
    na otázku — to je v přepisu nástroj bez výsledku),
  - nemá úlohy na pozadí ani zprávy ve frontě,
  - není to tab s úkolem ze serveru (hub/pocitac.py) — ten má vlastní hooky,
  - dlouho do něj nikdo nepsal a nic nevypsal.

Jak dlouho: `uspat_taby_min` v hub-config.json (nebo HUB_USPAT_TABY_MIN).
Výchozí je 5 minut (dřív 10, původně 30) v prostoru na serveru a od 2.155.0
15 minut i na počítači (dřív vypnuto: sedm otevřených chatů drželo ~8 GB, i když
pracoval jeden). Když je prostor blízko stropu paměti, uspává se už po pár
minutách klidu.

Procesy tabu: na Linuxu z /proc (tab = vlastní relace), na Macu z `ps`
a na Windows z Win32_Process — tam jako potomci procesu v tabu.
"""
import os
import subprocess
import time

from . import core

# Výchozí doba klidu v minutách: v prostoru na serveru / na počítači (0 = vypnuto).
VYCHOZI_SERVER = 5
VYCHOZI_POCITAC = 15        # každý otevřený chat drží ~250 MB; 45 minut bylo na slabší notebook moc
# Prostor nad tímhle podílem stropu (bez cache souborů) uspává dřív.
TLAK = 0.7
TLAK_MIN = 2
KAZDYCH = 60


def limit():
    """Kolik vteřin klidu stačí k uspání; 0 = vypnuto."""
    raw = os.environ.get("HUB_USPAT_TABY_MIN", "")
    if not raw:
        raw = core.CONFIG.get("uspat_taby_min", "")
    try:
        minut = float(raw) if raw not in ("", None) else None
    except (TypeError, ValueError):
        minut = None
    if minut is None:
        minut = VYCHOZI_SERVER if core.on_gateway() else VYCHOZI_POCITAC
    return max(0.0, minut) * 60


def podporovano():
    """Linux přes /proc, Mac přes `ps`, Windows přes Win32_Process."""
    return True


_PROC = os.path.isdir("/proc/self") and not core.IS_WINDOWS
_TABULKA = {"t": 0.0, "data": {}}
TABULKA_PLATI = 20          # vteřin — jeden průchod hlídače se ptá jednou


def _tabulka():
    """{pid: (ppid, jméno, rss_kB)} všech procesů — mimo Linux (bez /proc)."""
    now = time.time()
    if now - _TABULKA["t"] < TABULKA_PLATI:
        return _TABULKA["data"]
    data = {}
    try:
        if core.IS_WINDOWS:
            cmd = ["powershell", "-NoProfile", "-Command",
                   "Get-CimInstance Win32_Process | ForEach-Object { "
                   "\"$($_.ProcessId) $($_.ParentProcessId) $([int64]($_.WorkingSetSize/1024)) $($_.Name)\" }"]
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                 creationflags=0x08000000).stdout
        else:
            out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss=,comm="],
                                 capture_output=True, text=True, timeout=15).stdout
        for line in out.splitlines():
            parts = line.split(None, 3)
            if len(parts) < 4:
                continue
            try:
                data[int(parts[0])] = (int(parts[1]), os.path.basename(parts[3].strip()), int(parts[2]))
            except ValueError:
                continue
    except Exception as exc:
        core.log_error("uspávání: seznam procesů", exc)
    _TABULKA.update(t=now, data=data)
    return data


def _jmeno(comm):
    """`claude`, `claude.exe`, `/Users/x/.local/bin/claude` → `claude`."""
    name = os.path.basename(comm or "").lower()
    return name[:-4] if name.endswith(".exe") else name


def _zije(proc):
    if proc is None:
        return False
    if hasattr(proc, "poll"):
        return proc.poll() is None
    try:
        return bool(proc.isalive())          # pywinpty
    except Exception:
        return False


def _procesy_relace(sid):
    """[(pid, comm, rss_kB)] procesů tabu, jehož proces má id `sid`.

    Linux: tab je vlastní relace (setsid), stačí projít /proc. Jinde se
    vezme strom potomků z tabulky procesů."""
    if not _PROC:
        data = _tabulka()
        out, fronta, videno = [], [sid], set()
        while fronta:
            pid = fronta.pop()
            if pid in videno:
                continue
            videno.add(pid)
            if pid in data:
                _, name, rss = data[pid]
                out.append((pid, _jmeno(name), rss))
            fronta.extend(p for p, (pp, _, _) in data.items() if pp == pid)
        return out
    out = []
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return out
    for pid in pids:
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as fh:
                stat = fh.read()
            comm = stat[stat.index("(") + 1:stat.rindex(")")]
            pole = stat[stat.rindex(")") + 2:].split()
            if int(pole[3]) != sid:          # pole 6 ve stat = id relace
                continue
            rss = int(pole[21]) * (os.sysconf("SC_PAGE_SIZE") // 1024)
            out.append((int(pid), comm, rss))
        except (OSError, ValueError, IndexError):
            continue
    return out


def bezi_claude(session):
    """Běží v tabu doopravdy Claude Code? Po /exit z něj zbyde shell."""
    proc = getattr(session.pty, "proc", None)
    if not _zije(proc):
        return False
    return any(_jmeno(comm) == "claude" for _, comm, _ in _procesy_relace(proc.pid))


def pamet_tabu(session):
    """Kolik MB drží procesy tabu (Claude, MCP servery, shell)."""
    proc = getattr(session.pty, "proc", None)
    if proc is None:
        return 0
    return sum(rss for _, _, rss in _procesy_relace(proc.pid)) // 1024


def tlak():
    """Podíl stropu prostoru, který drží procesy (bez cache souborů); 0 = nevíme.

    Na počítači (bez stropu cgroupy) podíl obsazené paměti celého systému —
    na notebooku s 8 GB, kde je volných 1,8 GB, se nečinné chaty uspí po
    TLAK_MIN minutách místo po výchozích 45."""
    try:
        st = core.pamet_prostoru()
        if not st:
            return tlak_systemu()
        cur, mx, _ = st
        anon = core.pamet_anon()
        return (anon if anon else cur) / mx if mx else 0.0
    except Exception:
        return 0.0


def tlak_systemu():
    """1 − dostupná/celková paměť systému (Linux, Windows); 0 = nevíme."""
    if _PROC:
        try:
            info = {}
            with open("/proc/meminfo", encoding="ascii") as fh:
                for line in fh:
                    k, _, v = line.partition(":")
                    info[k] = int(v.split()[0])
            celk, volno = info.get("MemTotal", 0), info.get("MemAvailable", 0)
            return 1 - volno / celk if celk and volno else 0.0
        except (OSError, ValueError):
            return 0.0
    if core.IS_WINDOWS:
        try:
            import ctypes

            class _Stav(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = _Stav()
            st.dwLength = ctypes.sizeof(_Stav)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) and st.ullTotalPhys:
                return 1 - st.ullAvailPhys / st.ullTotalPhys
        except Exception:
            return 0.0
    return 0.0


def ma_konverzaci(path):
    """Má přepis aspoň jedno zadání od člověka? Prázdná session (tab otevřený,
    nic nenapsáno) se přes --resume obnovit nedá — Claude Code ji nenajde."""
    from . import restart
    import json
    try:
        with open(path, "rb") as fh:
            for line in fh:
                if b'"user"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if restart._je_zadani(entry):
                    return True
    except OSError:
        pass
    return False


def naposled(session, path):
    """Kdy se v chatu naposled něco dělo: psal nebo díval se člověk, přibylo
    v konverzaci, nebo Claude naběhl. Překreslení obrazovky se nepočítá — Claude
    Code ji občas obnoví sám (velikost okna, připojení stránky, vypršelá
    mezipaměť) a chat stojící čtyři hodiny kvůli tomu nikdy neusnul."""
    casy = [session.started, getattr(session, "_clovek_at", 0.0) or 0.0]
    try:
        casy.append(os.path.getmtime(path))
    except (OSError, TypeError):
        casy.append(session.posledni)            # bez konverzace platí i obrazovka
    return max(casy)


def muze_spat(session, klid):
    """(ano/ne, id konverzace k obnově nebo '')."""
    from . import cteni, restart
    if session.exited or getattr(session, "uspany", False):
        return False, ""
    if not (session.kind == "project" or session.kind.startswith("slash:")):
        return False, ""
    if (session.agent or core.default_agent()) != "claude":
        return False, ""
    if getattr(session, "ukol", None):
        return False, ""
    path = core.transcript_for(session)
    if time.time() - naposled(session, path) < klid:
        return False, ""
    if not bezi_claude(session):
        return False, ""
    if not path or not os.path.isfile(path):
        # Nový tab bez jediné zprávy: Claude se po probuzení pustí znovu čistý.
        return True, ""
    od_ms = int(session.started * 1000)
    try:
        if restart._uprostred_prace(path, od_ms) or cteni.pozadi(path, od_ms):
            return False, ""
        if cteni.nejde_uspat(path, od_ms):
            return False, ""
        fronta, _ = restart._fronta_a_prace(path, od_ms)
        if fronta:
            return False, ""
    except Exception as exc:
        core.log_error("uspávání: stav tabu", exc)
        return False, ""
    if not ma_konverzaci(path):
        return True, ""
    return True, os.path.basename(path)[:-6]


def pracuje(session):
    """Claude v tabu pracuje — uprostřed tahu, úlohy na pozadí (agenti,
    Monitor), zprávy ve frontě nebo úkol ze serveru. Obrácená muze_spat bez
    podmínky klidu: podle toho brána nesmí prostor uspat (gateway/server.py)."""
    from . import cteni, restart
    if session.exited or getattr(session, "uspany", False) or not bezi_claude(session):
        return False
    if getattr(session, "ukol", None):
        return True
    path = core.transcript_for(session)
    if not path or not os.path.isfile(path):
        return False
    od_ms = int(session.started * 1000)
    try:
        if restart._uprostred_prace(path, od_ms) or cteni.pozadi(path, od_ms):
            return True
        fronta, _ = restart._fronta_a_prace(path, od_ms)
        return bool(fronta)
    except Exception as exc:
        core.log_error("pracuje: stav tabu", exc)
        return False


def pracujicich(hub):
    """Kolik tabů v prostoru právě pracuje."""
    return sum(1 for s in list(hub.sessions.values()) if pracuje(s))


# Hlídač paměti jednoho Claudea: proces, který přeroste tenhle strop (MB),
# se v klidu uspí a tím vrátí paměť (po probuzení běží znovu od nuly, nad toutéž
# konverzací). `claude_rss_mb` v hub-config.json nebo HUB_CLAUDE_RSS_MB;
# 0 = vypnuto. Výchozí je 1536 MB v prostoru na serveru, na počítači vypnuto.
RSS_VYCHOZI = 1536
RSS_KLID = 120          # vteřin bez vstupu i výstupu, než se přerostlý tab uspí
TRIM_KAZDYCH = 300      # malloc_trim hubu každých pět minut


def rss_limit_mb():
    raw = os.environ.get("HUB_CLAUDE_RSS_MB", "")
    if not raw:
        raw = core.CONFIG.get("claude_rss_mb", "")
    try:
        mb = float(raw) if raw not in ("", None) else None
    except (TypeError, ValueError):
        mb = None
    if mb is None:
        mb = RSS_VYCHOZI if core.on_gateway() else 0
    return max(0.0, mb)


def rss_clauda(session):
    """Největší RSS (MB) procesu `claude` v tabu; 0 = nic neběží."""
    proc = getattr(session.pty, "proc", None)
    if not _zije(proc):
        return 0
    return max((rss for _, comm, rss in _procesy_relace(proc.pid) if _jmeno(comm) == "claude"),
               default=0) // 1024


def hlidej_rss(hub):
    """Uspí nečinné taby, jejichž Claude přerostl strop paměti. Stejná kritéria
    jako u uspávání po klidu (muze_spat): nepracuje, nečeká na souhlas ani otázku,
    nemá úlohy na pozadí."""
    strop = rss_limit_mb()
    if not strop:
        return
    for session in list(hub.sessions.values()):
        mb = rss_clauda(session)
        if mb < strop:
            continue
        ano, chat = muze_spat(session, RSS_KLID)
        if not ano:
            continue
        if session.uspi(chat):
            core.log(f"tab {session.id}: Claude držel {mb} MB (strop {int(strop)} MB), "
                     f"uspaný v klidu — uvolněno ~{mb} MB"
                     + (f" (konverzace {chat[:8]})" if chat else " (bez konverzace)"), "warn")
            hub.broadcast({"t": "tab-uspany", "id": session.id, "on": True})


def hlidej(hub, every=KAZDYCH):
    """Smyčka na pozadí: projde taby a nečinné uspí."""
    if not podporovano():
        return
    trim_at = time.time()
    while True:
        time.sleep(every)
        try:
            if time.time() - trim_at >= TRIM_KAZDYCH:
                trim_at = time.time()
                core.vrat_pamet_systemu()
        except Exception as exc:
            core.log_error("malloc_trim", exc)
        try:
            hlidej_rss(hub)
        except Exception as exc:
            core.log_error("hlídač paměti Claudea", exc)
        try:
            klid = limit()
            if not klid:
                continue
            if tlak() >= TLAK:
                klid = min(klid, TLAK_MIN * 60)
            for session in list(hub.sessions.values()):
                ano, chat = muze_spat(session, klid)
                if not ano:
                    continue
                mb = pamet_tabu(session)
                if session.uspi(chat):
                    core.log(f"tab {session.id}: uspaný po {int(klid // 60)} min klidu, "
                             f"uvolněno ~{mb} MB"
                             + (f" (konverzace {chat[:8]})" if chat else " (bez konverzace)"))
                    hub.broadcast({"t": "tab-uspany", "id": session.id, "on": True})
        except Exception as exc:
            core.log_error("uspávání tabů", exc)
