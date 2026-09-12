from __future__ import annotations

import html
import os
import re
import stat
import time
import zipfile
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Iterator, List, Optional, Tuple

try:
    import fitz
except ImportError:
    fitz = None

PDF_EXTENSIONS = frozenset({".pdf"})
DOCX_EXTENSIONS = frozenset({".docx"})
TEXT_EXTENSIONS = frozenset({
    ".txt", ".text", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv",
    ".json", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml",
    ".html", ".htm", ".tex", ".srt", ".vtt",
    ".py", ".js", ".ts", ".java", ".c", ".h", ".cpp", ".cs", ".sql",
    ".bat", ".cmd", ".ps1", ".sh",
})

MODE_PHRASE = "phrase"
MODE_ALL = "all"
MODE_ANY = "any"
MODE_REGEX = "regex"

ALWAYS_SKIP_DIRS = {"$recycle.bin", "system volume information", "__pycache__"}

MAX_SNIPPETS_PER_HIT = 8
SNIPPET_CONTEXT = 80


class SearchError(Exception):
    pass


@dataclass(frozen=True)
class SearchOptions:
    query: str
    mode: str = MODE_PHRASE
    case_sensitive: bool = False
    whole_word: bool = False
    ignore_hyphenation: bool = True
    include_subdirs: bool = True
    skip_hidden: bool = True
    search_pdf: bool = True
    search_text: bool = True
    search_docx: bool = True
    extra_extensions: frozenset = frozenset()
    max_file_mb: float = 250.0

    def extensions(self) -> frozenset:
        exts = set(self.extra_extensions)
        if self.search_pdf:
            exts |= PDF_EXTENSIONS
        if self.search_text:
            exts |= TEXT_EXTENSIONS
        if self.search_docx:
            exts |= DOCX_EXTENSIONS
        return frozenset(exts)


@dataclass
class Snippet:
    text: str
    highlight_start: int
    highlight_end: int


@dataclass
class Hit:
    path: str
    kind: str
    number: int
    count: int
    snippets: List[Snippet] = field(default_factory=list)

    @property
    def location_label(self) -> str:
        prefix = {"page": "Seite", "line": "Zeile", "para": "Absatz"}[self.kind]
        return f"{prefix} {self.number}"


@dataclass
class FileResult:
    path: str
    hits: List[Hit] = field(default_factory=list)
    error: Optional[str] = None
    no_text_layer: bool = False


@dataclass
class ScanReport:
    files_total: int = 0
    files_scanned: int = 0
    files_with_hits: int = 0
    hit_count: int = 0
    problems: List[Tuple[str, str]] = field(default_factory=list)
    no_text_layer: List[str] = field(default_factory=list)
    cancelled: bool = False
    seconds: float = 0.0


def _word_pattern(word: str, ignore_hyphenation: bool) -> str:
    if not ignore_hyphenation:
        return re.escape(word)
    joiner = "(?:­|-[ \\t]*\\r?\\n[ \\t]*)?"
    return joiner.join(re.escape(ch) for ch in word)


def _phrase_pattern(phrase: str, ignore_hyphenation: bool) -> str:
    words = phrase.split()
    return r"\s+".join(_word_pattern(w, ignore_hyphenation) for w in words)


class CompiledQuery:

    def __init__(self, options: SearchOptions):
        query = options.query.strip()
        if not query:
            raise SearchError("Bitte einen Suchbegriff eingeben.")
        self.mode = options.mode
        flags = re.UNICODE
        if not options.case_sensitive:
            flags |= re.IGNORECASE

        if options.mode == MODE_REGEX:
            raw_patterns = [query]
        elif options.mode == MODE_PHRASE:
            raw_patterns = [_phrase_pattern(query, options.ignore_hyphenation)]
        else:
            raw_patterns = [_word_pattern(w, options.ignore_hyphenation)
                            for w in query.split()]
        if options.whole_word and options.mode != MODE_REGEX:
            raw_patterns = [rf"(?<!\w){p}(?!\w)" for p in raw_patterns]

        try:
            self.patterns = [re.compile(p, flags) for p in raw_patterns]
        except re.error as exc:
            raise SearchError(f"Ungueltiger regulaerer Ausdruck: {exc}") from exc

    def find(self, text: str) -> List[Tuple[int, int]]:
        spans: List[Tuple[int, int]] = []
        for pattern in self.patterns:
            found = [(m.start(), m.end()) for m in pattern.finditer(text)
                     if m.end() > m.start()]
            if not found and self.mode == MODE_ALL:
                return []
            spans.extend(found)
        spans.sort()
        return spans


@dataclass
class Unit:
    number: int
    kind: str
    text: str


def _read_text_file(path: str) -> str:
    with open(path, "rb") as handle:
        raw = handle.read()
    if b"\x00" in raw[:8192]:
        raise SearchError("Binaerdatei uebersprungen")
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


_DOCX_TAG = re.compile(r"<[^>]+>")
_DOCX_TEXT = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)


def _read_docx(path: str) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise SearchError(f"DOCX konnte nicht gelesen werden: {exc}") from exc
    xml = xml.replace("<w:br/>", " ").replace("<w:tab/>", " ")
    paragraphs = []
    for para in re.split(r"</w:p>", xml):
        pieces = _DOCX_TEXT.findall(para)
        text = "".join(html.unescape(_DOCX_TAG.sub("", piece)) for piece in pieces)
        paragraphs.append(text)
    while paragraphs and not paragraphs[-1].strip():
        paragraphs.pop()
    return "\n".join(paragraphs)


def _iter_units(path: str, ext: str, cancel) -> Iterator[Unit]:
    if ext in PDF_EXTENSIONS:
        if fitz is None:
            raise SearchError("PyMuPDF ist nicht installiert - PDF nicht durchsuchbar")
        try:
            document = fitz.open(path)
        except Exception as exc:
            raise SearchError(f"PDF konnte nicht geoeffnet werden: {exc}") from exc
        with document:
            if document.needs_pass:
                raise SearchError("PDF ist passwortgeschuetzt")
            for index in range(document.page_count):
                if cancel is not None and cancel.is_set():
                    return
                try:
                    text = document.load_page(index).get_text("text")
                except Exception:
                    text = ""
                yield Unit(index + 1, "page", text)
    elif ext in DOCX_EXTENSIONS:
        yield Unit(0, "para", _read_docx(path))
    else:
        yield Unit(0, "line", _read_text_file(path))


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _make_snippet(text: str, start: int, end: int,
                  lo: int = 0, hi: Optional[int] = None) -> Snippet:
    if hi is None:
        hi = len(text)
    left = max(lo, start - SNIPPET_CONTEXT)
    right = min(hi, end + SNIPPET_CONTEXT)
    before = _normalize(text[left:start])
    matched = _normalize(text[start:end])
    after = _normalize(text[end:right])
    if before and text[start - 1:start].isspace():
        before += " "
    if left > lo:
        before = "…" + before
    if after and text[end:end + 1].isspace():
        after = " " + after
    if right < hi:
        after += "…"
    return Snippet(text=before + matched + after,
                   highlight_start=len(before),
                   highlight_end=len(before) + len(matched))


def _line_starts(text: str) -> List[int]:
    starts = [0]
    position = text.find("\n")
    while position != -1:
        starts.append(position + 1)
        position = text.find("\n", position + 1)
    return starts


def _hits_for_unit(path: str, unit: Unit,
                   spans: List[Tuple[int, int]]) -> List[Hit]:
    if not spans:
        return []
    if unit.kind == "page":
        hit = Hit(path=path, kind="page", number=unit.number, count=len(spans))
        for start, end in spans[:MAX_SNIPPETS_PER_HIT]:
            hit.snippets.append(_make_snippet(unit.text, start, end))
        return [hit]

    starts = _line_starts(unit.text)
    grouped: dict = {}
    for span in spans:
        line_number = bisect_right(starts, span[0])
        grouped.setdefault(line_number, []).append(span)
    hits = []
    for line_number in sorted(grouped):
        line_spans = grouped[line_number]
        lo = starts[line_number - 1]
        hi = (starts[line_number] - 1 if line_number < len(starts)
              else len(unit.text))
        hit = Hit(path=path, kind=unit.kind, number=line_number,
                  count=len(line_spans))
        for start, end in line_spans[:MAX_SNIPPETS_PER_HIT]:
            hit.snippets.append(
                _make_snippet(unit.text, start, min(end, hi), lo, hi))
        hits.append(hit)
    return hits


def search_file(path: str, query: CompiledQuery, options: SearchOptions,
                cancel=None) -> FileResult:
    result = FileResult(path=path)
    ext = os.path.splitext(path)[1].lower()
    try:
        size = os.path.getsize(path)
        if size > options.max_file_mb * 1024 * 1024:
            raise SearchError(
                f"Datei uebersprungen (groesser als {options.max_file_mb:.0f} MB)")
        pages = 0
        pages_with_text = 0
        for unit in _iter_units(path, ext, cancel):
            if cancel is not None and cancel.is_set():
                return result
            if unit.kind == "page":
                pages += 1
                if unit.text.strip():
                    pages_with_text += 1
            result.hits.extend(_hits_for_unit(path, unit, query.find(unit.text)))
        if pages and pages_with_text == 0:
            result.no_text_layer = True
    except SearchError as exc:
        result.error = str(exc)
    except OSError as exc:
        result.error = f"Lesefehler: {exc.strerror or exc}"
    except Exception as exc:
        result.error = f"Unerwarteter Fehler: {exc!r}"
    return result


def _is_hidden(entry_path: str, name: str) -> bool:
    if name.startswith("."):
        return True
    try:
        attributes = os.stat(entry_path, follow_symlinks=False).st_file_attributes
        return bool(attributes & stat.FILE_ATTRIBUTE_HIDDEN)
    except (OSError, AttributeError):
        return False


def collect_files(root: str, options: SearchOptions, cancel=None) -> List[str]:
    extensions = options.extensions()
    found: List[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        if cancel is not None and cancel.is_set():
            break
        kept = []
        for name in dirnames:
            if name.lower() in ALWAYS_SKIP_DIRS:
                continue
            if options.skip_hidden and _is_hidden(os.path.join(dirpath, name), name):
                continue
            kept.append(name)
        dirnames[:] = kept if options.include_subdirs else []
        for name in filenames:
            if os.path.splitext(name)[1].lower() not in extensions:
                continue
            full = os.path.join(dirpath, name)
            if options.skip_hidden and _is_hidden(full, name):
                continue
            found.append(full)
    found.sort(key=str.lower)
    return found


def scan(root: str, options: SearchOptions,
         on_progress: Optional[Callable[[int, int, str], None]] = None,
         on_result: Optional[Callable[[FileResult], None]] = None,
         cancel=None, max_workers: int = 6) -> ScanReport:
    started = time.monotonic()
    report = ScanReport()
    query = CompiledQuery(options)
    files = collect_files(root, options, cancel)
    report.files_total = len(files)

    def worker(path: str) -> FileResult:
        if cancel is not None and cancel.is_set():
            return FileResult(path=path)
        return search_file(path, query, options, cancel)

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {pool.submit(worker, path): path for path in files}
        for future in as_completed(futures):
            path = futures[future]
            result = future.result()
            report.files_scanned += 1
            if result.error:
                report.problems.append((path, result.error))
            if result.no_text_layer:
                report.no_text_layer.append(path)
            if result.hits:
                report.files_with_hits += 1
                report.hit_count += sum(h.count for h in result.hits)
            if on_result is not None and (result.hits or result.error
                                          or result.no_text_layer):
                on_result(result)
            if on_progress is not None:
                on_progress(report.files_scanned, report.files_total, path)
    report.cancelled = bool(cancel is not None and cancel.is_set())
    report.seconds = time.monotonic() - started
    return report
