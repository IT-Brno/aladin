"""UI automation by accessibility tree (Linux AT-SPI): list what is on screen as
named elements, click one by name, type into a field. Precise and instant — no
guessing from pixels. Needs `python3-gi` + the AT-SPI bus; apps must expose
their tree (GTK/Qt do; Chromium/Electron need `--force-renderer-accessibility`).

Everything that touches `gi` lives here and is imported lazily, so the hub
starts without it. Pure helpers (`format_rows`, `pick`) are unit-tested."""
import subprocess

CLICKABLE = frozenset({
    "push button", "toggle button", "check box", "radio button", "menu item", "menu", "link",
    "page tab", "tab", "list item", "tree item", "combo box", "button", "check menu item",
    "radio menu item", "table cell", "tree table cell"})
FIELDS = frozenset({"text", "entry", "password text", "paragraph", "terminal", "document text",
                    "document web", "spin button"})
# Labels are how a result is read back (calculator display, status line, dialog text).
LABELS = frozenset({"label", "static"})
SHOWN = FIELDS | CLICKABLE | LABELS
MAX_DEPTH = 40
MAX_NODES = 20000           # strop na jedno prohledání — Electron strom umí mít statisíce uzlů


class UiError(Exception):
    """Message is meant for Claude (and the person), in Czech."""


def _atspi():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        return Atspi
    except Exception:
        raise UiError("Ovládání oken podle názvů prvků potřebuje na počítači balíček python3-gi "
                      "a gir1.2-atspi-2.0 (sudo apt install python3-gi gir1.2-atspi-2.0). "
                      "Zatím funguje jen na Linuxu.")


def enable_accessibility():
    """Apps started after this expose their tree. Returns True when we had to switch it on."""
    try:
        cur = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "toolkit-accessibility"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        if cur == "false":
            subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "toolkit-accessibility", "true"],
                           capture_output=True, timeout=5)
            return True
    except Exception:
        pass
    return False


def _walk(node, depth, out, state, want_apps):
    if state["n"] >= MAX_NODES or depth > MAX_DEPTH:
        return
    state["n"] += 1
    Atspi = state["Atspi"]
    try:
        role = node.get_role_name()
        name = (node.get_name() or "").strip()
        if role in SHOWN and node.get_state_set().contains(Atspi.StateType.SHOWING):
            ext = node.get_extents(Atspi.CoordType.SCREEN)
            # GTK4 reports 0,0 for position: leave the box out, the click goes by action anyway.
            box = (ext.x, ext.y, ext.width, ext.height) if (ext.x or ext.y) and ext.width > 0 else None
            if (name or role in FIELDS) and not (role in LABELS and len(name) < 1):
                out.append({"app": state["app"], "role": role, "name": name[:80], "box": box, "node": node})
        for i in range(node.get_child_count()):
            _walk(node.get_child_at_index(i), depth + 1, out, state, want_apps)
    except Exception:
        return


def collect(app=""):
    """All visible clickable/typing elements of apps whose name contains `app`."""
    Atspi = _atspi()
    want = (app or "").strip().lower()
    desk = Atspi.get_desktop(0)
    out, names = [], []
    for i in range(desk.get_child_count()):
        a = desk.get_child_at_index(i)
        an = a.get_name() or ""
        names.append(an)
        if want and want not in an.lower():
            continue
        if an in ("gnome-shell", "mutter-x11-frames") and not want:
            continue                      # lišta systému jen na vyžádání (app="gnome-shell")
        _walk(a, 0, out, {"n": 0, "app": an, "Atspi": Atspi}, want)
    return out, names


def format_rows(rows, limit=80):
    """Numbered, compact text for Claude; index is what `ui_klik`/`ui_psat` can take."""
    lines = []
    for i, r in enumerate(rows[:limit]):
        box = f" @{r['box'][0]},{r['box'][1]} {r['box'][2]}×{r['box'][3]}" if r.get("box") else ""
        lines.append(f"{i}. [{r['app']}] {r['role']}: {r['name'] or '(bez názvu)'}{box}")
    if len(rows) > limit:
        lines.append(f"… a dalších {len(rows) - limit} (zúži hledání názvem aplikace)")
    return "\n".join(lines)


def pick(rows, name="", role="", index=None):
    """Choose one row: by index, or by name (exact first, then substring) and optional role."""
    if index is not None:
        if not 0 <= int(index) < len(rows):
            raise UiError(f"Prvek číslo {index} není — seznam má {len(rows)} položek.")
        return rows[int(index)]
    name = (name or "").strip().lower()
    if not name:
        raise UiError("Chybí název prvku (nebo jeho číslo ze seznamu).")
    # Novější AT-SPI hlásí „button“ tam, kde starší „push button“ — platí obojí.
    same = lambda x: "button" if x == "push button" else x
    pool = [r for r in rows if not role or same(r["role"]) == same(role)]
    exact = [r for r in pool if r["name"].lower() == name]
    near = exact or [r for r in pool if name in r["name"].lower()]
    if len(near) > 1 and not role:
        # Odkaz a jeho text se jmenují stejně — popisek se klikat ani přepisovat nedá.
        near = [r for r in near if r["role"] not in LABELS] or near
    if not near:
        raise UiError(f"Prvek „{name}“ jsem na obrazovce nenašel. Nejdřív zavolej ui_prvky a vyber z něj.")
    if len(near) > 1:
        shown = "; ".join(f"{i}: {r['role']} „{r['name']}“ v {r['app']}" for i, r in enumerate(near[:8]))
        raise UiError(f"„{name}“ odpovídá víc prvkům ({shown}). Upřesni aplikaci nebo roli.")
    return near[0]


def op_list(args):
    rows, names = collect(args.get("app") or "")
    if not rows:
        hint = ""
        if args.get("app"):
            hint = f" Běžící aplikace s přístupností: {', '.join(n for n in names if n)[:300]}."
        else:
            enable_accessibility()
        raise UiError("Na obrazovce není nic, co by aplikace nabízely k ovládání. Chromium a Electron "
                      "aplikace (Chrome, Beeper, Aladin) se musí spustit s --force-renderer-accessibility, "
                      "ostatní až po zapnutí přístupnosti (zapnul jsem ji, aplikace stačí spustit znovu)."
                      + hint)
    limit = max(1, min(int(args.get("limit") or 80), 300))
    return {"count": len(rows), "text": format_rows(rows, limit)}


def _ukaz_kurzor(row):
    """Člověk vidí, kde Aladin zrovna pracuje; jeho myši se to nedotkne."""
    box = row.get("box")
    if box:
        from . import kurzor
        kurzor.ukaz(box[0] + box[2] // 2, box[1] + box[3] // 2)


def op_click(args):
    rows, _ = collect(args.get("app") or "")
    row = pick(rows, args.get("name") or "", args.get("role") or "", args.get("index"))
    node = row["node"]
    _ukaz_kurzor(row)
    try:
        ok = node.do_action(0)
    except Exception as exc:
        ok = False
        err = str(exc)
    else:
        err = ""
    if not ok:
        box = row.get("box")
        if box:
            raise UiError(f"Prvek „{row['name']}“ nejde kliknout přes přístupnost{(' (' + err + ')') if err else ''}; "
                          f"leží na obrazovce na {box[0] + box[2] // 2},{box[1] + box[3] // 2}.")
        raise UiError(f"Prvek „{row['name']}“ nejde kliknout přes přístupnost.")
    out = {"clicked": f"{row['role']} „{row['name']}“ v {row['app']}"}
    if row.get("box"):
        out["box"] = list(row["box"])          # kam se klikalo — tabule na snímku ukáže značku
    return out


def op_type(args):
    text = str(args.get("text") if args.get("text") is not None else "")
    if len(text) > 20000:
        raise UiError("Text je moc dlouhý.")
    rows, _ = collect(args.get("app") or "")
    rows = [r for r in rows if r["role"] in FIELDS] if args.get("index") is None else rows
    row = pick(rows, args.get("name") or "", args.get("role") or "", args.get("index"))
    node = row["node"]
    _ukaz_kurzor(row)
    try:
        editable = node.get_editable_text_iface()
        ok = bool(editable and editable.set_text_contents(text))
    except Exception:
        ok = False
    if not ok:
        raise UiError(f"Do prvku „{row['name'] or row['role']}“ se psát nedá (není to editovatelné pole).")
    return {"typed": len(text), "into": f"{row['role']} „{row['name']}“ v {row['app']}"}
