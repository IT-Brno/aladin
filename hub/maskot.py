"""
Aladin na ploše — malý džin, který pobíhá po spodku obrazovky a ukazuje,
co Claude zrovna dělá.

Samostatný proces jako ikonka v liště (hub/tray.py): pouští ho hub/pozadi.py,
když je v Nastavení → Ostatní zapnuté „Aladin na ploše“ (config `maskot`),
a skončí sám, jakmile skončí appka.

* Když Claude v některém chatu pracuje, džin pluje sem a tam nad panelem
  a v bublině střídá „projekt · co dělá“ (poslední nástroj z přepisu).
* Když práce v chatu skončí, na chvíli ukáže „Hotovo“.
* Když se nic neděje, vznáší se na místě a podřimuje.
* Klik = otevře okno appky, tažení = přesun, pravé tlačítko = nabídka.

Jen Linux s GTK 3 (PyGObject + cairo, které appka má kvůli oknu WebKitGTK).
Pod X11 se okno samo posouvá; pod Waylandem okna svou polohu určovat nesmí,
tam zůstane tam, kam ho umístí kompozitor.

    python3 -m hub.maskot <adresa s ?t=token> <pid appky>
"""
import json
import math
import os
import random
import sys
import threading
import time
import urllib.parse
import urllib.request

NAZEV = "Aladin"
SIRKA, VYSKA = 300, 190          # okno: bublina nahoře, džin dole uprostřed
DZIN = 64                        # velikost postavičky
RYCHLOST = 55.0                  # px za sekundu, když pracuje
DOTAZ_S = 2.0                    # jak často se ptát appky na stav
BUBLINA_S = 4.0                  # jak dlouho jeden řádek v bublině, než se vystřídá
HOTOVO_S = 6.0


# ── co Claude dělá (volá i hub/server.py, bez GTK) ─────────────────────────
def _kratce(text, n=48):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _nastroj(name, vstup):
    vstup = vstup if isinstance(vstup, dict) else {}
    soubor = os.path.basename(str(vstup.get("file_path") or vstup.get("notebook_path") or ""))
    if name == "Bash":
        return _kratce(vstup.get("description") or "Spouští příkaz")
    if name == "Read":
        return f"Čte {soubor}" if soubor else "Čte soubor"
    if name in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        return f"Upravuje {soubor}" if soubor else "Upravuje soubor"
    if name in ("Grep", "Glob"):
        return "Hledá v souborech"
    if name in ("WebSearch", "WebFetch"):
        return "Hledá na webu"
    if name in ("Agent", "Task"):
        return _kratce("Pomocník: " + str(vstup.get("description") or "pracuje"))
    if name.startswith("mcp__"):
        casti = name.split("__")
        return _kratce(f"Napojení {casti[1]}" if len(casti) > 1 else "Napojení")
    return _kratce(name)


def co_dela(path):
    """Krátký popis poslední činnosti z konce přepisu ('' = nic nezjištěno)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 65536))
            tail = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for line in reversed(tail):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        obsah = (e.get("message") or {}).get("content")
        if not isinstance(obsah, list):
            continue
        for kus in reversed(obsah):
            if not isinstance(kus, dict):
                continue
            if kus.get("type") == "tool_use":
                return _nastroj(str(kus.get("name") or ""), kus.get("input"))
            if kus.get("type") == "text" and str(kus.get("text") or "").strip():
                return _kratce(kus["text"])
            if kus.get("type") in ("thinking", "redacted_thinking"):
                return "Přemýšlí"
    return ""


# ── spojení s appkou ─────────────────────────────────────────────────────────
def _api(base, name, data=None):
    u = urllib.parse.urlsplit(base)
    q = urllib.parse.parse_qs(u.query)
    url = f"{u.scheme}://{u.netloc}/api/{name}?t={urllib.parse.quote((q.get('t') or [''])[0])}"
    req = urllib.request.Request(url, data=json.dumps(data or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.loads(res.read() or b"{}")
    except Exception:
        return None


def _zije(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


# ── okno ─────────────────────────────────────────────────────────────────────
def linux(base, ppid):
    import cairo
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    okno = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    okno.set_title(f"{NAZEV} na ploše")
    okno.set_decorated(False)
    okno.set_resizable(False)
    okno.set_app_paintable(True)
    okno.set_keep_above(True)
    okno.set_skip_taskbar_hint(True)
    okno.set_skip_pager_hint(True)
    okno.set_accept_focus(False)
    okno.set_focus_on_map(False)
    okno.set_type_hint(Gdk.WindowTypeHint.UTILITY)
    okno.stick()
    okno.set_default_size(SIRKA, VYSKA)
    vizual = okno.get_screen().get_rgba_visual()
    if vizual is not None:
        okno.set_visual(vizual)
    okno.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                    | Gdk.EventMask.POINTER_MOTION_MASK)

    def plocha():
        disp = Gdk.Display.get_default()
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        return mon.get_workarea()

    wa = plocha()
    s = {
        "x": float(wa.x + wa.width - SIRKA - 40),
        "y": float(wa.y + wa.height - VYSKA),
        "smer": -1,
        "t": 0.0,
        "posledni": time.monotonic(),
        "taby": [],            # [{nazev, pracuje, co}]
        "radek": 0,
        "radek_od": 0.0,
        "hotovo": "",
        "hotovo_do": 0.0,
        "drag": None,          # (dx, dy, posunuto)
        "pauza_do": 0.0,
        "konec": False,
    }

    def pracujici():
        return [t for t in s["taby"] if t.get("pracuje")]

    def text_bubliny():
        now = time.monotonic()
        if s["hotovo"] and now < s["hotovo_do"]:
            return s["hotovo"]
        p = pracujici()
        if not p:
            return ""
        if now - s["radek_od"] > BUBLINA_S:
            s["radek"] = (s["radek"] + 1) % len(p)
            s["radek_od"] = now
        t = p[s["radek"] % len(p)]
        co = t.get("co") or "Pracuje"
        navic = f"  (+{len(p) - 1})" if len(p) > 1 else ""
        return f"{_kratce(t.get('nazev') or NAZEV, 26)}{navic}\n{co}"

    # ── kreslení ──
    def kresli_bublinu(cr, text):
        radky = text.split("\n")
        velikosti = [12.5 if i == 0 else 12.0 for i in range(len(radky))]
        sirky = []
        for i, (r, v) in enumerate(zip(radky, velikosti)):
            # first line is drawn bold, so it must be measured bold too
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if i == 0 else cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(v)
            sirky.append(cr.text_extents(r).x_advance)
        w = min(SIRKA - 8, max(sirky) + 24)
        h = 14 + 17 * len(radky)
        x = (SIRKA - w) / 2
        y = 6
        r = 10
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.line_to(SIRKA / 2 + 8, y + h)
        cr.line_to(SIRKA / 2, y + h + 9)
        cr.line_to(SIRKA / 2 - 8, y + h)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.10, 0.12, 0.18, 0.92)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.set_line_width(1)
        cr.stroke()
        ty = y + 20
        for i, (radek, v) in enumerate(zip(radky, velikosti)):
            cr.set_font_size(v)
            if i == 0:
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_source_rgba(0.55, 0.85, 1.0, 1)
            else:
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
                cr.set_source_rgba(0.95, 0.95, 0.97, 1)
            # oříznout, co se nevejde
            while cr.text_extents(radek).x_advance > w - 22 and len(radek) > 3:
                radek = radek[:-2] + "…"
            cr.move_to(x + 12, ty)
            cr.show_text(radek)
            ty += 17
        return (x, y, w, h + 9)

    def kresli_dzina(cr, cx, by, prace):
        t = s["t"]
        bob = math.sin(t * (5.0 if prace else 1.6)) * (3.0 if prace else 2.0)
        smer = s["smer"]
        cy = by - 40 + bob                              # střed hlavy/těla
        telo = (0.16, 0.56, 0.95) if prace else (0.30, 0.50, 0.78)
        # kouřový ocásek (džin z lampy)
        cr.save()
        cr.set_source_rgba(*telo, 0.9)
        cr.move_to(cx - 16, cy + 6)
        vlna = math.sin(t * 6.0) * 6 if prace else math.sin(t * 2) * 3
        cr.curve_to(cx - 18, cy + 26, cx + vlna - smer * 6, cy + 30, cx - smer * 14 + vlna, by - 4)
        cr.curve_to(cx - smer * 4 + vlna, cy + 30, cx + 18, cy + 24, cx + 16, cy + 6)
        cr.close_path()
        cr.fill()
        cr.restore()
        # tělo
        cr.set_source_rgba(*telo, 1)
        cr.arc(cx, cy, 20, 0, 2 * math.pi)
        cr.fill()
        # turban
        cr.set_source_rgba(0.98, 0.78, 0.25, 1)
        cr.save()
        cr.translate(cx, cy - 17)
        cr.scale(1.0, 0.55)
        cr.arc(0, 0, 17, 0, 2 * math.pi)
        cr.restore()
        cr.fill()
        cr.set_source_rgba(0.85, 0.20, 0.35, 1)
        cr.arc(cx, cy - 21, 3.5, 0, 2 * math.pi)
        cr.fill()
        # oči
        ox = smer * 3
        spi = not prace and not s["hotovo"]
        mrk = (t % 4.0) < 0.12
        for dx in (-7, 7):
            if spi or mrk:
                cr.set_source_rgba(0.05, 0.08, 0.15, 1)
                cr.set_line_width(2)
                cr.move_to(cx + dx + ox - 4, cy + 1)
                cr.line_to(cx + dx + ox + 4, cy + 1)
                cr.stroke()
            else:
                cr.set_source_rgba(1, 1, 1, 1)
                cr.arc(cx + dx + ox, cy, 5, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0.05, 0.08, 0.15, 1)
                cr.arc(cx + dx + ox + smer * 1.5, cy + 0.5, 2.4, 0, 2 * math.pi)
                cr.fill()
        # pusa
        cr.set_source_rgba(0.05, 0.08, 0.15, 1)
        cr.set_line_width(1.8)
        if s["hotovo"]:
            cr.arc(cx + ox, cy + 8, 5, 0.1 * math.pi, 0.9 * math.pi)
        else:
            cr.arc(cx + ox, cy + 9, 3, 0.15 * math.pi, 0.85 * math.pi)
        cr.stroke()
        # ruce
        cr.set_source_rgba(*telo, 1)
        mav = math.sin(t * 8) * 5 if prace else 0
        for strana in (-1, 1):
            cr.arc(cx + strana * 22, cy + 8 + (mav * strana), 5, 0, 2 * math.pi)
            cr.fill()
        # zzz
        if spi:
            cr.set_source_rgba(0.7, 0.8, 1.0, 0.85)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            faze = (t * 0.6) % 1.0
            cr.set_font_size(10 + 4 * faze)
            cr.move_to(cx + 20 + faze * 8, cy - 22 - faze * 14)
            cr.show_text("z")
        return (cx - 30, cy - 32, 60, by - (cy - 32))

    def on_draw(widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        prace = bool(pracujici())
        oblasti = [kresli_dzina(cr, SIRKA / 2, VYSKA - 2, prace)]
        text = text_bubliny()
        if text:
            oblasti.append(kresli_bublinu(cr, text))
        # klikat jde jen na džina a bublinu, zbytek okna propouští myš dál
        reg = cairo.Region()
        for (x, y, w, h) in oblasti:
            reg.union(cairo.RectangleInt(int(x), int(y), int(w) + 1, int(h) + 1))
        gw = widget.get_window()
        if gw is not None:
            gw.input_shape_combine_region(reg, 0, 0)
        return False

    okno.connect("draw", on_draw)

    # ── pohyb ──
    def krok():
        if s["konec"]:
            return False
        now = time.monotonic()
        dt = min(0.1, now - s["posledni"])
        s["posledni"] = now
        s["t"] += dt
        if pracujici() and s["drag"] is None and now > s["pauza_do"]:
            wa = plocha()
            levy = wa.x - SIRKA / 2 + DZIN
            pravy = wa.x + wa.width - SIRKA / 2 - DZIN
            s["x"] += s["smer"] * RYCHLOST * dt
            if s["x"] <= levy:
                s["x"], s["smer"] = levy, 1
            elif s["x"] >= pravy:
                s["x"], s["smer"] = pravy, -1
            elif random.random() < dt * 0.08:
                # občas se zastaví a otočí — jako by přemýšlel
                s["pauza_do"] = now + random.uniform(0.8, 2.5)
                s["smer"] = -s["smer"]
            okno.move(int(s["x"]), int(s["y"]))
        okno.queue_draw()
        return True

    def tik():
        # překreslování: plynule, když se něco děje, jinak úsporně
        krok()
        prodleva = 33 if (pracujici() or s["drag"] is not None) else 120
        GLib.timeout_add(prodleva, tik)
        return False

    # ── stav z appky ──
    def nacti():
        while not s["konec"]:
            if not _zije(ppid):
                GLib.idle_add(Gtk.main_quit)
                return
            data = _api(base, "maskot-stav")
            if data is not None:
                GLib.idle_add(prijmi, data.get("taby") or [])
            time.sleep(DOTAZ_S)

    def prijmi(taby):
        pred = {t.get("id"): t for t in s["taby"] if t.get("pracuje")}
        for t in taby:
            p = pred.get(t.get("id"))
            if p and not t.get("pracuje"):
                s["hotovo"] = f"Hotovo ✓\n{_kratce(t.get('nazev') or NAZEV, 40)}"
                s["hotovo_do"] = time.monotonic() + HOTOVO_S
        s["taby"] = taby
        return False

    # ── myš ──
    def press(_w, ev):
        if ev.button == 1:
            s["drag"] = (ev.x_root - s["x"], ev.y_root - s["y"], False)
        elif ev.button == 3:
            menu = Gtk.Menu()
            for text, fn in (("Otevřít Aladina", lambda *_: _api(base, "okno-otevrit")),
                             ("Schovat z plochy", lambda *_: _api(base, "config", {"maskot": False}))):
                polozka = Gtk.MenuItem(label=text)
                polozka.connect("activate", fn)
                menu.append(polozka)
            menu.show_all()
            menu.popup_at_pointer(ev)
        return True

    def motion(_w, ev):
        if s["drag"] is None:
            return False
        dx, dy, _ = s["drag"]
        nx, ny = ev.x_root - dx, ev.y_root - dy
        if abs(nx - s["x"]) + abs(ny - s["y"]) > 3:
            s["drag"] = (dx, dy, True)
            s["x"], s["y"] = nx, ny
            okno.move(int(nx), int(ny))
        return True

    def release(_w, ev):
        if ev.button == 1 and s["drag"] is not None:
            posunuto = s["drag"][2]
            s["drag"] = None
            if not posunuto:
                threading.Thread(target=_api, args=(base, "okno-otevrit"), daemon=True).start()
        return True

    okno.connect("button-press-event", press)
    okno.connect("motion-notify-event", motion)
    okno.connect("button-release-event", release)
    okno.connect("destroy", lambda *_: Gtk.main_quit())

    okno.move(int(s["x"]), int(s["y"]))
    okno.show_all()
    threading.Thread(target=nacti, daemon=True).start()
    GLib.timeout_add(33, tik)
    try:
        Gtk.main()
    finally:
        s["konec"] = True


# ── spuštění z appky ─────────────────────────────────────────────────────────
def spust(url):
    """Pustí maskota jako samostatný proces (z hub/pozadi.py). Tichý neúspěch:
    bez GTK nebo grafiky se nic neukáže, appka běží dál."""
    import subprocess
    from . import core
    if core.TEST_MODE or core.on_gateway() or not sys.platform.startswith("linux"):
        return None
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        return subprocess.Popen(
            [sys.executable, "-m", "hub.maskot", url, str(os.getpid())], cwd=root,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=open(os.path.join(core.CLAUDE_DIR, "hub-maskot.log"), "a"),
            start_new_session=True)
    except OSError as exc:
        core.log(f"maskot: nespuštěno ({exc})", "warn")
        return None


if __name__ == "__main__":
    try:
        linux(sys.argv[1], int(sys.argv[2]))
    except Exception as exc:                               # bez GTK / grafiky
        print("maskot:", repr(exc), file=sys.stderr)
        sys.exit(1)
