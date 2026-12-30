#!/usr/bin/env python3
"""Waking sleeping spaces (gateway/budik.py). Run: python3 tools/test_budik.py"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gateway import budik, server, workspace  # noqa: E402

NOW = dt.datetime(2026, 11, 27, 10, 30)     # Friday


def ts(*a):
    return int(time.mktime(dt.datetime(*a).timetuple()))


def task(**kw):
    return {"id": "t1", "kdy": {"typ": "denne", "cas": "10:00"}, "od": ts(2026, 11, 26, 12, 0), **kw}


def schedule(*tasks):
    return json.dumps({"ulohy": list(tasks)})


def wakes(*entries):
    return json.dumps({"buzeni": list(entries)})


class Due(unittest.TestCase):
    def test_due_task(self):
        self.assertEqual(budik.due(schedule(task()), NOW), [("t1", NOW.replace(minute=0))])

    def test_not_due(self):
        for t in (task(zapnuto=False), task(posledni=ts(2026, 11, 27, 10, 1)), task(od=0),
                  task(kdy={"typ": "denne", "cas": "11:00"}, od=ts(2026, 11, 27, 9, 0)),
                  task(od=ts(2026, 11, 20, 9, 0), kdy={"typ": "tydne", "cas": "09:30", "dny": [5]})):
            self.assertEqual(budik.due(schedule(t), NOW), [], t)

    def test_garbage(self):
        for text in (None, "", "[1]", "x", '{"ulohy": 5}', '{"ulohy": "ab"}', "[" * 100000,
                     schedule(task(od=10 ** 30), 7)):
            self.assertEqual(budik.due(text, NOW), [])


class Declared(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(budik.declared(wakes({"typ": "denne", "cas": "10:00"}), NOW), [NOW.replace(minute=0)])
        self.assertEqual(budik.declared(wakes({"typ": "hodinove", "cas": "00:15"}), NOW),
                         [NOW.replace(minute=15)])

    def test_future_or_long_past(self):
        for cas in ("10:31", "09:29"):
            self.assertEqual(budik.declared(wakes({"typ": "denne", "cas": cas}), NOW), [], cas)

    def test_strict(self):
        ok = {"typ": "denne", "cas": "10:00"}
        for bad in ({"cas": "10:00"}, {**ok, "typ": "stale"}, {**ok, "cas": "10:0"}, {**ok, "cas": 1000},
                    {**ok, "dny": ["1"]}, {**ok, "dny": [7]}, {**ok, "dny": [True]}, {**ok, "den": 29},
                    {**ok, "navic": 1}, "10:00", None):
            self.assertEqual(budik.declared(wakes(bad), NOW), [], bad)
        for text in (None, "x", "[]", '{"buzeni": {}}', "[" * 100000):
            self.assertEqual(budik.declared(text, NOW), [])

    def test_only_first_entries(self):
        bad = [{}] * budik.MAX_ENTRIES
        self.assertEqual(budik.declared(wakes(*bad, {"typ": "denne", "cas": "10:00"}), NOW), [])


class Accounts:
    def __init__(self, *ids, disabled=()):
        self.rows = [{"id": i, "disabled": i in disabled} for i in ids]

    def list(self):
        return self.rows

    def by_id(self, uid):
        return {"id": uid}


class Hubs:
    def __init__(self, full=False):
        self.full, self.up, self.started = full, set(), []

    def running(self, uid):
        return uid in self.up

    def get(self, user, evict=True):
        assert not evict
        if self.full:
            raise RuntimeError("plno")
        self.up.add(user["id"])
        self.started.append(user["id"])


class Check(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.home_for = workspace.home_for
        workspace.home_for = lambda u: os.path.join(self.dir, str(u["id"]))

    def tearDown(self):
        workspace.home_for = self.home_for
        shutil.rmtree(self.dir)

    def write(self, uid, rel, text):
        path = os.path.join(self.dir, str(uid), rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def test_one_wake_per_term_and_retry_when_full(self):
        self.write(1, budik.SCHEDULE, schedule(task()))
        self.write(2, budik.SCHEDULE, schedule(task()))
        accounts, woken = Accounts(1, 2, 3, disabled=(2,)), set()
        self.assertEqual(budik.check(accounts, Hubs(full=True), woken, {}, NOW), [])
        hubs = Hubs()
        self.assertEqual(budik.check(accounts, hubs, woken, {}, NOW), [1])
        hubs.up.clear()                        # fell asleep again
        self.assertEqual(budik.check(accounts, hubs, woken, {}, NOW), [])

    def test_declared_is_rate_limited(self):
        self.write(1, budik.DECLARED, wakes(*[{"typ": "hodinove", "cas": f"00:{m:02d}"} for m in range(0, 20)]))
        hubs, woken, last, hours = Hubs(), set(), {}, 6
        for minute in range(hours * 60):
            hubs.up.clear()
            budik.check(Accounts(1), hubs, woken, last, NOW + dt.timedelta(minutes=minute))
        self.assertLessEqual(len(hubs.started), hours)
        self.assertGreaterEqual(len(hubs.started), hours - 1)

    def test_link_and_oversize_ignored(self):
        text = wakes({"typ": "denne", "cas": "10:00"})
        self.write(1, "elsewhere.json", text)
        os.makedirs(os.path.join(self.dir, "1", ".claude"))
        os.symlink("../elsewhere.json", os.path.join(self.dir, "1", budik.DECLARED))
        self.write(2, budik.DECLARED, text + " " * budik.MAX_DECLARED)
        self.assertEqual(budik.check(Accounts(1, 2), Hubs(), set(), {}, NOW), [])

    def test_old_terms_forgotten(self):
        woken = {(1, "t1", NOW - dt.timedelta(days=3)), (1, "t1", NOW)}
        budik.check(Accounts(), Hubs(), woken, {}, NOW)
        self.assertEqual(len(woken), 1)


class Room(unittest.TestCase):
    """A wake-up must not evict anybody and keeps one slot free."""

    def manager(self, size, alive):
        class Proc:
            conns, last_active, uid = 0, 0, 0

            def alive(self):
                return True

            def stop(self, *a):
                raise AssertionError("evicted")

        m = server.HubManager.__new__(server.HubManager)
        import threading
        m._lock, m.mode, m.max_sessions = threading.Lock(), "x", size
        m.procs = {i: Proc() for i in range(alive)}
        return m

    def test_no_eviction(self):
        for size, alive in ((4, 3), (4, 4), (1, 1)):
            with self.assertRaises(RuntimeError):
                self.manager(size, alive).get({"id": 99}, evict=False)


if __name__ == "__main__":
    unittest.main()
