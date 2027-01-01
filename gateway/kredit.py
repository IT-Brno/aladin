"""
Došel kredit na klíči API: poznat to dřív než lidé, kteří na něm jedou.

Účty na klíči API (společném, pro registrované, nebo vlastním) dostanou po
vyčerpání kreditu od Anthropicu jen anglické „credit balance is too low“
a správce se o tom dozví, až když si někdo postěžuje. Brána se proto na každý
používaný klíč ptá sama. Ptá se na spočítání tokenů, které nic nestojí
a prázdný kredit odmítne stejně jako zpráva.

* `hlidac` — vlákno brány: po vyčerpání pošle administrátorům oznámení do
  zvonku a hlavnímu z nich e-mail, po dobití oznámí, že to zase jede. Co už
  ohlásil, si pamatuje na disku, restart brány nic neopakuje;
* `stopka` — prostor na takovém klíči zprávu neodešle a řekne proč a komu
  napsat (stejný tvar jako stopka limitů);
* `prehled` — pruh a Nastavení → Členové pro administrátora.

Když se stav nedá zjistit (výpadek spojení, jiná chyba), nic se nezastavuje.
Klíč ani jeho otisk z brány neodejde.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

from . import config, shared, workspace
from hub import limity as _limity

DOBIT = "https://console.anthropic.com/settings/billing"
URL = "https://api.anthropic.com/v1/messages/count_tokens"
MODEL = "claude-haiku-5-5"
KAZDYCH = 600           # jak často se ptá hlídač
TTL = 120               # jak dlouho platí odpověď pro zprávy
CEKAT = 2.5


def _zeptej(key):
    """{"ok": True} / {"ok": False, "druh": "kredit"}; jiná chyba = neví se."""
    req = urllib.request.Request(URL, data=json.dumps(
        {"model": MODEL, "messages": [{"role": "user", "content": "."}]}).encode(), headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10):
            return {"ok": True}
    except urllib.error.HTTPError as exc:
        text = exc.read(4096).decode("utf-8", "replace").lower()
        if exc.code in (400, 402, 403) and "credit balance is too low" in text:
            return {"ok": False, "druh": "kredit"}
        return {"ok": False, "druh": "nevim"}


STAVY = _limity.Limity(ttl=TTL, fetch=_zeptej)


def stav(key, cekat=0.0):
    """"ok" / "dosel" / "" (neví se)."""
    def precti(**kw):
        data = STAVY.zjisti({"k": key}, **kw)[0].get("k") or {}
        return "ok" if data.get("ok") else "dosel" if data.get("druh") == "kredit" else ""
    out = precti(cekat=cekat)
    # Po dobití ať se dá psát hned, ne až za TTL.
    return precti(cekat=cekat, obnovit=True) if out == "dosel" else out


def klic(user):
    """Klíč API, na kterém prostor účtu jede, nebo ""."""
    p = workspace.pristup_claude(user)
    return "" if p["predplatne"] else p["klic"]


def spravce():
    """Hlavní administrátor serveru (kdo klíč platí), nebo None."""
    lide = [u for u in (shared.ACCOUNTS.list() if shared.ACCOUNTS else []) if not u["disabled"]]
    return next((u for u in lide if u["owner"]), None) or next((u for u in lide if u["role"] == "admin"), None)


def stopka(user):
    """Prostor jede na klíči bez kreditu: nová zpráva neodejde a člověk ví proč."""
    k = klic(user)
    if not k or stav(k, cekat=CEKAT) != "dosel":
        return None
    out = {"kredit": True, "do": 0}
    if user.get("role") == "admin":
        return {**out, "odkaz": DOBIT,
                "text": "Na klíči API, na kterém jede tvůj účet, došel kredit. Claude teď neodpoví, "
                        "dokud ho nedobiješ, nebo se v Nastavení → Předplatné nepřepneš na předplatné."}
    s = spravce()
    komu = " · ".join(x for x in ((s or {}).get("name"), (s or {}).get("email")) if x)
    return {**out, "technik": (s or {}).get("email") or "",
            "text": "Claude ti teď neodpoví: na klíči API, na kterém jede tvůj účet, došel kredit. "
                    "Chyba není u tebe. "
                    + (f"Napiš správci serveru, ať ho dobije: {komu}." if komu else "Napiš správci serveru, ať ho dobije.")
                    + " Nebo si v Nastavení → Předplatné připoj vlastní předplatné Claude."}


def _na_klicich(users):
    """{klíč: [účty, které na něm jedou]}"""
    out = {}
    for u in users:
        if not u["disabled"]:
            k = klic(u)
            if k:
                out.setdefault(k, []).append(u)
    return out


def _jmena(lide):
    return [u.get("name") or u["email"] for u in lide]


def prehled(users, cekat=0.0):
    """Pro administrátora: {"dosel": bool, "lide": [jména], "od", "odkaz"}."""
    lide, od = [], 0
    ulozene = _nacti()
    for k, kdo in _na_klicich(users).items():
        if stav(k, cekat) == "dosel":
            lide += _jmena(kdo)
            od = max(od, int((ulozene.get(_limity.otisk(k)) or {}).get("od") or 0))
    return {"dosel": bool(lide), "lide": sorted(lide), "od": od, "odkaz": DOBIT}


# ── hlídač ───────────────────────────────────────────────────────────────────
def _path():
    return os.path.join(config.GATEWAY_DIR, "kredit.json")


def _nacti():
    """{otisk klíče: {"od": kdy došel}} — co je ohlášené."""
    try:
        with open(_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def zkontroluj(users, log=print):
    """Jedno kolo hlídače. Ohlásí jen změnu; stav, který se nedá zjistit, nic
    nemění. Vrací [(co, [jména])]."""
    ohlasene, zmeny, na_klicich = _nacti(), [], _na_klicich(users)
    platne = {_limity.otisk(k) for k in na_klicich}
    nove = {o: v for o, v in ohlasene.items() if o in platne}     # odebraný klíč nikoho netrápí
    for k, kdo in na_klicich.items():
        o, s = _limity.otisk(k), stav(k, cekat=12.0)
        if s == "dosel" and o not in nove:
            nove[o] = {"od": int(time.time())}
            zmeny.append(("dosel", _jmena(kdo)))
        elif s == "ok" and nove.pop(o, None):
            zmeny.append(("dobity", _jmena(kdo)))
    if nove != ohlasene:
        workspace._zapis_text(_path(), json.dumps(nove))          # dřív než oznámení: radši jednou než pořád
    for co, jmena in zmeny:
        try:
            _ohlas(users, co, jmena, log)
        except Exception as exc:
            log(f"kredit: oznámení se nepovedlo ({exc})")
    return zmeny


def _ohlas(users, co, jmena, log):
    from . import oznameni, posta
    koho = ", ".join(jmena[:10]) + (f" a další ({len(jmena) - 10})" if len(jmena) > 10 else "")
    if co == "dosel":
        title = "Na klíči API došel kredit"
        text = (f"Claude teď neodpovídá účtům, které na něm jedou: {koho}. "
                f"Kredit dobiješ tady: {DOBIT}. Nebo je v Nastavení → Členové přepni na něco jiného.")
    else:
        title, text = "Kredit na klíči API je dobitý", f"Claude zase odpovídá: {koho}."
    for u in users:
        if u["role"] == "admin" and not u["disabled"]:
            oznameni.pridat(u["id"], u["email"], title, text, kind="kredit",
                            severity="vazne" if co == "dosel" else "info", replace_kind=True)
    log(f"kredit: {title} ({len(jmena)} účtů)")
    s = spravce()
    if co == "dosel" and s and posta.nastaveni():
        posta.poslat(s["email"], f"Aladin: {title[0].lower()}{title[1:]}", f"Ahoj,\n\n{text}\n\nAladin")


def hlidac(get_users):
    """Vlákno brány."""
    def smycka():
        time.sleep(60)
        while True:
            try:
                zkontroluj([dict(u) for u in get_users()], log=lambda t: print(t, flush=True))
            except Exception as exc:                  # hlídač nesmí spadnout s bránou
                print("kredit:", exc, flush=True)
            time.sleep(KAZDYCH)
    threading.Thread(target=smycka, daemon=True, name="kredit").start()
