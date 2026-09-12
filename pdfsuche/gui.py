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
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import APP_NAME, COPYRIGHT, GITHUB_URL, __version__
from . import search

SETTINGS_FILE = "pdfsuche_einstellungen.json"
MAX_TREE_ROWS = 5000
POLL_INTERVAL_MS = 80

MODE_LABELS = [
    ("Wortgruppe (genau)", search.MODE_PHRASE),
    ("Alle Wörter (UND)", search.MODE_ALL),
    ("Eines der Wörter (ODER)", search.MODE_ANY),
    ("Regulärer Ausdruck", search.MODE_REGEX),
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
        self.minsize(860, 560)
        self.geometry("1080x680")

        self._queue: "queue.Queue" = queue.Queue()
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._row_hits: dict[str, search.Hit] = {}
        self._report: search.ScanReport | None = None
        self._root_folder = ""
        self._hidden_rows = 0
        self._sort_state: dict[str, bool] = {}

        self._setup_style()
        self._build_ui()
        self._load_settings()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(POLL_INTERVAL_MS, self._poll_queue)

    def _setup_style(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(name).configure(family="Segoe UI", size=10)
            except tk.TclError:
                pass
        style.configure("Treeview", rowheight=24)
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        top.columnconfigure(1, weight=1)

        ttk.Label(top, text="Ordner:").grid(row=0, column=0, sticky="w")
        self.folder_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder_var).grid(
            row=0, column=1, sticky="ew", padx=(6, 6))
        ttk.Button(top, text="Durchsuchen…", command=self._choose_folder).grid(
            row=0, column=2, sticky="ew")

        ttk.Label(top, text="Suchbegriff:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.query_var = tk.StringVar()
        self.query_entry = ttk.Entry(top, textvariable=self.query_var)
        self.query_entry.grid(row=1, column=1, sticky="ew", padx=(6, 6), pady=(6, 0))
        self.query_entry.bind("<Return>", lambda _e: self._start_search())
        self.mode_var = tk.StringVar(value=MODE_LABELS[0][0])
        self.mode_box = ttk.Combobox(top, textvariable=self.mode_var, state="readonly",
                                     values=[label for label, _ in MODE_LABELS], width=22)
        self.mode_box.grid(row=1, column=2, sticky="ew", pady=(6, 0))

        opts = ttk.Frame(top)
        opts.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.case_var = tk.BooleanVar(value=False)
        self.word_var = tk.BooleanVar(value=False)
        self.hyphen_var = tk.BooleanVar(value=True)
        self.subdir_var = tk.BooleanVar(value=True)
        self.hidden_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Groß-/Kleinschreibung beachten",
                        variable=self.case_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Nur ganze Wörter",
                        variable=self.word_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Worttrennung am Zeilenende überbrücken",
                        variable=self.hyphen_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Unterordner einbeziehen",
                        variable=self.subdir_var).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Versteckte Ordner/Dateien überspringen",
                        variable=self.hidden_var).pack(side="left")

        types = ttk.Frame(top)
        types.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Label(types, text="Dateitypen:").pack(side="left", padx=(0, 8))
        self.pdf_var = tk.BooleanVar(value=True)
        self.text_var = tk.BooleanVar(value=True)
        self.docx_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(types, text="PDF", variable=self.pdf_var).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(types, text="Text (.txt, .md, .csv, .log, …)",
                        variable=self.text_var).pack(side="left", padx=(0, 10))
        ttk.Checkbutton(types, text="Word (.docx)", variable=self.docx_var).pack(
            side="left", padx=(0, 14))
        ttk.Label(types, text="Weitere Endungen:").pack(side="left", padx=(0, 6))
        self.extra_var = tk.StringVar()
        extra_entry = ttk.Entry(types, textvariable=self.extra_var, width=22)
        extra_entry.pack(side="left")
        ttk.Label(types, text="(z. B.  nfo, dat)", foreground="#777777").pack(
            side="left", padx=(6, 0))

        actions = ttk.Frame(top)
        actions.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 2))
        actions.columnconfigure(3, weight=1)
        self.search_button = ttk.Button(actions, text="  Suchen  ",
                                        style="Accent.TButton",
                                        command=self._start_search)
        self.search_button.grid(row=0, column=0, padx=(0, 6))
        self.cancel_button = ttk.Button(actions, text="Abbrechen", state="disabled",
                                        command=self._cancel_search)
        self.cancel_button.grid(row=0, column=1, padx=(0, 6))
        self.export_button = ttk.Button(actions, text="Als CSV exportieren…",
                                        state="disabled", command=self._export_csv)
        self.export_button.grid(row=0, column=2, padx=(0, 12))
        self.progress = ttk.Progressbar(actions, mode="determinate")
        self.progress.grid(row=0, column=3, sticky="ew")

        paned = ttk.PanedWindow(self, orient="vertical")
        paned.pack(fill="both", expand=True, padx=8, pady=(2, 0))

        tree_frame = ttk.Frame(paned)
        columns = ("file", "location", "count", "preview", "folder")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings",
                                 selectmode="browse")
        headings = [("file", "Datei", 230), ("location", "Fundort", 90),
                    ("count", "Treffer", 60), ("preview", "Textstelle", 430),
                    ("folder", "Unterordner", 200)]
        for key, label, width in headings:
            self.tree.heading(key, text=label,
                              command=lambda k=key: self._sort_rows(k))
            stretch = key in ("preview", "folder")
            anchor = "e" if key == "count" else "w"
            self.tree.column(key, width=width, anchor=anchor, stretch=stretch)
        scroll_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        paned.add(tree_frame, weight=3)

        detail_frame = ttk.LabelFrame(paned, text="Fundstellen der ausgewählten Zeile")
        self.detail = tk.Text(detail_frame, height=7, wrap="word", state="disabled",
                              font=("Segoe UI", 10), relief="flat",
                              background=self.cget("background"))
        detail_scroll = ttk.Scrollbar(detail_frame, orient="vertical",
                                      command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=4)
        detail_scroll.pack(side="right", fill="y")
        self.detail.tag_configure("hl", background="#ffe58a", foreground="#000000")
        self.detail.tag_configure("head", font=("Segoe UI", 10, "bold"))
        self.detail.tag_configure("dim", foreground="#666666")
        paned.add(detail_frame, weight=1)

        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_detail())
        self.tree.bind("<Double-1>", lambda _e: self._open_selected())
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.bind("<Escape>", lambda _e: self._cancel_search())

        self._menu = tk.Menu(self, tearoff=0)
        self._menu.add_command(label="Datei öffnen", command=self._open_selected)
        self._menu.add_command(label="PDF im Browser auf Seite öffnen",
                               command=self._open_in_browser)
        self._menu.add_command(label="Im Explorer anzeigen", command=self._show_in_explorer)
        self._menu.add_separator()
        self._menu.add_command(label="Pfad kopieren", command=self._copy_path)

        status_bar = ttk.Frame(self)
        status_bar.pack(fill="x", padx=8, pady=(4, 6))
        self.status_var = tk.StringVar(value="Bereit.")
        ttk.Label(status_bar, textvariable=self.status_var, anchor="w").pack(
            side="left", fill="x", expand=True)
        self.about_link = ttk.Label(status_bar,
                                    text=f"{COPYRIGHT} · Version {__version__}",
                                    foreground="#1a6fb5", cursor="hand2",
                                    font=("Segoe UI", 9))
        self.about_link.pack(side="right", padx=(12, 0))
        self.about_link.bind("<Button-1>", lambda _e: webbrowser.open(GITHUB_URL))
        self.about_link.bind(
            "<Enter>", lambda _e: self.about_link.configure(
                foreground="#0d4f85", font=("Segoe UI", 9, "underline")))
        self.about_link.bind(
            "<Leave>", lambda _e: self.about_link.configure(
                foreground="#1a6fb5", font=("Segoe UI", 9)))
        self.notes_button = ttk.Button(status_bar, text="Hinweise", state="disabled",
                                       command=self._show_notes)
        self.notes_button.pack(side="right")

    def _load_settings(self):
        try:
            with open(_settings_path(), "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return
        self.folder_var.set(data.get("folder", ""))
        self.query_var.set(data.get("query", ""))
        for label, mode in MODE_LABELS:
            if mode == data.get("mode"):
                self.mode_var.set(label)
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
            "mode": self._selected_mode(),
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

    def _selected_mode(self) -> str:
        for label, mode in MODE_LABELS:
            if label == self.mode_var.get():
                return mode
        return search.MODE_PHRASE

    def _options_from_ui(self) -> search.SearchOptions:
        extra = frozenset(
            "." + part.strip().lstrip(".").lower()
            for part in self.extra_var.get().replace(";", ",").split(",")
            if part.strip())
        return search.SearchOptions(
            query=self.query_var.get(),
            mode=self._selected_mode(),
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
            self.folder_var.set(os.path.normpath(folder))

    def _start_search(self):
        if self._worker is not None and self._worker.is_alive():
            return
        folder = os.path.normpath(self.folder_var.get().strip().strip('"'))
        if not folder or not os.path.isdir(folder):
            messagebox.showerror(APP_NAME, "Bitte einen vorhandenen Ordner auswählen.")
            return
        options = self._options_from_ui()
        if not options.extensions():
            messagebox.showerror(APP_NAME, "Bitte mindestens einen Dateityp auswählen.")
            return
        try:
            search.CompiledQuery(options)
        except search.SearchError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return

        self._clear_results()
        self._root_folder = folder
        self._report = None
        self._cancel.clear()
        self.search_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.export_button.configure(state="disabled")
        self.notes_button.configure(state="disabled", text="Hinweise")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.status_var.set("Dateien werden gesucht…")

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
            self.status_var.set("Wird abgebrochen…")

    def _clear_results(self):
        self.tree.delete(*self.tree.get_children())
        self._row_hits.clear()
        self._hidden_rows = 0
        self._set_detail_text([])

    def _poll_queue(self):
        try:
            for _ in range(500):
                kind, *payload = self._queue.get_nowait()
                if kind == "result":
                    self._add_result(payload[0])
                elif kind == "progress":
                    done, total = payload
                    if str(self.progress.cget("mode")) != "determinate":
                        self.progress.stop()
                        self.progress.configure(mode="determinate")
                    self.progress.configure(maximum=max(total, 1), value=done)
                    self.status_var.set(
                        f"Durchsuche… {done} von {total} Dateien")
                elif kind == "done":
                    self._finish(payload[0])
                elif kind == "fatal":
                    self._finish(None, error=payload[0])
        except queue.Empty:
            pass
        self.after(POLL_INTERVAL_MS, self._poll_queue)

    def _add_result(self, result: search.FileResult):
        for hit in result.hits:
            if len(self._row_hits) >= MAX_TREE_ROWS:
                self._hidden_rows += hit.count
                continue
            preview = hit.snippets[0].text if hit.snippets else ""
            if len(preview) > 200:
                preview = preview[:200] + "…"
            rel_dir = os.path.relpath(os.path.dirname(hit.path), self._root_folder)
            item = self.tree.insert("", "end", values=(
                os.path.basename(hit.path), hit.location_label, hit.count,
                preview, "" if rel_dir == "." else rel_dir))
            self._row_hits[item] = hit

    def _finish(self, report, error: str | None = None):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.search_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self._worker = None
        if error:
            self.status_var.set("Fehler: " + error)
            messagebox.showerror(APP_NAME, error)
            return
        self._report = report
        self.progress.configure(maximum=max(report.files_total, 1),
                                value=report.files_scanned)
        seconds = f"{report.seconds:.1f}".replace(".", ",")
        prefix = "Abgebrochen" if report.cancelled else "Fertig"
        text = (f"{prefix}: {report.hit_count} Treffer in {report.files_with_hits} "
                f"von {report.files_scanned} durchsuchten Dateien ({seconds} s)")
        if self._hidden_rows:
            text += f" – Anzeige auf {MAX_TREE_ROWS} Zeilen begrenzt"
        self.status_var.set(text)
        if self._row_hits:
            self.export_button.configure(state="normal")
        notes = len(report.problems) + len(report.no_text_layer)
        if notes:
            self.notes_button.configure(state="normal", text=f"Hinweise ({notes})")
        if not report.cancelled and not self._row_hits and not notes:
            messagebox.showinfo(APP_NAME, "Keine Treffer gefunden.")

    def _selected_hit(self) -> search.Hit | None:
        selection = self.tree.selection()
        if not selection:
            return None
        return self._row_hits.get(selection[0])

    def _show_detail(self):
        hit = self._selected_hit()
        if hit is None:
            self._set_detail_text([])
            return
        self._set_detail_text([(hit, s) for s in hit.snippets], hit)

    def _set_detail_text(self, entries, hit=None):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if hit is not None:
            self.detail.insert("end", f"{hit.path}  –  {hit.location_label}\n", "head")
            shown = len(entries)
            if hit.count > shown:
                self.detail.insert(
                    "end", f"{hit.count} Treffer, die ersten {shown} Fundstellen:\n",
                    "dim")
            for _hit, snippet in entries:
                start_index = self.detail.index("end-1c")
                self.detail.insert("end", "•  " + snippet.text + "\n")
                row = int(start_index.split(".")[0])
                self.detail.tag_add(
                    "hl",
                    f"{row}.{3 + snippet.highlight_start}",
                    f"{row}.{3 + snippet.highlight_end}")
        self.detail.configure(state="disabled")

    def _sort_rows(self, column: str):
        reverse = self._sort_state.get(column, False)
        self._sort_state = {column: not reverse}

        def key(item):
            hit = self._row_hits[item]
            if column == "file":
                return os.path.basename(hit.path).lower()
            if column == "location":
                return (hit.path.lower(), hit.number)
            if column == "count":
                return hit.count
            if column == "preview":
                return self.tree.set(item, "preview").lower()
            return self.tree.set(item, "folder").lower()

        items = sorted(self.tree.get_children(""), key=key, reverse=reverse)
        for position, item in enumerate(items):
            self.tree.move(item, "", position)

    def _show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            hit = self._row_hits.get(item)
            browser_state = "normal" if hit and hit.kind == "page" else "disabled"
            self._menu.entryconfigure("PDF im Browser auf Seite öffnen",
                                      state=browser_state)
            self._menu.tk_popup(event.x_root, event.y_root)

    def _open_selected(self):
        hit = self._selected_hit()
        if hit is None:
            return
        try:
            os.startfile(hit.path)
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Datei konnte nicht geöffnet werden:\n{exc}")

    def _open_in_browser(self):
        hit = self._selected_hit()
        if hit is None or hit.kind != "page":
            return
        url = "file:///" + urllib.parse.quote(hit.path.replace("\\", "/"))
        webbrowser.open(f"{url}#page={hit.number}")

    def _show_in_explorer(self):
        hit = self._selected_hit()
        if hit is None:
            return
        subprocess.Popen(f'explorer /select,"{os.path.normpath(hit.path)}"')

    def _copy_path(self):
        hit = self._selected_hit()
        if hit is None:
            return
        self.clipboard_clear()
        self.clipboard_append(hit.path)
        self.status_var.set("Pfad kopiert: " + hit.path)

    def _export_csv(self):
        if not self._row_hits:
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
                for item in self.tree.get_children(""):
                    hit = self._row_hits[item]
                    writer.writerow([
                        os.path.basename(hit.path), hit.location_label, hit.count,
                        self.tree.set(item, "preview"), hit.path])
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Export fehlgeschlagen:\n{exc}")
            return
        self.status_var.set("Ergebnisliste gespeichert: " + target)

    def _show_notes(self):
        report = self._report
        if report is None:
            return
        window = tk.Toplevel(self)
        window.title(f"{APP_NAME} – Hinweise")
        window.geometry("760x420")
        window.transient(self)
        text = tk.Text(window, wrap="word", font=("Segoe UI", 10))
        scroll = ttk.Scrollbar(window, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", pady=8)
        text.tag_configure("head", font=("Segoe UI", 10, "bold"))
        if report.no_text_layer:
            text.insert("end", "PDFs ohne durchsuchbaren Text "
                               "(vermutlich eingescannt, OCR nötig):\n", "head")
            for path in report.no_text_layer:
                text.insert("end", f"  • {path}\n")
            text.insert("end", "\n")
        if report.problems:
            text.insert("end", "Übersprungene oder fehlerhafte Dateien:\n", "head")
            for path, reason in report.problems:
                text.insert("end", f"  • {path}\n      {reason}\n")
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
