"""
Víc vlastních předplatných Claude na jeden účet a rychlé přepínání mezi nimi.

Když jednomu předplatnému dojde týdenní limit (ve čtvrtek 82 %), přepne člověk
na druhé — svoje, třeba druhý účet Pro — a po obnovení limitu zpátky. Tokeny
leží u brány (workspace.predplatna); tenhle modul je to, co s nimi dělá
/gw/claude:

* `uprav` — přidat, obnovit, přejmenovat, odebrat, přepnout (POST /gw/claude);
* `limity` — skutečný limit každého předplatného (5 h a týden) od Anthropicu.
  Ptá se brána, token z ní neodejde; ven jdou jen procenta;
* `cekej` / `vyzvedni_meta` — přidání přímo v prostoru (bez appky na
  počítači): `claude setup-token` běží v hubu prostoru, brána si token
  vyzvedne a tady si mezitím pamatuje, k čemu patří (nové / obnovení).

Kromě vlastních předplatných účtů má server svoje (workspace.SERVER), přidávají
je administrátoři stejným přihlášením; `serverove` z nich dělá přehled bez tokenů.
"""
import json
import os
import secrets
import threading
import time

from . import config, workspace
from hub import limity as _limity

LIMITY = _limity.Limity()
_lock = threading.Lock()
CEKANI = 15 * 60
def uprav(user, form, bearer=False, ua=""):
    """Změna podle POST /gw/claude. Vrací (změnilo se přihlášení?, id přidaného).

    Starší appka posílá jen {token, label} a „label“ u ní znamená, odkud token
    je; nový token u ní nahrazoval ten jediný. Pozná se podle chybějícího
    `source` a chová se pořád stejně — obnoví aktivní předplatné, nepřidá druhé.
    `ua` = prohlížeč, odkud to přišlo (zdroj u starší stránky v prostoru)."""
    if form.get("remove") is True:
        sid = str(form.get("id") or "")
        if not sid:
            # Starší appka posílá „Odpojit“ bez čísla.
            raise ValueError("Tahle aplikace neví, které předplatné odebrat. Odeber ho v Nastavení → "
                             "Předplatné v prostoru, nebo aplikaci aktualizuj.")
        return workspace.odeber_predplatne(user, sid, form.get("dalsi")), ""
    if form.get("activate"):
        return workspace.set_active_predplatne(user, str(form.get("activate"))), ""
    if form.get("rename"):
        sid = str(form.get("rename"))
        if "email" in form:                       # špatný e-mail nesmí změnit ani název
            workspace.udaje_predplatne(user, sid, email=form.get("email"), tarif=form.get("tarif"))
        workspace.rename_predplatne(user, sid, form.get("label"))
        return False, ""
    if "source" in form:
        sid = workspace.save_predplatne(user, form.get("token"), str(form.get("source") or ""),
                                        label=str(form.get("label") or ""),
                                        replace=str(form.get("replace") or ""))
        return True, sid
    # Starší appka (bearer) nebo starší stránka v prostoru (cookie).
    _items, active = workspace.predplatna(user)
    source = str(form.get("label") or "") if bearer else str(ua or "")[:60]
    sid = workspace.save_predplatne(user, form.get("token"), source, replace=active)
    return True, sid


def limity(user, cekat=0.0, obnovit=False):
    """{"limity": {id: {ok, session, week, …}}, "limity_pocita": bool} pro
    všechna vlastní předplatná účtu. Drží se 5 minut (hub/limity.py)."""
    items, _active = workspace.predplatna(user)
    out, pocita = LIMITY.zjisti({it["id"]: it["token"] for it in items},
                                cekat=cekat, obnovit=obnovit)
    return {"limity": out, "limity_pocita": pocita}


def dopln_emaily(user, dalsi=()):
    """E-mail a tarif k předplatným bez nich, když totéž předplatné (stejná
    organizace) e-mail u toho člověka už jednou má. `dalsi` = další jeho seznamy."""
    items, _active = workspace.predplatna(user)
    zname = {}
    for kdo in (user, *dalsi):
        for it in workspace.predplatna(kdo)[0]:
            # Team a Enterprise sdílí víc lidí, číslo organizace tam člověka neurčí.
            if it["email"] and it["tarif"] not in ("team", "enterprise"):
                zname.setdefault(LIMITY.org(it["token"]), it)
    zname.pop("", None)
    for it in items:
        vzor = None if it["email"] else zname.get(LIMITY.org(it["token"]))
        if vzor:
            try:
                workspace.udaje_predplatne(user, it["id"], email=vzor["email"], tarif=it["tarif"] or vzor["tarif"])
            except ValueError:
                return                     # poškozený soubor: hlásí se jinde


def serverovy_stav(cekat=0.0):
    """Jak je na tom server pro ty, kdo na něm jedou: {"stav", "nazev", "limit"}.
    stav: ok, api (klíč API), chybi (aktivní předplatné odebrané), neplatne
    (Anthropic přihlášení odmítl), zadne (nic nastaveného), porucha
    (server.json nejde přečíst a není z čeho)."""
    if workspace._nezname_predplatne(workspace.SERVER):
        return {"stav": "porucha", "nazev": "", "limit": None}
    items, active, zalozeny = workspace.server_predplatne()
    out = {"stav": "zadne", "nazev": "", "limit": None}
    if not zalozeny or active == workspace.API:
        out["stav"] = "api" if workspace.api_key() else "zadne"
        return out
    item = next((it for it in items if it["id"] == active), None)
    if not item:
        out["stav"] = "chybi"
        return out
    data, _ = LIMITY.zjisti({"server": item["token"]}, cekat=cekat)
    limit = data.get("server")
    out.update(stav="neplatne" if limit and limit.get("druh") == "vyprselo" else "ok",
               nazev=item["label"] or workspace.NAZEV_PREDPLATNEHO, limit=limit)
    return out


def serverove(cekat=0.0, obnovit=False, admin=None):
    """Seznam předplatných serveru pro administrátora — bez tokenů."""
    items, active, zalozeny = workspace.server_predplatne()
    klic = bool(workspace.api_key())
    if not zalozeny and klic:
        active = workspace.API
    limity_, pocita = LIMITY.zjisti({it["id"]: it["token"] for it in items},
                                    cekat=cekat, obnovit=obnovit)
    if admin:
        dopln_emaily(workspace.SERVER, (admin,))
        items = workspace.server_predplatne()[0]
    return {"items": [workspace.predplatne_verejne(it, active) for it in items], "aktivni": active,
            "chyba": (workspace.CHYBA_SERVER + workspace.CHYBA_DAL
                      if workspace._nacti_predplatne(workspace.SERVER)[1] else ""),
            "klic_api": klic, "limity": limity_, "limity_pocita": pocita,
            "stav": serverovy_stav(cekat)["stav"]}


STOPKY = {"chybi": "administrátor aktivní předplatné serveru odebral",
          "neplatne": "přihlášení předplatného serveru už neplatí",
          "zadne": "server už nemá klíč API ani předplatné",
          "api": "server jede na klíči API a ten tenhle účet nedostává"}


def stopka(user):
    """Účet na předplatném serveru, které není, nebo s údaji, které nejdou
    přečíst: nová zpráva neodejde a nic jiného se místo něj samo nepoužije.
    Stejný tvar jako stopka limitů."""
    if workspace.nezname(user):
        return {"predplatne": True, "do": 0,
                "text": workspace.chyba_udaju(user) + " Nová zpráva neodejde."}
    from . import kredit
    if workspace.zdroj_predplatneho(user) != "server":
        return kredit.stopka(user)
    stav = serverovy_stav(cekat=2.5)["stav"]
    if stav in ("ok", "api", "zadne"):
        # „Zadne“ u účtu, který na server nikdo nezapsal, je čerstvý server —
        # tam se každý přihlásí sám.
        if not workspace.pristup_claude(user)["chybi"]:
            return kredit.stopka(user)
    proc = STOPKY[stav]
    return {"predplatne": True, "do": 0,
            "text": f"Předplatné serveru teď není k dispozici: {proc}. Nová zpráva neodejde. "
                    "Požádej administrátora, nebo se v Nastavení → Předplatné přepni na svoje."}


def _cekajici_path():
    return os.path.join(config.CLAUDE_TOKENS_DIR, "cekajici.json")


def _cekajici():
    """Rozdělaná přihlášení. Na disku, aby cíl přežil restart brány; co nejde
    přečíst, jako by nebylo — token se pak neuloží nikam."""
    try:
        with open(_cekajici_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _zapis_cekajici(data):
    os.makedirs(config.CLAUDE_TOKENS_DIR, mode=0o700, exist_ok=True)
    now = time.time()
    workspace._zapis_text(_cekajici_path(), json.dumps(
        {k: v for k, v in data.items() if now - v.get("t", 0) <= CEKANI}, ensure_ascii=False))


def cekej(user, replace="", label="", email="", tarif="", server=False):
    """Prostor začíná přihlášení (`claude setup-token`) — k čemu token bude
    (a e-mail a tarif účtu, které z tokenu zjistit nejde). `server` = do seznamu
    serveru, ne k účtu. Vrací číslo běhu; token se uloží jen s ním."""
    run = secrets.token_hex(8)
    with _lock:
        data = _cekajici()
        data[str(user["id"])] = {"run": run, "replace": str(replace or "")[:16],
                                 "label": str(label or "")[:80], "email": str(email or "")[:120],
                                 "tarif": str(tarif or "")[:16],
                                 "server": bool(server), "t": time.time()}
        _zapis_cekajici(data)
    return run


def ceka(user):
    """Rozdělané přihlášení v prostoru účtu, nebo None (žádné / vypršelo)."""
    meta = _cekajici().get(str(user["id"]))
    if not isinstance(meta, dict) or time.time() - meta.get("t", 0) > CEKANI:
        return None
    return meta


def zrus(user):
    with _lock:
        data = _cekajici()
        if data.pop(str(user["id"]), None) is not None:
            _zapis_cekajici(data)


def vyzvedni_meta(user, run):
    """K čemu je právě vyzvednutý token; jednorázové. None = nevíme (vypršelo,
    jiný běh) a token se zahodí."""
    with _lock:
        meta = ceka(user)
        if not meta or not run or meta.get("run") != run:
            return None
        data = _cekajici()
        data.pop(str(user["id"]), None)
        _zapis_cekajici(data)
    return meta
