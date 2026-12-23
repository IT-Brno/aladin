"""Aladinův vlastní kurzor (Linux): ukazuje, kam Aladin kliká nebo píše, ale
myší nehýbe — klik jde přes přístupnost, takže člověk může mezitím pracovat.

Je to průhledné okénko, kterým se dá proklikat: stejná šipka, jakou má člověk,
jen v jiné barvě a se jménem. Každý agent má svůj kurzor (jméno a barvu), takže
když jich pracuje víc, je vidět, kdo co dělá. Jeden kurzor = jeden proces:
`ukaz(x, y, kdo="Překladatel", barva="#0891b2")` mu pošle, kam má dojet. Po
chvíli bez práce zmizí a proces po minutě skončí.
"""
import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time

LET = 0.22          # vteřin jízdy na místo
PULZ = 0.6          # vteřin kolečko po kliknutí
ZUSTANE = 8.0       # pak zmizí
KONEC = 60.0        # schovaný proces po téhle době skončí
STRED = 40          # špička šipky uvnitř okénka
SIRKA, VYSKA = 300, 100
JMENO, BARVA = "Aladin", "#f88052"


def kdo_jsem():
    """(jméno, barva) agenta, který v tomhle procesu pracuje; bez agenta Aladin."""
    return os.environ.get("ALADIN_KURZOR_JMENO") or JMENO, os.environ.get("ALADIN_KURZOR_BARVA") or BARVA


def _adresa(kdo):
    slozka = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    # každá obrazovka a každý agent má svůj kurzor
    obraz = "".join(z for z in os.environ.get("DISPLAY", "") if z.isalnum())
    return os.path.join(slozka, f"aladin-kurzor-{obraz}-{hashlib.sha1(kdo.encode()).hexdigest()[:10]}.sock")


def ukaz(x, y, zustane=ZUSTANE, klik=True, kdo="", barva=""):
    """Pošle kurzor na (x, y) a počká, až tam dojede (None = zůstane, kde je).
    Bez obrazovky nebo GTK nedělá nic."""
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        return
    jmeno, moje = kdo_jsem()
    kdo, barva = " ".join((kdo or jmeno).split())[:30], barva or moje
    zprava = json.dumps([x if x is None else int(x), y if y is None else int(y), float(zustane), bool(klik), barva])
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.sendto(zprava.encode("utf-8"), _adresa(kdo))
        time.sleep(LET if x is not None else 0)
    except OSError:                 # ještě neběží
        if x is None:
            return
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), kdo, zprava],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(LET + 0.25)
        except OSError:
            pass
    finally:
        s.close()


def _sipka(Gdk, cairo, rgb):
    """Systémová šipka přebarvená na `rgb` (bílý obrys zůstane) a poloha její špičky."""
    kurzor = Gdk.Cursor.new_from_name(Gdk.Display.get_default(), "default")
    plocha, hx, hy = kurzor.get_surface()
    w, h = plocha.get_width(), plocha.get_height()
    obraz = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(obraz)
    c.set_source_surface(plocha, 0, 0)
    c.paint()
    obraz.flush()
    data = obraz.get_data()
    for i in range(0, len(data), 4):
        a = data[i + 3]
        if a:
            svetlo = min(1.0, max(data[i:i + 3]) / a)       # 1 = bílý obrys, 0 = černá výplň
            for k, barva in enumerate(reversed(rgb)):
                data[i + k] = min(a, round(a * (svetlo + (1 - svetlo) * barva)))
    obraz.mark_dirty()
    return obraz, hx, hy


def main(kdo, x, y, zustane, klik, barva):
    import cairo
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    adresa = _adresa(kdo)
    try:
        os.unlink(adresa)           # zbytek po minulém procesu
    except OSError:
        pass
    zasuvka = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    zasuvka.bind(adresa)
    os.chmod(adresa, 0o600)
    zasuvka.setblocking(False)
    ino = os.stat(adresa).st_ino

    okno = Gtk.Window(type=Gtk.WindowType.POPUP, title="Aladin kurzor")
    obraz = okno.get_screen()
    if not obraz.is_composited():     # bez kompozitoru by z průhledného okna byl černý obdélník
        zasuvka.close()
        os.unlink(adresa)
        return
    if obraz.get_rgba_visual():
        okno.set_visual(obraz.get_rgba_visual())
    okno.set_app_paintable(True)
    okno.set_default_size(SIRKA, VYSKA)
    # poprvé přijede kousek zprava zdola
    s = {"x": x + 220.0, "y": y + 160.0}

    def cil(nx, ny, vterin, kliknuti, barva):
        nx, ny = s["cx"] if nx is None else nx, s["cy"] if ny is None else ny
        s.update(ox=s["x"], oy=s["y"], cx=nx, cy=ny, zustane=vterin, klik=kliknuti, start=time.monotonic())
        if barva != s.get("barva"):
            s["barva"] = barva
            s["rgb"] = tuple(int(barva[i:i + 2], 16) / 255 for i in (1, 3, 5))
            s["sipka"], s["hx"], s["hy"] = _sipka(Gdk, cairo, s["rgb"])

    def kresli(_w, c):
        c.set_operator(cairo.OPERATOR_SOURCE)
        c.set_source_rgba(0, 0, 0, 0)
        c.paint()
        c.set_operator(cairo.OPERATOR_OVER)
        t = time.monotonic() - s["start"] - LET
        if s["klik"] and 0 <= t < PULZ:
            k = t / PULZ
            c.set_source_rgba(*s["rgb"], .9 * (1 - k))
            c.set_line_width(3)
            c.arc(STRED, STRED, 4 + 20 * k, 0, 2 * math.pi)
            c.stroke()
        c.set_source_surface(s["sipka"], STRED - s["hx"], STRED - s["hy"])
        c.paint()
        c.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        c.set_font_size(12)
        px, py, pw, ph = STRED + 14, STRED + 20, min(c.text_extents(kdo).x_advance + 16, SIRKA - STRED - 16), 22
        c.new_sub_path()
        c.arc(px + pw - 11, py + 11, 11, -math.pi / 2, math.pi / 2)
        c.arc(px + 11, py + 11, 11, math.pi / 2, 3 * math.pi / 2)
        c.close_path()
        c.set_source_rgb(*s["rgb"])
        c.fill_preserve()
        c.set_source_rgb(1, 1, 1)
        c.set_line_width(1.5)
        c.stroke()
        r, g, b = s["rgb"]
        if r * .3 + g * .59 + b * .11 > .62:                # světlá barva: tmavé písmo
            c.set_source_rgb(.15, .1, .07)
        c.move_to(px + 8, py + ph - 6.5)
        c.show_text(kdo)

    def krok():
        try:                        # platí jen poslední zpráva
            while True:
                data = json.loads(zasuvka.recv(2048))
                cil(*data)
                if not okno.get_visible():
                    okno.show()
                okno.get_window().raise_()
        except (OSError, ValueError, TypeError):
            pass
        uplynulo = time.monotonic() - s["start"]
        if uplynulo > LET + s["zustane"]:
            okno.hide()
            if uplynulo > s["zustane"] + KONEC:
                Gtk.main_quit()
                return False
        else:
            k = 1 - (1 - min(1.0, uplynulo / LET)) ** 3
            s["x"], s["y"] = s["ox"] + (s["cx"] - s["ox"]) * k, s["oy"] + (s["cy"] - s["oy"]) * k
            okno.move(round(s["x"] - STRED), round(s["y"] - STRED))
            okno.queue_draw()
        # v pohybu plynule, jinak šetří procesor (na novou zprávu čeká nejvýš 40 ms)
        GLib.timeout_add(16 if uplynulo < LET + PULZ else 40, krok)
        return False

    cil(x, y, zustane, klik, barva)
    okno.connect("draw", kresli)
    okno.move(round(s["x"] - STRED), round(s["y"] - STRED))
    okno.realize()
    okno.input_shape_combine_region(cairo.Region())     # myš jím projde, nic nezakrývá
    okno.show_all()
    krok()
    Gtk.main()
    try:
        if os.stat(adresa).st_ino == ino:
            os.unlink(adresa)
    except OSError:
        pass


if __name__ == "__main__":
    main(sys.argv[1], *json.loads(sys.argv[2]))
