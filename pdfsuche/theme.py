"""Farben, Schriften und selbst gezeichnete Bedienelemente der Oberfläche.

Die Elemente (runde Felder, Häkchen, Pfeile) werden beim Start als kleine
PNG-Bilder mit Kantenglättung berechnet. Dadurch braucht die Oberfläche keine
Bilddateien und keine zusätzliche Bibliothek und bleibt bei jeder
Windows-Skalierung scharf.
"""
from __future__ import annotations

import base64
import struct
import tkinter as tk
import zlib
from tkinter import font as tkfont, ttk

DESK = "#e6eaf1"        # Fensterfläche
DESK_DARK = "#d5dbe6"   # vertiefte Flächen
SHEET = "#ffffff"       # Ergebnisse, Eingabefelder
LINE = "#b9c2d2"        # Ränder
RULE = "#e3e7ee"        # feine Trennlinien auf Weiß
INK = "#1a2136"         # Text
MUTED = "#556078"       # Nebentext
FAINT = "#98a2b5"       # deaktiviert
PEN = "#2541b2"         # Aktionen, Auswahl, Fokus
PEN_DARK = "#1b3190"
PEN_WASH = "#dfe5f9"    # ausgewählte Zeile
HOVER = "#f3f5f9"
MARKER = "#ffe14d"      # ausschließlich für Treffer
ALERT = "#b3261e"


# --- Zeichnen -------------------------------------------------------------

def _rgb(color: str):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def box(x0, y0, x1, y1, radius):
    """Abstandsfunktion eines abgerundeten Rechtecks (innen negativ)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hw, hh = (x1 - x0) / 2 - radius, (y1 - y0) / 2 - radius

    def distance(x, y):
        dx, dy = abs(x - cx) - hw, abs(y - cy) - hh
        outside = (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** 0.5
        return outside + min(max(dx, dy), 0) - radius
    return distance


def stroke(points, width):
    """Abstandsfunktion eines Linienzugs mit runden Enden."""
    segments = list(zip(points, points[1:]))

    def distance(x, y):
        best = 1e9
        for (ax, ay), (bx, by) in segments:
            vx, vy = bx - ax, by - ay
            t = ((x - ax) * vx + (y - ay) * vy) / ((vx * vx + vy * vy) or 1)
            t = min(max(t, 0), 1)
            best = min(best, ((x - ax - t * vx) ** 2 + (y - ay - t * vy) ** 2) ** 0.5)
        return best - width / 2
    return distance


def draw(master, width, height, *layers, stretch=(1, 1)) -> tk.PhotoImage:
    """Zeichnet (Abstandsfunktion, Farbe)-Ebenen auf transparenten Grund.

    stretch wiederholt die mittlere Spalte bzw. Zeile. ttk kachelt den
    Mittelteil dehnbarer Bilder; ist er nur wenige Pixel groß, dauert das
    Zeichnen eines Fensters mehrere Sekunden.
    """
    colors = [(shape, _rgb(color)) for shape, color in layers]
    raw = bytearray()
    for py in range(height):
        line = bytearray(1)   # PNG-Zeilenfilter 0
        for px in range(width):
            r = g = b = alpha = 0.0
            for shape, color in colors:
                cover = min(max(0.5 - shape(px + 0.5, py + 0.5), 0), 1)
                if not cover:
                    continue
                rest = alpha * (1 - cover)
                total = cover + rest
                r, g, b = ((new * cover + old * rest) / total
                           for new, old in zip(color, (r, g, b)))
                alpha = total
            pixel = bytes(round(v) for v in (r, g, b, alpha * 255))
            line += pixel * (stretch[0] if px == width // 2 else 1)
        raw += line * (stretch[1] if py == height // 2 else 1)
    width += stretch[0] - 1
    height += stretch[1] - 1

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw)))
           + chunk(b"IEND", b""))
    return tk.PhotoImage(master=master, data=base64.b64encode(png))


def app_icon(master, size: int) -> tk.PhotoImage:
    """Programmsymbol: ein Blatt mit einer markierten Textzeile."""
    u = size / 32
    line = max(2.2 * u, 1.3)
    return draw(
        master, size, size,
        (box(3 * u, 1 * u, 29 * u, 31 * u, 4 * u), PEN),
        (box(6 * u, 4 * u, 26 * u, 28 * u, 1.5 * u), SHEET),
        (stroke([(10 * u, 9 * u), (22 * u, 9 * u)], line), LINE),
        (box(6 * u, 12.5 * u, 26 * u, 19.5 * u, 0), MARKER),
        (stroke([(10 * u, 16 * u), (22 * u, 16 * u)], line), INK),
        (stroke([(10 * u, 23 * u), (18 * u, 23 * u)], line), LINE))


# --- Theme ----------------------------------------------------------------

class Theme:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.scale = max(root.winfo_fpixels("1i") / 96, 1.0)
        self._images = []   # Tk hält selbst keine Referenz auf die Bilder
        self._make_fonts()
        self._make_styles()

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def _make_fonts(self):
        families = set(tkfont.families(self.root))
        strong = ("Bahnschrift SemiBold" if "Bahnschrift SemiBold" in families
                  else "Segoe UI Semibold")
        label = "Bahnschrift" if "Bahnschrift" in families else "Segoe UI"

        def font(family, size):
            return tkfont.Font(root=self.root, family=family, size=size)

        self.text = font("Segoe UI", 10)
        self.small = font("Segoe UI", 9)
        self.query = font("Segoe UI", 13)
        self.label = font(label, 10)
        self.strong = font(strong, 11)
        self.title = font(strong, 14)
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family="Segoe UI", size=10)

    def _image(self, width, height, *layers, stretch=(1, 1)):
        image = draw(self.root, width, height, *layers, stretch=stretch)
        self._images.append(image)
        return image

    def _panel(self, fill, border=None, border_width=1, radius=6):
        """Dehnbares abgerundetes Rechteck, optional mit Rand."""
        r = self.px(radius)
        size = 2 * r + 4
        layers = [(box(0, 0, size, size, r), border or fill)]
        if border:
            w = self.px(border_width)
            layers.append((box(w, w, size - w, size - w, max(r - w, 0)), fill))
        return self._image(size, size, *layers, stretch=(self.px(240), self.px(48)))

    def _checkbox(self, checked, border, fill, tick=SHEET, ring=False):
        n, gap = self.px(16), self.px(8)
        w = self.px(2 if ring else 1)
        s = self.scale
        layers = [(box(0, 0, n, n, 4 * s), border),
                  (box(w, w, n - w, n - w, max(4 * s - w, 0)), fill)]
        if checked:
            layers.append((stroke([(4.2 * s, 8.3 * s), (7 * s, 11 * s),
                                   (11.8 * s, 5.2 * s)], 1.9 * s), tick))
        return self._image(n + gap, n, *layers)

    def _make_styles(self):
        px, style = self.px, ttk.Style(self.root)
        self.style = style
        style.theme_use("clam")
        self.root.configure(background=DESK)
        edge = px(6) + 1

        def element(name, default, *states, **options):
            options.setdefault("border", edge)
            options.setdefault("sticky", "nsew")
            if options["border"] == edge:
                # Mindestgröße: nur die Ecken, nicht das ganze Vorratsbild.
                options.setdefault("width", 2 * edge)
                options.setdefault("height", 2 * edge)
            options.setdefault("padding", 0)   # sonst zählt der Rand als Innenabstand
            style.element_create(name, "image", default, *states, **options)

        style.configure(".", background=DESK, foreground=INK, font=self.text,
                        borderwidth=0, focuscolor=PEN)
        style.configure("Sheet.TFrame", background=SHEET)
        for prefix, background in (("", DESK), ("Sheet.", SHEET)):
            style.configure(prefix + "TLabel", background=background)
            style.configure(prefix + "Muted.TLabel", background=background,
                            foreground=MUTED, font=self.small)
            style.configure(prefix + "Head.TLabel", background=background,
                            font=self.strong)
        style.configure("Alert.Muted.TLabel", foreground=ALERT)
        style.configure("Title.Sheet.TLabel", font=self.title)
        style.configure("Link.Muted.TLabel", foreground=MUTED)

        # Eingabefelder
        element("Round.field", self._panel(SHEET, LINE),
                ("focus", self._panel(SHEET, PEN, 2)))
        style.layout("TEntry", [("Round.field", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [
                ("Entry.textarea", {"sticky": "nsew"})]})]})])
        style.configure("TEntry", padding=(px(11), px(7)), insertcolor=INK,
                        selectbackground=PEN, selectforeground=SHEET)
        style.map("TEntry", selectbackground=[("!focus", DESK_DARK)],
                  selectforeground=[("!focus", INK)])

        # Schaltflächen
        def button(name, normal, hover, pressed, disabled, focus, **options):
            element(name + ".face", normal, ("disabled", disabled),
                    ("pressed", pressed), ("focus", focus), ("active", hover))
            style.layout(name, [(name + ".face", {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"})]})]})])
            style.configure(name, anchor="center", **options)

        button("Primary.TButton", self._panel(PEN), self._panel(PEN_DARK),
               self._panel(PEN_DARK), self._panel(DESK_DARK),
               self._panel(PEN, INK, 2),
               foreground=SHEET, font=self.strong, padding=(px(30), px(8)))
        style.map("Primary.TButton", foreground=[("disabled", MUTED)])
        button("TButton", self._panel(SHEET, LINE), self._panel(HOVER, MUTED),
               self._panel(DESK_DARK, MUTED), self._panel(SHEET, RULE),
               self._panel(SHEET, PEN, 2),
               font=self.label, padding=(px(13), px(7)))
        style.map("TButton", foreground=[("disabled", FAINT)])

        # Aufklappmenü
        s = self.scale
        chevron = self._image(px(18), px(10), (stroke(
            [(9 * s, 3 * s), (13 * s, 7 * s), (17 * s, 3 * s)], 1.6 * s), MUTED))
        element("Chevron.indicator", chevron, border=0, sticky="")
        style.layout("TMenubutton", [("TButton.face", {"sticky": "nsew", "children": [
            ("Menubutton.padding", {"sticky": "nsew", "children": [
                ("Chevron.indicator", {"side": "right", "sticky": ""}),
                ("Menubutton.label", {"sticky": "nsew"})]})]})])
        style.configure("TMenubutton", font=self.label, padding=(px(13), px(7)))
        style.map("TMenubutton", foreground=[("disabled", FAINT)])

        # Häkchen
        element("Tick.indicator", self._checkbox(False, MUTED, SHEET),
                ("disabled", "selected", self._checkbox(True, LINE, DESK_DARK, MUTED)),
                ("disabled", self._checkbox(False, LINE, DESK)),
                ("selected", "focus", self._checkbox(True, INK, PEN, ring=True)),
                ("selected", self._checkbox(True, PEN, PEN)),
                ("focus", self._checkbox(False, PEN, SHEET, ring=True)),
                ("active", self._checkbox(False, PEN, SHEET)),
                border=0, sticky="n")
        style.layout("TCheckbutton", [("Checkbutton.padding", {
            "sticky": "nsew", "children": [
                ("Tick.indicator", {"side": "left", "sticky": "n"}),
                ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})])
        style.configure("TCheckbutton", padding=(0, px(4)))
        style.map("TCheckbutton", background=[], foreground=[("disabled", MUTED)])

        # Suchmodus: nebeneinanderliegende Segmente
        element("Track.face", self._panel(DESK_DARK, radius=8), border=px(8) + 1,
                width=px(18), height=px(18))
        style.layout("Track.TFrame", [("Track.face", {"sticky": "nsew"})])
        element("Segment.face", self._panel(DESK_DARK),
                ("selected", "focus", self._panel(SHEET, PEN, 2)),
                ("selected", self._panel(SHEET)),
                ("focus", self._panel(DESK_DARK, PEN, 2)),
                ("active", self._panel(DESK)))
        style.layout("Segment.TRadiobutton", [("Segment.face", {
            "sticky": "nsew", "children": [("Radiobutton.padding", {
                "sticky": "nsew", "children": [
                    ("Radiobutton.label", {"sticky": "nsew"})]})]})])
        style.configure("Segment.TRadiobutton", font=self.label, foreground=MUTED,
                        background=DESK_DARK, padding=(px(14), px(6)))
        style.map("Segment.TRadiobutton", background=[],
                  foreground=[("selected", PEN), ("active", INK)])

        # Bildlaufleiste
        def thumb(color):
            w, h, r = px(12), px(16), px(3)
            layers = [(box(px(3), px(2), px(3) + 2 * r, h - px(2), r), color)] if color else []
            return self._image(w, h, *layers, stretch=(1, px(120)))
        element("Thin.thumb", thumb(LINE), ("disabled", thumb(None)),
                ("pressed", thumb(MUTED)), ("active", thumb(MUTED)),
                border=(0, px(6)), width=px(12), height=px(28))
        style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {
            "sticky": "ns", "children": [("Thin.thumb", {"sticky": "nsew"})]})])
        style.configure("Vertical.TScrollbar", troughcolor=SHEET, background=SHEET,
                        bordercolor=SHEET, lightcolor=SHEET, darkcolor=SHEET,
                        troughrelief="flat", troughborderwidth=0)
        style.map("Vertical.TScrollbar", background=[])

    def menu(self, parent) -> tk.Menu:
        return tk.Menu(parent, tearoff=0, font=self.text, background=SHEET,
                       foreground=INK, activebackground=PEN,
                       activeforeground=SHEET, disabledforeground=FAINT,
                       activeborderwidth=self.px(2), selectcolor=PEN)


class ProgressLine(tk.Canvas):
    """Schmale Fortschrittslinie, die im Ruhezustand unsichtbar ist."""

    def __init__(self, parent, theme: Theme):
        super().__init__(parent, height=theme.px(3), background=DESK,
                         highlightthickness=0, borderwidth=0)
        self._bar = self.create_rectangle(0, 0, 0, 0, fill=PEN, width=0)
        self._job = None
        self._phase = 0.0

    def start(self):
        """Lauflicht, solange die Gesamtzahl der Dateien unbekannt ist."""
        self.stop()
        self._phase = 0.0
        self._tick()

    def _tick(self):
        width = self.winfo_width()
        self._phase = (self._phase + 0.012) % 1.25
        self._place((self._phase - 0.25) * width, self._phase * width)
        self._job = self.after(16, self._tick)

    def set(self, fraction: float):
        self._cancel_job()
        self._place(0, fraction * self.winfo_width())

    def stop(self):
        self._cancel_job()
        self._place(0, 0)

    def _cancel_job(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _place(self, x0, x1):
        self.coords(self._bar, x0, 0, x1, self.winfo_height())
