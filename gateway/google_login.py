"""
Přihlášení přes Google (OpenID Connect, kód + PKCE).

Google jen potvrdí, že e-mail patří tomu, kdo se přihlašuje. Účet musí na
serveru už být (pozvánka, registrace) a hledá se podle ověřeného e-mailu;
nový se tudy nezakládá. Kód z aplikace se po Googlu nechce: Google si člověka
ověřil sám (heslo a jeho vlastní dvoufázové ověření), takže přihlášení přes
Google platí za oba kroky. Kdo se přihlašuje heslem, kód zadává dál.

Klíče klienta leží v `google-login.json` (0600): {"client_id", "client_secret"}.
Bez souboru se tlačítko na přihlášení neukáže.
"""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

FILE = os.environ.get("HUB_GW_GOOGLE_LOGIN_FILE", os.path.join(config.GATEWAY_DIR, "google-login.json"))
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
COOKIE = "hub_gl"
TTL = 10 * 60
_lock = threading.Lock()
_stavy = {}             # state -> (verifier, expires)


posledni_jmeno = ""   # jméno z Googlu k poslednímu přihlášení (jen pro založení účtu)


def klient():
    try:
        with open(FILE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("client_id") and d.get("client_secret") else None


def zapnuto():
    return klient() is not None


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def start(redirect_uri):
    """(adresa Googlu, state). State patří i do cookie — přesměrování z cizí stránky ho nemá."""
    k = klient()
    if not k:
        raise ValueError("Přihlášení přes Google tu není zapnuté.")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    now = time.time()
    with _lock:
        for s in [s for s, (_v, do) in _stavy.items() if do < now]:
            _stavy.pop(s, None)
        if len(_stavy) > 2000:
            _stavy.clear()
        _stavy[state] = (verifier, now + TTL)
    query = urllib.parse.urlencode({
        "client_id": k["client_id"], "redirect_uri": redirect_uri, "response_type": "code",
        "scope": "openid email", "state": state, "prompt": "select_account",
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256"})
    return AUTH + "?" + query, state


def _claims(id_token):
    try:
        payload = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return {}


def dokoncit(code, state, cookie_state, redirect_uri):
    """Ověřený e-mail z Googlu. ValueError s hláškou pro člověka, když něco nesedí."""
    k = klient()
    if not k:
        raise ValueError("Přihlášení přes Google tu není zapnuté.")
    with _lock:
        verifier, do = _stavy.pop(state or "", (None, 0))
    if not verifier or do < time.time() or not cookie_state or not secrets.compare_digest(
            cookie_state, state or ""):
        raise ValueError("Přihlášení vypršelo, zkus to prosím znovu.")
    body = urllib.parse.urlencode({
        "code": code, "client_id": k["client_id"], "client_secret": k["client_secret"],
        "redirect_uri": redirect_uri, "grant_type": "authorization_code",
        "code_verifier": verifier}).encode()
    try:
        req = urllib.request.Request(TOKEN, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=15) as res:      # noqa: S310 — pevná adresa Googlu
            data = json.loads(res.read())
    except urllib.error.HTTPError as exc:
        try:
            chyba = str(json.loads(exc.read()).get("error") or exc.code)
        except (OSError, ValueError):
            chyba = str(exc.code)
        print(f"google-login: Google odmítl výměnu kódu: {chyba}", flush=True)
        raise ValueError(f"Google přihlášení odmítl ({chyba}). Zkus to znovu od začátku.") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"google-login: výměna kódu selhala: {exc!r}", flush=True)
        raise ValueError(f"Google teď neodpověděl ({type(exc).__name__}), zkus to za chvíli.") from None
    # id_token přišel přímo z token endpointu Googlu přes TLS — podpis se podle OIDC
    # nemusí ověřovat, jen to, komu patří a že platí.
    c = _claims(str(data.get("id_token") or ""))
    if c.get("aud") != k["client_id"] or c.get("iss") not in ISSUERS or float(c.get("exp") or 0) < time.time():
        raise ValueError("Google vrátil neplatné přihlášení.")
    email = str(c.get("email") or "").strip().lower()
    if not email or c.get("email_verified") not in (True, "true"):
        raise ValueError("Google u tohohle účtu nepotvrdil e-mail.")
    global posledni_jmeno
    posledni_jmeno = " ".join(str(c.get("name") or "").split())[:80]
    return email
