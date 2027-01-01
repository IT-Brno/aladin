"""
Whose subscription is it: the e-mail and plan behind a `claude setup-token`.

The token itself does not say (it may only use Claude, the profile endpoint
answers 403). Every answer of the API does carry the id of the organization,
though, and a personal plan is an organization of its own. So the hub remembers
who was signed in to Claude Code on this computer (`~/.claude.json`) and a token
of the same organization gets that e-mail. A Team or Enterprise organization is
shared by many people, there the id says nothing about the person.

What can't be matched stays empty and the person fills it in once.
"""
import json
import os
import secrets
import threading

from . import core

SOUBOR = "hub-ucty-claude.json"
OSOBNI = ("claude_max", "claude_pro")
TARIFY = {"pro": "Pro", "max5": "Max 5×", "max20": "Max 20×"}
_lock = threading.Lock()


def _path():
    return os.path.join(core.CLAUDE_DIR, SOUBOR)


def z_prihlaseni(acct):
    """(organization id, {"email", "tarif"}) of a personal plan, or None."""
    if not isinstance(acct, dict) or acct.get("organizationType") not in OSOBNI:
        return None
    org, email = str(acct.get("organizationUuid") or ""), str(acct.get("emailAddress") or "")
    if not org or "@" not in email:
        return None
    vyse = str(acct.get("organizationRateLimitTier") or "")
    tarif = ("pro" if acct["organizationType"] == "claude_pro"
             else "max20" if "max_20x" in vyse else "max5" if "max_5x" in vyse else "")
    return org, {"email": email[:120], "tarif": tarif}


def _nacti():
    try:
        with open(_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _uloz(data):
    tmp = f"{_path()}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, _path())


def zname():
    """{organization id: {"email", "tarif"}} of everybody who was signed in here."""
    ted = z_prihlaseni(core._claude_json().get("oauthAccount"))
    with _lock:
        data = _nacti()
        if ted and data.get(ted[0]) != ted[1]:
            data[ted[0]] = ted[1]
            try:
                _uloz(data)
            except OSError as exc:
                core.log_error("účty Claude: uložení", exc)
    return data
