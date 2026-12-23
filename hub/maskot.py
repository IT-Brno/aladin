"""
Aladin na ploše — malí džinové, kteří pobíhají po spodku obrazovky a ukazují,
co Claude zrovna dělá. Na každý pracující chat jeden džin (vlastní barva).

Samostatný proces jako ikonka v liště (hub/tray.py): pouští ho hub/pozadi.py,
když je v Nastavení → O Aladinovi zapnuté „Aladin na ploše“ (config `maskot`),
a skončí sám, jakmile skončí appka.

* Claude v chatu pracuje → džin se objeví (spadne shora), chodí sem a tam
  a v bublině ukazuje „chat · co dělá“ (poslední nástroj z přepisu).
* Práce skončí → džin udělá radostný skok, ukáže „Hotovo ✓“ a odejde.
* Žádný chat nepracuje → jeden spící džin.
* Interakce: koukají za myší a mávají, když na ně najedeš; klik = skočí
  a něco řekne; dvojklik = otevře Aladina; tažením ho zvedneš a pustíš
  (spadne a odskočí); pravé tlačítko = nabídka.

Jen Linux s GTK 3 (PyGObject + cairo, které appka má kvůli oknu WebKitGTK),
pod X11. Okno je průhledný pruh nad panelem, myš prochází všude kromě džinů.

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
PALETA = [(0.16, 0.56, 0.95), (0.18, 0.72, 0.48), (0.92, 0.36, 0.62), (0.96, 0.56, 0.20),
          (0.58, 0.42, 0.92), (0.10, 0.70, 0.76), (0.90, 0.32, 0.32), (0.72, 0.66, 0.18)]
VETY = ["Čau!", "Co potřebuješ?", "Jsem tu.", "Jedu, jedu…", "Hned to bude.", "Nerušit, pracuju :)",
        "Přání?", "Hotovo bude brzy."]
MAX_DZINU = 8
VYSKA_PASU = 320                 # pruh nad panelem; džina jde zvednout a pustit, spadne zpátky
GRAVITACE = 1400.0               # px/s²


def linux(base, ppid):
    import cairo
    import gi
    import zlib
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    disp = Gdk.Display.get_default()

    def plocha():
        mon = disp.get_primary_monitor() or disp.get_monitor(0)
        return mon.get_workarea()

    wa = plocha()
    W, H = wa.width, VYSKA_PASU
    PODLAHA = H - 2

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
    okno.set_default_size(W, H)
    okno.set_size_request(W, H)
    vizual = okno.get_screen().get_rgba_visual()
    if vizual is not None:
        okno.set_visual(vizual)
    okno.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                    | Gdk.EventMask.POINTER_MOTION_MASK)

    s = {"t": 0.0, "posledni": time.monotonic(), "dzini": [], "drag": None,
         "konec": False, "tvar": None, "mys": (-999, -999), "dirty": []}

    def novy(klic, nazev="", pracuje=False, spici=False):
        barva = PALETA[zlib.crc32(str(klic).encode()) % len(PALETA)]
        return {"id": klic, "nazev": nazev, "pracuje": pracuje, "co": "", "spici": spici,
                "x": random.uniform(120, max(121, W - 120)), "ym": 260.0, "vy": 0.0,
                "smer": random.choice((-1, 1)), "pauza_do": 0.0, "barva": barva,
                "hotovo_do": 0.0, "odchod": 0.0, "mrk": random.random() * 4,
                "veta": "", "veta_do": 0.0, "klik_t": 0.0, "bub": None, "skok": 0.0}

    # ── kreslení ──
    def kresli_dzina(cr, d, t, hover, look):
        prace = d["pracuje"]
        hotovo = d["hotovo_do"] > time.monotonic()
        spi = not prace and not hotovo and not hover and d["skok"] <= 0
        bob = math.sin(t * (5.0 if prace else 1.6) + d["mrk"]) * (3.0 if prace else 2.0)
        smer = d["smer"]
        cy = -40 + bob
        r, g, b = d["barva"]
        if not prace:
            r, g, b = r * 0.8 + 0.1, g * 0.8 + 0.1, b * 0.8 + 0.1
        cr.save()
        cr.set_source_rgba(r, g, b, 0.9)
        cr.move_to(-16, cy + 6)
        vlna = math.sin(t * 6.0) * 6 if prace else math.sin(t * 2) * 3
        cr.curve_to(-18, cy + 26, vlna - smer * 6, cy + 30, -smer * 14 + vlna, -4)
        cr.curve_to(-smer * 4 + vlna, cy + 30, 18, cy + 24, 16, cy + 6)
        cr.close_path()
        cr.fill()
        cr.restore()
        cr.set_source_rgba(r, g, b, 1)
        cr.arc(0, cy, 20, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.98, 0.78, 0.25, 1)
        cr.save()
        cr.translate(0, cy - 17)
        cr.scale(1.0, 0.55)
        cr.arc(0, 0, 17, 0, 2 * math.pi)
        cr.restore()
        cr.fill()
        cr.set_source_rgba(0.85, 0.20, 0.35, 1)
        cr.arc(0, cy - 21, 3.5, 0, 2 * math.pi)
        cr.fill()
        # eyes: while walking they look ahead, otherwise they follow the pointer
        lx, ly = (smer * 3.0, 0.5) if prace else look
        mrk = ((t + d["mrk"]) % 4.0) < 0.12
        for dx in (-7, 7):
            if spi or mrk:
                cr.set_source_rgba(0.05, 0.08, 0.15, 1)
                cr.set_line_width(2)
                cr.move_to(dx + lx * 0.5 - 4, cy + 1)
                cr.line_to(dx + lx * 0.5 + 4, cy + 1)
                cr.stroke()
            else:
                cr.set_source_rgba(1, 1, 1, 1)
                cr.arc(dx + lx * 0.5, cy, 5, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0.05, 0.08, 0.15, 1)
                cr.arc(dx + lx, cy + ly, 2.4, 0, 2 * math.pi)
                cr.fill()
        cr.set_source_rgba(0.05, 0.08, 0.15, 1)
        cr.set_line_width(1.8)
        if hotovo or hover or d["skok"] > 0:
            cr.arc(lx * 0.5, cy + 8, 5, 0.1 * math.pi, 0.9 * math.pi)
        else:
            cr.arc(lx * 0.5, cy + 9, 3, 0.15 * math.pi, 0.85 * math.pi)
        cr.stroke()
        cr.set_source_rgba(r, g, b, 1)
        mav = math.sin(t * 8) * 5 if (prace or hover) else 0
        for strana in (-1, 1):
            nahoru = -14 if (hover and strana == 1) else 0       # waves hello at the pointer
            cr.arc(strana * 22, cy + 8 + nahoru + mav * strana, 5, 0, 2 * math.pi)
            cr.fill()
        if spi:
            cr.set_source_rgba(0.7, 0.8, 1.0, 0.85)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            faze = (t * 0.6) % 1.0
            cr.set_font_size(10 + 4 * faze)
            cr.move_to(20 + faze * 8, cy - 22 - faze * 14)
            cr.show_text("z")

    def kresli_bublinu(cr, text, cx, spodek):
        """Bublina nad hlavou (cx = střed džina, spodek = y, kde končí). Vrací obdélník."""
        radky = text.split("\n")
        sirky = []
        for i, radek in enumerate(radky):
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if i == 0 else cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(12.5 if i == 0 else 12.0)
            sirky.append(cr.text_extents(radek).x_advance)
        w = min(260, max(sirky) + 24)
        h = 14 + 17 * len(radky)
        x = min(max(4, cx - w / 2), W - w - 4)
        y = spodek - h - 9
        r = 10
        tx = min(max(cx, x + r + 8), x + w - r - 8)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.line_to(tx + 8, y + h)
        cr.line_to(tx, y + h + 9)
        cr.line_to(tx - 8, y + h)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.10, 0.12, 0.18, 0.92)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.set_line_width(1)
        cr.stroke()
        ty = y + 20
        for i, radek in enumerate(radky):
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL,
                                cairo.FONT_WEIGHT_BOLD if i == 0 else cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(12.5 if i == 0 else 12.0)
            cr.set_source_rgba(0.55, 0.85, 1.0, 1) if i == 0 else cr.set_source_rgba(0.95, 0.95, 0.97, 1)
            while cr.text_extents(radek).x_advance > w - 22 and len(radek) > 3:
                radek = radek[:-2] + "…"
            cr.move_to(x + 12, ty)
            cr.show_text(radek)
            ty += 17
        return (x, y, w, h + 9)

    def meritko(d):
        if d["odchod"]:
            return max(0.0, 1.0 - (time.monotonic() - d["odchod"]) / 0.5)
        return 1.0

    def noha(d):
        return PODLAHA - d["ym"]

    def obdelnik(d):
        sc = meritko(d)
        return (d["x"] - 32 * sc, noha(d) - 92 * sc, 64 * sc, 98 * sc)

    def kdo_hover():
        mx, my = s["mys"]
        for d in reversed(s["dzini"]):
            x, y, w, h = obdelnik(d)
            if x <= mx <= x + w and y <= my <= y + h:
                return d
        return None

    def text_bubliny(d, hover, kolik_pracuje):
        now = time.monotonic()
        if d["veta_do"] > now:
            return f"{_kratce(d['nazev'] or NAZEV, 28)}\n{d['veta']}"
        if d["hotovo_do"] > now:
            return f"Hotovo ✓\n{_kratce(d['nazev'] or NAZEV, 40)}"
        if d["pracuje"] and (hover or kolik_pracuje <= 2):
            return f"{_kratce(d['nazev'] or NAZEV, 28)}\n{d['co'] or 'Pracuje'}"
        if hover:
            return "Čau!\nKlikni na mě, dvojklik otevře Aladina" if d["spici"] else \
                f"{_kratce(d['nazev'] or NAZEV, 28)}\nTeď nic nedělám"
        return ""

    def on_draw(widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        hv = kdo_hover()
        kolik = sum(1 for d in s["dzini"] if d["pracuje"])
        mx, my = s["mys"]
        rects = []
        for d in s["dzini"]:
            sc = meritko(d)
            if sc <= 0:
                continue
            look = (max(-1.0, min(1.0, (mx - d["x"]) / 90.0)) * 3.0,
                    max(-1.0, min(1.0, (my - (noha(d) - 40)) / 90.0)) * 2.0)
            cr.save()
            cr.translate(d["x"], noha(d))
            cr.scale(sc, sc)
            kresli_dzina(cr, d, s["t"], d is hv, look)
            cr.restore()
            rects.append(obdelnik(d))
        for d in s["dzini"]:
            if meritko(d) <= 0:
                d["bub"] = None
                continue
            text = text_bubliny(d, d is hv, kolik)
            d["bub"] = kresli_bublinu(cr, text, d["x"], noha(d) - 98) if text else None
            if d["bub"]:
                rects.append(d["bub"])
        # clicks only land on mascots and bubbles, everything else falls through to the desktop
        klic = tuple(tuple(int(v) for v in r) for r in rects)
        gw = widget.get_window()
        if gw is not None and klic != s["tvar"]:
            s["tvar"] = klic
            reg = cairo.Region()
            for (x, y, w, h) in klic:
                reg.union(cairo.RectangleInt(x, y, w + 2, h + 2))
            gw.input_shape_combine_region(reg, 0, 0)
        return False

    okno.connect("draw", on_draw)

    # ── pohyb a stav ──
    def krok():
        now = time.monotonic()
        dt = min(0.1, now - s["posledni"])
        s["posledni"] = now
        s["t"] += dt
        try:
            _, px, py = disp.get_default_seat().get_pointer().get_position()
            s["mys"] = (px - wa.x, py - (wa.y + wa.height - H))
        except Exception:
            pass
        dzini = s["dzini"]
        hv = kdo_hover()                          # a džin under the pointer stops and greets you
        for d in dzini:
            if d["odchod"] and now - d["odchod"] > 0.5:
                d["_pryc"] = True
                continue
            if d["hotovo_do"] and now > d["hotovo_do"] and not d["pracuje"] and not d["spici"] and not d["odchod"]:
                d["odchod"] = now
            if s["drag"] is not None and s["drag"][0] is d:
                continue
            # gravity: a dropped džin falls back down and bounces a little
            if d["ym"] > 0 or d["vy"] != 0:
                d["vy"] -= GRAVITACE * dt
                d["ym"] += d["vy"] * dt
                if d["ym"] <= 0:
                    d["ym"] = 0.0
                    d["vy"] = -d["vy"] * 0.35 if d["vy"] < -150 else 0.0
            elif d["hotovo_do"] > now and d["skok"] <= 0 and random.random() < dt * 0.9:
                d["vy"] = 330.0                      # happy hop after finishing
            if d["skok"] > 0:
                d["skok"] -= dt
            if d["pracuje"] and d["ym"] <= 0 and now > d["pauza_do"] and d is not hv:
                d["x"] += d["smer"] * RYCHLOST * dt
                if d["x"] <= 50:
                    d["x"], d["smer"] = 50, 1
                elif d["x"] >= W - 50:
                    d["x"], d["smer"] = W - 50, -1
                elif random.random() < dt * 0.08:
                    d["pauza_do"] = now + random.uniform(0.8, 2.5)
                    d["smer"] = -d["smer"]
                for o in dzini:                       # do not stack on top of each other
                    if o is not d and abs(o["x"] - d["x"]) < 60 and o["ym"] <= 0:
                        d["smer"] = 1 if d["x"] >= o["x"] else -1
        s["dzini"] = [d for d in dzini if not d.get("_pryc")]
        # repaint only around the mascots (before and after the move)
        nove = []
        for d in s["dzini"]:
            nove.append((int(d["x"] - 140), int(noha(d) - 175), 280, 190))
        for r in s["dirty"] + nove:
            okno.queue_draw_area(max(0, r[0]), max(0, r[1]), r[2], r[3])
        s["dirty"] = nove

    def tik():
        if s["konec"]:
            return False
        krok()
        aktivni = s["drag"] is not None or any(
            d["pracuje"] or d["ym"] > 0 or d["hotovo_do"] or d["odchod"] or d["skok"] > 0 or d["veta_do"] > time.monotonic()
            for d in s["dzini"])
        GLib.timeout_add(33 if aktivni else 120, tik)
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
        now = time.monotonic()
        podle = {d["id"]: d for d in s["dzini"] if not d["spici"]}
        videne = set()
        for t in taby:
            klic = t.get("id")
            videne.add(klic)
            d = podle.get(klic)
            if t.get("pracuje"):
                if d is None:
                    if len([x for x in s["dzini"] if not x["spici"] and not x["odchod"]]) >= MAX_DZINU:
                        continue
                    d = novy(klic, t.get("nazev") or "", True)
                    s["dzini"].append(d)
                d.update(nazev=t.get("nazev") or "", co=t.get("co") or "", pracuje=True,
                         hotovo_do=0.0, odchod=0.0)
            elif d is not None and d["pracuje"]:
                d["pracuje"] = False
                d["hotovo_do"] = now + HOTOVO_S
                d["vy"] = 330.0
        for d in s["dzini"]:
            if not d["spici"] and d["id"] not in videne and d["pracuje"]:
                d["pracuje"] = False
                d["odchod"] = now                # chat zmizel (zavřený), džin odejde
        pracuje = [d for d in s["dzini"] if not d["spici"] and not d["odchod"]]
        spici = [d for d in s["dzini"] if d["spici"] and not d["odchod"]]
        if pracuje:
            for d in spici:
                d["odchod"] = now
        elif not spici:
            s["dzini"].append(novy("_spici", NAZEV, False, True))
        return False

    # ── myš ──
    def press(_w, ev):
        d = kdo_hover()
        if ev.button == 3:
            menu = Gtk.Menu()
            for text, fn in (("Otevřít Aladina", lambda *_: _api(base, "okno-otevrit")),
                             ("Schovat z plochy", lambda *_: _api(base, "config", {"maskot": False}))):
                polozka = Gtk.MenuItem(label=text)
                polozka.connect("activate", fn)
                menu.append(polozka)
            menu.show_all()
            menu.popup_at_pointer(ev)
            return True
        if ev.button == 1 and d is not None:
            s["dzini"].remove(d)
            s["dzini"].append(d)                  # picked one is drawn on top
            s["drag"] = (d, ev.x - d["x"], ev.y - noha(d), False, time.monotonic())
        return True

    def motion(_w, ev):
        s["mys"] = (ev.x, ev.y)
        if s["drag"] is None:
            return False
        d, dx, dy, posunuto, t0 = s["drag"]
        nx, ny = ev.x - dx, ev.y - dy
        if posunuto or abs(nx - d["x"]) + abs(ny - noha(d)) > 4:
            s["drag"] = (d, dx, dy, True, t0)
            d["x"] = min(max(30, nx), W - 30)
            d["ym"] = min(max(0.0, PODLAHA - ny), H - 120)
            d["vy"] = 0.0
        return True

    def release(_w, ev):
        if ev.button != 1 or s["drag"] is None:
            return True
        d, _dx, _dy, posunuto, t0 = s["drag"]
        s["drag"] = None
        if posunuto:
            return True
        now = time.monotonic()
        if now - d["klik_t"] < 0.4:                   # double click = open Aladin
            threading.Thread(target=_api, args=(base, "okno-otevrit"), daemon=True).start()
            d["veta"], d["veta_do"] = "Otevírám Aladina…", now + 2.0
        else:                                          # single click = jump and say something
            d["vy"] = 380.0
            d["skok"] = 0.8
            d["veta"] = random.choice(VETY)
            d["veta_do"] = now + 3.5
        d["klik_t"] = now
        return True

    okno.connect("button-press-event", press)
    okno.connect("motion-notify-event", motion)
    okno.connect("button-release-event", release)
    okno.connect("destroy", lambda *_: Gtk.main_quit())

    okno.move(wa.x, wa.y + wa.height - H)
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
