"""Trefferliste: nach Datei gruppiert, Suchwort in jeder Zeile an gleicher Stelle.

Gezeichnet werden nur die gerade sichtbaren Zeilen, daher bleibt die Liste
auch mit mehreren tausend Treffern flüssig.
"""
from __future__ import annotations

import os
import tkinter as tk
from bisect import bisect_right
from dataclasses import dataclass
from typing import Callable, Iterator, List, Optional

from . import search, theme as th

SORT_FILE = "file"
SORT_COUNT = "count"
SORT_FOLDER = "folder"


@dataclass
class Group:
    path: str
    name: str
    folder: str
    hits: List[search.Hit]
    total: int


@dataclass
class Row:
    group: Group
    hit: Optional[search.Hit]   # None = Dateizeile


def _sort_key(order: str) -> Callable[[Group], tuple]:
    if order == SORT_COUNT:
        return lambda g: (-g.total, g.name.lower(), g.path.lower())
    if order == SORT_FOLDER:
        return lambda g: (g.folder.lower(), g.name.lower())
    return lambda g: (g.name.lower(), g.folder.lower())


class ResultList(tk.Canvas):
    def __init__(self, parent, theme: th.Theme, on_select, on_open, on_menu):
        super().__init__(parent, background=th.SHEET, highlightthickness=0,
                         borderwidth=0, takefocus=1, yscrollincrement=0)
        self.theme = theme
        self._on_select, self._on_open, self._on_menu = on_select, on_open, on_menu
        self._file_height = theme.px(40)
        self._hit_height = theme.px(28)
        self._place_width = theme.label.measure("Absatz 00000") + theme.px(20)
        self._order = SORT_FILE
        self._groups: List[Group] = []
        self._rows: List[Row] = []
        self._tops: List[int] = [0]
        self._row_of = {}
        self._offset = 0
        self._selected: Optional[search.Hit] = None
        self._hover: Optional[int] = None
        self._message = ""
        self._dirty = False
        self._job = None
        self._scroll_command = None

        self.bind("<Configure>", lambda _e: self._scroll_to(self._offset))
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Motion>", lambda e: self._set_hover(self._row_at(e.y)))
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<Button-1>", self._click)
        self.bind("<Double-1>", lambda e: self._row_at(e.y) is not None and self._on_open())
        self.bind("<Button-3>", self._right_click)
        self.bind("<FocusIn>", lambda _e: self._focus_in())
        self.bind("<FocusOut>", lambda _e: self._redraw())
        self.bind("<Return>", lambda _e: self._selected and self._on_open())
        for key in ("<App>", "<Shift-F10>"):
            self.bind(key, self._key_menu)
        for key, step in (("<Up>", -1), ("<Down>", 1), ("<Home>", None), ("<End>", None),
                          ("<Prior>", None), ("<Next>", None)):
            self.bind(key, lambda e, s=step: self._key_move(e.keysym, s))

    # --- Inhalt -----------------------------------------------------------

    def clear(self):
        self._groups.clear()
        self._selected = self._hover = None
        self._offset = 0
        self._layout()

    def set_message(self, text: str):
        """Text, der angezeigt wird, solange die Liste leer ist."""
        self._message = text
        self._redraw()

    def add(self, path: str, folder: str, hits: List[search.Hit]):
        self._groups.append(Group(path, os.path.basename(path), folder, hits,
                                  sum(hit.count for hit in hits)))
        self._dirty = True

    def refresh(self):
        """Übernimmt per add() ergänzte Dateien, ohne dass die Ansicht springt."""
        if not self._dirty:
            return
        self._dirty = False
        anchor = self._rows[self._index_at(self._offset)] if self._offset else None
        shift = self._offset - self._tops[self._index_at(self._offset)] if anchor else 0
        self._layout()
        if anchor:
            index = self._row_of[id(anchor.hit or anchor.group)]
            self._scroll_to(self._tops[index] + shift)

    def set_order(self, order: str):
        self._order = order
        self._layout()
        if self._selected:
            self._reveal(self._row_of[id(self._selected)])
        else:
            self._scroll_to(0)

    def hits(self) -> Iterator[search.Hit]:
        """Alle Treffer in der angezeigten Reihenfolge."""
        return (row.hit for row in self._rows if row.hit is not None)

    def select_first(self):
        """Wählt den obersten Treffer, falls noch nichts ausgewählt ist."""
        if self._selected is None and self._rows:
            self._select(0)

    @property
    def selected(self) -> Optional[search.Hit]:
        return self._selected

    def _layout(self):
        self._groups.sort(key=_sort_key(self._order))
        self._rows, self._tops, self._row_of = [], [0], {}
        for group in self._groups:
            for hit in (None, *group.hits):
                self._row_of[id(hit or group)] = len(self._rows)
                self._rows.append(Row(group, hit))
                self._tops.append(self._tops[-1] + (
                    self._hit_height if hit else self._file_height))
        self._hover = None
        self._scroll_to(self._offset)

    # --- Bildlauf ---------------------------------------------------------

    def configure_scroll(self, command):
        self._scroll_command = command

    def yview(self, *args):
        if args[0] == "moveto":
            self._scroll_to(float(args[1]) * self._tops[-1])
        else:
            step = self._hit_height if args[2] == "units" else self._page()
            self._scroll_to(self._offset + int(args[1]) * step)

    def _page(self) -> int:
        return max(self.winfo_height() - self._file_height - self._hit_height,
                   self._hit_height)

    def _wheel(self, event):
        self._scroll_to(self._offset - event.delta / 120 * 3 * self._hit_height)
        self._set_hover(self._row_at(event.y))

    def _scroll_to(self, offset):
        total, height = self._tops[-1], self.winfo_height()
        self._offset = int(min(max(offset, 0), max(total - height, 0)))
        if self._scroll_command:
            if total:
                self._scroll_command(self._offset / total,
                                     min((self._offset + height) / total, 1))
            else:
                self._scroll_command(0, 1)
        self._redraw()

    def _reveal(self, index: int):
        # Die Dateizeile bleibt oben stehen und darf den Treffer nicht verdecken.
        top, bottom = self._tops[index] - self._file_height, self._tops[index + 1]
        if top < self._offset:
            self._scroll_to(top)
        elif bottom > self._offset + self.winfo_height():
            self._scroll_to(bottom - self.winfo_height())
        else:
            self._redraw()

    # --- Bedienung --------------------------------------------------------

    def _index_at(self, y: float) -> int:
        return min(bisect_right(self._tops, y) - 1, len(self._rows) - 1)

    def _row_at(self, y: int) -> Optional[int]:
        if not self._rows or not 0 <= y + self._offset < self._tops[-1]:
            return None
        if y < self._file_height:   # stehende Dateizeile
            return self._row_of[id(self._rows[self._index_at(self._offset)].group)] \
                if y < self._sticky_bottom() else self._index_at(y + self._offset)
        return self._index_at(y + self._offset)

    def _sticky_bottom(self) -> int:
        """Unterkante der stehenden Dateizeile; die nächste Datei schiebt sie weg."""
        index = self._index_at(self._offset)
        group = self._rows[index].group
        after = self._row_of[id(group)] + len(group.hits) + 1
        return min(self._file_height, self._tops[after] - self._offset)

    def _set_hover(self, index: Optional[int]):
        if index != self._hover:
            self._hover = index
            self._redraw()

    def _select(self, index: int):
        if self._rows[index].hit is None:
            index += 1
        self._selected = self._rows[index].hit
        self._reveal(index)
        self._on_select()

    def _click(self, event):
        self.focus_set()
        index = self._row_at(event.y)
        if index is not None:
            self._select(index)

    def _right_click(self, event):
        index = self._row_at(event.y)
        if index is not None:
            self.focus_set()
            self._select(index)
            self._on_menu(event.x_root, event.y_root)

    def _key_menu(self, _event):
        if self._selected:
            index = self._row_of[id(self._selected)]
            self._reveal(index)
            self._on_menu(self.winfo_rootx() + self._place_width,
                          self.winfo_rooty() + self._tops[index + 1] - self._offset)
        return "break"

    def _focus_in(self):
        if self._selected is None and self._rows:
            self._select(self._index_at(self._offset))
        self._redraw()

    def _key_move(self, key: str, step: Optional[int]):
        if not self._rows:
            return "break"
        last = len(self._rows) - 1
        current = self._row_of[id(self._selected)] if self._selected else 0
        if key == "Home":
            target = 0
        elif key == "End":
            target = last
        elif step is None:
            delta = self._page() if key == "Next" else -self._page()
            target = max(self._index_at(max(self._tops[current] + delta, 0)), 0)
        else:
            target = current + step
            if 0 < target <= last and self._rows[target].hit is None:
                target += step   # Dateizeilen überspringen
        if 0 <= target <= last:
            self._select(target)
        return "break"

    # --- Zeichnen ---------------------------------------------------------

    def _redraw(self):
        if self._job is None:
            self._job = self.after_idle(self._draw)

    def _draw(self):
        self._job = None
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if not self._rows:
            self._draw_message(width)
            return
        index = self._index_at(self._offset)
        first = index
        while index < len(self._rows) and self._tops[index] < self._offset + height:
            row, y = self._rows[index], self._tops[index] - self._offset
            if row.hit is None:
                self._draw_file(row.group, y, width, index == self._hover)
            else:
                self._draw_hit(row.hit, y, width, index == self._hover)
            index += 1
        group = self._rows[first].group
        header = self._row_of[id(group)]
        if self._tops[header] < self._offset:
            self._draw_file(group, self._sticky_bottom() - self._file_height, width,
                            header == self._hover, sticky=True)

    def _draw_message(self, width):
        px = self.theme.px
        self.create_text(px(20), px(12), text=self._message, anchor="nw",
                         font=self.theme.text, fill=th.INK,
                         width=min(width - px(40), px(520)))

    def _draw_file(self, group: Group, y, width, hover, sticky=False):
        px, h = self.theme.px, self._file_height
        self.create_rectangle(0, y, width, y + h, width=0,
                              fill=th.HOVER if hover else th.SHEET)
        self.create_line(0, y + h - 1 if sticky else y, width,
                         y + h - 1 if sticky else y, fill=th.RULE)
        mid = y + h // 2 + (0 if sticky else px(2))
        count = f"{group.total} Treffer"
        self.create_text(width - px(4), mid, text=count, anchor="e",
                         font=self.theme.label, fill=th.MUTED)
        x = px(20)
        room = width - x - px(4) - self.theme.label.measure(count) - px(24)
        name = self._fit(group.name, self.theme.strong, room)
        self.create_text(x, mid, text=name, anchor="w", font=self.theme.strong,
                         fill=th.INK)
        used = self.theme.strong.measure(name) + px(12)
        if group.folder and room - used > px(60):
            self.create_text(
                x + used, mid, anchor="w", font=self.theme.small, fill=th.MUTED,
                text=self._fit(group.folder, self.theme.small, room - used))

    def _draw_hit(self, hit: search.Hit, y, width, hover):
        px, font, h = self.theme.px, self.theme.text, self._hit_height
        mid = y + h // 2
        if hit is self._selected:
            focused = self.focus_get() is self
            self.create_rectangle(0, y, width, y + h, width=0,
                                  fill=th.PEN_WASH if focused else th.DESK)
        elif hover:
            self.create_rectangle(0, y, width, y + h, width=0, fill=th.HOVER)

        self.create_text(px(20), mid, text=hit.location_label, anchor="w",
                         font=self.theme.label,
                         fill=th.PEN if hit is self._selected else th.MUTED)
        left = px(20) + self._place_width
        right = width - px(4) - self.theme.small.measure("0000×") - px(8)
        if hit.count > 1:
            self.create_text(width - px(4), mid, text=f"{hit.count}×", anchor="e",
                             font=self.theme.small, fill=th.MUTED)
        if not hit.snippets or right - left < px(80):
            return

        # Alle Suchwörter beginnen an derselben senkrechten Achse.
        axis = left + min(int((right - left) * 0.4), px(460))
        snippet = hit.snippets[0]
        start, end = snippet.highlight_start, snippet.highlight_end
        before = self._fit(snippet.text[:start], font, axis - left, from_end=True)
        match = self._fit(snippet.text[start:end], font, right - axis)
        after_x = axis + font.measure(match)
        after = self._fit(snippet.text[end:], font, right - after_x)
        half = font.metrics("linespace") // 2 + px(1)
        self.create_rectangle(axis - px(2), mid - half, after_x + px(2), mid + half,
                              fill=th.MARKER, width=0)
        self.create_text(axis - font.measure(before), mid, text=before, anchor="w",
                         font=font, fill=th.MUTED)
        self.create_text(axis, mid, text=match, anchor="w", font=font, fill=th.INK)
        self.create_text(after_x, mid, text=after, anchor="w", font=font, fill=th.MUTED)

    @staticmethod
    def _fit(text: str, font, room: int, from_end: bool = False) -> str:
        """Kürzt Text mit „…“ auf die verfügbare Breite (vorn oder hinten)."""
        if font.measure(text) <= room:
            return text
        low, high = 0, len(text)
        while low < high:
            keep = (low + high + 1) // 2
            part = "…" + text[-keep:] if from_end else text[:keep] + "…"
            if font.measure(part) <= room:
                low = keep
            else:
                high = keep - 1
        if not low:
            return ""
        return "…" + text[-low:] if from_end else text[:low] + "…"
