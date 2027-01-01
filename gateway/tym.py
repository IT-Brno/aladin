"""
Správa týmu z hubu (Nastavení → Tým) — jen pro administrátory.

Role: hlavní administrátor (`owner`, právě jeden) — jako jediný dává a bere roli
administrátora, nastavuje odchozí poštu, připojuje účty na svoje předplatné
a jeho účet nemění nikdo jiný. Administrátor (`role = admin`) — členové
a předplatná všech. Správce (`role = user` + `stats`) — jen vidí statistiky
všech. Člen — interní, nebo externí (`verejny`: oddělený od týmu).

Totéž, co umí `claude-hub-admin` na serveru, jen naklikáním: pozvat člověka,
nové heslo, role, zablokování, reset ověření z telefonu, správci poznámek,
odemknutí zablokovaného přihlášení a web (FTP), kam Claude v prostoru
zveřejňuje — heslo FTP se stránce nikdy nevrací, jen „nastaveno“. Taky předplatná
serveru a přepínání účtů mezi nimi a vlastním. Mazání účtu zůstává jen na serveru —
je nevratné a odkládá celý domov.

Hesla vymýšlí brána (čitelná slova + čísla), ukážou se adminovi jednou a on
je předá. Při prvním přihlášení si člověk nastaví ověření v telefonu (2FA)
a heslo si může změnit v Nastavení → Účet. Každá změna jde do záznamu
`gateway/tym.jsonl` (kdo, komu, co — bez hesel).
"""
import json
import os
import secrets
import time

from . import archiv, brzda, config, firmy, posta, poznamky, pristup, shared, workspace

ROLES = ("user", "spravce", "admin")

LOG = os.path.join(config.GATEWAY_DIR, "tym.jsonl")

_WORDS = ("jablko hruska tresen svestka malina borovka ostruzina meloun citron pomeranc "
          "slunce mesic hvezda mrak vitr dest duha snih led kamen reka potok more ostrov "
          "hora les louka pole zahrada kvetina ruze tulipan lipa dub buk javor briza "
          "kocka pes kun ovce koza kralik liska jezek sova vrana labut kachna ryba zelva "
          "stul zidle lampa okno dvere kniha pero papir hrnek talir lzice vidlicka "
          "vlak auto kolo lod letadlo most vez hrad mlyn kostel skola park trh").split()


def new_password():
    """Heslo, které jde nadiktovat: tři slova a číslo (přes 40 bitů náhody)."""
    words = [secrets.choice(_WORDS) for _ in range(3)]
    return "-".join(words) + "-" + str(secrets.randbelow(900) + 100)


def _log(admin, target, action, **extra):
    entry = {"cas": time.strftime("%Y-%m-%d %H:%M:%S"), "admin": admin.get("email", ""),
             "komu": target, "akce": action, **extra}
    try:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _obnova_texty(odkaz, kdo, server, email):
    """(předmět, text, html) odkazu na nové heslo pro člověka, který už účet používá."""
    import html as _h
    predmet = f"Nové heslo do Aladina ({server})"
    text = (f"Ahoj,\n\n{kdo} ti posílá odkaz na nastavení nového hesla do Aladina "
            f"na serveru {server}.\n\nOtevři odkaz a nastav si nové heslo:\n{odkaz}\n\n"
            "Pak se přihlásíš jako vždycky, kódem z aplikace v mobilu.\n\n"
            f"Přihlašuješ se e-mailem {email}. Odkaz platí 7 dní a jde použít jednou. "
            "Když jsi o nové heslo nežádal(a), dej vědět administrátorovi — staré heslo platí, "
            "dokud odkaz nepoužiješ.\n\nAladin")
    e = _h.escape
    html_text = f"""<!doctype html><html lang=cs><body style="margin:0;background:#f4f5f7;padding:24px;
font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:#1f2328">
<div style="max-width:30rem;margin:0 auto;background:#fff;border-radius:12px;padding:28px;border:1px solid #e1e4e8">
<h1 style="font-size:20px;margin:0 0 12px">Nové heslo do Aladina</h1>
<p style="margin:0 0 16px"><b>{e(kdo)}</b> ti posílá odkaz na nové heslo na serveru <b>{e(server)}</b>.</p>
<p style="margin:0 0 20px"><a href="{e(odkaz)}" style="display:inline-block;background:#4c97f0;color:#fff;
text-decoration:none;font-weight:600;padding:11px 20px;border-radius:8px">Nastavit nové heslo</a></p>
<p style="margin:0 0 10px;color:#57606a;font-size:14px">Pak se přihlásíš jako vždycky, kódem z aplikace v mobilu.</p>
<p style="margin:0;color:#57606a;font-size:14px">Účet <b>{e(email)}</b>. Odkaz platí 7 dní a jde použít jednou.
Když jsi o nové heslo nežádal(a), dej vědět administrátorovi — staré heslo platí, dokud odkaz nepoužiješ.</p>
<p style="margin:18px 0 0;color:#8b949e;font-size:12px;overflow-wrap:anywhere">Tlačítko nefunguje? Zkopíruj
do prohlížeče: {e(odkaz)}</p>
</div></body></html>"""
    return predmet, text, html_text


def _pozvanka_texty(odkaz, kdo, server, email):
    """(předmět, text, html) pozvánky. `kdo` = jméno toho, kdo zve."""
    import html as _h
    predmet = f"Pozvánka do Aladina ({server})"
    text = (f"Ahoj,\n\n{kdo} tě zve do Aladina (server {server}).\n\n"
            f"1. Otevři odkaz a nastav si heslo:\n{odkaz}\n\n"
            "2. Pak si v mobilu zapneš ověření kódem (Google Authenticator, Microsoft "
            "Authenticator nebo na iPhonu aplikace Hesla) a jsi uvnitř.\n\n"
            f"Přihlašuješ se e-mailem {email}. Odkaz platí 7 dní; kdyby vypršel, "
            f"ozvi se administrátorovi ({kdo}), pošle ti nový.\n\nAladin")
    e = _h.escape
    html_text = f"""<!doctype html><html lang=cs><body style="margin:0;background:#f4f5f7;padding:24px;
font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;color:#1f2328">
<div style="max-width:30rem;margin:0 auto;background:#fff;border-radius:12px;padding:28px;border:1px solid #e1e4e8">
<h1 style="font-size:20px;margin:0 0 12px">Pozvánka do Aladina</h1>
<p style="margin:0 0 16px"><b>{e(kdo)}</b> tě zve do Aladina (server <b>{e(server)}</b>).</p>
<p style="margin:0 0 20px"><a href="{e(odkaz)}" style="display:inline-block;background:#4c97f0;color:#fff;
text-decoration:none;font-weight:600;padding:11px 20px;border-radius:8px">Nastavit heslo a vstoupit</a></p>
<p style="margin:0 0 10px;color:#57606a;font-size:14px">Pak si v mobilu zapneš ověření kódem
(Google Authenticator, Microsoft Authenticator nebo na iPhonu aplikace Hesla).</p>
<p style="margin:0;color:#57606a;font-size:14px">Přihlašuješ se e-mailem <b>{e(email)}</b>.
Odkaz platí 7 dní — kdyby vypršel, ozvi se administrátorovi ({e(kdo)}), pošle ti nový.</p>
<p style="margin:18px 0 0;color:#8b949e;font-size:12px;overflow-wrap:anywhere">Tlačítko nefunguje? Zkopíruj
do prohlížeče: {e(odkaz)}</p>
</div></body></html>"""
    return predmet, text, html_text


def pozvat_clena(accounts, admin, form, base):
    """Administrátor přidá člena: založí účet (heslo nikdo nezná) a pošle
    mu e-mailem odkaz na nastavení hesla. Když e-mail odejít nemůže, vrátí
    odkaz, ať ho správce pošle sám. `base` = https://adresa-serveru."""
    email = str(form.get("email") or "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1] or len(email) > 200:
        raise ValueError("Vyplň platný e-mail.")
    if accounts.get(email):
        raise ValueError(f"{email} už tu účet má.")
    form = dict(form, email=email)
    role, externi = _role_a_typ(form)
    email, _heslo = _novy_ucet(accounts, form, role, externi=externi)
    user = accounts.get(email)
    _log(admin, email, "pozvat-clena", role=role, externi=externi)
    return _poslat_pozvanku(accounts, admin, user, base)


def _poslat_pozvanku(accounts, admin, user, base, obnova=False):
    token = accounts.invite_new(user["id"], admin.get("email", ""))
    odkaz = base.rstrip("/") + "/pozvanka?t=" + token
    kdo = admin.get("name") or admin.get("email") or "Administrátor"
    server = base.split("://", 1)[-1].strip("/")
    predmet, text, html_text = (_obnova_texty if obnova else _pozvanka_texty)(odkaz, kdo, server, user["email"])
    out = {"ok": True, "email": user["email"], "poslano": False}
    try:
        posta.poslat(user["email"], predmet, text, html_text, odpovedet=admin.get("email"))
        out["poslano"] = True
        _log(admin, user["email"], "pozvanka-odeslana")
    except RuntimeError as exc:
        out["chyba"] = str(exc)
        out["odkaz"] = odkaz          # pošle ho administrátor sám
        out["text"] = text
        _log(admin, user["email"], "pozvanka-neodesla", chyba=str(exc))
    return out


def pozvanka_znovu(accounts, admin, form, base):
    """Nová pozvánka pro člověka, který se ještě nepřihlásil (stará přestane platit)."""
    row = _target(accounts, form)
    if row["disabled"]:
        raise ValueError("Účet je zablokovaný.")
    if row["id"] not in accounts.invites_pending() and _prihlasil_se(accounts, row):
        raise ValueError("Tenhle člověk už se přihlásil — pozvánku nepotřebuje.")
    return _poslat_pozvanku(accounts, admin, accounts.get(row["email"]), base)


def heslo_odkaz(accounts, admin, form, base):
    """Odkaz na nové heslo e-mailem (zapomenuté heslo). Kdo se ještě nikdy
    nepřihlásil, dostane místo toho obyčejnou pozvánku. Staré heslo platí,
    dokud člověk odkaz nepoužije; po nastavení se mu zruší zámky přihlášení."""
    row = _target(accounts, form)
    if row["disabled"]:
        raise ValueError("Účet je zablokovaný — nejdřív ho odblokuj.")
    obnova = _prihlasil_se(accounts, row)
    _log(admin, row["email"], "heslo-odkaz" if obnova else "pozvanka-znovu")
    out = _poslat_pozvanku(accounts, admin, accounts.get(row["email"]), base, obnova=obnova)
    out["obnova"] = obnova
    return out


def _prihlasil_se(accounts, row):
    return bool(row.get("twofa")) or bool(accounts.devices(row["email"]))


def people(accounts, hubs=None, viewer=None):
    """Tým pro stránku: kdo je kdo a v jakém stavu. Co se týká předplatných,
    dostane jen administrátor (`viewer` None = správa ze serveru)."""
    subs = viewer is None or accounts.manages_subscriptions(viewer)
    managers = set(poznamky.managers())
    pending = accounts.invites_pending()
    locked = {part[len("email:"):] for r in accounts.fail_list() if r["locked"]
              for part in r["key"].split("|") if part.startswith("email:")}
    out = []
    pravidlo = getattr(accounts, "pravidlo", None)
    for r in accounts.list():
        running = False
        if hubs:
            proc = hubs.procs.get(r["id"])
            running = bool(proc and proc.alive())
        out.append({
            "id": r["id"], "email": r["email"], "name": r["name"] or "",
            "role": r["role"], "blokovany": bool(r["disabled"]),
            "majitel": bool(r["owner"]),
            "spravuje_predplatne": bool(r["owner"] or r["role"] == "admin"),
            # Správce: člen, který vidí statistiky všech. (`spravce` níž jsou poznámky.)
            "statistiky": bool(r["stats"] and r["role"] != "admin"),
            "archivovany": archiv.je(r["email"]),
            "verejny": bool(r.get("verejny")),       # externí
            "z_registrace": bool(r.get("z_registrace")),
            "overeni": bool(r["twofa"]),
            # Povinné 2FA (gateway/dvafa.py): do kdy ho smí mít vypnuté, 0 = bez odkladu.
            "overeni_do": (int(pravidlo.odklad_do(dict(r))) if pravidlo and not r["twofa"]
                           and not r["disabled"] else 0),
            "firma": accounts.company_level(dict(r)) if not r["disabled"] else "none",
            "spravce": r["id"] in managers,
            "zakladatel": firmy.muze_zakladat(dict(r)),
            "zamceny": r["email"] in locked,
            "pracuje": running,
            # Pozvánka odeslaná, člověk si ještě nenastavil heslo.
            "pozvanka": (pending[r["id"]]["plati_do"] if r["id"] in pending else None),
            # Už se někdy přihlásil (ověření v telefonu nebo zařízení) — pak je čekající
            # odkaz „nové heslo“, ne pozvánka.
            "prihlasen": _prihlasil_se(accounts, r),
            # Web (FTP) od správce — bez hesla, jen že je nastavené.
            "web": workspace.web_public(dict(r)),
            # Na čem jede Claude (server / vlastni), smí-li na předplatné serveru
            # a jestli má připojené vlastní — jen pro administrátory.
            "zdroj": workspace.zdroj_predplatneho(r) if subs else "",
            "server_povolen": bool(subs and workspace.server_povolen(r)),
            "ma_predplatne": bool(subs and workspace.predplatna(r)[0]),
        })
    return out


def dvafa_pravidlo(accounts, admin, form):
    """Povinné 2FA pro všechny + odklad (gateway/dvafa.py). Kdo ho zapíná,
    musí ho mít sám — jinak by se pravidlem odhlásil (a s odkladem 0 by se
    zpátky dostal jen přes nastavení ověření)."""
    pravidlo = accounts.pravidlo
    if not hasattr(pravidlo, "uloz"):
        raise ValueError("Pravidlo jde měnit jen na serveru.")
    povinne = bool(form.get("povinne"))
    odklad = form.get("odklad_dni") or 0
    if povinne and not accounts.twofa(admin["id"])["enabled"]:
        raise ValueError("Nejdřív si zapni dvoufázové ověření sám (Zabezpečení výš), "
                         "pak ho zapni pro všechny.")
    stare = pravidlo.verejne()
    nove = pravidlo.uloz(povinne, odklad, admin.get("email", ""))
    _log(admin, "", "dvafa-pravidlo", povinne=nove["povinne"], odklad_dni=nove["odklad_dni"],
         predtim=[stare["povinne"], stare["odklad_dni"]])
    return {"ok": True, "dvafa": pravidlo.verejne()}


def _role_a_typ(form):
    """(role, externí) nového účtu z formuláře."""
    role = str(form.get("role") or "user")
    if role not in ROLES:
        role = "user"
    externi = str(form.get("typ") or "") == "externi"
    if externi and role != "user":
        raise ValueError("Externí může být jen člen.")
    return role, externi


def zmen_typ(accounts, email, externi):
    """Interní ↔ externí, stejně ze stránky i z `claude-hub-admin typ`."""
    from . import registrace, spotreba
    user = accounts.get(email)
    if not user:
        raise ValueError(f"{email} tu žádný účet nemá.")
    registrovany = accounts.from_registration(user)
    accounts.set_external(user["email"], externi)
    if externi:
        workspace.nastav_volbu(user, povoleno=False)     # povolení dává administrátor znovu
        spravci = set(poznamky.managers())
        if user["id"] in spravci:
            spravci.discard(user["id"])
            poznamky.set_managers([r["email"] for r in accounts.list() if r["id"] in spravci])
    elif registrovany:
        # Zkušební strop z registrace by interního člena zastavil. Ručně
        # nastavený limit (jiný než zkušební) zůstane.
        nast, lim = registrace.nastaveni(), spotreba.limity().get(user["email"].lower())
        if lim and lim["stopka"] and (lim["usd"], lim["tokeny"]) == (nast["usd"], nast["tokeny"]):
            spotreba.set_limity(user["email"], usd=0, tokeny=0, pct=0, stopka=False)


def _novy_ucet(accounts, form, role="user", company=None, externi=False):
    """Založí účet s heslem, které vymyslí brána. Vrací (e-mail, heslo).
    `company` = úroveň v dnešní firmě (none/read/write), když nemá platit
    výchozí — člověk pozvaný do jiné firmy do dnešní automaticky nepatří."""
    email = str(form.get("email") or "").strip().lower()
    name = " ".join(str(form.get("jmeno") or "").split())[:80]
    password = new_password()
    # Jak se v prostoru přihlašuje Claude: stejně jako většina týmu.
    auths = [r.get("claude_auth") or "central" for r in accounts.list()]
    auth = max(set(auths), key=auths.count) if auths else "central"
    accounts.add(email, password, name=name, role="admin" if role == "admin" else "user",
                 claude_auth=auth)
    if externi:
        accounts.set_external(email, True)
    if role == "spravce":
        accounts.set_stats(email, True)
    user = accounts.get(email)
    if company:
        accounts.set_company_level({"role": "admin", "email": "brána"}, user["id"], company)
    try:
        workspace.migrate_home(user)
        workspace.ensure(user)
    except OSError:
        pass                         # domov se založí při prvním přihlášení
    return email, password


def pozvat_do_firmy(accounts, captain, slug, form):
    """Generál pozve nového člověka rovnou do své firmy (Nastavení → Firmy).
    Účet dostane roli `user`; do dnešní firmy patří, jen když se zve do ní."""
    if not firmy.exists(slug) or firmy.role(captain, slug) != "kapitan":
        raise PermissionError("Zvát do firmy může jen její generál.")
    new_role = str(form.get("role") or "clen")
    if new_role not in firmy.ROLES:
        raise ValueError("Neznámá role.")
    email, password = _novy_ucet(accounts, form,
                                 company=None if slug == firmy.LEGACY else "none")
    user = accounts.get(email)
    firmy.nastavit_cloveka(captain, slug, user["id"], new_role, bool(form.get("mazat")))
    _log(captain, email, "pozvat-do-firmy", firma=slug, role=new_role)
    return {"ok": True, "email": email, "heslo": password}


def _target(accounts, form):
    try:
        uid = int(form.get("id"))
    except (TypeError, ValueError):
        raise ValueError("Neznámý člověk.") from None
    row = next((r for r in accounts.list() if r["id"] == uid), None)
    if not row:
        raise ValueError("Tenhle člověk tu účet nemá.")
    return row


def posta_akce(admin, action, form):
    """Nastavení → Účet → E-mail serveru: schránka, ze které chodí pozvánky.
    Heslo se stránce nevrací; prázdné pole při úpravě nechá to uložené."""
    if action == "posta-smazat":
        posta.smaz()
        _log(admin, "", "posta-smazat")
        return {"ok": True, "posta": None}
    if action == "posta-test":
        komu = str(form.get("komu") or admin.get("email") or "").strip()
        if "@" not in komu or len(komu) > 200:
            raise ValueError("Komu poslat zkušební e-mail?")
        try:
            posta.poslat(komu, "Aladin: zkušební e-mail",
                         "Odesílání e-mailů z Aladina funguje. Pozvánky pro nové členy půjdou odsud.",
                         odpovedet=admin.get("email"))
        except RuntimeError as exc:
            raise ValueError(str(exc)) from None
        _log(admin, komu, "posta-test")
        return {"ok": True, "komu": komu}
    stare = posta.nastaveni() or {}
    user = str(form.get("user") or "").strip()
    heslo = str(form.get("heslo") or "")
    if not heslo and stare.get("password") and user == (stare.get("user") or ""):
        heslo = stare["password"]
    if user and not heslo:
        raise ValueError("Vyplň heslo ke schránce.")
    od = str(form.get("od") or "").strip() or user
    posta.uloz(form.get("host"), form.get("port"), user, heslo, od, form.get("jmeno") or "Aladin")
    _log(admin, od, "posta-ulozit", host=str(form.get("host") or "").strip())
    return {"ok": True, "posta": posta.verejne()}


def _zrusit(accounts, email):
    """Smaže účet i vazby (stejně jako `claude-hub-admin remove`); jeho domov se
    jen odloží stranou (`_smazany-…`), data se nemažou. Vrací text s cestou."""
    import contextlib
    import io
    import types
    from . import admin as spravce
    with contextlib.redirect_stdout(io.StringIO()) as out:
        spravce.cmd_remove(accounts, types.SimpleNamespace(email=email))
    return out.getvalue().strip()


ADMINS_ONLY = "Tohle smí jen administrátor."
OWNER_ONLY = "Tohle smí jen hlavní administrátor."
OWNER_ACCOUNT = "Účet hlavního administrátora mění jen on sám."
# Akce, po kterých by se šlo dostat do cizího účtu.
CREDENTIALS = ("heslo", "overeni", "heslo-odkaz", "clen-znovu")
SUBS_ACTIONS = ("predplatne-stav", "predplatne-pridat", "predplatne-aktivovat",
                "predplatne-odebrat", "predplatne-odpojit", "apiklic-odebrat",
                "predplatne-zdroj", "predplatne-povolit")
SERVER_ACTIONS = ("server-stav", "server-pridat", "server-aktivovat", "server-prejmenovat",
                  "server-odebrat", "server-klic-ulozit", "server-klic-smazat",
                  "server-udaje", "vsichni-na-server")


def _guard(accounts, admin, action, form):
    """Kdo smí co. Vrací, jestli se z odpovědi musí vyškrtnout odkaz na heslo."""
    if accounts.is_owner(admin):
        return False
    if not accounts.manages_subscriptions(admin):       # administrátor, ne správce ani člen
        raise PermissionError(ADMINS_ONLY)
    # Whoever controls outgoing mail reads password links.
    if action in ("posta-ulozit", "posta-smazat"):
        raise PermissionError(OWNER_ONLY)
    if action in ("pozvat", "clen-pozvat"):
        if form.get("role") == "admin":
            raise PermissionError(OWNER_ONLY)
        return False
    try:
        row = _target(accounts, form)
    except ValueError:
        return False                   # akce bez cíle (pošta, 2FA)
    if action == "role" and (form.get("role") == "admin" or row["role"] == "admin"):
        raise PermissionError("Roli administrátora dává a bere jen hlavní administrátor.")
    if row["owner"] and row["id"] != admin["id"] and action != "predplatne-stav":
        raise PermissionError(OWNER_ACCOUNT)
    if row["id"] == admin["id"]:
        return False
    if row["role"] == "admin" and action in CREDENTIALS + ("blokovat", "archivovat", "zrusit"):
        raise PermissionError("Účty ostatních administrátorů mění jen hlavní administrátor.")
    # Kdo se přihlásí do účtu s vlastním předplatným, má v prostoru i jeho token.
    if action in CREDENTIALS and workspace.predplatna(row)[0]:
        if action == "overeni":
            raise PermissionError("Účet má připojené předplatné — ověření mu mění jen "
                                  "hlavní administrátor.")
        if action == "heslo":
            raise PermissionError("Účet má připojené předplatné — nové heslo mu pošli "
                                  "odkazem na e-mail.")
        return True
    return False


def _subscriptions(accounts, admin, action, form, hubs=None):
    """Předplatné cizího účtu: přehled, připojit, přepnout, odebrat. Token se
    jen zapisuje, ven nejde nikdy."""
    row = _target(accounts, form)
    user = dict(row)
    changed = False
    sid = str(form.get("id_predplatneho") or "")[:16]
    if action == "predplatne-pridat":
        workspace.save_predplatne(user, form.get("token"), "administrátor",
                                  label=str(form.get("nazev") or "")[:80])
        changed = True
    elif action == "predplatne-aktivovat":
        changed = workspace.set_active_predplatne(user, sid)
    elif action in ("predplatne-odebrat", "predplatne-odpojit"):
        if not sid:
            raise ValueError("Vyber předplatné.")
        changed = workspace.odeber_predplatne(user, sid, form.get("dalsi"))
    elif action == "apiklic-odebrat":
        changed = workspace.remove_own_api_key(user)
    elif action == "predplatne-zdroj":
        if form.get("zdroj") == "server" and not workspace.server_povolen(user):
            raise ValueError("Nejdřív účtu předplatné serveru povol.")
        changed = workspace.prepni_zdroj(user, form.get("zdroj"))
    elif action == "predplatne-povolit":
        on = bool(form.get("zapnout"))
        # Povolení rovnou přepne na server; bez něj účet jede na svém.
        changed = workspace.nastav_volbu(user, povoleno=on, zdroj="server" if on else "")
    if action != "predplatne-stav":
        _log(admin, row["email"], action)
    if changed and hubs:
        hubs.preved_prihlaseni(accounts.by_id(row["id"]) or user)
    items, _active = workspace.predplatna_verejne(user)
    return {"ok": True, "predplatna": items, "vlastni_klic": workspace.has_own_api_key(user),
            "chyba": workspace.chyba_udaju(user),
            "zdroj": workspace.zdroj_predplatneho(user),
            "server_povolen": workspace.server_povolen(user),
            "server_dostupny": workspace.server_dostupny(),
            "vlastni_jine": "" if items else workspace.vlastni_jine(user)}


def _jede_na(user):
    p = workspace.pristup_claude(user)
    if p["zdroj"] == "server":
        return "server"
    return "vlastni" if p["predplatne"] else "klic" if p["klic"] else "nic"


def _bez_serveru(user):
    """Na čem by účet jel, kdyby nejel na předplatném serveru."""
    if workspace.predplatna(user)[0]:
        return "vlastni"
    if workspace.has_own_api_key(user):
        return "klic"
    # Externí dostává klíč API serveru (viz workspace.pristup_claude).
    if shared.verejny(user) and workspace.claude_auth(user) == "central" and workspace.api_key(user):
        return "klic"
    return "prihlaseni" if workspace.vlastni_jine(user) else "nic"


def _clovek(r, limity):
    """Řádek přehledu „Kdo na čem jede“. Bez názvů cizích předplatných."""
    from . import kredit
    lim = limity.get(r["email"].lower()) or {}
    jede = _jede_na(r)
    if jede == "nic" and workspace.vlastni_jine(r):
        jede = "prihlaseni"
    return {"id": r["id"], "name": r["name"] or "", "email": r["email"], "externi": bool(r["verejny"]),
            "role": r["role"], "majitel": bool(r["owner"]), "jede": jede, "bez": _bez_serveru(r),
            "povoleno": workspace.server_povolen(r),
            "limit": {k: lim.get(k) or 0 for k in ("usd", "tokeny", "pct")},
            "stoji": bool(jede == "klic" and kredit.stopka(r))}


def na_server(accounts, admin):
    """Účty, které by „Přepnout všechny na předplatné serveru“ přepnulo. Účet
    hlavního administrátora za něj nikdo jiný nepřepíná."""
    return [r for r in accounts.list()
            if not r["disabled"] and workspace.server_povolen(r)
            and workspace.zdroj_predplatneho(r) != "server" and workspace.server_pro(r)
            and (not r["owner"] or r["id"] == admin["id"])]


def _server(accounts, admin, action, form, hubs=None):
    """Předplatná serveru (spravuje každý administrátor) a hromadné přepnutí.
    Token se jen zapisuje, ven nejde nikdy."""
    from . import predplatna
    if action not in SERVER_ACTIONS:
        raise ValueError("Neznámá akce.")
    sid = str(form.get("id_predplatneho") or "")[:16]
    count = None
    if action == "server-pridat":
        workspace.save_predplatne(workspace.SERVER, form.get("token"), "administrátor",
                                  label=str(form.get("nazev") or "")[:80])
    elif action == "server-aktivovat":
        workspace.set_active_predplatne(workspace.SERVER, sid)
    elif action == "server-prejmenovat":
        workspace.rename_predplatne(workspace.SERVER, sid, form.get("nazev"))
    elif action == "server-udaje":
        workspace.udaje_predplatne(workspace.SERVER, sid, email=form.get("email"))
        workspace.rename_predplatne(workspace.SERVER, sid, form.get("nazev"))
    elif action == "server-odebrat":
        if not sid or not workspace.remove_predplatne(workspace.SERVER, sid):
            raise ValueError("Takové předplatné server nemá — obnov stránku.")
    elif action in ("server-klic-ulozit", "server-klic-smazat"):
        from . import admin as prikazy
        if action == "server-klic-ulozit":
            prikazy.save_server_key(form.get("klic"))
        else:
            prikazy.remove_server_key()
    elif action == "vsichni-na-server":
        if predplatna.serverovy_stav(cekat=2.5)["stav"] not in ("ok", "api"):
            raise ValueError("Server teď nemá fungující předplatné ani klíč API — nejdřív ho nastav.")
        workspace.zkontroluj("volby")
        rows = na_server(accounts, admin)
        if not rows:
            raise ValueError("Není koho přepnout.")
        for r in rows:
            workspace.nastav_volbu(r, zdroj="server")
        count = len(rows)
    if action != "server-stav":
        _log(admin, "", action, **({"pocet": count} if count is not None else {}))
        if hubs:
            hubs.preved_zmenene()
    from . import kredit, spotreba
    ucty, limity = accounts.list(), spotreba.limity()
    # Každý účet zvlášť, i externí: administrátor tu na předplatné serveru pouští
    # svoje další účty. Hromadné přepnutí bere jen ty, které už mají povoleno.
    out = {"ok": True, **predplatna.serverove(cekat=2.0, admin=dict(admin)), "zmeni": len(na_server(accounts, admin)),
           "kredit": kredit.prehled(ucty, cekat=2.0),
           "lide": [_clovek(r, limity) for r in ucty if not r["disabled"]]}
    if count is not None:
        out["prepnuto"] = count
    return out


def stav_brzdy(accounts):
    """Pro koho brzda platí a čísla vybraných účtů — do Nastavení → Členové."""
    return {"brzda_pro": brzda.pro_koho(),
            "brzda_ucty": [r["id"] for r in accounts.list() if brzda.vybrany(r)]}


def act(accounts, admin, form, hubs=None, base=""):
    """Provede jednu akci z Nastavení → Tým. Vrací odpověď pro stránku."""
    action = str(form.get("akce") or "")
    hide_link = _guard(accounts, admin, action, form)
    out = _act(accounts, admin, action, form, hubs, base)
    if hide_link:
        out.pop("odkaz", None)
        out.pop("text", None)
    return out


def _act(accounts, admin, action, form, hubs, base):
    if action.startswith("predplatne-") or action == "apiklic-odebrat":
        if action not in SUBS_ACTIONS:
            raise ValueError("Neznámá akce.")
        return _subscriptions(accounts, admin, action, form, hubs)
    if action == "clen-pozvat":
        return pozvat_clena(accounts, admin, form, base)
    if action == "clen-znovu":
        return pozvanka_znovu(accounts, admin, form, base)
    if action == "heslo-odkaz":
        return heslo_odkaz(accounts, admin, form, base)
    if action in ("posta-ulozit", "posta-test", "posta-smazat"):
        return posta_akce(admin, action, form)
    if action == "dvafa-pravidlo":
        return dvafa_pravidlo(accounts, admin, form)
    if action == "brzda":
        ucty = None
        if form.get("ucty") is not None:
            ids = form.get("ucty") if isinstance(form.get("ucty"), list) else []
            ucty = [r for r in accounts.list() if r["id"] in ids]
            if len(ucty) != len(set(map(str, ids))):
                raise ValueError("Některý z vybraných účtů už neexistuje — obnov stránku.")
        zapnout = bool(form.get("zapnout")) if "zapnout" in form else None
        brzda.nastav(zapnout, admin.get("email", ""), form.get("pro"), ucty)
        _log(admin, "", "brzda", zapnuto=brzda.zapnuta(), pro=brzda.pro_koho())
        if hubs:
            hubs.obnov_stopku()
        return {"ok": True, "brzda": brzda.zapnuta(), **stav_brzdy(accounts)}
    if action.startswith("server-") or action == "vsichni-na-server":
        return _server(accounts, admin, action, form, hubs)
    if action == "pozvat":
        role, externi = _role_a_typ(form)
        email, password = _novy_ucet(accounts, form, role, externi=externi)
        _log(admin, email, "pozvat", role=role, externi=externi)
        return {"ok": True, "email": email, "heslo": password}

    row = _target(accounts, form)
    email = row["email"]
    if action == "heslo":
        password = new_password()
        accounts.set_password(email, password)
        _log(admin, email, "nove-heslo")
        return {"ok": True, "email": email, "heslo": password}
    if action == "role":
        role = str(form.get("role") or "user")
        if role not in ROLES:
            raise ValueError("Neznámá role.")
        if row["id"] == admin["id"] and role != row["role"]:
            raise ValueError("Sám sobě roli nezměníš.")
        if role == "spravce" and row["verejny"]:
            raise ValueError("Externí účet správcem být nemůže — nejdřív ho přepni na interního.")
        accounts.set_role(email, "admin" if role == "admin" else "user")
        if role != "admin":
            accounts.set_stats(email, role == "spravce")
        _log(admin, email, "role", na=role)
        return {"ok": True}
    if action == "typ":
        if form.get("typ") not in ("interni", "externi"):
            raise ValueError("Neznámý typ účtu.")
        externi = form["typ"] == "externi"
        if externi != bool(row["verejny"]):
            zmen_typ(accounts, email, externi)
            if externi:
                pristup.LIVE.kick(guest_id=row["id"])   # „všichni na serveru“ mu přestává platit
            if hubs:
                hubs.restart({"id": row["id"]})     # prostor naběhne s novými právy
            _log(admin, email, "typ", na=form["typ"])
        return {"ok": True}
    if action == "jmeno":
        accounts.set_name(email, form.get("jmeno"))
        _log(admin, email, "jmeno")
        return {"ok": True}
    if action == "blokovat":
        on = bool(form.get("zapnout"))
        if on and row["id"] == admin["id"]:
            raise ValueError("Sám sebe zablokovat nejde.")
        accounts.set_disabled(email, on)
        if on:
            pristup.forget_user(row["id"])       # pryč i z cizích prostorů
        if on and hubs:
            hubs.restart({"id": row["id"]})      # zastavit jeho prostor hned
        _log(admin, email, "zablokovat" if on else "odblokovat")
        return {"ok": True}
    if action == "archivovat":
        on = bool(form.get("zapnout"))
        if on and row["id"] == admin["id"]:
            raise ValueError("Sám sebe archivovat nejde.")
        accounts.set_disabled(email, on)       # archive = deactivated + hidden
        if on:
            archiv.uloz(email, admin.get("email", ""))
            pristup.forget_user(row["id"])
            if hubs:
                hubs.restart({"id": row["id"]})
        else:
            archiv.vrat(email)
        _log(admin, email, "archivovat" if on else "z-archivu")
        return {"ok": True}
    if action == "zrusit":
        if row["id"] == admin["id"]:
            raise ValueError("Sám sebe zrušit nejde.")
        if str(form.get("potvrzeni") or "").strip().lower() != email.lower():
            raise ValueError("Pro zrušení účtu napiš jeho e-mail přesně.")
        if row["role"] == "admin" and sum(1 for r in accounts.list()
                                          if r["role"] == "admin" and not r["disabled"]
                                          and r["id"] != row["id"]) < 1:
            raise ValueError("Tohle je poslední administrátor, ten zrušit nejde.")
        if hubs:
            try:
                hubs.restart({"id": row["id"]})
            except Exception:
                pass
        zprava = _zrusit(accounts, email)
        archiv.vrat(email)
        _log(admin, email, "zrusit")
        return {"ok": True, "zprava": zprava}
    if action == "overeni":
        if row["id"] == admin["id"]:
            # Vlastní reset by správce odhlásil uprostřed práce; ztracený
            # telefon řeší jiný správce, nebo `claude-hub-admin 2fa reset` na serveru.
            raise ValueError("Svoje ověření si nevynuluješ — požádej jiného administrátora.")
        accounts.reset_totp(email)
        _log(admin, email, "reset-overeni")
        return {"ok": True}
    if action == "odemknout":
        accounts.fail_unlock(email)
        _log(admin, email, "odemknout")
        return {"ok": True}
    if action == "zakladatel":
        firmy.nastavit_zakladatele(admin, row["id"], bool(form.get("zapnout")))
        _log(admin, email, "zakladatel-firem", zapnuto=bool(form.get("zapnout")))
        return {"ok": True}
    if action == "spravce":
        ids = set(poznamky.managers())
        if form.get("zapnout"):
            ids.add(row["id"])
        else:
            ids.discard(row["id"])
        emails = [r["email"] for r in accounts.list() if r["id"] in ids]
        poznamky.set_managers(emails)
        _log(admin, email, "spravce-poznamek", zapnuto=bool(form.get("zapnout")))
        return {"ok": True}
    if action == "web":
        # Web (FTP), kam Claude v prostoru zveřejňuje. Heslo zůstane, když se
        # mění jen adresa nebo složka a nové se nevyplní.
        old = workspace.web(dict(row)) or {}
        password = str(form.get("heslo") or "") or old.get("password", "")
        data = workspace.save_web(dict(row), form.get("host"), form.get("uzivatel"), password,
                                  form.get("url"), form.get("slozka") or "/",
                                  form.get("port") or 21, "Tým: " + admin.get("email", ""))
        if hubs:
            hubs.preved_web(dict(row))
        _log(admin, email, "web", url=data["url"], host=data["host"])
        return {"ok": True, "web": workspace.web_public(dict(row))}
    if action == "web-pryc":
        gone = workspace.remove_web(dict(row))
        if hubs:
            hubs.preved_web(dict(row))
        _log(admin, email, "web-pryc")
        return {"ok": True, "odebrano": gone}
    raise ValueError("Neznámá akce.")
