#!/usr/bin/env python3
"""Generate updates.json for a signed Firefox .xpi (self-distributed, AMO "Na vlastní pěst").

    ./updates.py <signed.xpi> <https://url/where/the.xpi/will/be> [updates.json]

Upload updates.json as `updates.txt` next to `updates.php` (WEDOS blocks static .json).
Reads id + version from the xpi's manifest, keeps older entries already in updates.json,
writes the new one with sha256. Upload both the .xpi and updates.json to the update_url folder.
"""
import hashlib, json, os, sys, zipfile

xpi, url = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else "updates.json"
m = json.loads(zipfile.ZipFile(xpi).read("manifest.json"))
gecko = m["browser_specific_settings"]["gecko"]
eid, ver = gecko["id"], m["version"]
sha = hashlib.sha256(open(xpi, "rb").read()).hexdigest()
data = json.load(open(out)) if os.path.exists(out) else {"addons": {}}
lst = [u for u in data["addons"].setdefault(eid, {"updates": []})["updates"] if u["version"] != ver]
lst.append({"version": ver, "update_link": url, "update_hash": "sha256:" + sha,
            "applications": {"gecko": {"strict_min_version": gecko.get("strict_min_version", "142.0")}}})
data["addons"][eid]["updates"] = lst
json.dump(data, open(out, "w"), indent=2)
print(f"{eid} {ver} → {out}")
