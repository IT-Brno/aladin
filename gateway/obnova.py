"""
Zapomenuté heslo: odkaz na nové heslo přijde e-mailem.

Použije se stejná stránka jako u pozvánky (/pozvanka?t=…); u účtu s ověřením
v telefonu po nastavení hesla zůstane i druhý krok, takže odkaz z cizí schránky
sám bez kódu z aplikace dovnitř nepustí. Odkaz platí hodinu a odpověď je pro
existující i neexistující e-mail stejná — z formuláře se nedá zjistit, kdo tu
účet má.
"""
import html
import re
import threading
import time

from . import posta

TTL = 60 * 60
NA_ADRESU = 10          # žádostí z jedné IP za hodinu
NA_ÚČET = 3             # žádostí na jeden e-mail za hodinu
CELKEM = 60
EMAIL = re.compile(r"[^@\s]{1,100}@[^@\s]{1,100}\.[^@\s]{2,30}")
_lock = threading.Lock()
_pokusy = []            # (čas, ip, e-mail)


def _smi(ip, email, now=None):
    now = now or time.time()
    with _lock:
        _pokusy[:] = [p for p in _pokusy if now - p[0] < 3600]
        if (len(_pokusy) >= CELKEM or sum(1 for p in _pokusy if p[1] == ip) >= NA_ADRESU
                or sum(1 for p in _pokusy if p[2] == email) >= NA_ÚČET):
            return False
        _pokusy.append((now, ip, email))
    return True


def texty(odkaz, server, email):
    e = html.escape
    predmet = "Aladin: nové heslo"
    text = (f"Ahoj,\n\nněkdo (nejspíš ty) požádal o nové heslo k účtu {email} na {server}.\n\n"
            f"Nastav si ho tady (odkaz platí hodinu):\n{odkaz}\n\n"
            "Při přihlášení pak zadáš kód z aplikace v mobilu jako vždycky.\n\n"
            "Když jsi o heslo nežádal(a), nic nedělej — staré heslo dál platí.\n\nAladin")
    telo = (f"<p style=\"margin:0 0 16px\">Někdo (nejspíš ty) požádal o nové heslo k účtu "
            f"<b>{e(email)}</b> na <b>{e(server)}</b>.</p>"
            f"<p style=\"margin:0 0 20px\"><a href=\"{e(odkaz)}\" style=\"display:inline-block;"
            "background:#000;color:#fff;text-decoration:none;font-weight:600;padding:11px 20px;"
            "border-radius:8px\">Nastavit nové heslo</a></p>"
            "<p style=\"margin:0 0 10px;color:#57606a;font-size:14px\">Odkaz platí hodinu. Při přihlášení "
            "pak zadáš kód z aplikace v mobilu jako vždycky.</p>"
            "<p style=\"margin:0;color:#57606a;font-size:14px\">Když jsi o heslo nežádal(a), nic nedělej — "
            "staré heslo dál platí.</p>"
            "<p style=\"margin:18px 0 0;color:#8b949e;font-size:12px;overflow-wrap:anywhere\">"
            f"Tlačítko nefunguje? Zkopíruj do prohlížeče: {e(odkaz)}</p>")
    html_text = ("<!doctype html><html lang=cs><body style=\"margin:0;background:#f4f5f7;padding:24px;"
                 "font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:#1f2328\">"
                 "<div style=\"max-width:30rem;margin:0 auto;background:#fff;border-radius:12px;padding:28px;"
                 "border:1px solid #e1e4e8\"><h1 style=\"font-size:20px;margin:0 0 12px\">Aladin</h1>"
                 + telo + "</div></body></html>")
    return predmet, text, html_text


def poslat(accounts, email, base, ip):
    """Pošle odkaz, má-li e-mail účet. Vyhodí ValueError jen pro chyby, které
    nic neprozradí (špatný tvar, moc žádostí, nenastavená pošta)."""
    email = str(email or "").strip().lower()
    if not EMAIL.fullmatch(email) or len(email) > 200:
        raise ValueError("Tohle nevypadá jako e-mail.")
    if not posta.nastaveni():
        raise ValueError("Odeslání e-mailu tu není nastavené. Napiš správci serveru, ať ti heslo obnoví.")
    if not _smi(ip, email):
        raise ValueError("Žádostí je teď moc. Zkus to za hodinu.")
    user = accounts.get(email)
    if not user or user.get("disabled"):
        return False
    token = accounts.invite_new(user["id"], "zapomenuté heslo", ttl=TTL)
    server = base.split("://", 1)[-1].strip("/")
    predmet, text, html_text = texty(base.rstrip("/") + "/pozvanka?t=" + token, server, email)
    try:
        posta.poslat(email, predmet, text, html_text)
    except RuntimeError:
        raise ValueError("E-mail se teď nepodařilo odeslat. Zkus to za chvíli.") from None
    print(f"obnova hesla: odkaz pro účet #{user['id']}", flush=True)
    return True


def page(error="", hotovo=False, email=""):
    e = html.escape
    if hotovo:
        return """<div class=card>
<h1>Mrkni do e-mailu</h1>
<p class=sub>Pokud k tomuhle e-mailu existuje účet, poslali jsme na něj odkaz na nové heslo. Platí hodinu. Když nepřijde do pár minut, mrkni do spamu.</p>
<a class=button href="/login">Na přihlášení</a>
</div>"""
    err = f'<div class=err>{e(error)}</div>' if error else ''
    return f"""<form class=card method=post action="/zapomenute-heslo">
<h1>Nové heslo</h1>
<p class=sub>Napiš e-mail k účtu a pošleme ti odkaz na nastavení nového hesla.</p>
<label>E-mail</label>
<input name=email type=email autocomplete=username autofocus required value="{e(email)}">
<button type=submit>Poslat odkaz</button>
{err}
<p class=hint style="text-align:center"><a href="/login">Zpět na přihlášení</a></p>
</form>"""
