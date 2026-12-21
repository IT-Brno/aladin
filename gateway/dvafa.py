"""
Povinné dvoufázové ověření — pravidlo serveru (kdo ho musí mít a odkdy).

Samotné ověření (kód z aplikace, záložní kódy, passkey) je v totp.py,
webauthn.py a accounts.py. Tady je jen pravidlo a jeho výklad:

* **Povinné pro všechny** (výchozí, `HUB_GW_REQUIRE_2FA=0` mění jen výchozí
  hodnotu, dokud správce pravidlo neuloží). Správce ho mění v Nastavení →
  Účet → Členové, nebo `claude-hub-admin 2fa pravidlo`.
* **Odklad** (0–30 dní): kdo ověření ještě nemá, smí se po hesle přihlásit
  a pracovat, ale nahoře vidí odpočet. Odklad běží od chvíle, kdy se pravidlo
  zapnulo (nebo se odklad změnil), u nového účtu od jeho založení. Po něm
  přihlášení bez ověření přestanou platit a další přihlášení končí na
  nastavení ověření, dál se nejde.
* Odklad je jen pro přihlášení v prohlížeči. Appka na počítači, napojení
  z appky Claude (MCP) a WhatsApp chtějí ověření hned — dlouhodobé tokeny
  bez druhého kroku nevznikají.

Tokeny zařízení nesou, čím se člověk prokázal (`tokens.mfa`):

    0  — z doby před 2FA (do 2.7.0); s povinným ověřením nikdy neplatí,
    1  — heslo + druhý krok (nebo passkey, nebo Google u účtu s ověřením),
    2  — jen heslo (pravidlo vypnuté, nebo odklad); s povinným ověřením
         platí jen během odkladu a jen dokud si člověk ověření nezapne.

Pravidlo leží v `dvafa.json` vedle databáze účtů. Změny jdou do záznamu
týmu (tym.jsonl) — kdo a kdy.
"""
import json
import os
import threading
import time

from . import config

MFA_ZADNE = 0       # token z doby před 2FA
MFA_PLNE = 1        # heslo + druhý krok
MFA_HESLO = 2       # jen heslo (pravidlo vypnuté / odklad)
ODKLAD_MAX = 30     # dní
DEN = 86400


def _soubor():
    return os.environ.get("HUB_GW_2FA_FILE") or os.path.join(config.GATEWAY_DIR, "dvafa.json")


class Pravidlo:
    """Pravidlo serveru. Čte se při každém požadavku (user_for_token), takže
    se drží v paměti a znovu se načte, jen když se soubor změnil."""

    def __init__(self, path=None, default=True):
        self.path = path or _soubor()
        self.default = bool(default)
        self._lock = threading.Lock()
        self._cache = None
        self._mtime = None

    # ── uložené pravidlo ────────────────────────────────────────────────────
    def nacti(self):
        """{"povinne", "odklad_dni", "od", "zmenil", "zmeneno", "ulozene"}."""
        try:
            mtime = os.stat(self.path).st_mtime_ns
        except OSError:
            mtime = None
        with self._lock:
            if self._cache is not None and mtime == self._mtime:
                return dict(self._cache)
            data = {}
            if mtime is not None:
                try:
                    with open(self.path, encoding="utf-8") as fh:
                        data = json.load(fh)
                except (OSError, ValueError):
                    data = {}
            if not isinstance(data, dict):
                data = {}
            out = {
                "povinne": bool(data.get("povinne", self.default)),
                "odklad_dni": _dni(data.get("odklad_dni", 0)),
                "od": float(data.get("od") or 0),
                "zmenil": str(data.get("zmenil") or ""),
                "zmeneno": float(data.get("zmeneno") or 0),
                "ulozene": mtime is not None and bool(data),
            }
            self._cache, self._mtime = out, mtime
            return dict(out)

    def uloz(self, povinne, odklad_dni, kdo="", now=None):
        """Uloží pravidlo. Odklad se počítá znovu (`od` = teď), jen když se
        pravidlo zapíná nebo se odklad mění — opakované uložení ho neprodlouží."""
        now = time.time() if now is None else now
        old = self.nacti()
        povinne, odklad = bool(povinne), _dni(odklad_dni)
        od = old["od"]
        if povinne and (not old["povinne"] or odklad != old["odklad_dni"] or not od):
            od = now
        data = {"povinne": povinne, "odklad_dni": odklad, "od": od,
                "zmenil": str(kdo or ""), "zmeneno": now}
        tmp = self.path + ".tmp"
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)
        with self._lock:
            self._cache = None
        return self.nacti()

    # ── výklad pro jeden účet ───────────────────────────────────────────────
    def povinne(self, user=None):
        return self.nacti()["povinne"]

    def odklad_do(self, user, pravidlo=None):
        """Do kdy smí účet bez ověření (unix čas), 0 = žádný odklad."""
        p = pravidlo or self.nacti()
        if not p["povinne"] or p["odklad_dni"] <= 0:
            return 0
        start = max(p["od"], float((user or {}).get("created") or 0))
        return start + p["odklad_dni"] * DEN

    def v_odkladu(self, user, now=None):
        now = time.time() if now is None else now
        return now < self.odklad_do(user)

    def token_ok(self, user, mfa, now=None):
        """Platí token s úrovní `mfa` pro účet `user` (řádek users, s totp_secret)?"""
        p = self.nacti()
        if not p["povinne"]:
            return True
        if (user or {}).get("totp_secret"):
            return int(mfa or 0) == MFA_PLNE
        # Ověření nemá: jen v odkladu, a ne se starým tokenem z doby před 2FA.
        now = time.time() if now is None else now
        return int(mfa or 0) in (MFA_PLNE, MFA_HESLO) and now < self.odklad_do(user, p)

    def splnuje(self, user, now=None):
        """Smí účet používat dlouhodobé cesty (MCP, WhatsApp, appka)? Ano, když
        ověření má, nebo když povinné není. Odklad se tu nepočítá."""
        if not self.nacti()["povinne"]:
            return True
        return bool((user or {}).get("totp_secret"))

    def stav(self, user, enabled, now=None):
        """Pro hub (banner) a Nastavení: co platí pro tenhle účet."""
        now = time.time() if now is None else now
        p = self.nacti()
        do = 0 if enabled else self.odklad_do(user, p)
        return {"povinne": p["povinne"], "odklad_dni": p["odklad_dni"],
                "zapnuto": bool(enabled),
                "odklad_do": int(do) if do else 0,
                "zbyva_s": max(0, int(do - now)) if do else 0,
                "musi_nastavit": p["povinne"] and not enabled}

    def verejne(self):
        p = self.nacti()
        return {"povinne": p["povinne"], "odklad_dni": p["odklad_dni"], "od": int(p["od"]),
                "zmenil": p["zmenil"], "zmeneno": int(p["zmeneno"]), "ulozene": p["ulozene"]}


def _dni(value):
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        n = 0
    return max(0, min(ODKLAD_MAX, n))


class Pevne:
    """Pravidlo bez souboru — pro Accounts bez brány (CLI, testy): povinné
    podle `require_mfa`, bez odkladu. Chová se jako před zavedením pravidla."""

    def __init__(self, povinne):
        self._p = bool(povinne)

    def nacti(self):
        return {"povinne": self._p, "odklad_dni": 0, "od": 0.0, "zmenil": "", "zmeneno": 0.0,
                "ulozene": False}

    povinne = Pravidlo.povinne
    odklad_do = Pravidlo.odklad_do
    v_odkladu = Pravidlo.v_odkladu
    token_ok = Pravidlo.token_ok
    splnuje = Pravidlo.splnuje
    stav = Pravidlo.stav
    verejne = Pravidlo.verejne


def cesky_zbyva(sekundy):
    """„5 dní“, „1 den“, „3 hodiny“ — pro stránky brány."""
    s = max(0, int(sekundy))
    if s >= DEN:
        d = (s + DEN - 1) // DEN
        return f"{d} {'den' if d == 1 else 'dny' if d < 5 else 'dní'}"
    h = max(1, (s + 3599) // 3600)
    return f"{h} {'hodinu' if h == 1 else 'hodiny' if h < 5 else 'hodin'}"
