from __future__ import annotations

import csv
import json
import os
import queue
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, COPYRIGHT, GITHUB_URL, __version__
from . import results, search, theme as th

SETTINGS_FILE = "pdfsuche_einstellungen.json"
MAX_ROWS = 5000
POLL_INTERVAL_MS = 80

MODES = [
    (search.MODE_PHRASE, "Wortgruppe (genau)",
     "Findet die Eingabe genau so, in dieser Reihenfolge."),
    (search.MODE_ALL, "Alle Wörter (UND)",
     "Alle Wörter müssen auf derselben PDF-Seite stehen, bei Text und Word in derselben Datei."),
    (search.MODE_ANY, "Eines der Wörter (ODER)",
     "Ein einziges der Wörter genügt, z. B. Aufzug Fahrstuhl Lift."),
    (search.MODE_REGEX, "Regulärer Ausdruck",
     r"Muster in Python-Schreibweise, z. B. \b\d{5}\b für fünfstellige Zahlen."),
]

SORT_LABELS = [
    (results.SORT_FILE, "Dateiname"),
    (results.SORT_FOLDER, "Unterordner"),
    (results.SORT_COUNT, "Meiste Treffer"),
]


def _app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _settings_path() -> str:
    return os.path.join(_app_dir(), SETTINGS_FILE)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} {__version__} – Stichwortsuche in PDF- und Textdateien")
        self.theme = th.Theme(self)
        px = self.theme.px
        self.minsize(px(960), px(620))
        self.geometry(f"{px(1120)}x{px(740)}")
        self._icons = [th.app_icon(self, size) for size in (64, 48, 32, 16)]
        self.iconphoto(True, *self._icons)

        self._queue: "queue.Queue" = queue.Queue()
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._row_count = 0
        self._report: search.ScanReport | None = None
        self._root_folder = ""
        self._hidden_rows = 0
        self._flash_job = None
        self._summary = ""

        self._build_ui()
        self._load_settings()
        self._mode_changed()
        self._sort_changed()
        self.query_entry.focus_set()
        self.query_entry.select_range(0, "end")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(POLL_INTERVAL_MS, self._poll_queue)

    # --- Aufbau -----------------------------------------------------------

    def _build_ui(self):
        self._build_search_bar()
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        self.progress = th.ProgressLine(body, self.theme)
        self.progress.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._build_options(body)
        self._build_results(body)
        self.bind("<Escape>", lambda _e: self._cancel_search())

    def _build_search_bar(self):
        px = self.theme.px
        bar = ttk.Frame(self, padding=(px(20), px(14), px(20), px(10)))
        bar.pack(fill="x")
        bar.columnconfigure(0, weight=1, uniform="fields")
        bar.columnconfigure(1, weight=1, uniform="fields")

        ttk.Label(bar, text="Suchbegriff", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, px(3)))
        ttk.Label(bar, text="Ordner", style="Muted.TLabel").grid(
            row=0, column=1, sticky="w", padx=(px(12), 0), pady=(0, px(3)))

        self.query_var = tk.StringVar()
        self.query_entry = ttk.Entry(bar, textvariable=self.query_var,
                                     font=self.theme.query)
        self.query_entry.grid(row=1, column=0, sticky="nsew")
        self.query_entry.bind("<Return>", lambda _e: self._start_search())
        self.folder_var = tk.StringVar()
        self.folder_entry = ttk.Entry(bar, textvariable=self.folder_var,
                                      font=self.theme.text)
        self.folder_entry.grid(row=1, column=1, sticky="nsew", padx=(px(12), px(6)))
        self.folder_entry.bind("<Return>", lambda _e: self._start_search())
        ttk.Button(bar, text="Auswählen…", command=self._choose_folder).grid(
            row=1, column=2, sticky="nsew")
        self.search_button = ttk.Button(bar, text="Suchen", style="Primary.TButton",
                                        command=self._start_search)
        self.search_button.grid(row=1, column=3, sticky="nsew", padx=(px(12), 0))

        self.mode_var = tk.StringVar(value=search.MODE_PHRASE)
        track = ttk.Frame(bar, style="Track.TFrame", padding=px(3))
        track.grid(row=2, column=0, columnspan=4, sticky="w", pady=(px(12), px(5)))
        for mode, label, _hint in MODES:
            ttk.Radiobutton(track, text=label, value=mode, variable=self.mode_var,
                            style="Segment.TRadiobutton",
                            command=self._mode_changed).pack(side="left")
        self.hint = ttk.Label(bar, style="Muted.TLabel")
        self.hint.grid(row=3, column=0, columnspan=4, sticky="w")

    def _build_options(self, parent):
        px = self.theme.px
        side = ttk.Frame(parent, padding=(px(20), px(6), px(14), px(12)))
        side.grid(row=1, column=0, sticky="ns")

        def section(title, first=False):
            ttk.Label(side, text=title, style="Head.TLabel").pack(
                anchor="w", pady=(0 if first else px(14), px(3)))

        def check(text, value):
            var = tk.BooleanVar(value=value)
            box = ttk.Checkbutton(side, text=text, variable=var)
            box.pack(anchor="w")
            return var, box

        section("Schreibweise", first=True)
        self.case_var, _ = check("Groß-/Kleinschreibung\nbeachten", False)
        self.word_var, self.word_check = check("Nur ganze Wörter", False)
        self.hyphen_var, self.hyphen_check = check(
            "Worttrennung am\nZeilenende überbrücken", True)

        section("Umfang")
        self.subdir_var, _ = check("Unterordner einbeziehen", True)
        self.hidden_var, _ = check("Versteckte Ordner/Dateien\nüberspringen", True)

        section("Dateitypen")
        self.pdf_var, _ = check("PDF", True)
        self.docx_var, _ = check("Word (.docx)", True)
        self.text_var, _ = check("Text (.txt, .md, .csv, .log, …)", True)
        ttk.Label(side, text="Weitere Endungen, z. B. nfo, dat",
                  style="Muted.TLabel").pack(anchor="w", pady=(px(6), px(3)))
        self.extra_var = tk.StringVar()
        ttk.Entry(side, textvariable=self.extra_var).pack(fill="x")

        about = ttk.Label(side, text=f"{COPYRIGHT}, Version {__version__}",
                          style="Link.Muted.TLabel", cursor="hand2")
        about.pack(side="bottom", anchor="w")
        about.bind("<Button-1>", lambda _e: webbrowser.open(GITHUB_URL))
        about.bind("<Enter>", lambda _e: about.configure(foreground=th.PEN))
        about.bind("<Leave>", lambda _e: about.configure(foreground=""))

    def _build_results(self, parent):
        px = self.theme.px
        # Der Spalt zwischen den beiden Blättern ist zugleich der Ziehgriff.
        paned = tk.PanedWindow(parent, orient="vertical", background=th.DESK,
                               borderwidth=0, sashwidth=px(8), sashrelief="flat",
                               opaqueresize=True)
        paned.grid(row=1, column=1, sticky="nsew")

        sheet = ttk.Frame(paned, style="Sheet.TFrame")
        sheet.rowconfigure(1, weight=1)
        sheet.columnconfigure(0, weight=1)
        head = ttk.Frame(sheet, style="Sheet.TFrame",
                         padding=(px(20), px(12), px(16), px(12)))
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.title_var = tk.StringVar(value="Noch keine Suche gestartet")
        self.status_var = tk.StringVar()
        ttk.Label(head, textvariable=self.title_var, style="Title.Sheet.TLabel").grid(
            row=0, column=0, sticky="w")
        # Feste Breite: lange Pfade sollen die Schaltflächen nicht verdrängen.
        ttk.Label(head, textvariable=self.status_var, style="Sheet.Muted.TLabel",
                  width=1).grid(row=1, column=0, sticky="ew")

        self.cancel_button = ttk.Button(head, text="Abbrechen",
                                        command=self._cancel_search)
        self.cancel_button.grid(row=0, column=1, rowspan=2)
        self.cancel_button.grid_remove()
        self.result_actions = ttk.Frame(head, style="Sheet.TFrame")
        self.result_actions.grid(row=0, column=2, rowspan=2)
        self.notes_button = ttk.Button(self.result_actions, text="Hinweise",
                                       command=self._show_notes)
        self.notes_button.pack(side="left", padx=(0, px(6)))
        self.sort_var = tk.StringVar(value=results.SORT_FILE)
        self.sort_button = ttk.Menubutton(self.result_actions)
        sort_menu = self.theme.menu(self.sort_button)
        for order, label in SORT_LABELS:
            sort_menu.add_radiobutton(label=label, value=order, variable=self.sort_var,
                                      command=self._sort_changed)
        self.sort_button.configure(menu=sort_menu)
        ttk.Label(self.result_actions, text="Sortiert nach",
                  style="Sheet.Muted.TLabel").pack(side="left", padx=(px(8), px(6)))
        self.sort_button.pack(side="left", padx=(0, px(6)))
        self.export_button = ttk.Button(self.result_actions, text="CSV exportieren…",
                                        command=self._export_csv)
        self.export_button.pack(side="left")
        self.result_actions.grid_remove()

        self.list = results.ResultList(sheet, self.theme, on_select=self._show_detail,
                                       on_open=self._open_selected,
                                       on_menu=self._show_context_menu)
        self.list.grid(row=1, column=0, sticky="nsew")
        self.list.set_message(
            "Suchbegriff eingeben, Ordner auswählen und Enter drücken. "
            "Hier erscheinen dann alle Fundstellen, nach Datei gruppiert.")
        scroll = ttk.Scrollbar(sheet, orient="vertical", command=self.list.yview)
        self.list.configure_scroll(scroll.set)
        scroll.grid(row=1, column=1, sticky="ns")
        paned.add(sheet, stretch="always", minsize=px(200))

        self._paned = paned
        self._build_detail(paned)

        self._menu = self.theme.menu(self)
        self._menu.add_command(label="Datei öffnen", command=self._open_selected)
        self._menu.add_command(label="PDF im Browser auf Seite öffnen",
                               command=self._open_in_browser)
        self._menu.add_command(label="Im Explorer anzeigen", command=self._show_in_explorer)
        self._menu.add_separator()
        self._menu.add_command(label="Pfad kopieren", command=self._copy_path)

    def _build_detail(self, paned):
        """Unteres Blatt; wird erst mit der ersten Auswahl eingeblendet."""
        px = self.theme.px
        sheet = ttk.Frame(paned, style="Sheet.TFrame")
        self.detail_sheet = sheet
        sheet.columnconfigure(0, weight=1)
        sheet.rowconfigure(1, weight=1)
        head = ttk.Frame(sheet, style="Sheet.TFrame",
                         padding=(px(20), px(10), px(16), px(6)))
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.detail_title = ttk.Label(head, style="Sheet.Head.TLabel", width=1)
        self.detail_title.grid(row=0, column=0, sticky="ew")
        self.detail_info = ttk.Label(head, style="Sheet.Muted.TLabel", width=1)
        self.detail_info.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(4), 0))
        actions = ttk.Frame(head, style="Sheet.TFrame")
        actions.grid(row=0, column=1, padx=(px(12), 0))
        ttk.Button(actions, text="Datei öffnen", command=self._open_selected).pack(
            side="left")
        self.browser_button = ttk.Button(actions, text="Seite im Browser öffnen",
                                         command=self._open_in_browser)
        self.browser_button.pack(side="left", padx=px(6))
        ttk.Button(actions, text="Im Explorer anzeigen",
                   command=self._show_in_explorer).pack(side="left")

        self.detail = tk.Text(sheet, height=1, wrap="word", state="disabled",
                              font=self.theme.text, relief="flat", borderwidth=0,
                              highlightthickness=0, background=th.SHEET,
                              foreground=th.INK, selectbackground=th.PEN,
                              selectforeground=th.SHEET, padx=px(20), pady=px(2),
                              spacing1=px(3), spacing3=px(3), cursor="arrow")
        self.detail.grid(row=1, column=0, sticky="nsew", pady=(0, px(8)))
        scroll = ttk.Scrollbar(sheet, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=scroll.set)
        scroll.grid(row=1, column=1, sticky="ns")
        self.detail.tag_configure("hl", background=th.MARKER, foreground=th.INK)
        self.detail.tag_raise("sel")

    # --- Zustand der Oberfläche -------------------------------------------

    def _mode_changed(self):
        mode = self.mode_var.get()
        self.hint.configure(style="Muted.TLabel",
                            text=next(hint for key, _l, hint in MODES if key == mode))
        # Beide Optionen wirken bei regulären Ausdrücken nicht.
        state = "disabled" if mode == search.MODE_REGEX else "!disabled"
        self.word_check.state([state])
        self.hyphen_check.state([state])

    def _sort_changed(self):
        self._label_sort_button()
        self.list.set_order(self.sort_var.get())

    def _label_sort_button(self):
        label = dict(SORT_LABELS)[self.sort_var.get()]
        self.sort_button.configure(text=label)

    def _input_error(self, message: str, field=None):
        """Zeigt einen Eingabefehler unter den Feldern statt in einem Dialog."""
        self.hint.configure(style="Alert.Muted.TLabel", text=message)
        self.bell()
        if field is not None:
            field.focus_set()
            field.select_range(0, "end")

    def _flash_status(self, text: str):
        """Kurze Rückmeldung; danach erscheint wieder die Zusammenfassung."""
        if self._flash_job is not None:
            self.after_cancel(self._flash_job)
        self.status_var.set(text)
        self._flash_job = self.after(4000, self._end_flash)

    def _end_flash(self):
        if self._flash_job is not None:
            self.after_cancel(self._flash_job)
            self._flash_job = None
        self.status_var.set(self._summary)

    # --- Einstellungen ----------------------------------------------------

    def _load_settings(self):
        try:
            with open(_settings_path(), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return
        self._set_folder(data.get("folder", ""))
        self.query_var.set(data.get("query", ""))
        if data.get("mode") in [mode for mode, _label, _hint in MODES]:
            self.mode_var.set(data["mode"])
        if data.get("sort") in dict(SORT_LABELS):
            self.sort_var.set(data["sort"])
        for key, var in (("case", self.case_var), ("word", self.word_var),
                         ("hyphen", self.hyphen_var), ("subdirs", self.subdir_var),
                         ("hidden", self.hidden_var), ("pdf", self.pdf_var),
                         ("text", self.text_var), ("docx", self.docx_var)):
            if key in data:
                var.set(bool(data[key]))
        self.extra_var.set(data.get("extra", ""))
        geometry = data.get("geometry")
        if geometry:
            try:
                self.geometry(geometry)
            except tk.TclError:
                pass

    def _save_settings(self):
        data = {
            "folder": self.folder_var.get(),
            "query": self.query_var.get(),
            "mode": self.mode_var.get(),
            "sort": self.sort_var.get(),
            "case": self.case_var.get(),
            "word": self.word_var.get(),
            "hyphen": self.hyphen_var.get(),
            "subdirs": self.subdir_var.get(),
            "hidden": self.hidden_var.get(),
            "pdf": self.pdf_var.get(),
            "text": self.text_var.get(),
            "docx": self.docx_var.get(),
            "extra": self.extra_var.get(),
            "geometry": self.geometry(),
        }
        try:
            with open(_settings_path(), "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _on_close(self):
        self._cancel.set()
        self._save_settings()
        self.destroy()

    def _options_from_ui(self) -> search.SearchOptions:
        extra = frozenset(
            "." + part.strip().lstrip(".").lower()
            for part in self.extra_var.get().replace(";", ",").split(",")
            if part.strip())
        return search.SearchOptions(
            query=self.query_var.get(),
            mode=self.mode_var.get(),
            case_sensitive=self.case_var.get(),
            whole_word=self.word_var.get(),
            ignore_hyphenation=self.hyphen_var.get(),
            include_subdirs=self.subdir_var.get(),
            skip_hidden=self.hidden_var.get(),
            search_pdf=self.pdf_var.get(),
            search_text=self.text_var.get(),
            search_docx=self.docx_var.get(),
            extra_extensions=extra,
        )

    def _choose_folder(self):
        initial = self.folder_var.get() or os.path.expanduser("~")
        folder = filedialog.askdirectory(title="Ordner zum Durchsuchen wählen",
                                         initialdir=initial)
        if folder:
            self._set_folder(os.path.normpath(folder))

    def _set_folder(self, folder: str):
        self.folder_var.set(folder)
        # Bei langen Pfaden ist das Ende aussagekräftiger als der Anfang.
        self.folder_entry.icursor("end")
        self.after_idle(self.folder_entry.xview_moveto, 1)

    def _start_search(self):
        if self._worker is not None and self._worker.is_alive():
            return
        self._mode_changed()
        entered = self.folder_var.get().strip().strip('"')
        folder = os.path.normpath(entered)
        if not entered or not os.path.isdir(folder):
            self._input_error("Diesen Ordner gibt es nicht. Bitte einen vorhandenen "
                              "Ordner auswählen.", self.folder_entry)
            return
        options = self._options_from_ui()
        if not options.extensions():
            self._input_error("Bitte links mindestens einen Dateityp auswählen.")
            return
        try:
            search.CompiledQuery(options)
        except search.SearchError as exc:
            self._input_error(str(exc), self.query_entry)
            return

        self._clear_results()
        self._root_folder = folder
        self._report = None
        self._cancel.clear()
        self.search_button.configure(state="disabled")
        self.result_actions.grid_remove()
        self.cancel_button.grid()
        self.progress.start()
        self.list.set_message("")
        self._set_status("Suche läuft", "Dateien werden gesucht…")

        def on_progress(done, total, _path):
            self._queue.put(("progress", done, total))

        def on_result(result):
            self._queue.put(("result", result))

        def run():
            try:
                report = search.scan(folder, options,
                                     on_progress=on_progress,
                                     on_result=on_result,
                                     cancel=self._cancel,
                                     max_workers=min(8, os.cpu_count() or 4))
                self._queue.put(("done", report))
            except search.SearchError as exc:
                self._queue.put(("fatal", str(exc)))
            except Exception as exc:
                self._queue.put(("fatal", f"Unerwarteter Fehler: {exc!r}"))

        self._worker = threading.Thread(target=run, daemon=True)
        self._worker.start()

    def _cancel_search(self):
        if self._worker is not None and self._worker.is_alive():
            self._cancel.set()
            self._set_status("Suche läuft", "Wird abgebrochen…")

    def _set_status(self, title: str, summary: str):
        self.title_var.set(title)
        self._summary = summary
        self._end_flash()

    def _clear_results(self):
        self.list.clear()
        self._row_count = 0
        self._hidden_rows = 0
        self._show_detail()

    def _poll_queue(self):
        try:
            for _ in range(500):
                kind, *payload = self._queue.get_nowait()
                if kind == "result":
                    self._add_result(payload[0])
                elif kind == "progress":
                    done, total = payload
                    self.progress.set(done / max(total, 1))
                    if not self._cancel.is_set():
                        self._set_status("Suche läuft",
                                         f"{done} von {total} Dateien durchsucht")
                elif kind == "done":
                    self._finish(payload[0])
                elif kind == "fatal":
                    self._finish(None, error=payload[0])
        except queue.Empty:
            pass
        self.list.refresh()
        self.after(POLL_INTERVAL_MS, self._poll_queue)

    def _add_result(self, result: search.FileResult):
        room = MAX_ROWS - self._row_count
        shown = result.hits[:room]
        self._hidden_rows += len(result.hits) - len(shown)
        if shown:
            self._row_count += len(shown)
            self.list.add(result.path, self._subfolder(result.path), shown)

    def _subfolder(self, path: str) -> str:
        folder = os.path.relpath(os.path.dirname(path), self._root_folder)
        return "" if folder == "." else folder

    def _finish(self, report, error: str | None = None):
        self.progress.stop()
        self.search_button.configure(state="normal")
        self.cancel_button.grid_remove()
        self._worker = None
        if error:
            self._set_status("Suche fehlgeschlagen", "")
            self.list.set_message(error)
            return
        self._report = report
        self.list.refresh()

        seconds = f"{report.seconds:.1f}".replace(".", ",")
        files = "Datei" if report.files_with_hits == 1 else "Dateien"
        title = (f"{report.hit_count} Treffer in {report.files_with_hits} {files}"
                 if report.hit_count else "Keine Treffer")
        summary = f"{report.files_scanned} Dateien in {seconds} s durchsucht"
        if report.cancelled:
            summary = (f"Abgebrochen nach {report.files_scanned} "
                       f"von {report.files_total} Dateien")
        if self._hidden_rows:
            summary += f", Anzeige auf {MAX_ROWS} Zeilen begrenzt"
        self._set_status(title, summary)

        notes = len(report.problems) + len(report.no_text_layer)
        self.notes_button.configure(text=f"Hinweise ({notes})",
                                    state="normal" if notes else "disabled")
        found = "normal" if self._row_count else "disabled"
        self.sort_button.configure(state=found)
        self.export_button.configure(state=found)
        self.result_actions.grid()

        if self._row_count:
            self.list.select_first()
        elif report.cancelled:
            self.list.set_message("Bis zum Abbruch wurde nichts gefunden.")
        elif not report.files_total:
            self.list.set_message("Der Ordner enthält keine passenden Dateien. Links "
                                  "weitere Dateitypen auswählen oder Unterordner "
                                  "einbeziehen.")
        else:
            text = "Tipp: einen kürzeren Begriff oder „Eines der Wörter (ODER)“ versuchen."
            if notes:
                text += (" Einige Dateien waren nicht durchsuchbar, "
                         "siehe „Hinweise“.")
            self.list.set_message(text)

    def _show_detail(self):
        hit = self.list.selected
        visible = str(self.detail_sheet) in map(str, self._paned.panes())
        if hit is None:
            if visible:
                self._paned.forget(self.detail_sheet)
            return
        if not visible:
            self._paned.add(self.detail_sheet, stretch="never",
                            minsize=self.theme.px(120), height=self.theme.px(210))
        self.detail_title.configure(
            text=f"{hit.location_label} in {os.path.basename(hit.path)}")
        shown = len(hit.snippets)
        info = os.path.dirname(hit.path)
        if hit.count > shown:
            info = f"{hit.count} Treffer, die ersten {shown} Fundstellen. {info}"
        self.detail_info.configure(text=info)
        self.browser_button.configure(
            state="normal" if hit.kind == "page" else "disabled")

        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        for snippet in hit.snippets:
            start, end = snippet.highlight_start, snippet.highlight_end
            self.detail.insert("end", snippet.text[:start], "",
                               snippet.text[start:end], "hl",
                               snippet.text[end:] + "\n", "")
        self.detail.delete("end-1c")
        self.detail.configure(state="disabled")

    def _show_context_menu(self, x: int, y: int):
        hit = self.list.selected
        self._menu.entryconfigure(
            "PDF im Browser auf Seite öffnen",
            state="normal" if hit.kind == "page" else "disabled")
        self._menu.tk_popup(x, y)

    # --- Aktionen ---------------------------------------------------------

    def _open_selected(self):
        hit = self.list.selected
        if hit is None:
            return
        try:
            os.startfile(hit.path)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Datei konnte nicht geöffnet werden:\n{exc}")

    def _open_in_browser(self):
        hit = self.list.selected
        if hit is None or hit.kind != "page":
            return
        url = "file:///" + urllib.parse.quote(hit.path.replace("\\", "/"))
        webbrowser.open(f"{url}#page={hit.number}")

    def _show_in_explorer(self):
        hit = self.list.selected
        if hit is None:
            return
        subprocess.Popen(f'explorer /select,"{os.path.normpath(hit.path)}"')

    def _copy_path(self):
        hit = self.list.selected
        if hit is None:
            return
        self.clipboard_clear()
        self.clipboard_append(hit.path)
        self._flash_status("Pfad kopiert: " + hit.path)

    def _export_csv(self):
        if not self._row_count:
            return
        target = filedialog.asksaveasfilename(
            title="Ergebnisliste speichern",
            defaultextension=".csv",
            initialfile="Suchergebnisse.csv",
            filetypes=[("CSV-Datei", "*.csv"), ("Alle Dateien", "*.*")])
        if not target:
            return
        try:
            with open(target, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle, delimiter=";")
                writer.writerow(["Datei", "Fundort", "Treffer",
                                 "Textstelle", "Vollständiger Pfad"])
                for hit in self.list.hits():
                    preview = hit.snippets[0].text if hit.snippets else ""
                    if len(preview) > 200:
                        preview = preview[:200] + "…"
                    writer.writerow([
                        os.path.basename(hit.path), hit.location_label, hit.count,
                        preview, hit.path])
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Export fehlgeschlagen:\n{exc}")
            return
        self._flash_status("Ergebnisliste gespeichert: " + target)

    def _show_notes(self):
        report = self._report
        if report is None:
            return
        window = tk.Toplevel(self)
        window.title(f"{APP_NAME} – Hinweise")
        px = self.theme.px
        window.configure(background=th.SHEET)
        window.geometry(f"{px(760)}x{px(420)}")
        window.transient(self)
        window.bind("<Escape>", lambda _e: window.destroy())
        text = tk.Text(window, wrap="word", font=self.theme.text, relief="flat",
                       borderwidth=0, highlightthickness=0, background=th.SHEET,
                       foreground=th.INK, padx=px(20), pady=px(16), spacing3=px(3))
        scroll = ttk.Scrollbar(window, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.tag_configure("head", font=self.theme.strong, spacing3=px(6))
        text.tag_configure("dim", foreground=th.MUTED)
        if report.no_text_layer:
            text.insert("end", "PDFs ohne durchsuchbaren Text "
                               "(vermutlich eingescannt, OCR nötig)\n", "head")
            for path in report.no_text_layer:
                text.insert("end", f"{path}\n")
            text.insert("end", "\n")
        if report.problems:
            text.insert("end", "Übersprungene oder fehlerhafte Dateien\n", "head")
            for path, reason in report.problems:
                text.insert("end", f"{path}\n", "", f"{reason}\n", "dim")
        text.configure(state="disabled")


def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
