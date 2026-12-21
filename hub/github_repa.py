"""
GitHub jen do vybraných repozitářů — „Aladin smí jen do těchto repozitářů“.

Napojení GitHubu (hub/connect.py) je jeden token na celý účet: MCP server
GitHubu (api.githubcopilot.com) i `gh` vidí všechno, co uživatel. Tenhle modul
přidává seznam povolených repozitářů (owner/repo → čtení, nebo zápis) a hlídá
ho na třech místech:

* **Vlastní napojení** (Nastavení → Napojení → GitHub → Repozitáře): když je
  seznam zapnutý, registrace `github-<login>` v ~/.claude.json se vymění za
  stdio most `tools/github_repa_mcp.py --ucet github-<login>`. Most předává
  zprávy MCP serveru GitHubu, ale každé volání nástroje nejdřív projde
  `Filtr` níže: nástroj na nepovolené repo se vůbec neodešle, hledání se
  zúží na povolená repa (repo:…), výsledky hledání se ještě jednou procedí.
  Seznam se čte při každém volání — změna v nastavení platí hned.
* **Sdílení kolegům / podkategorii firmy** (gateway/mcp_sdilene.py, účet
  služby „github“): sdílet jde jen se seznamem rep. Token drží brána, členové
  ho nevidí, a stejný `Filtr` běží na bráně — tady je to skutečná hranice.
* **Agenti** (hub/postavy.py): agent může mít vlastní, užší seznam; dostane
  most s `--agent <id>` a k plnému napojení přístup nemá.

Co tím hlídané NENÍ (a proto se v UI nabízí omezený token):
`gh` a `git` v chatu pořád používají token z `gh auth login` a Claude na
tomhle počítači/prostoru technicky může přečíst i token z ~/.claude.json.
Skutečně vynucené GitHubem je jen to, co dovolí token: fine-grained token
(github_pat_…) omezený na vybraná repa. „Vyměnit token za omezený“ ho
nastaví pro MCP i gh najednou (connect.github_add_token), filtr pak zůstává
jako druhá vrstva (fine-grained token neumí „tohle repo jen číst, tamto i
zapisovat“ — to dělá filtr).

Uloženo v ~/.claude/hub-github-repa.json (0600):
    {"ucty":  {"github-login": {"zapnuto": true, "repa": {"Owner/Repo": "zapis"}}},
     "agenti": {"<id agenta>": {"github-login": {"Owner/Repo": "cteni"}}}}

Jen standardní knihovna — modul importuje i most (tools/github_repa_mcp.py)
a brána.
"""
import copy
import json
import os
import re
import threading
import urllib.parse

CTENI, ZAPIS = "cteni", "zapis"
PRAVA = (CTENI, ZAPIS)
MAX_REP = 200
MOST = "github_repa_mcp.py"
_URL_ENV, _TOKEN_ENV = "GITHUB_REPA_URL", "GITHUB_REPA_TOKEN"
VYCHOZI_URL = "https://api.githubcopilot.com/mcp/x/all"

# Jména na GitHubu: uživatel/organizace max 39 znaků (písmena, číslice,
# pomlčka; EMU účty mají i podtržítko), repo max 100 znaků z [A-Za-z0-9._-].
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,38})")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
_GH_HOSTS = ("github.com", "www.github.com", "api.github.com")


class Odmitnuto(Exception):
    """Volání do repozitáře mimo seznam (text je pro Clauda i člověka)."""


# ── jména repozitářů ─────────────────────────────────────────────────────────
def _cast_repo(repo):
    repo = str(repo)
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not _REPO.fullmatch(repo) or repo in (".", ".."):
        raise ValueError(f"„{repo[:60]}“ není platné jméno repozitáře.")
    return repo


def _cast_owner(owner):
    owner = str(owner)
    if not _OWNER.fullmatch(owner):
        raise ValueError(f"„{owner[:60]}“ není platné jméno vlastníka na GitHubu.")
    return owner


def normalizuj(text, zachovat_velikost=False):
    """„Owner/Repo“ z čehokoli, co člověk nebo Claude napíše:

        owner/repo, Owner/Repo.git, https://github.com/owner/repo/tree/main,
        git@github.com:owner/repo.git, github.com/owner/repo,
        https://api.github.com/repos/owner/repo/issues

    Vrací „owner/repo“ malými písmeny (GitHub velikost nerozlišuje), nebo
    ValueError. Cokoli divného (%2F, mezery uvnitř, `..`, víc lomítek bez
    adresy) je chyba, ne odhad."""
    s = str(text if text is not None else "").strip().strip('"').strip("'").strip()
    if not s or len(s) > 300:
        raise ValueError("Chybí repozitář.")
    cesta = None
    if "://" in s:
        u = urllib.parse.urlsplit(s)
        host = (u.hostname or "").lower()
        if u.scheme.lower() not in ("https", "http", "ssh", "git") or host not in _GH_HOSTS:
            raise ValueError(f"„{s[:80]}“ není adresa repozitáře na GitHubu.")
        casti = [p for p in u.path.split("/") if p]
        if host == "api.github.com":
            if len(casti) < 3 or casti[0] != "repos":
                raise ValueError(f"„{s[:80]}“ není adresa repozitáře na GitHubu.")
            casti = casti[1:]
        if len(casti) < 2:
            raise ValueError(f"„{s[:80]}“ není adresa repozitáře na GitHubu.")
        cesta = casti[:2]
    elif s.lower().startswith("git@github.com:"):
        casti = s.split(":", 1)[1].split("/")
        if len(casti) != 2:
            raise ValueError(f"„{s[:80]}“ není adresa repozitáře na GitHubu.")
        cesta = casti
    else:
        low = s.lower()
        for pre in ("www.github.com/", "github.com/"):
            if low.startswith(pre):
                s = s[len(pre):]
                casti = [p for p in s.split("/") if p]
                if len(casti) < 2:
                    raise ValueError(f"„{s[:80]}“ není repozitář.")
                cesta = casti[:2]
                break
        if cesta is None:
            casti = s.split("/")
            if len(casti) != 2:
                raise ValueError(f"„{s[:80]}“ — čekám vlastník/repozitář.")
            cesta = casti
    owner, repo = _cast_owner(cesta[0]), _cast_repo(cesta[1])
    plne = f"{owner}/{repo}"
    return plne if zachovat_velikost else plne.lower()


def _par(owner, repo):
    """(owner, repo) z argumentů nástroje → „owner/repo“, nebo Odmitnuto."""
    if not isinstance(owner, str) or not isinstance(repo, str):
        raise Odmitnuto("Vlastník a repozitář musí být text.")
    try:
        # Bez strip(): co neprojde přesně, by API dostalo jinak, než to filtr viděl.
        return f"{_cast_owner(owner)}/{_cast_repo(repo)}".lower()
    except ValueError as exc:
        raise Odmitnuto(str(exc)) from None


# ── pravidla ─────────────────────────────────────────────────────────────────
class Pravidla:
    """Povolená repa: {„owner/repo“ (malými): CTENI | ZAPIS}."""

    def __init__(self, repa=None):
        self.repa, self.nazvy = {}, {}
        for nazev, pravo in (repa or {}).items():
            try:
                klic = normalizuj(nazev)
            except ValueError:
                continue
            pravo = ZAPIS if pravo == ZAPIS else CTENI
            if self.repa.get(klic) != ZAPIS:       # dvakrát totéž repo → silnější právo
                self.repa[klic] = pravo
                self.nazvy[klic] = normalizuj(nazev, zachovat_velikost=True)

    def __bool__(self):
        return bool(self.repa)

    def pravo(self, plne):
        return self.repa.get(plne)

    def prunik(self, jine):
        """Užší ze dvou seznamů (agent nesmí víc než účet)."""
        out = Pravidla()
        for klic, pravo in self.repa.items():
            druhe = jine.repa.get(klic)
            if druhe:
                out.repa[klic] = ZAPIS if pravo == druhe == ZAPIS else CTENI
                out.nazvy[klic] = self.nazvy[klic]
        return out

    def popis(self):
        return ", ".join(f"{self.nazvy[k]} ({'čtení i zápis' if p == ZAPIS else 'jen čtení'})"
                         for k, p in sorted(self.repa.items()))

    def ma_zapis(self):
        return ZAPIS in self.repa.values()


# ── nástroje MCP serveru GitHubu ────────────────────────────────────────────
# Bez repozitáře v argumentech, a přesto neškodné (nic o cizích repech neprozradí).
BEZ_REPA_OK = frozenset({
    "get_me", "github_support_docs_search", "list_global_security_advisories",
    "get_global_security_advisory", "list_available_automation_tools",
    "list_available_automation_triggers", "list_available_toolsets",
    "get_toolset_tools", "enable_toolset",
})
# Nikdy: zakládají nová repa mimo seznam.
NIKDY = frozenset({"fork_repository", "create_repository"})
# Sahají přes číselné id na issue jinde (pod-issue může být z jiného repa) —
# filtr to nepozná, tak radši ne.
NEJDE_OVERIT = frozenset({"sub_issue_write"})
HLEDANI = frozenset({"search_code", "search_commits", "search_issues",
                     "search_pull_requests", "search_repositories"})
# Jen čtení podle tools/list (readOnlyHint, 21. 12. 2026) — záloha, než most
# uvidí seznam nástrojů sám. Co tu není a server to neoznačí, je zápis.
ZNAME_CTENI = frozenset("""
actions_get actions_list check_dependency_vulnerabilities get_automation get_automation_group
get_automation_revision get_automations_configuration_for_repository get_code_quality_finding
get_code_scanning_alert get_commit get_dependabot_alert get_discussion get_discussion_comments
get_file_contents get_job_logs get_label get_latest_release get_me get_release_by_tag
get_repository_tree get_secret_scanning_alert get_tag issue_read list_automation_groups
list_automation_revisions list_automations list_branches list_code_quality_findings
list_code_scanning_alerts list_commits list_dependabot_alerts list_discussion_categories
list_discussions list_issue_fields list_issue_types list_issues list_label list_notifications
list_pull_requests list_releases list_repository_collaborators list_repository_security_advisories
list_secret_scanning_alerts list_tags pull_request_read repository_ruleset_read
run_secret_scanning search_code search_commits search_issues search_pull_requests
search_repositories semantic_issue_similarity_search ui_get custom_properties_read
github_support_docs_search list_global_security_advisories get_global_security_advisory
""".split())
_RO = {}                               # jméno nástroje → readOnlyHint (z tools/list)
_RO_LOCK = threading.Lock()

_REPO_KLICE = ("repo", "repository", "repo_name", "repository_name")
_PLNE_KLICE = ("full_name", "repository_full_name", "repo_full_name", "nwo")


def jen_cteni(nastroj):
    with _RO_LOCK:
        if nastroj in _RO:
            return _RO[nastroj]
    return nastroj in ZNAME_CTENI


def zapamatuj_nastroje(tools):
    with _RO_LOCK:
        for t in tools or []:
            if isinstance(t, dict) and isinstance(t.get("name"), str):
                _RO[t["name"]] = bool((t.get("annotations") or {}).get("readOnlyHint"))


def _github_url(v):
    """Repo z hodnoty, která vypadá jako adresa na GitHubu; None = adresa
    mimo GitHub (třeba odkaz na web v textu). Adresa GitHubu bez repa → Odmitnuto."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    low = s.lower()
    if not re.match(r"^(https?://|git@|ssh://)?(www\.|api\.)?github\.com[/:]", low):
        if re.match(r"^[a-z]+://", low) and (urllib.parse.urlsplit(s).hostname or "").lower().endswith(".github.com"):
            raise Odmitnuto(f"Adresa {s[:80]} nepatří k povolenému repozitáři.")
        return None
    try:
        return normalizuj(s)
    except ValueError:
        raise Odmitnuto(f"Adresa {s[:80]} nevede na konkrétní repozitář.") from None


def cile(args):
    """Repozitáře, na které volání sahá: [„owner/repo“]. Odmitnuto, když sahá
    na celou organizaci/uživatele nebo nejde poznat kam."""
    if not isinstance(args, dict):
        raise Odmitnuto("Argumenty nástroje nejsou objekt.")
    out, pouzite = [], set()
    klice = {k.lower(): k for k in args if isinstance(k, str)}
    if len(klice) != len(args):
        # owner i Owner naráz: server (Go) by mohl vzít jiný, než jaký filtr zkontroloval.
        raise Odmitnuto("Argumenty se stejným jménem v jiné velikosti písmen tu nejdou.")
    for kl, k in klice.items():
        if not kl.endswith("owner"):
            continue
        owner = args[k]
        prefix = kl[:-5]
        rk = next((klice[prefix + s] for s in _REPO_KLICE if prefix + s in klice), None)
        repo = args.get(rk) if rk else None
        if owner in (None, "") and repo in (None, ""):
            continue
        if owner in (None, "") or repo in (None, ""):
            raise Odmitnuto("Tohle volání míří na celý účet nebo organizaci, ne na jeden "
                            "repozitář — smíš jen do povolených repozitářů.")
        out.append(_par(owner, repo))
        pouzite.update({k, rk})
    for kl, k in klice.items():
        if k in pouzite:
            continue
        v = args[k]
        if v in (None, "", [], {}):
            continue
        if kl in _REPO_KLICE or kl in _PLNE_KLICE or kl.endswith("_repo") or kl.endswith("_repository"):
            if isinstance(v, str) and "/" in v:
                try:
                    out.append(normalizuj(v))
                except ValueError as exc:
                    raise Odmitnuto(str(exc)) from None
            else:
                raise Odmitnuto(f"U „{k}“ chybí vlastník (čekám vlastník/repozitář).")
        elif kl in ("org", "organization", "enterprise", "username", "user"):
            raise Odmitnuto("Tohle volání míří na organizaci nebo uživatele, ne na repozitář "
                            "— smíš jen do povolených repozitářů.")
        elif kl == "level" and str(v).lower() not in ("repository", "repo"):
            raise Odmitnuto("Smíš jen na úrovni povolených repozitářů, ne organizace.")
        elif kl == "url" or kl.endswith("_url") or kl.endswith("url"):
            r = _github_url(v)
            if r:
                out.append(r)
    return out


# ── hledání ─────────────────────────────────────────────────────────────────
def _tokeny(q):
    out, cur, uvoz = [], "", False
    for ch in q:
        if ch == '"':
            uvoz = not uvoz
            cur += ch
        elif ch.isspace() and not uvoz:
            if cur:
                out.append(cur)
            cur = ""
        else:
            cur += ch
    if uvoz:
        raise Odmitnuto("Dotaz má neuzavřené uvozovky.")
    if cur:
        out.append(cur)
    return out


def _mimo_uvozovky(t):
    return re.sub(r'"[^"]*"', "", t)


MAX_DOTAZ = 256                         # GitHub hledání delší dotaz odmítne


def zuz_dotaz(query, pravidla, jen_tato=None):
    """Dotaz hledání jen do povolených rep. Vrací nový dotaz, nebo Odmitnuto.

    * repo:X v dotazu → X musí být povolené (víc repo: GitHub bere jako NEBO),
    * org:/user:/owner: → odmítnout (hledal by i v jiných repech),
    * OR/NOT/závorky → odmítnout (s nimi by šlo z omezení „utéct“),
    * bez repo: → připojí se repo: všech povolených (nebo `jen_tato`)."""
    if not isinstance(query, str):
        raise Odmitnuto("Chybí dotaz.")
    if len(query) > 1000:
        raise Odmitnuto("Dotaz je moc dlouhý.")
    tokeny = _tokeny(query)
    repa, zbytek = [], []
    for t in tokeny:
        holy = _mimo_uvozovky(t)
        if t in ("OR", "NOT", "AND") or "(" in holy or ")" in holy or "|" in holy:
            raise Odmitnuto("V hledání nejde OR, NOT ani závorky (hledá se jen v povolených "
                            "repozitářích) — závorky v kódu dej do uvozovek.")
        neg = t.startswith("-")
        jadro = t[1:] if neg else t
        m = re.match(r"^([A-Za-z_]+):(.*)$", jadro)
        if m:
            klic, hodnota = m.group(1).lower(), m.group(2)
            if klic in ("repo", "repository", "repos"):
                if neg:
                    zbytek.append(t)
                    continue
                try:
                    r = normalizuj(hodnota)
                except ValueError:
                    raise Odmitnuto(f"repo:{hodnota[:60]} — čekám vlastník/repozitář.") from None
                if not pravidla.pravo(r):
                    raise Odmitnuto(f"Repozitář {hodnota[:80]} není mezi povolenými. "
                                    f"Smíš jen do: {pravidla.popis()}.")
                repa.append(r)
                continue
            if klic in ("org", "user", "owner", "enterprise"):
                if neg:
                    zbytek.append(t)
                    continue
                raise Odmitnuto(f"{klic}: hledá v celém účtu — použij repo:vlastník/repozitář "
                                f"(povolené: {pravidla.popis()}).")
        zbytek.append(t)
    if not repa:
        repa = list(jen_tato) if jen_tato else sorted(pravidla.repa)
        repa = [pravidla.nazvy.get(r, r) for r in repa]
    else:
        repa = [pravidla.nazvy.get(r, r) for r in repa]
    novy = " ".join(zbytek + [f"repo:{r}" for r in dict.fromkeys(repa)])
    if len(novy) > MAX_DOTAZ:
        raise Odmitnuto("Povolených repozitářů je na jeden dotaz moc — přidej do dotazu "
                        "repo:vlastník/repozitář, kde hledat.")
    return novy


# ── posouzení jednoho volání ─────────────────────────────────────────────────
def posoudit(nastroj, args, pravidla, cteni=None):
    """Projde-li volání, vrací (případně upravené) argumenty; jinak Odmitnuto."""
    if not pravidla:
        raise Odmitnuto("GitHub tu má prázdný seznam povolených repozitářů — nesmíš nikam.")
    nastroj = str(nastroj or "")
    if nastroj in NIKDY:
        raise Odmitnuto("Zakládat nová repa (ani forky) tady nesmíš — smíš jen do "
                        f"povolených repozitářů: {pravidla.popis()}.")
    if nastroj in NEJDE_OVERIT:
        raise Odmitnuto(f"„{nastroj}“ může sáhnout i do jiného repozitáře (přes číslo issue) "
                        "— s omezením na vybraná repa ho Aladin nepouští.")
    args = dict(args or {})
    repa = cile(args)
    # „Repo.git“ filtr pustí (je to totéž repo), API GitHubu ale ne — poslat bez .git.
    for k, v in list(args.items()):
        kl = str(k).lower()
        if isinstance(v, str) and v.strip().lower().endswith(".git") and \
                (kl in _REPO_KLICE or kl.endswith("_repo") or kl.endswith("_repository")):
            args[k] = v.strip()[:-4]
    if cteni is None:
        cteni = jen_cteni(nastroj)
    for r in repa:
        pravo = pravidla.pravo(r)
        if not pravo:
            raise Odmitnuto(f"Repozitář {r} není mezi povolenými. Smíš jen do: {pravidla.popis()}.")
        if not cteni and pravo != ZAPIS:
            raise Odmitnuto(f"Do repozitáře {pravidla.nazvy.get(r, r)} smíš jen číst — "
                            f"„{nastroj}“ by v něm něco měnil.")
    if nastroj in HLEDANI:
        q = args.get("query")
        args["query"] = zuz_dotaz(q if q is not None else "", pravidla, jen_tato=repa or None)
        return args
    if not repa and nastroj not in BEZ_REPA_OK:
        raise Odmitnuto(f"„{nastroj}“ není vázaný na jeden repozitář — smíš jen do "
                        f"povolených: {pravidla.popis()}.")
    return args


def _repo_polozky(item):
    if not isinstance(item, dict):
        return None
    r = item.get("repository")
    if isinstance(r, dict) and isinstance(r.get("full_name"), str):
        return r["full_name"]
    if isinstance(r, str) and "/" in r:
        return r
    for k in ("repository_url", "html_url", "url"):
        v = item.get(k)
        if isinstance(v, str) and "github.com" in v:
            try:
                return normalizuj(v)
            except ValueError:
                pass
    if isinstance(item.get("full_name"), str):
        return item["full_name"]
    return None


def _procedit(data, pravidla):
    """Položky výsledku hledání mimo povolená repa pryč. Vrací (data, kolik pryč)."""
    pryc = 0
    if isinstance(data, dict):
        for k in ("items", "repositories", "results"):
            if isinstance(data.get(k), list):
                data[k], n = _procedit(data[k], pravidla)
                pryc += n
        return data, pryc
    if isinstance(data, list):
        out = []
        for it in data:
            r = _repo_polozky(it)
            if r is not None:
                try:
                    ok = bool(pravidla.pravo(normalizuj(r)))
                except ValueError:
                    ok = False
                if not ok:
                    pryc += 1
                    continue
            out.append(it)
        return out, pryc
    return data, 0


def procedit_vysledek(nastroj, result, pravidla):
    """Výsledek hledání: co je z nepovolených rep, se zahodí (druhá vrstva —
    dotaz už je zúžený)."""
    if nastroj not in HLEDANI or not isinstance(result, dict):
        return result
    result = copy.deepcopy(result)
    for c in result.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str):
            try:
                data = json.loads(c["text"])
            except ValueError:
                continue
            data, pryc = _procedit(data, pravidla)
            if pryc:
                c["text"] = json.dumps(data, ensure_ascii=False)
    sc = result.get("structuredContent")
    if isinstance(sc, (dict, list)):
        result["structuredContent"], _ = _procedit(sc, pravidla)
    return result


def viditelny(tool, pravidla):
    """Má Claude nástroj vůbec vidět? Co by se vždycky odmítlo, jen plete."""
    name = tool.get("name") if isinstance(tool, dict) else None
    if not isinstance(name, str) or name in NIKDY or name in NEJDE_OVERIT:
        return False
    if name in BEZ_REPA_OK or name in HLEDANI:
        return True
    props = {k.lower() for k in ((tool.get("inputSchema") or {}).get("properties") or {})}
    if not ("owner" in props and any(k in props for k in _REPO_KLICE)):
        return False
    ro = bool((tool.get("annotations") or {}).get("readOnlyHint"))
    return ro or pravidla.ma_zapis()


# ── JSON-RPC: jedna vrstva pro most v prostoru i pro bránu ───────────────────
def _chyba(mid, text):
    return {"jsonrpc": "2.0", "id": mid,
            "result": {"isError": True, "content": [{"type": "text", "text": "Aladin: " + text}]}}


_PROPUSTIT = {"initialize", "ping", "tools/list", "prompts/list", "prompts/get",
              "resources/list", "resources/templates/list", "logging/setLevel"}


class Filtr:
    """`pred(msg)` → (zpráva k odeslání, None) nebo (None, odpověď místo serveru);
    `po(odeslana, odpovedi)` → odpovědi upravené pro Clauda. `pravidla` je
    funkce — seznam se čte znovu u každé zprávy (změna platí hned)."""

    def __init__(self, pravidla):
        self._pravidla = pravidla

    def pravidla(self):
        p = self._pravidla() if callable(self._pravidla) else self._pravidla
        return p if isinstance(p, Pravidla) else Pravidla(p)

    def pred(self, msg):
        if not isinstance(msg, dict):
            return msg, None
        method, mid = msg.get("method"), msg.get("id")
        if method is not None and mid is None and not str(method).startswith("notifications/"):
            # A request without id (or with `"id": null`) would skip the check
            # below — some servers still run it. Drop it, nobody waits for a reply.
            return None, None
        if method is None or mid is None:
            return msg, None                     # odpověď nebo notifikace
        p = self.pravidla()
        if method == "tools/call":
            params = msg.get("params") or {}
            try:
                args = posoudit(params.get("name"), params.get("arguments") or {}, p)
            except Odmitnuto as exc:
                return None, _chyba(mid, str(exc))
            out = copy.deepcopy(msg)
            out.setdefault("params", {})["arguments"] = args
            return out, None
        if method == "resources/read":
            uri = str((msg.get("params") or {}).get("uri") or "")
            m = re.match(r"^repo://([^/]+)/([^/]+)(/|$)", uri)
            try:
                r = _par(urllib.parse.unquote(m.group(1)), urllib.parse.unquote(m.group(2))) if m else None
            except Odmitnuto:
                r = None
            if not r or not p.pravo(r):
                return None, {"jsonrpc": "2.0", "id": mid, "error": {
                    "code": -32602, "message": "Aladin: smíš jen do povolených repozitářů: " + p.popis()}}
            return msg, None
        if method in _PROPUSTIT:
            return msg, None
        # completion/complete by napovídal jména cizích rep; cokoli neznámého taky ne.
        return None, {"jsonrpc": "2.0", "id": mid, "error": {
            "code": -32601, "message": f"Aladin: {method} tady není povolené."}}

    def po(self, odeslana, odpovedi):
        if not isinstance(odeslana, dict) or odeslana.get("id") is None:
            return odpovedi
        method, mid = odeslana.get("method"), odeslana.get("id")
        p = self.pravidla()
        out = []
        for r in odpovedi or []:
            if not isinstance(r, dict) or r.get("id") != mid or not isinstance(r.get("result"), dict):
                out.append(r)
                continue
            r = dict(r)
            res = dict(r["result"])
            if method == "initialize":
                note = ("Aladin: GitHub tu smíš jen do těchto repozitářů: " + (p.popis() or "žádných")
                        + ". Volání jinam se odmítne. Hledání se samo zúží na tato repa.")
                res["instructions"] = ((res.get("instructions") or "") + "\n\n" + note).strip()
            elif method == "tools/list":
                tools = res.get("tools") or []
                zapamatuj_nastroje(tools)
                res["tools"] = [t for t in tools if viditelny(t, p)]
            elif method == "tools/call":
                res = procedit_vysledek((odeslana.get("params") or {}).get("name"), res, p)
            elif method == "resources/list":
                res["resources"] = [x for x in res.get("resources") or []
                                    if _uri_ok(x.get("uri") if isinstance(x, dict) else None, p)]
            r["result"] = res
            out.append(r)
        return out


def _uri_ok(uri, p):
    m = re.match(r"^repo://([^/]+)/([^/]+)(/|$)", str(uri or ""))
    if not m:
        return False
    try:
        return bool(p.pravo(_par(urllib.parse.unquote(m.group(1)), urllib.parse.unquote(m.group(2)))))
    except Odmitnuto:
        return False


def pres_filtr(pravidla, msg, poslat):
    """Jedna zpráva přes filtr: `poslat(msg)` → seznam odpovědí serveru."""
    f = Filtr(pravidla)
    ven, hned = f.pred(msg)
    if hned is not None:
        return [hned]
    if ven is None:
        return []
    return f.po(ven, poslat(ven))


# ── nastavení (~/.claude/hub-github-repa.json) ──────────────────────────────
def _claude_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def soubor():
    return os.path.join(_claude_dir(), "hub-github-repa.json")


_LOCK = threading.RLock()


def nacti():
    try:
        with open(soubor(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("ucty", {})
    data.setdefault("agenti", {})
    return data


def _uloz(data):
    path = soubor()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def ciste_repa(repa):
    """{„Owner/Repo“: právo} z formuláře — platná jména, nejvýš MAX_REP."""
    if repa is None:
        return {}
    if isinstance(repa, list):
        repa = {(x.get("repo") if isinstance(x, dict) else x): (x.get("pravo") if isinstance(x, dict) else CTENI)
                for x in repa}
    if not isinstance(repa, dict):
        raise ValueError("Seznam repozitářů je poškozený.")
    out, klice = {}, {}
    for nazev, pravo in repa.items():
        try:
            plne = normalizuj(nazev, zachovat_velikost=True)
        except ValueError as exc:
            raise ValueError(str(exc)) from None
        if pravo not in PRAVA:
            raise ValueError(f"U {plne}: právo je „cteni“, nebo „zapis“.")
        plne = klice.setdefault(plne.lower(), plne)     # Acme/Web a acme/web je totéž repo
        out[plne] = ZAPIS if out.get(plne) == ZAPIS else pravo
    if len(out) > MAX_REP:
        raise ValueError(f"Nejvýš {MAX_REP} repozitářů.")
    return out


def pravidla_uctu(ucet, data=None):
    """Pravidla účtu, když je omezení zapnuté; jinak None (= celý účet)."""
    u = (data or nacti())["ucty"].get(ucet) or {}
    if not u.get("zapnuto"):
        return None
    return Pravidla(u.get("repa") or {})


def pravidla_agenta(aid, ucet, data=None):
    """Pravidla agenta pro účet (průnik s omezením účtu); None = agent omezení nemá."""
    data = data or nacti()
    repa = ((data["agenti"].get(aid) or {}).get(ucet))
    if repa is None:
        return None
    p = Pravidla(repa)
    ucet_p = pravidla_uctu(ucet, data)
    return p.prunik(ucet_p) if ucet_p is not None else p


# ── registrace v ~/.claude.json ─────────────────────────────────────────────
def je_most(entry):
    args = [str(a) for a in (entry.get("args") or [])] if isinstance(entry, dict) else []
    return bool(args) and os.path.basename(args[0]) == MOST


def puvodni(entry):
    """Registrace GitHubu bez mostu — tak, jak ji zapsal connect.py (adresa
    + hlavička). Ostatní záznamy beze změny."""
    if not je_most(entry):
        return entry
    env = entry.get("env") or {}
    token = str(env.get(_TOKEN_ENV) or "")
    return {"type": "http", "url": str(env.get(_URL_ENV) or VYCHOZI_URL),
            "headers": {"Authorization": "Bearer " + token} if token else {}}


def token_a_url(entry):
    """(token, adresa MCP serveru) z registrace — mostu i obyčejné."""
    e = puvodni(entry) if isinstance(entry, dict) else {}
    auth = str((e.get("headers") or {}).get("Authorization") or "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    return token, str(e.get("url") or VYCHOZI_URL)


def skript():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", MOST)


def most_zaznam(ucet, url, token, python):
    return {"type": "stdio", "command": python, "args": [skript(), "--ucet", ucet],
            "env": {_URL_ENV: url, _TOKEN_ENV: token}}


# ── správa v hubu: registrace, API pro Nastavení, agenti ────────────────────
# (importy hubu až uvnitř funkcí — horní část modulu používá i most a brána)
GITHUB_API = os.environ.get("HUB_GITHUB_API", "https://api.github.com").rstrip("/")


def _servery():
    from . import core, mcp_lina
    return {k: mcp_lina.puvodni(v) for k, v in (core._claude_json().get("mcpServers") or {}).items()
            if k.startswith("github-") and isinstance(v, dict)}


def _surove(ucet):
    from . import core
    return (core._claude_json().get("mcpServers") or {}).get(ucet)


def _argv_add(claude, ucet, zaznam):
    """`claude mcp add` s údaji v argumentech — záloha, když add-json přes
    stdin nejde (Claude Code ho odmítá, když hub běží ze sezení Claude Code).
    Takhle token předává i connect.py při přihlášení GitHubu."""
    if zaznam.get("url"):
        argv = [claude, "mcp", "add", "--transport", zaznam.get("type") or "http", "-s", "user", ucet,
                zaznam["url"]]
        for k, v in (zaznam.get("headers") or {}).items():
            argv += ["--header", f"{k}: {v}"]
        return argv
    flags = [x for k, v in (zaznam.get("env") or {}).items() for x in ("-e", f"{k}={v}")]
    return [claude, "mcp", "add", "-s", "user", ucet, *flags, "--",
            str(zaznam.get("command") or ""), *[str(a) for a in zaznam.get("args") or []]]


def _env_bez_sezeni():
    from . import core
    env = core.child_env()
    for k in list(env):
        if k == "CLAUDECODE" or k.startswith("CLAUDE_CODE_"):
            env.pop(k, None)
    return env


def _prepis(ucet, novy, runner=None):
    """Vymění registraci: remove + add-json přes stdin (token nejde do ps),
    když to nejde, `claude mcp add` s argumenty. Když selže i to, vrátí
    původní registraci. Vrací "" nebo text chyby."""
    from . import connect, core
    claude = connect._claude()
    if not claude:
        return "Claude Code (claude) tu není nainstalovaný."
    run = runner or (lambda argv, data=None: __import__("subprocess").run(
        argv, input=data, capture_output=True, text=True, timeout=60, cwd=core.HOME,
        creationflags=core._NO_WINDOW, env=_env_bez_sezeni(),
        stdin=None if data is not None else __import__("subprocess").DEVNULL))
    stare = _surove(ucet)
    run([claude, "mcp", "remove", ucet, "-s", "user"])
    r = run([claude, "mcp", "add-json", ucet, "-", "-s", "user"], json.dumps(novy))
    if r.returncode != 0:
        r = run(_argv_add(claude, ucet, novy))
    if r.returncode != 0:
        chyba = (r.stderr or r.stdout or "").strip()[:300] or "registrace selhala"
        if isinstance(stare, dict):
            z = run([claude, "mcp", "add-json", ucet, "-", "-s", "user"], json.dumps(stare))
            if z.returncode != 0:
                run(_argv_add(claude, ucet, stare))
        return chyba
    return ""


def srovnej(ucet=None, runner=None):
    """Registrace účtů podle nastavení: zapnuté omezení = most, jinak přímo.
    Vrací {účet: "" | chyba}."""
    import sys
    data, out = nacti(), {}
    python = sys.executable or "python3"
    for name in ([ucet] if ucet else list(_servery())):
        raw = _surove(name)
        if not isinstance(raw, dict):
            continue
        from . import mcp_lina
        raw_bez_liny = mcp_lina.puvodni(raw)
        token, url = token_a_url(raw_bez_liny)
        if not token:
            continue
        chce = pravidla_uctu(name, data) is not None
        if chce:
            novy = most_zaznam(name, url, token, python)
            if je_most(raw_bez_liny) and raw_bez_liny.get("args") == novy["args"] \
                    and raw_bez_liny.get("env") == novy["env"] \
                    and os.path.exists(str(raw_bez_liny.get("command") or "")):
                continue
        else:
            if not je_most(raw_bez_liny):
                continue
            novy = puvodni(raw_bez_liny)
        out[name] = _prepis(name, novy, runner)
        from . import core
        core.log(f"GitHub {name}: " + ("jen vybraná repa (most github_repa_mcp)" if chce
                                       else "zase celý účet") + (f" — selhalo: {out[name]}" if out[name] else ""),
                 "warn" if out[name] else "info")
    return out


def _api_get(token, path, timeout=20):
    """GET na REST API GitHubu → (data, hlavičky). Token jen v hlavičce."""
    import urllib.request
    req = urllib.request.Request(GITHUB_API + path, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "User-Agent": "claude-code-hub", "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(8 * 1024 * 1024).decode("utf-8") or "null"), dict(resp.headers)


def _token_uctu(ucet):
    raw = _surove(ucet)
    if not isinstance(raw, dict):
        raise ValueError("Takový GitHub účet tu není.")
    from . import mcp_lina
    token, _ = token_a_url(mcp_lina.puvodni(raw))
    if not token:
        raise ValueError("U účtu chybí token — přihlas GitHub znovu.")
    return token


def druh_tokenu(token):
    """Jen podle předpony — token se nikam nevypisuje."""
    if token.startswith("github_pat_"):
        return "omezeny"
    if token.startswith(("gho_", "ghp_", "ghu_")):
        return "cely"
    return "jiny"


def repa_uctu(ucet, hledat="", stranek=5):
    """Repozitáře, které token vidí (vlastní, spolupráce, organizace), nejnovější první."""
    token = _token_uctu(ucet)
    out = []
    for strana in range(1, stranek + 1):
        data, _ = _api_get(token, "/user/repos?per_page=100&sort=pushed&page=%d"
                           "&affiliation=owner,collaborator,organization_member" % strana)
        if not isinstance(data, list):
            break
        for r in data:
            if not isinstance(r, dict) or not r.get("full_name"):
                continue
            out.append({"repo": r["full_name"], "soukrome": bool(r.get("private")),
                        "popis": str(r.get("description") or "")[:140],
                        "zapis": bool((r.get("permissions") or {}).get("push")),
                        "archiv": bool(r.get("archived"))})
        if len(data) < 100:
            break
    h = str(hledat or "").strip().lower()
    if h:
        out = [r for r in out if h in r["repo"].lower() or h in r["popis"].lower()]
    return out


def odkaz_na_token(repa, login=""):
    """Adresa nového fine-grained tokenu na GitHubu s předvyplněným jménem
    a oprávněními (šablona GitHubu, 2025). Repa si člověk vybere na stránce
    sám — šablona je neumí; vlastník (target_name) jen jeden."""
    vlastnici = sorted({r.split("/")[0] for r in repa}) or ([login] if login else [])
    zapis = ZAPIS in repa.values()
    prava = {"contents": "write" if zapis else "read", "issues": "write" if zapis else "read",
             "pull_requests": "write" if zapis else "read", "actions": "write" if zapis else "read",
             "metadata": "read"}
    if zapis:
        prava["workflows"] = "write"
    out = []
    for v in vlastnici or [""]:
        q = {"name": "Aladin – vybraná repa", "description": "Aladin: jen " + ", ".join(
            r for r in sorted(repa) if r.split("/")[0] == v)[:900]}
        if v:
            q["target_name"] = v
        q.update(prava)
        out.append({"vlastnik": v, "url": "https://github.com/settings/personal-access-tokens/new?"
                    + urllib.parse.urlencode(q)})
    return out


def over_token(token, repa, login):
    """Co omezený token opravdu vidí. Vrací {ok, login, vidi, chybi, navic, zprava}."""
    token = str(token or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if druh_tokenu(token) != "omezeny":
        return {"ok": False, "zprava": "Tohle není fine-grained token (začíná github_pat_). "
                "Jen ten jde na GitHubu omezit na vybraná repa."}
    try:
        me, _ = _api_get(token, "/user")
    except Exception:
        return {"ok": False, "zprava": "GitHub token nepřijal — zkopíruj ho znovu celý."}
    jmeno = str((me or {}).get("login") or "")
    if login and jmeno.lower() != login.lower():
        return {"ok": False, "zprava": f"Token patří účtu {jmeno}, ne {login}."}
    vidi = []
    try:
        for strana in range(1, 6):
            data, _ = _api_get(token, f"/user/repos?per_page=100&page={strana}")
            if not isinstance(data, list):
                break
            vidi += [str(r.get("full_name")) for r in data if isinstance(r, dict) and r.get("full_name")]
            if len(data) < 100:
                break
    except Exception:
        pass
    chci = {normalizuj(r): r for r in repa}
    vidim = {normalizuj(r): r for r in vidi}
    chybi = [chci[k] for k in sorted(chci) if k not in vidim]
    navic = [vidim[k] for k in sorted(vidim) if k not in chci]
    vlastnici = sorted({r.split("/")[0].lower() for r in chci})
    if chybi and len(vlastnici) > 1:
        zprava = ("Token nevidí: " + ", ".join(chybi) + ". Omezený token jde na GitHubu jen pro "
                  "jednoho vlastníka (tebe, nebo jednu organizaci) — vybraná repa mají víc vlastníků ("
                  + ", ".join(vlastnici) + "). Buď nech hlídat jen Aladina, nebo vyber repa jednoho vlastníka.")
    elif chybi:
        zprava = "Token nevidí: " + ", ".join(chybi) + ". Na GitHubu u tokenu přidej tahle repa."
    elif navic:
        zprava = ("Token vidí i repa mimo seznam: " + ", ".join(navic[:10])
                  + (" …" if len(navic) > 10 else "") + ". Aladin je stejně nepustí, ale "
                  "GitHub by je pustil — na GitHubu je u tokenu odeber.")
    else:
        zprava = "Token vidí přesně vybraná repa."
    return {"ok": not chybi, "login": jmeno, "vidi": sorted(vidi), "chybi": chybi,
            "navic": navic, "zprava": zprava, "token": token}


def _login(ucet):
    return ucet[len("github-"):] if ucet.startswith("github-") else ucet


def stav():
    data = nacti()
    ucty = []
    for name, entry in sorted(_servery().items()):
        token, _ = token_a_url(entry)
        u = data["ucty"].get(name) or {}
        raw = _surove(name)
        from . import mcp_lina
        ucty.append({"ucet": name, "login": _login(name), "zapnuto": bool(u.get("zapnuto")),
                     "repa": u.get("repa") or {}, "token": druh_tokenu(token) if token else "",
                     "most": je_most(mcp_lina.puvodni(raw) if isinstance(raw, dict) else {})})
    return {"ucty": ucty}


def uloz_ucet(ucet, zapnuto, repa):
    if ucet not in _servery():
        raise ValueError("Takový GitHub účet tu není.")
    repa = ciste_repa(repa)
    if zapnuto and not repa:
        raise ValueError("Vyber aspoň jeden repozitář — nebo omezení vypni.")
    with _LOCK:
        data = nacti()
        data["ucty"][ucet] = {"zapnuto": bool(zapnuto), "repa": repa}
        _uloz(data)
    chyby = srovnej(ucet)
    if chyby.get(ucet):
        raise RuntimeError("Nastavení je uložené, ale napojení se nepřepnulo: " + chyby[ucet])
    from . import connect
    try:
        connect._recheck()
    except Exception:
        pass
    return {"ok": True, **stav()}


def uloz_agenta(aid, ucet, repa):
    """Agentovi seznam rep pro účet; repa None = bez omezení (jako účet)."""
    if not re.fullmatch(r"[a-f0-9]{12}", str(aid or "")):
        raise ValueError("Nejdřív agenta ulož, pak mu vyber repa.")
    if not str(ucet).startswith("github-"):
        raise ValueError("Takový GitHub účet tu není.")
    with _LOCK:
        data = nacti()
        agent = data["agenti"].setdefault(aid, {})
        if repa is None:
            agent.pop(ucet, None)
        else:
            agent[ucet] = ciste_repa(repa)
        if not agent:
            data["agenti"].pop(aid, None)
        _uloz(data)
    return {"ok": True, "repa": (nacti()["agenti"].get(aid) or {}).get(ucet)}


def vymen_token(ucet, token):
    """Účet přepne na omezený (fine-grained) token — MCP i gh. Nejdřív ověří,
    že patří stejnému účtu a vidí vybraná repa."""
    data = nacti()
    repa = (data["ucty"].get(ucet) or {}).get("repa") or {}
    if not repa:
        raise ValueError("Nejdřív vyber repozitáře a ulož je.")
    over = over_token(token, repa, _login(ucet))
    if not over.get("ok"):
        return {"ok": False, "zprava": over["zprava"], "chybi": over.get("chybi", [])}
    from . import connect
    r = connect.github_add_token(over.pop("token"))
    if not r.get("ok"):
        return {"ok": False, "zprava": r.get("detail") or "Token se nepovedlo nastavit."}
    srovnej(ucet)
    return {"ok": True, "zprava": over["zprava"], "navic": over["navic"], **stav()}


def pro_agenta(a, navic):
    """Přepínače chatu agenta: účty, kde má agent vlastní seznam rep, dostane
    jen přes most s --agent (plné napojení se mu zakáže). Vrací nový `navic`."""
    aid = str((a or {}).get("id") or "")
    if not aid:
        return navic
    agent = (nacti()["agenti"].get(aid) or {})
    if not agent:
        return navic
    import sys
    servery = _servery()
    povolena = a.get("napojeni") if isinstance(a.get("napojeni"), list) else None
    mcp, zakaz = {}, []
    for ucet in sorted(agent):
        if ucet not in servery or (povolena is not None and ucet not in povolena):
            continue
        zakaz.append("mcp__" + ucet)
        mcp["repa-" + ucet] = {"type": "stdio", "command": sys.executable or "python3",
                               "args": [skript(), "--ucet", ucet, "--agent", aid]}
    if not mcp:
        return navic
    out, hotovo = [], False
    for x in navic:
        if x.startswith("--disallowedTools="):
            stare = [t for t in x.split("=", 1)[1].split(",") if t]
            x = "--disallowedTools=" + ",".join(dict.fromkeys(stare + zakaz))
            hotovo = True
        out.append(x)
    if not hotovo:
        out.append("--disallowedTools=" + ",".join(zakaz))
    out.append("--mcp-config=" + json.dumps({"mcpServers": mcp}))
    return out


def api(payload):
    """/api/github-repa — Nastavení → Napojení → GitHub → Repozitáře."""
    akce = str((payload or {}).get("akce") or "stav")
    ucet = str(payload.get("ucet") or "")
    try:
        if akce == "stav":
            out = stav()
            aid = str(payload.get("agent") or "")
            if aid:
                out["agent"] = nacti()["agenti"].get(aid) or {}
            return out, 200
        if akce == "repa":
            return {"repa": repa_uctu(ucet, payload.get("hledat") or "")}, 200
        if akce == "uloz":
            return uloz_ucet(ucet, payload.get("zapnuto") is True, payload.get("repa")), 200
        if akce == "agent":
            repa = payload.get("repa")
            return uloz_agenta(str(payload.get("agent") or ""), ucet,
                               None if payload.get("bez_omezeni") else (repa or {})), 200
        if akce == "odkaz-token":
            repa = ciste_repa(payload.get("repa")) or (nacti()["ucty"].get(ucet) or {}).get("repa") or {}
            return {"odkazy": odkaz_na_token(repa, _login(ucet))}, 200
        if akce == "token":
            return vymen_token(ucet, str(payload.get("token") or "")), 200
        if akce == "over":
            ciste = ciste_repa(payload.get("repa")) if payload.get("repa") else None
            o = over_token(str(payload.get("token") or ""), ciste or {}, _login(ucet))
            o.pop("token", None)
            return o, 200
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc)}, 400
    except OSError as exc:
        # 400, ne 502 — okno 5xx bere jako „hub se restartuje“.
        return {"error": f"GitHub teď neodpovídá: {exc}"}, 400
    return {"error": "Neznámá akce."}, 400
