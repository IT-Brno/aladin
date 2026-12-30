"""Wakes sleeping spaces for their scheduled tasks.

The scheduler (hub/naplanovane.py) lives inside the space, and the gateway puts
a space without a browser to sleep — its tasks then waited until somebody opened
it. The gateway therefore reads each sleeping space's schedule and starts the
space once a task is due; the space's own scheduler then runs it.

A space can also declare extra wake-up times for its own runner in
~/.claude/hub-buzeni.json:
    {"buzeni": [{"typ": "pracovni", "cas": "06:50"}, {"typ": "hodinove", "cas": "00:15"}]}
The file is user-controlled: it is size-limited, validated strictly and can wake
the space at most once per MIN_GAP_S.

A space is also woken for a queued message (hub/fronta.py) and for a scheduled
task that were waiting for a stop or the brake (gateway/brzda.py), once these
let them through.

A wake-up never puts another space to sleep and keeps one slot free for people.
"""
import datetime
import json
import re
import threading
import time

from hub import fronta, naplanovane, restart

from . import safefs, workspace

EVERY_S = 60
SCHEDULE = ".claude/hub-naplanovane.json"
DECLARED = ".claude/hub-buzeni.json"
MAX_SCHEDULE = 8 * 1024 * 1024
MAX_DECLARED = 16 * 1024       # bytes
MAX_ENTRIES = 20
QUEUE = ".claude/hub-fronta.json"
RESTORE = ".claude/hub-restore.json"
MAX_STATE = 8 * 1024 * 1024
TRIES = 3                      # wake-ups for one waiting message or task
AGAIN_S = 30 * 60              # and the pause between them
MIN_GAP_S = 60 * 60            # declared wake-ups of one space
LATE_S = 60 * 60               # a declared term missed by more than this is dropped
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def due(text, now):
    """(id, term) of every enabled task that is due, from the schedule file."""
    try:
        tasks = json.loads(text or "{}").get("ulohy") or []
    except (ValueError, AttributeError, RecursionError):
        return []
    if not isinstance(tasks, list):
        return []
    out = []
    for task in tasks[:naplanovane.MAX_ULOH]:
        try:
            if not task.get("zapnuto", True):
                continue
            since = max(int(task.get("posledni") or 0),
                        int(task.get("od") or task.get("vytvoreno") or 0))
            if not since:
                continue
            term = naplanovane.dalsi_beh(task.get("kdy"), datetime.datetime.fromtimestamp(since))
            # Older terms are dropped by the scheduler, no reason to wake for them.
            if term and term <= now and ((now - term).total_seconds() <= naplanovane.DOHNAT_S
                                         or task.get("ceka") == int(term.timestamp())):
                out.append((str(task.get("id")), term))
        except Exception:      # a broken task must not stop the others
            continue
    return out


def waiting(text, now):
    """Ids of the scheduled tasks the brake is holding (hub/naplanovane.py)."""
    try:
        tasks = json.loads(text or "{}").get("ulohy") or []
        marked = {str(t.get("id")): t.get("ceka") for t in tasks[:naplanovane.MAX_ULOH] if t.get("ceka")}
    except (ValueError, AttributeError, TypeError, RecursionError):
        return set()
    return {(i, term) for i, term in due(text, now) if marked.get(i) == int(term.timestamp())}


def queued(text, state, now):
    """Ids of the messages that would be delivered if the space ran: not typed
    yet, not paused, and their chat is among the tabs the space restores."""
    try:
        data = json.loads(text or "{}")
        saved = json.loads(state or "{}")
        age = now.timestamp() - float(saved.get("at") or 0)
        if age > (restart.MAX_AGE if saved.get("duvod") == "restart" else restart.MAX_AGE_CLOSED):
            return []
        chats = {t.get(key) for t in saved.get("tabs") or [] for key in ("resume", "chat")} - {"", None}
        paused = set(data.get("pauza") or [])
        return [str(p["id"]) for p in (data.get("zpravy") or [])[:500]
                if p.get("stav") == "ceka" and not p.get("typed")
                and p.get("chat") in chats and p.get("chat") not in paused
                and now.timestamp() - float(p.get("ts") or 0) / 1000 < fronta.STARE_S]
    except (ValueError, AttributeError, TypeError, KeyError, RecursionError):
        return []


def _blocked(accounts, user):
    """Would a new turn be refused right now (stop from limits, or the brake)?"""
    from . import brzda, predplatna, registrace, spotreba
    out = registrace.stopka(spotreba.stopka_pro(accounts.list(), user), user)
    return bool(out.get("stopka") or predplatna.stopka(user) or brzda.stopka(user))


def _valid(entry):
    """A declared entry exactly in the scheduler's format, nothing repaired."""
    if not isinstance(entry, dict) or set(entry) - {"typ", "cas", "dny", "den"}:
        return False
    days, day = entry.get("dny", []), entry.get("den", 1)
    return (entry.get("typ") in naplanovane.TYPY
            and isinstance(entry.get("cas"), str) and bool(_TIME.fullmatch(entry["cas"]))
            and isinstance(days, list) and len(days) <= 7
            and all(type(d) is int and 0 <= d <= 6 for d in days)
            and type(day) is int and 1 <= day <= 28)


def declared(text, now):
    """Terms of the declared wake-ups that fell due within the last LATE_S."""
    try:
        entries = json.loads(text or "{}").get("buzeni")
    except (ValueError, AttributeError, RecursionError):
        return []
    if not isinstance(entries, list):
        return []
    out = []
    for entry in entries[:MAX_ENTRIES]:
        if not _valid(entry):
            continue
        term = naplanovane.dalsi_beh(entry, now - datetime.timedelta(seconds=LATE_S))
        if term and term <= now:
            out.append(term)
    return out


def check(accounts, hubs, woken, last=None, now=None, tries=None, blocked=None):
    """One round. `woken` remembers terms already handled (one wake per term),
    `last` when each space was woken by its declared times, `tries` the wake-ups
    spent on what waits for the brake: {(uid, what): (count, when)}."""
    now = now or datetime.datetime.now()
    last = {} if last is None else last
    tries = {} if tries is None else tries
    blocked = blocked or (lambda user: _blocked(accounts, user))
    # Forget terms too old to come back, the set would grow for ever.
    old = now - datetime.timedelta(seconds=2 * naplanovane.DOHNAT_S)
    woken.difference_update({key for key in woken if key[-1] < old})
    started = []
    for row in accounts.list():
        uid = row["id"]
        if row.get("disabled") or hubs.running(uid):
            continue
        try:
            user = accounts.by_id(uid)
            if not user:
                continue
            home = workspace.home_for(user)
            text = safefs.read_text(home, SCHEDULE, limit=MAX_SCHEDULE)
            held = waiting(text, now)
            tasks = [(uid,) + item for item in due(text, now) if item not in held]
            tasks = [key for key in tasks if key not in woken]
            pending = [("task",) + item for item in held]
            queue = safefs.read_text(home, QUEUE, limit=MAX_STATE)
            if queue:
                state = safefs.read_text(home, RESTORE, limit=MAX_STATE)
                pending += [("message", i) for i in queued(queue, state, now)]
            if pending and blocked(user):
                # Forget the tries: it is woken again as soon as it may run.
                for key in [k for k in tries if k[0] == uid]:
                    del tries[key]
                pending = []
            ready = []
            for what in pending:
                count, when = tries.get((uid, what), (0, None))
                if count < TRIES and (not when or (now - when).total_seconds() >= AGAIN_S):
                    ready.append((uid, what))
            extra = []
            if uid not in last or (now - last[uid]).total_seconds() >= MIN_GAP_S:
                text = safefs.read_text(home, DECLARED, limit=MAX_DECLARED)
                extra = [(uid, "declared", term) for term in declared(text, now)]
                extra = [key for key in extra if key not in woken]
            if not tasks and not extra and not ready:
                continue
            hubs.get(user, evict=False)
            for key in ready:
                tries[key] = (tries.get(key, (0, None))[0] + 1, now)
            woken.update(tasks + extra)
            if extra:
                last[uid] = now
            started.append(uid)
        except Exception as exc:      # full server etc.: try again next round
            print(f"budík: prostor {uid}: {exc}", flush=True)
    return started


def start(accounts, hubs):
    def loop():
        woken, last, tries = set(), {}, {}
        while True:
            time.sleep(EVERY_S)
            try:
                check(accounts, hubs, woken, last, tries=tries)
            except Exception as exc:
                print(f"budík: {exc}", flush=True)

    threading.Thread(target=loop, daemon=True, name="budik").start()
