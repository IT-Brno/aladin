"""Does a Claude Code tab run on a key of its own instead of the space's
subscription? The brake on a shared subscription (gateway/brzda.py) must not hold
such a tab. Standard library only: tools/stopka_hook.py loads this on every
prompt."""
import json
import os

_CLOUD = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")


def _json(path):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def prostredi(stop):
    """The environment to judge `stop` by. With no credit on the gateway's key,
    the key the gateway itself put there is the empty one, not the person's own."""
    return {k: v for k, v in os.environ.items() if not (stop.get("kredit") and k == "ANTHROPIC_API_KEY")}


def vlastni_klic(cwd="", environ=None, home=None):
    """True when Claude Code would not use the subscription token: an auth token,
    a key helper, a cloud provider, or an API key the person has approved (an
    unapproved one is ignored by Claude Code). A base URL alone does not count,
    the subscription token would still be sent."""
    environ = os.environ if environ is None else environ
    home = home or os.path.expanduser("~")
    env = {k: environ.get(k) for k in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY") + _CLOUD}
    files = [os.path.join(home, ".claude", "settings.json")]
    if cwd:
        files += [os.path.join(cwd, ".claude", name) for name in ("settings.json", "settings.local.json")]
    for path in files:
        data = _json(path)
        if data.get("apiKeyHelper"):
            return True
        if isinstance(data.get("env"), dict):
            env.update({k: v for k, v in data["env"].items() if k in env})
    if env["ANTHROPIC_AUTH_TOKEN"] or any(env[k] for k in _CLOUD):
        return True
    key = str(env["ANTHROPIC_API_KEY"] or "")
    if not key:
        return False
    answers = _json(os.path.join(home, ".claude.json")).get("customApiKeyResponses")
    approved = answers.get("approved") if isinstance(answers, dict) else None
    return isinstance(approved, list) and key[-20:] in approved
