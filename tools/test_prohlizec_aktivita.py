"""Živé sledování prohlížeče: brána drží proud událostí a Claude si je čte (gateway/prohlizece.py)."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from gateway import prohlizece  # noqa: E402

b = prohlizece.Broker()
r = b.call(1, "aktivita", {})
assert not r["ok"] and "zapnuté" in r["error"], r

now = time.time() * 1000
n = b.aktivita_pridej(1, "abcdefgh", "Chrome", [
    {"t": now - 5000, "typ": "klik", "co": "tlačítko „Odeslat“", "url": "https://x.cz/", "title": "Formulář", "karta": 7},
    {"t": now - 1000, "typ": "psani", "co": "pole „Jméno“: Pavel", "karta": 7},
    {"t": now, "typ": "hack", "co": "tohle se zahodí"},
], [{"karta": 7, "url": "https://x.cz/", "title": "Formulář", "text": "Vítejte " * 600, "aktivni": True}])
assert n == 3, n
out = b.call(1, "aktivita", {})
assert out["ok"] and out["prohlizec"] == "Chrome"
res = out["result"]
assert [e["typ"] for e in res["udalosti"]] == ["klik", "psani"] and res["zive"] is True
assert len(res["vidim"][0]["text"]) <= 2500 and res["vidim"][0]["aktivni"]
za = res["za"]
# jen novinky
assert b.call(1, "aktivita", {"za": za})["result"]["udalosti"] == []
# čekání na novou událost se probudí hned, jak přijde
def pozdeji():
    time.sleep(0.3)
    b.aktivita_pridej(1, "abcdefgh", "Chrome", [{"typ": "posun", "co": "dolů"}], [])
t = threading.Thread(target=pozdeji); t.start()
t0 = time.time()
res = b.call(1, "aktivita", {"za": za, "cekej_s": 5})["result"]
assert [e["typ"] for e in res["udalosti"]] == ["posun"] and time.time() - t0 < 3
t.join()
# jiný člověk nic nevidí; vypnutí sledování smaže data
assert not b.call(2, "aktivita", {})["ok"]
assert b.aktivita_konec(1) and not b.call(1, "aktivita", {})["ok"]
print("ok")
