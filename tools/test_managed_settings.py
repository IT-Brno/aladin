#!/usr/bin/env python3
"""Test gateway/managed_settings.py. Spuštění: python3 tools/test_managed_settings.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "gateway"))
import managed_settings as m

d = tempfile.mkdtemp(); p = os.path.join(d, "x", "managed-settings.json")
assert m.zapsat(p) is True                      # nový soubor
a = json.load(open(p))
assert "mcp__playwright__browser_navigate" in a["permissions"]["allow"]
assert a["autoMode"]["allow"][0] == "$defaults" and m.VYJIMKA in a["autoMode"]["allow"]
assert m.zapsat(p) is False                     # podruhé beze změny
json.dump({"permissions": {"allow": ["Bash(ls)"], "deny": ["Bash(rm *)"]}, "foo": 1,
           "autoMode": {"allow": ["moje pravidlo"]}}, open(p, "w"))
assert m.zapsat(p) is True
b = json.load(open(p))
assert b["foo"] == 1 and b["permissions"]["deny"] == ["Bash(rm *)"] and "Bash(ls)" in b["permissions"]["allow"]
assert b["autoMode"]["allow"][:2] == ["$defaults", "moje pravidlo"]
open(p, "w").write("{rozbité"); 
try: m.zapsat(p); raise SystemExit("mělo selhat")
except ValueError: pass
assert open(p).read() == "{rozbité"             # nečitelný soubor se nepřepíše
print("OK")
