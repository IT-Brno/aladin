"""
Archiv účtů: člověk, který na serveru skončil, ale jeho data zůstávají.

Archivovaný účet je zároveň deaktivovaný (nepřihlásí se, jeho prostor
neběží, nemá přístup do cizích prostorů) a navíc zmizí ze seznamů — z Členů
a ze Statistik ukáže jen sbalený oddíl Archiv. Z archivu jde vrátit jedním
klikem. Seznam je v `gateway/archiv.json` ({e-mail: {kdy, kdo}}), účty
v databázi se nemění.
"""
import json
import os
import time

from . import config

SOUBOR = os.path.join(config.GATEWAY_DIR, "archiv.json")


def _nacti():
    try:
        with open(SOUBOR, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def vsichni():
    """{e-mail malými písmeny: {"kdy": čas, "kdo": e-mail správce}}"""
    return _nacti()


def je(email):
    return str(email or "").strip().lower() in _nacti()


def uloz(email, kdo=""):
    data = _nacti()
    data[str(email).strip().lower()] = {"kdy": int(time.time()), "kdo": str(kdo or "")[:120]}
    _zapis(data)


def vrat(email):
    data = _nacti()
    if data.pop(str(email).strip().lower(), None) is not None:
        _zapis(data)


def _zapis(data):
    os.makedirs(os.path.dirname(SOUBOR), exist_ok=True)
    tmp = SOUBOR + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, SOUBOR)


def bez_archivu(radky):
    """Řádky účtů bez archivovaných."""
    a = _nacti()
    return [r for r in radky if str(r.get("email") or "").lower() not in a]
