"""Signed in computer shows the agents of the server space (hub/agenti_server.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hub import agenti_server, zrcadlo   # noqa: E402

CHYBY = []


def over(co, ok):
    print(("ok   " if ok else "FAIL ") + co)
    if not ok:
        CHYBY.append(co)


volani = []
TADY = {"agenti": [{"id": "a1", "nazev": "Účetní"}, {"id": "jen", "nazev": "Jen tady"}],
        "ulohy": [], "tymy": [{"id": "t9", "nazev": "Obchod"}], "napojeni": ["beeper"]}
SERVER = {"agenti": [{"id": "a1", "nazev": "Účetní"}], "ulohy": [], "tymy": [{"id": "t1", "nazev": "Obchod"}],
          "napojeni": ["google"]}


def odpoved(payload):
    volani.append(payload)
    if payload.get("akce"):
        return {"ty": []}, 200
    return {k: list(v) for k, v in SERVER.items()}, 200


zrcadlo.pripojeno = lambda: True
agenti_server._volat = odpoved

data, kod = agenti_server.obslouzit({}, lambda: TADY)
over("seznam je ze serveru", data["ze_serveru"] and kod == 200)
over("agent jen v počítači zůstane", [a["id"] for a in data["agenti"]] == ["a1", "jen"])
over("tým se stejným jménem se nezdvojí", [t["id"] for t in data["tymy"]] == ["t1"])
over("napojení z obou stran", data["napojeni"] == ["beeper", "google"])
over("úkoly jdou na server", agenti_server.obslouzit({"akce": "ukoly"}, dict) == ({"ty": []}, 200))
over("agent jen v počítači se obslouží tady", agenti_server.obslouzit({"akce": "uloz", "id": "jen"}, dict) is None)
over("export zůstává v počítači", agenti_server.obslouzit({"akce": "export", "id": "a1"}, dict) is None)


def spadne(payload):
    raise OSError("HTTP 502")


agenti_server._volat = spadne
over("nedostupný server = data z počítače", agenti_server.obslouzit({}, dict) is None)
agenti_server._volat = odpoved
over("po chybě se chvíli neptá", agenti_server.obslouzit({}, lambda: TADY) is None)
agenti_server._STAV["chyba_do"] = 0
agenti_server._volat = lambda p: ({"agenti": [], "ulohy": [], "tymy": []}, 200)
over("server bez agentů = data z počítače", agenti_server.obslouzit({}, lambda: TADY) is None)
over("a chvíli se ho neptá ani na úkoly", agenti_server.obslouzit({"akce": "ukoly"}, dict) is None)
agenti_server._STAV["prazdny_do"] = 0
agenti_server._volat = odpoved
zrcadlo.pripojeno = lambda: False
over("bez přihlášení se server nevolá", agenti_server.obslouzit({}, lambda: TADY) is None)

print(f"\n{len(CHYBY)} chyb" if CHYBY else "\nvše ok")
sys.exit(1 if CHYBY else 0)
