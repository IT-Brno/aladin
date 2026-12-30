"""
Veřejná registrace: kdokoli si na /registrace založí účet sám.

Účet z registrace (`users.verejny = 1`) žije **oddělený od týmu**:

* do firemního Obsidianu nesmí (accounts.company_level → none, i kdyby ho
  někdo zkusil zapnout), do firem ho nikdo nepřidá omylem,
* v nabídkách „s kým sdílet“ nevidí nikoho a tým nevidí jeho
  (shared.people, Nastavení → Přístup); přístup „všichni na serveru“ na něj
  neplatí (accounts.access_detail),
* Claude jede na zkoušku na klíči API brány (`central`) — **ne** na
  předplatném serveru (to jim může povolit jen administrátor, účet po účtu).
  Klíč API se platí po tokenech, proto má každý účet zkušební týdenní limit se stopkou
  (gateway/spotreba.py). Kdo chce víc, připojí si vlastní předplatné
  (průvodce, Nastavení → Účet → Claude) — pak jede na něm a stopka pro něj
  neplatí (`stopka`),
* prostor má stejné stropy paměti jako ostatní (gateway/isolation.py).

Postup: jméno + e-mail + souhlas → účet bez známého hesla → e-mail s odkazem
(stejná pozvánka jako od správce, /pozvanka) → heslo → ověření kódem →
uvnitř. Kdo odkaz do 8 dní nepoužije, tomu se účet sám smaže (`uklid`), ať
roboti nezaberou místo. Registrace je ve výchozím stavu vypnutá; zapíná ji
správce serveru: `claude-hub-admin registrace zapnout`.
"""
import json
import os
import re
import secrets
import threading
import time

from . import config, posta, spotreba

NASTAVENI = os.path.join(config.GATEWAY_DIR, "registrace.json")
LOG = os.path.join(config.GATEWAY_DIR, "registrace.jsonl")
VYCHOZI = {
    "zapnuto": False,
    "usd": 5.0,          # týdenní strop v USD (odhad podle ceníku API)
    "tokeny": 300000,    # týdenní strop napsaných tokenů
    "max": 50,           # kolik účtů z registrace smí být na serveru
    # Kontakt na technika Aladina („Jméno · e-mail · telefon“) — přidá se ke
    # hlášce o vyčerpaném limitu. Jen na serveru, v repozitáři žádný není.
    "technik": "",
}
NEPOTVRZENY_DNI = 8      # nepoužitý odkaz → účet pryč
NA_ADRESU_ZA_HODINU = 3  # registrací z jedné IP adresy
CELKEM_ZA_HODINU = 30    # registrací na celém serveru
EMAIL = re.compile(r"[^@\s]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")

_pokusy = []             # [(čas, ip)] — jen v paměti, restart je vynuluje
_lock = threading.Lock()


def nastaveni():
    try:
        with open(NASTAVENI, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    out = dict(VYCHOZI)
    if isinstance(data, dict):
        out.update({k: data[k] for k in VYCHOZI if k in data})
    return out


def uloz(**zmeny):
    """Změní nastavení (zapnuto, usd, tokeny, max). Vrací, co teď platí."""
    data = nastaveni()
    for k, v in zmeny.items():
        if k not in VYCHOZI or v is None:
            continue
        if k == "zapnuto":
            data[k] = bool(v)
        elif k == "technik":
            data[k] = " ".join(str(v).split())[:200]
        elif k == "usd":
            data[k] = max(0.0, min(1000.0, float(v)))
        else:
            data[k] = max(0, min(10_000_000, int(v)))
    tmp = NASTAVENI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, NASTAVENI)
    return data


def zapnuto():
    return bool(nastaveni()["zapnuto"])


def _zapis(akce, **extra):
    try:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kdy": time.strftime("%Y-%m-%d %H:%M:%S"), "akce": akce, **extra},
                                ensure_ascii=False) + "\n")
    except OSError:
        pass


def _smi(ip, now=None):
    """Brzda proti robotům: pár registrací z jedné adresy a pár desítek celkem za hodinu."""
    now = now or time.time()
    with _lock:
        _pokusy[:] = [(t, a) for t, a in _pokusy if now - t < 3600]
        if len(_pokusy) >= CELKEM_ZA_HODINU:
            return False
        if sum(1 for _t, a in _pokusy if a == ip) >= NA_ADRESU_ZA_HODINU:
            return False
        _pokusy.append((now, ip))
    return True


def verejni(accounts):
    """Externí účty, o které se stará registrace. Ty, které přidal nebo přepnul
    administrátor, se neuklízí a nepočítají do stropu."""
    return [r for r in accounts.list() if r.get("verejny") and r.get("z_registrace")]


def uklid(accounts, now=None):
    """Smaže účty z registrace, které odkaz z e-mailu nepoužily do NEPOTVRZENY_DNI.
    Domov ještě nemají (zakládá se až při prvním přihlášení). Vrací e-maily."""
    now = now or time.time()
    cekaji = accounts.invites_pending()
    pryc = []
    for r in verejni(accounts):
        if r["id"] in cekaji and now - float(r["created"] or now) > NEPOTVRZENY_DNI * 86400:
            accounts.remove(r["email"])
            spotreba.set_limity(r["email"], usd=0, tokeny=0, pct=0, stopka=False)
            pryc.append(r["email"])
            _zapis("smazano-nepotvrzene", email=r["email"])
    return pryc


def stopka(out, user):
    """Stopka pro prostor (`/gw/spotreba/stopka`) u účtu z registrace.

    Zkušební limit hlídá jen klíč API brány: kdo si připojil vlastní
    předplatné Claude, jede na něm a stopka pro něj neplatí. Kdo limit
    vyčerpal, dostane místo „počkej“ nabídku předplatné připojit
    (`pripojit` — hub otevře Nastavení → Účet → Claude)."""
    from . import shared, workspace
    if not isinstance(out, dict):
        return out
    if not (shared.ACCOUNTS and shared.ACCOUNTS.from_registration(user)):
        return _s_technikem(out)
    st = workspace.claude_state(user)
    # Na předplatném serveru limit platí dál — to není jeho vlastní.
    if st["mode"] == "predplatne" and st.get("zdroj") != "server":
        return {**out, "stopka": None, "vlastni_predplatne": True}
    st = out.get("stopka")
    if isinstance(st, dict) and st.get("text"):
        kdy = st.get("kdy") or ""
        st = {**st, "pripojit": True,
              "text": "Zkušební týdenní limit Aladina je vyčerpaný. Připoj si svoje předplatné Claude "
                      "(Pro nebo Max) v Nastavení → Účet → Claude a pokračuj hned, bez limitu"
                      + (f" — nebo počkej, limit se uvolní {kdy}." if kdy else ".")}
        out = {**out, "stopka": st}
    return _s_technikem(out)


def _s_technikem(out):
    """K hlášce o stopce přidá kontakt na technika Aladina (když je nastavený)."""
    st = out.get("stopka")
    technik = nastaveni().get("technik") or ""
    if not (technik and isinstance(st, dict) and st.get("text")) or technik in st["text"]:
        return out
    return {**out, "stopka": {**st, "technik": technik,
                              "text": st["text"].rstrip() + f" Potřebuješ víc? Ozvi se technikovi Aladina: {technik}."}}


def _texty(odkaz, server, email, jmeno, uz_ma=False):
    import html as _h
    e = _h.escape
    if uz_ma:
        predmet = "Aladin: účet už máš"
        text = (f"Ahoj,\n\nněkdo (nejspíš ty) se chtěl na {server} zaregistrovat s e-mailem {email}. "
                f"Účet s tímhle e-mailem už existuje — přihlas se na https://{server}/login.\n\n"
                "Když jsi to nebyl(a) ty, nic nedělej, nic se nezměnilo.\n\nAladin")
        telo = (f"<p style=\"margin:0 0 16px\">Někdo (nejspíš ty) se chtěl zaregistrovat s e-mailem "
                f"<b>{e(email)}</b>. Účet s tímhle e-mailem už existuje.</p>"
                f"<p style=\"margin:0 0 20px\"><a href=\"https://{e(server)}/login\" style=\"display:inline-block;"
                "background:#fafafa;color:#000;text-decoration:none;font-weight:600;padding:11px 20px;"
                "border-radius:8px\">Přihlásit se</a></p>"
                "<p style=\"margin:0;color:#57606a;font-size:14px\">Když jsi to nebyl(a) ty, nic nedělej.</p>")
    else:
        predmet = "Aladin: potvrď e-mail a nastav si heslo"
        oslovení = f"Ahoj {jmeno}," if jmeno else "Ahoj,"
        text = (f"{oslovení}\n\ndíky za registraci do Aladina na {server}.\n\n"
                f"1. Otevři odkaz a nastav si heslo:\n{odkaz}\n\n"
                "2. Pak si v mobilu zapneš ověření kódem (Google Authenticator, Microsoft "
                "Authenticator nebo na iPhonu aplikace Hesla).\n\n"
                "3. Aladin tě provede nastavením a krátkou prohlídkou. Na zkoušku máš týdenní limit; "
                "bez limitu pojedeš, když si připojíš svoje předplatné Claude (Pro nebo Max).\n\n"
                f"Přihlašuješ se e-mailem {email}. Odkaz platí 7 dní. Když ses neregistroval(a), "
                "nic nedělej — účet bez hesla se za pár dní sám smaže.\n\nAladin")
        telo = (f"<p style=\"margin:0 0 16px\">{e(oslovení)} díky za registraci do Aladina na "
                f"<b>{e(server)}</b>.</p>"
                f"<p style=\"margin:0 0 20px\"><a href=\"{e(odkaz)}\" style=\"display:inline-block;"
                "background:#fafafa;color:#000;text-decoration:none;font-weight:600;padding:11px 20px;"
                "border-radius:8px\">Potvrdit e-mail a nastavit heslo</a></p>"
                "<p style=\"margin:0 0 10px;color:#57606a;font-size:14px\">Pak si v mobilu zapneš ověření "
                "kódem a Aladin tě provede nastavením.</p>"
                f"<p style=\"margin:0;color:#57606a;font-size:14px\">Účet <b>{e(email)}</b>. Odkaz platí 7 dní. "
                "Když ses neregistroval(a), nic nedělej — účet bez hesla se sám smaže.</p>"
                "<p style=\"margin:18px 0 0;color:#8b949e;font-size:12px;overflow-wrap:anywhere\">"
                f"Tlačítko nefunguje? Zkopíruj do prohlížeče: {e(odkaz)}</p>")
    html_text = ("<!doctype html><html lang=cs><body style=\"margin:0;background:#f4f5f7;padding:24px;"
                 "font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:#1f2328\">"
                 "<div style=\"max-width:30rem;margin:0 auto;background:#fff;border-radius:12px;padding:28px;"
                 "border:1px solid #e1e4e8\"><h1 style=\"font-size:20px;margin:0 0 12px\">Aladin</h1>"
                 + telo + "</div></body></html>")
    return predmet, text, html_text


def registrovat(accounts, form, base, ip):
    """Zpracuje formulář. Vrací {"ok": True} (e-mail odešel), nebo vyhodí
    ValueError s hláškou pro člověka. Na existující e-mail odpovídá stejně
    jako na nový (jen mu přijde jiný e-mail) — z formuláře se nedá zjistit,
    kdo tu účet má."""
    nast = nastaveni()
    if not nast["zapnuto"]:
        raise ValueError("Registrace je teď vypnutá. Účet ti může založit správce.")
    if str(form.get("web") or ""):        # past na roboty (pole je skryté)
        _zapis("robot", ip=ip)
        return {"ok": True}
    jmeno = " ".join(str(form.get("jmeno") or "").split())[:80]
    email = str(form.get("email") or "").strip().lower()
    if len(jmeno) < 2:
        raise ValueError("Napiš, jak se jmenuješ.")
    if not EMAIL.fullmatch(email) or len(email) > 200:
        raise ValueError("Tohle nevypadá jako e-mail.")
    if not form.get("souhlas"):
        raise ValueError("Bez souhlasu s podmínkami to nejde.")
    if not _smi(ip):
        raise ValueError("Registrací je teď moc najednou. Zkus to za hodinu.")
    uklid(accounts)
    server = base.split("://", 1)[-1].strip("/")
    stary = accounts.get(email)
    if stary:
        cekaji = accounts.invites_pending()
        nas = any(r["id"] == stary["id"] for r in verejni(accounts))
        if nas and stary["id"] in cekaji:
            # Registroval se už dřív, ale odkaz nepoužil — nový odkaz.
            token = accounts.invite_new(stary["id"], "registrace")
            predmet, text, html_text = _texty(base.rstrip("/") + "/pozvanka?t=" + token, server,
                                              email, stary.get("name") or jmeno)
        else:
            predmet, text, html_text = _texty("", server, email, jmeno, uz_ma=True)
        try:
            posta.poslat(email, predmet, text, html_text)
        except RuntimeError as exc:
            _zapis("email-neodesel", email=email, chyba=str(exc))
            raise ValueError("E-mail se teď nepodařilo odeslat. Zkus to za chvíli.") from None
        _zapis("znovu" if stary.get("verejny") else "uz-ma-ucet", email=email, ip=ip)
        return {"ok": True}
    if len(verejni(accounts)) >= int(nast["max"]):
        _zapis("plno", email=email, ip=ip)
        raise ValueError("Aladin je teď plný. Zkus to prosím za pár dní, nebo napiš správci.")
    accounts.add(email, secrets.token_urlsafe(24), name=jmeno, role="user",
                 claude_auth="central", verejny=True)
    user = accounts.get(email)
    spotreba.set_limity(email, usd=nast["usd"], tokeny=nast["tokeny"], stopka=True)
    token = accounts.invite_new(user["id"], "registrace")
    predmet, text, html_text = _texty(base.rstrip("/") + "/pozvanka?t=" + token, server, email, jmeno)
    try:
        posta.poslat(email, predmet, text, html_text)
    except RuntimeError as exc:
        accounts.remove(email)
        spotreba.set_limity(email, usd=0, tokeny=0, pct=0, stopka=False)
        _zapis("email-neodesel", email=email, chyba=str(exc))
        raise ValueError("E-mail se teď nepodařilo odeslat. Zkus to za chvíli.") from None
    _zapis("novy", email=email, jmeno=jmeno, ip=ip)
    print(f"registrace: nový účet #{user['id']}", flush=True)
    return {"ok": True, "id": user["id"]}


def z_googlu(accounts, email, jmeno, ip):
    """Založí účet pro e-mail ověřený Googlem (registrace přes Google). Heslo nemá,
    přihlašuje se Googlem (nebo si ho nastaví přes „Zapomenuté heslo“). Vrací
    účet, nebo vyhodí ValueError s hláškou pro člověka."""
    nast = nastaveni()
    if not nast["zapnuto"]:
        raise ValueError("Registrace je teď vypnutá. Účet ti může založit správce.")
    if not _smi(ip):
        raise ValueError("Registrací je teď moc najednou. Zkus to za hodinu.")
    uklid(accounts)
    if len(verejni(accounts)) >= int(nast["max"]):
        _zapis("plno", email=email, ip=ip)
        raise ValueError("Aladin je teď plný. Zkus to prosím za pár dní, nebo napiš správci.")
    accounts.add(email, secrets.token_urlsafe(24), name=(jmeno or email.split("@")[0])[:80], role="user",
                 claude_auth="central", verejny=True)
    spotreba.set_limity(email, usd=nast["usd"], tokeny=nast["tokeny"], stopka=True)
    _zapis("novy-google", email=email, ip=ip)
    return accounts.get(email)


def page(error="", hotovo=False, form=None, podminky="/ochrana-soukromi"):
    """Stránka /registrace (HTML do server._page)."""
    import html
    form = form or {}
    e = html.escape
    if hotovo:
        return """<div class=card>
<h1>Mrkni do e-mailu</h1>
<p class=sub>Poslali jsme ti odkaz na nastavení hesla. Když nepřijde do pár minut, mrkni do spamu.</p>
<a class=button href="/login">Na přihlášení</a>
</div>"""
    err = f'<div class=err>{e(error)}</div>' if error else ''
    nast = nastaveni()
    if not nast["zapnuto"]:
        return """<div class=card>
<h1>Registrace</h1>
<p class=sub>Registrace je teď vypnutá. Účet ti může založit správce serveru.</p>
<a class=button href="/login">Na přihlášení</a>
</div>"""
    return f"""<form class=card method=post action="/registrace">
<h1>Založit účet</h1>
<p class=sub>Aladin je pracovní prostor s Claudem. Účet je zdarma, na zkoušku s týdenním limitem —
bez limitu pojedeš, když si připojíš svoje předplatné Claude.</p>
<label>Jméno</label>
<input name=jmeno autocomplete=name maxlength=80 required value="{e(str(form.get('jmeno') or ''))}" autofocus>
<label>E-mail</label>
<input name=email type=email autocomplete=email maxlength=200 required value="{e(str(form.get('email') or ''))}">
<div style="position:absolute;left:-9999px" aria-hidden=true><label>Web</label><input name=web tabindex=-1 autocomplete=off></div>
<label style="display:flex;gap:8px;align-items:flex-start;font-weight:400;margin-top:14px">
<input type=checkbox name=souhlas value=1 required style="width:auto;margin-top:3px">
<span>Souhlasím s <a href="{e(podminky)}" target=_blank>podmínkami a zpracováním osobních údajů</a>.</span></label>
<button type=submit>Založit účet</button>
{err}
<p class=hint style="text-align:center;margin:16px 0 0">nebo</p>
<a class="button druhy" style="margin-top:8px" href="/login/google">Registrovat se přes Google</a>
<p class=sub style="margin-top:8px;font-size:13px">Přes Google se souhlas s podmínkami bere jako dán.</p>
<p class=sub style="margin-top:14px">Účet už máš? <a href="/login">Přihlas se</a>.</p>
</form>"""
