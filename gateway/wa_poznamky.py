"""
Čtení Obsidianu (a přepisů WhatsApp skupin) pro Aladina na WhatsAppu.

Brána sestaví seznam poznámek, které ten člověk smí vidět (stejná pravidla jako
v jeho prostoru), a `claude -p` k nim dostane jen tyhle tři nástroje. Skript
spuštěný jako MCP server umí číst výhradně soubory ze seznamu, takže ani
podstrčený pokyn nedostane nic navíc.
"""
import json
import os
import sys
import unicodedata

MAX_CTENI = 60_000
MAX_VELIKOST = 512 * 1024


def povolene(user):
    """{"<obsidian>/<cesta>.md": skutečná cesta} — jen co účet smí číst."""
    from . import firmy, poznamky, shared, workspace

    out = {}

    def projit(popis, koren, smi):
        koren = os.path.realpath(koren)
        for slozka, podslozky, soubory in os.walk(koren):     # neprochází odkazy
            podslozky[:] = [d for d in podslozky if not d.startswith(".")]
            for jmeno in soubory:
                cesta = os.path.join(slozka, jmeno)
                if jmeno.startswith(".") or not jmeno.lower().endswith(".md") or os.path.islink(cesta):
                    continue
                if os.path.realpath(cesta) != cesta or os.path.getsize(cesta) > MAX_VELIKOST:
                    continue
                rel = os.path.relpath(cesta, koren).replace(os.sep, "/")
                if smi(rel):
                    out[f"{popis}/{rel}"] = cesta

    projit("osobní", os.path.join(workspace.home_for(user), "Obsidian"), lambda rel: True)
    for f in firmy.firmy_for(user):
        slug = f["zkratka"]
        skryte = poznamky.hidden_for(user, firma=slug)

        def smi(rel, slug=slug, skryte=skryte):
            if any(rel == h or rel.startswith(h + "/") for h in skryte):
                return False
            return poznamky.allowed_path(user, rel, slug)

        projit(f"firma {f['nazev']}".replace("/", "-"), f["cesta"], smi)
    for v in shared.vaults_for(user):
        projit(f"sdílený {v['slug']}", shared.vault_dir(v["slug"]), lambda rel: True)
    return out


# Napojení, která se do WhatsAppu nedávají: ovládání počítače a prohlížeč
# (nedávají smysl bez otevřeného tabu) a brány samotné.
NAPOJENI_VYNECHAT = {"pocitac", "playwright", "server", "server-aladin"}


def napojeni(user):
    """({jméno: záznam}, domov) — napojení, která má člověk v Nastavení → Napojení.

    Bere se jeho ~/.claude.json; zástupce `mcp_lazy` se rozbalí na původní příkaz.
    Domov se vrací proto, že přihlášení k napojením (OAuth) leží v něm."""
    from . import workspace

    home = workspace.home_for(user)
    try:
        with open(os.path.join(home, ".claude.json"), encoding="utf-8") as fh:
            data = json.load(fh).get("mcpServers") or {}
    except (OSError, ValueError):
        return {}, home
    out = {}
    for jmeno, z in data.items():
        if jmeno in NAPOJENI_VYNECHAT or not isinstance(z, dict):
            continue
        args = [str(a) for a in z.get("args") or []]
        if "mcp_lazy.py" in " ".join(args) and "--" in args:     # zabalené zástupcem
            rest = args[args.index("--") + 1:]
            if rest:
                z = dict(z, command=rest[0], args=rest[1:])
        out[jmeno] = z
    return out, home


# Počítač člověka pro WhatsApp: stejné nástroje jako v prostoru na serveru. Žeton platí
# krátce a patří jednomu účtu; co smí, hlídá dál počítač (povolený přístup v appce).
POCITAC_PLATI = 20 * 60
_ZETONY = {}


def pocitac_zeton(uid):
    import secrets
    import time
    now = time.time()
    for z in [z for z, (_, do) in _ZETONY.items() if do < now]:
        _ZETONY.pop(z, None)
    zeton = secrets.token_urlsafe(32)
    _ZETONY[zeton] = (uid, now + POCITAC_PLATI)
    return zeton


def pocitac_uid(zeton):
    """Id účtu, kterému žeton patří, nebo None."""
    import secrets
    import time
    for z, (uid, do) in list(_ZETONY.items()):
        if secrets.compare_digest(z, zeton or "") and do >= time.time():
            return uid
    return None


# ── MCP server (stdio) ───────────────────────────────────────────────────────
def _bez_hacku(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def _cti(cesta):
    if isinstance(cesta, dict):          # přepis WhatsApp skupiny, předaný rovnou textem
        return str(cesta.get("text") or "")[:MAX_CTENI]
    with open(cesta, encoding="utf-8", errors="replace") as fh:
        return fh.read(MAX_CTENI)


def nastroj(soubory, jmeno, args):
    if jmeno == "seznam":
        cast = _bez_hacku(str(args.get("cast") or ""))
        nazvy = sorted(n for n in soubory if cast in _bez_hacku(n))
        return "\n".join(nazvy[:800]) or "Nic."
    if jmeno == "hledat":
        slova = _bez_hacku(str(args.get("dotaz") or "")).split()
        if not slova:
            return "Chybí dotaz."
        nalezy = []
        for nazev, cesta in soubory.items():
            try:
                text = _cti(cesta)
            except OSError:
                continue
            kde = _bez_hacku(nazev + "\n" + text)
            shod = sum(s in kde for s in slova)
            if shod:
                i = max(_bez_hacku(text).find(slova[0]), 0)
                nalezy.append((-shod, nazev, " ".join(text[max(i - 80, 0):i + 240].split())))
        return "\n\n".join(f"{n}\n{u}" for _, n, u in sorted(nalezy)[:15]) or "Nic nenalezeno."
    if jmeno == "cti":
        cesta = soubory.get(str(args.get("cesta") or ""))
        return _cti(cesta) if cesta else "Taková poznámka není."
    return "Neznámý nástroj."


def _schema(jmeno, popis, pole):
    return {"name": jmeno, "description": popis,
            "inputSchema": {"type": "object", "properties": {pole: {"type": "string"}}}}


NASTROJE = [_schema("hledat", "Najde poznámky podle slov; vrátí cesty a úryvky.", "dotaz"),
            _schema("cti", "Přečte poznámku podle cesty z hledat nebo seznam.", "cesta"),
            _schema("seznam", "Vypíše cesty poznámek, volitelně jen ty obsahující `cast`.", "cast")]


def main(manifest):
    with open(manifest, encoding="utf-8") as fh:
        soubory = json.load(fh)
    for radek in sys.stdin:
        try:
            zprava = json.loads(radek)
        except ValueError:
            continue
        mid, metoda, params = zprava.get("id"), zprava.get("method"), zprava.get("params") or {}
        if mid is None:
            continue
        if metoda == "initialize":
            vysledek = {"protocolVersion": params.get("protocolVersion") or "2025-06-18",
                        "capabilities": {"tools": {}}, "serverInfo": {"name": "poznamky", "version": "1"}}
        elif metoda == "tools/list":
            vysledek = {"tools": NASTROJE}
        elif metoda == "tools/call":
            text = nastroj(soubory, params.get("name"), params.get("arguments") or {})
            vysledek = {"content": [{"type": "text", "text": text}]}
        else:
            vysledek = {}
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": vysledek}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
