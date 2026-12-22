"""Odpověď na konkrétní zprávu: blok s citací za textem zprávy.

Skládá ho okno (hub/static/citace.js), Claude z něj pozná, na co člověk reaguje.
Do bubliny, názvu chatu ani náhledu v seznamu blok nepatří — tam ho `rozeber`
vyndá. Tvar bloku je na dvou místech: tady a v citace.js.
"""
import re

HLAVA = "[Odpověď na zprávu — Aladin]"
_BLOK = re.compile(r"\n*\[Odpověď na zprávu — Aladin\]\nAutor: ([^\n]*)\n((?:>[^\n]*(?:\n|$))+)")


def napis(text):
    """Jak odpověď s citací napsat do Claude Code: vlastní text jako psaný (Alt+Enter =
    nový řádek), vložené jen bloky za ním — jinak by Claude Code obalil <pasted_content>
    i vlastní slova člověka. None = zpráva citaci nemá (citace.js má totéž)."""
    i = text.find("\n\n" + HLAVA)
    if i <= 0 or text.startswith("?"):
        return None
    return text[:i].replace("\n", "\x1b\r") + "\x1b[200~" + text[i:] + "\x1b[201~"


def rozeber(text):
    """(text bez bloku, {autor, text} nebo None)."""
    if not isinstance(text, str) or HLAVA not in text:
        return text, None
    m = _BLOK.search(text)
    if not m:
        return text, None
    citovano = "\n".join(re.sub(r"^> ?", "", r) for r in m.group(2).strip().split("\n"))
    return (text[:m.start()] + text[m.end():]).strip(), {"autor": m.group(1).strip(), "text": citovano}
