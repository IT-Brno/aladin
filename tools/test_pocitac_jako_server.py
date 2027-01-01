"""End to end on loopback: a signed in computer sees the agents of its server space
and its skills arrive there. Real gateway, a real hub as the space."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import types
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="hub-dve-mista-")
os.environ["HUB_GW_DIR"] = os.path.join(TMP, "gateway")
os.environ["HUB_GW_USERS"] = os.path.join(TMP, "users")
os.environ["HUB_GW_FIRMY_DIR"] = os.path.join(TMP, "firmy")
PROSTOR, PC = os.path.join(TMP, "prostor"), os.path.join(TMP, "pc")
for d in (os.environ["HUB_GW_DIR"], PROSTOR, PC):
    os.makedirs(d, exist_ok=True)
os.environ["HOME"] = os.environ["USERPROFILE"] = PC
for k in ("CLAUDE_CONFIG_DIR", "HUB_TEST", "DISPLAY", "WAYLAND_DISPLAY"):
    os.environ.pop(k, None)

from hub import agenti_server, core, postavy, vybava_server, zrcadlo   # noqa: E402
from gateway import server, shared   # noqa: E402
from gateway.accounts import Accounts   # noqa: E402

CHYBY = []


def over(co, ok):
    print(("ok   " if ok else "FAIL ") + co)
    if not ok:
        CHYBY.append(co)


def napis(cesta, obsah):
    os.makedirs(os.path.dirname(cesta), exist_ok=True)
    with open(cesta, "w", encoding="utf-8") as fh:
        fh.write(obsah)


# ── the space: a real hub with gateway_user set ─────────────────────────────
napis(os.path.join(PROSTOR, ".claude", "hub-config.json"),
      json.dumps({"gateway_user": {"email": "t@x.cz", "name": "T", "role": "user"}, "onboarded": True,
                  "project_dirs": [PROSTOR], "browser": ""}))
env = {**os.environ, "HOME": PROSTOR, "USERPROFILE": PROSTOR}
hub = subprocess.Popen([sys.executable, os.path.join(ROOT, "claude-hub.py"), "--no-browser"], env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
try:
    url = ""
    while "?t=" not in url:
        url = hub.stdout.readline()
        if not url:
            raise SystemExit("prostor nenaběhl")
    u = urllib.parse.urlsplit(url.strip().split()[-1])
    threading.Thread(target=lambda: [None for _ in hub.stdout], daemon=True).start()
    prostor = types.SimpleNamespace(port=u.port, token=urllib.parse.parse_qs(u.query)["t"][0], touch=lambda: None)

    ucty = Accounts(os.path.join(TMP, "accounts.db"))
    shared.ACCOUNTS = ucty
    ucty.add("t@x.cz", "heslo-heslo-123", name="t")
    zeton = ucty.issue_token(ucty.get("t@x.cz"), "test", mfa=True)
    gw = server.Gateway(("127.0.0.1", 0), ucty, types.SimpleNamespace(procs={}, get=lambda user: prostor))
    threading.Thread(target=gw.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    # ── the computer signed in to that gateway ───────────────────────────────
    over("zkouška počítače běží v dočasné složce", core.CLAUDE_DIR.startswith(TMP))
    core.save_config({"gw_server": f"http://127.0.0.1:{gw.server_address[1]}", "gw_token": zeton})
    over("počítač je připojený", zrcadlo.pripojeno())

    data, kod = agenti_server._volat({"akce": "sablona", "klic": "rano"})
    over("na serveru vznikne agent", kod == 200 and data["agent"]["id"])
    aid = data["agent"]["id"]
    res = agenti_server.obslouzit({}, lambda: {"agenti": [], "ulohy": [], "tymy": [], "napojeni": []})
    over("počítač ukazuje serverového agenta", bool(res) and aid in [a["id"] for a in res[0]["agenti"]])
    over("nový chat na počítači zná jeho pokyny", bool((postavy.najdi(aid) or {}).get("pokyny")))
    res = agenti_server.obslouzit({"akce": "ukoly"}, dict)
    over("úkoly jsou ze serveru", bool(res) and res[1] == 200 and "ty" in res[0])
    res = agenti_server.obslouzit({"akce": "vlakno-stav"}, dict)
    over("živá čísla jsou ze serveru", bool(res) and res[1] == 200 and "ukoly" in res[0])

    napis(os.path.join(core.CLAUDE_DIR, "skills", "ceny", "SKILL.md"), "---\nname: ceny\n---\nCeník")
    pocet = vybava_server.projit()
    over("skill odešel", pocet == 1)
    over("skill je v prostoru", os.path.isfile(os.path.join(PROSTOR, ".claude", "skills", "ceny", "SKILL.md")))
    over("podruhé se neposílá", vybava_server.projit() == 0)
    gw.shutdown()
    gw.server_close()
finally:
    hub.terminate()
    hub.wait(timeout=15)

print(f"\n{len(CHYBY)} chyb" if CHYBY else "\nvše ok")
sys.exit(1 if CHYBY else 0)
