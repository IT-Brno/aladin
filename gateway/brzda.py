"""
Brzda sdíleného předplatného: ať jeden člověk nevyčerpá 5hodinový
nebo týdenní limit dlouho před jeho obnovením. Vypnutá, dokud ji administrátor
nezapne (Nastavení → Členové, nebo `claude-hub-admin brzda zapnout`).

Čára říká, kolik limitu smí být vyčerpáno podle času do obnovení. Týdenní okno
má stejný tvar roztažený na 7 dní. Je měkká: rozdělaná práce doběhne, jen nová
zpráva počká, dokud čára nedojde k dnešnímu čerpání. Když limit neznáme nebo je
starý, nebrzdí se.

Platí jen pro účty na předplatném serveru — ne pro ty, kdo jedou na „Moje
osobní“, ani pro klíč API (ten limity 5 h / týden nemá). Buď pro všechny z nich,
nebo jen pro vybrané účty; čára se vždycky měří z celkového čerpání serveru.
"""
import hashlib
import json
import math
import os
import threading
import time

from . import config, predplatna, spotreba, workspace

# (hodin do obnovení 5h okna, nejvýš vyčerpáno %); mezi body přímka.
KRIVKA = ((4.0, 50.0), (3.0, 75.0), (2.0, 90.0), (1.0, 95.0), (0.5, 98.0), (0.25, 99.0),
          (1 / 12, 99.5))
OKNA = (("session", 5 * 3600, "5hodinového"), ("week", 7 * 86400, "týdenního"))
STARE = 15 * 60        # starší údaj o limitu už nic nezastaví
CEKAT = 2.5            # hook i hub čekají na bránu jen pár vteřin


def _cesta():
    return os.path.join(config.GATEWAY_DIR, "brzda.json")


PRO = ("vsichni", "vybrane")
_zamek = threading.Lock()


def _ok(data):
    return (isinstance(data, dict) and data.get("pro", "vsichni") in PRO
            and isinstance(data.get("ucty", []), list)
            and all(isinstance(u, dict) and isinstance(u.get("id"), int) for u in data.get("ucty", [])))


def _nacti():
    """(nastavení, porouchané?). Poškozený soubor brzdu nevypne: platí poslední
    dobrá kopie (jako u voleb předplatného, workspace._nacti)."""
    data, porucha = workspace._nacti(_cesta(), _ok)
    return data or {}, porucha


def zapnuta():
    return bool(_nacti()[0].get("zapnuto"))


def pro_koho():
    """"vsichni" (na předplatném serveru), nebo "vybrane"."""
    return _nacti()[0].get("pro") or "vsichni"


def vybrany(user):
    # E-mail vedle čísla: sqlite čísla smazaných účtů používá znovu.
    email = str(user.get("email") or "").lower()
    return any(u["id"] == user.get("id") and str(u.get("email") or "").lower() == email
               for u in _nacti()[0].get("ucty") or [])


def _zapis(data):
    os.makedirs(config.GATEWAY_DIR, exist_ok=True)
    workspace._zapis_json(_cesta(), data)


def nastav(zapnout=None, kdo="", pro=None, ucty=None):
    """Zapíše nastavení (None = neměnit). `ucty` = řádky vybraných účtů."""
    if pro not in (None, *PRO):
        raise ValueError("Neznámá volba, pro koho brzda platí.")
    with _zamek:
        data, porucha = _nacti()
        if porucha:
            raise workspace.Necitelne("Uložené nastavení brzdy je poškozené (brzda.json). "
                                      "Nic se nezměnilo, opravit to musí správce serveru.")
        novy = {"zapnuto": bool(data.get("zapnuto")), "pro": data.get("pro") or "vsichni",
                "ucty": data.get("ucty") or []}
        if zapnout is not None:
            novy["zapnuto"] = bool(zapnout)
        if pro is not None:
            novy["pro"] = pro
        if ucty is not None:
            novy["ucty"] = [{"id": int(u["id"]), "email": str(u["email"])} for u in ucty]
        if (pro is not None or ucty is not None) and novy["pro"] == "vybrane" and not novy["ucty"]:
            raise ValueError("Zaškrtni aspoň jeden účet, pro který má brzda platit.")
        _zapis({**novy, "kdo": kdo, "kdy": int(time.time())})


def zapomen(user):
    """Smazaný účet z výběru vypadne."""
    with _zamek:
        data, porucha = _nacti()
        zbyle = [u for u in data.get("ucty") or [] if u["id"] != user.get("id")]
        if not porucha and len(zbyle) != len(data.get("ucty") or []):
            _zapis({**data, "ucty": zbyle})


def znacka():
    """Otisk nastavení — podle něj brána pozná, že běžící prostor má starou odpověď."""
    data = _nacti()[0]
    return hashlib.sha256(json.dumps([data.get("zapnuto"), data.get("pro"), data.get("ucty")],
                                     sort_keys=True).encode()).hexdigest()[:16]


def povoleno(zbyva, okno):
    """Kolik % limitu smí být vyčerpáno, když do obnovení zbývá `zbyva` vteřin."""
    hodin = max(0.0, zbyva) / okno * 5
    if hodin >= KRIVKA[0][0]:
        return KRIVKA[0][1]
    for (h1, p1), (h2, p2) in zip(KRIVKA, KRIVKA[1:]):
        if hodin >= h2:
            return p2 + (p1 - p2) * (hodin - h2) / (h1 - h2)
    return KRIVKA[-1][1]


def cekat_s(cerpano, zbyva, okno):
    """Za kolik vteřin bude čerpání `cerpano` % zase povolené (0 = hned).
    Nad poslední bod čáry to jde až s obnovením limitu."""
    if cerpano <= povoleno(zbyva, okno):
        return 0.0
    if cerpano > KRIVKA[-1][1]:
        return max(0.0, zbyva)
    for (h1, p1), (h2, p2) in zip(KRIVKA, KRIVKA[1:]):
        if p1 <= cerpano <= p2:
            hodin = h1 - (h1 - h2) * (cerpano - p1) / (p2 - p1)
            return max(0.0, zbyva - hodin / 5 * okno)
    return 0.0


def doba(vterin):
    minut = max(1, math.ceil(vterin / 60))
    dny, zbytek = divmod(minut, 1440)
    hodin, minut = divmod(zbytek, 60)
    if dny:
        return f"{dny} d" + (f" {hodin} h" if hodin else "")
    if hodin:
        return f"{hodin} h" + (f" {minut} min" if minut else "")
    return f"{minut} min"


def vyhodnot(limit, now=None):
    """Z limitu předplatného (hub/limity.py) {"pct", "povoleno", "cekat", "okno"}
    toho okna, které drží nejdéle, nebo None (nebrzdí se)."""
    now = now or time.time()
    if not limit or not limit.get("ok") or now - float(limit.get("cas") or 0) > STARE:
        return None
    out = None
    for klic, delka, nazev in OKNA:
        w = limit.get(klic) or {}
        obnova = spotreba._resets_ts(w.get("resets"))
        if w.get("pct") is None or not obnova or obnova <= now:
            continue
        zbyva = min(obnova - now, delka)
        cekat = cekat_s(float(w["pct"]), zbyva, delka)
        if cekat > 0 and (not out or cekat > out["cekat"]):
            out = {"pct": float(w["pct"]), "povoleno": povoleno(zbyva, delka), "cekat": cekat,
                   "okno": nazev}
    return out


def stopka(user):
    """Stopka pro prostor účtu `user` (stejný tvar jako od limitu administrátora),
    nebo None."""
    vyber = pro_koho() == "vybrane"
    if not zapnuta() or (vyber and not vybrany(user)):
        return None
    p = workspace.pristup_claude(user)
    sub = p["predplatne"]
    if p["zdroj"] != "server" or not sub:
        return None
    data, _ = predplatna.LIMITY.zjisti({"brzda": sub["token"]}, cekat=CEKAT)
    v = vyhodnot(data.get("brzda"))
    if not v:
        return None
    za = doba(v["cekat"])
    return {"brzda": True, "do": int(time.time() + v["cekat"]), "kdy": f"za {za}",
            "text": f"Brzda sdíleného předplatného{' je nastavená pro tvůj účet' if vyber else ''}: "
                    f"z {v['okno']} limitu je vyčerpáno "
                    f"{math.floor(v['pct'])} %, teď se smí nejvýš {math.floor(v['povoleno'])} %. "
                    f"Další zpráva půjde za {za}. Rozdělaná práce doběhne. "
                    "V Nastavení → Předplatné se můžeš přepnout na svoje."}
