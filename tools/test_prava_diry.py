#!/usr/bin/env python3
"""An administrator must not get past the other member checks."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from gateway import tym  # noqa: E402

BOSS = {"id": 1, "email": "o@x.test", "role": "admin", "owner": 1}
SUBS = {"id": 2, "email": "s@x.test", "role": "admin", "owner": 0}


class Ucty:
    def is_owner(self, u):
        return bool(u.get("owner"))

    def manages_subscriptions(self, u):
        return True

    def get(self, email):
        return next((u for u in (BOSS, SUBS) if u["email"] == email), None)

    def list(self):
        return [BOSS, SUBS]

    def by_id(self, i):
        return next((u for u in (BOSS, SUBS) if u["id"] == i), None)


class Straz(unittest.TestCase):
    def odmitne(self, action, form):
        with self.assertRaises(PermissionError):
            tym._guard(Ucty(), SUBS, action, form)

    def test_admin_neobejde_kontroly(self):
        for action in ("heslo", "overeni", "role", "pozvat", "clen-pozvat"):
            self.odmitne(action, {"id": 1, "role": "admin"})

    def test_ucet_hlavniho_nemeni(self):
        self.odmitne("predplatne-odebrat", {"id": 1})

    def test_posta_jen_majitel(self):
        self.odmitne("posta-ulozit", {})
        self.odmitne("posta-smazat", {})

    def test_predplatne_spravovat_smi(self):
        self.assertFalse(tym._guard(Ucty(), SUBS, "predplatne-odebrat", {"id": 2}))


if __name__ == "__main__":
    unittest.main()
