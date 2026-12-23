"""
Profilovky lidí na serveru (/gw/profilovka).

Jeden obrázek na účet, čtverec z prohlížeče do 700 kB. Čte a mění ho jen jeho
majitel: appka na počítači tokenem zařízení, hub v prostoru žetonem prostoru
(ověřuje gateway/server.py, _gw_nastaveni). Soubor je vedle osobního nastavení,
GATEWAY_DIR/nastaveni/<uid>.profilovka (0600).
"""
import base64
import os

from hub.profilovka import MAX, typ, verze, z_base64

from . import nastaveni_sync


def _cesta(user):
    return os.path.join(nastaveni_sync.DIR, "%d.profilovka" % int(user["id"]))


def nacti(user):
    try:
        with open(_cesta(user), "rb") as fh:
            data = fh.read(MAX + 1)
    except OSError:
        return None
    return data if len(data) <= MAX and typ(data) else None


def zapsat(user, data):
    cesta = _cesta(user)
    if data is None:
        try:
            os.remove(cesta)
        except FileNotFoundError:
            pass
        return
    os.makedirs(nastaveni_sync.DIR, mode=0o700, exist_ok=True)
    tmp = f"{cesta}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, cesta)


def obsluha(user, method, form, query):
    """GET ?od=<verze> → obrázek, jen když je jiný. POST {obr: base64 | ""}."""
    if method == "POST":
        try:
            zapsat(user, z_base64(form["obr"]) if form.get("obr") else None)
        except ValueError as exc:
            return {"error": str(exc)}, 400
        return {"ok": True, "verze": verze(nacti(user))}, 200
    if method != "GET":
        return {"error": "Jen GET nebo POST."}, 405
    data = nacti(user)
    out = {"ok": True, "verze": verze(data)}
    if data and (query.get("od") or [""])[0] != out["verze"]:
        out["obr"] = base64.b64encode(data).decode("ascii")
    return out, 200
