# PDFSuche

Portable Windows-Software mit Oberfläche: einen Ordner auswählen, ein Stichwort
eingeben – PDFSuche durchsucht alle Unterordner und listet auf, **in welcher
Datei auf welcher Seite** (bzw. Zeile/Absatz) das Stichwort vorkommt.


## Benutzung

1. `dist\PDFSuche.exe` starten (keine Installation nötig – läuft auch vom
   USB-Stick; Einstellungen werden in `pdfsuche_einstellungen.json` neben der
   EXE gespeichert, sofern der Ort beschreibbar ist).
2. Ordner wählen, Suchbegriff eingeben, **Suchen** (oder Enter).
3. Die Ergebnisse sind nach Datei gruppiert. Jede Zeile zeigt den Fundort
   (Seite/Zeile/Absatz) und die Textstelle; der Suchbegriff steht gelb markiert
   immer an derselben Stelle. Ein Klick auf eine Zeile zeigt unten alle
   Fundstellen.

* **Doppelklick** oder Enter öffnet die Datei. Die Schaltflächen unten (und der
  **Rechtsklick**) bieten außerdem „Seite im Browser öffnen“ (springt direkt
  zur Trefferseite) und „Im Explorer anzeigen“.
* **Sortiert nach** ordnet die Dateien nach Name, Unterordner oder Trefferzahl.
* **Pfeiltasten**, Bild auf/ab, Pos1 und Ende bewegen die Auswahl, **Esc**
  bricht eine laufende Suche ab.
* **CSV exportieren…** speichert die Liste (Semikolon-getrennt, öffnet
  direkt in Excel).
* **Hinweise** zeigt übersprungene Dateien (z. B. passwortgeschützte PDFs)
  und PDFs ohne Textebene.

## Die Suchmodi erklärt

Der Modus (Auswahl unter dem Suchbegriff) bestimmt, **wie** die
Eingabe interpretiert wird.

### Wortgruppe (genau) – der Standard

Die Eingabe wird als **zusammenhängende Phrase in genau dieser Reihenfolge**
gesucht. Ohne die Option „Nur ganze Wörter“ zählen auch Treffer **innerhalb**
längerer Wörter.

Beispiel – Suchbegriff `kleine Rechnung`:

| Text im Dokument | Treffer? | Warum |
| --- | --- | --- |
| „…eine kleine Rechnung über…“ | ✅ | Phrase kommt genau so vor |
| „…eine kleine⏎Rechnung über…“ | ✅ | Zeilenumbruch statt Leerzeichen ist egal (wichtig bei PDF-Fließtext) |
| „…die Rechnung war kleine…“ | ❌ | falsche Reihenfolge |
| „…kleine Nebenkosten-Rechnung…“ | ❌ | ein anderes Wort steht dazwischen |

### Alle Wörter (UND)

Die Eingabe wird an den Leerzeichen in **einzelne Wörter** zerlegt.
**Reihenfolge und Abstand sind egal** – aber es müssen **alle** Wörter im
selben Bereich vorkommen:

* bei **PDFs**: alle auf **derselben Seite**
* bei **Text-/Word-Dateien**: alle irgendwo **in derselben Datei**

Die Ergebnisliste zeigt anschließend jede Stelle, an der eines der Wörter
steht.

Beispiel – Suchbegriff `Rechnung 2024`:

| PDF-Seite enthält | Treffer? |
| --- | --- |
| „Rechnung vom 03.05.2024“ | ✅ beide Wörter auf der Seite |
| „2024 haben wir die Rechnung bezahlt“ | ✅ Reihenfolge egal |
| nur „Rechnung“ (2024 steht auf einer anderen Seite) | ❌ |

### Eines der Wörter (ODER)

Wie UND wird die Eingabe in einzelne Wörter zerlegt, aber **ein einziges
Wort genügt** für einen Treffer. Praktisch für Synonyme und
Schreibvarianten, z. B. `Aufzug Fahrstuhl Lift` oder `Strasse Straße`.

### Regulärer Ausdruck

Für Profis: Die Eingabe ist ein Muster in
[Python-Regex-Syntax](https://docs.python.org/de/3/library/re.html), statt
eines festen Begriffs. Beispiele:

* `Rechnungs?-?[Nn]r\.?\s*\d+` → „Rechnung Nr. 42“, „Rechnungsnr 7“, …
* `\b\d{5}\b` → fünfstellige Zahlen (z. B. Postleitzahlen)
* `2024-\d{2}-\d{2}` → Datumsangaben wie 2024-05-03

Fehlerhafte Ausdrücke werden vor dem Start der Suche gemeldet. In diesem
Modus greifen „Nur ganze Wörter“ und die Trennstrich-Überbrückung **nicht** –
das Muster gilt exakt so, wie es eingegeben wurde. „Groß-/Kleinschreibung
beachten“ wirkt dagegen auch hier.

### Die Zusatzoptionen (Häkchen)

| Option | aus (Standard) | an |
| --- | --- | --- |
| **Groß-/Kleinschreibung beachten** | `rechnung` = `Rechnung` = `RECHNUNG` | nur exakt gleiche Schreibung zählt |
| **Nur ganze Wörter** | `Bau` findet auch `Baustelle` und `Anbau` | `Bau` findet nur das alleinstehende Wort „Bau“ (Wortgrenze = alles außer Buchstaben/Ziffern/`_`, Umlaute zählen als Buchstaben) |
| **Worttrennung am Zeilenende überbrücken** *(standardmäßig an)* | – | findet „Rechnung“ auch, wenn es im PDF als „Rech-⏎nung“ getrennt wurde (auch bedingte Trennstriche) |
| **Unterordner einbeziehen** *(standardmäßig an)* | nur der gewählte Ordner selbst | alle Unterordner werden mit durchsucht |
| **Versteckte Ordner/Dateien überspringen** *(standardmäßig an)* | auch versteckte Elemente durchsuchen | versteckte Ordner/Dateien (z. B. `.git`) werden ausgelassen |

Die ersten drei Häkchen wirken in den Modi Wortgruppe/UND/ODER („Groß-/Klein“
zusätzlich auch bei Regex); die letzten beiden steuern, welche Dateien
überhaupt eingesammelt werden.

## Unterstützte Dateitypen

* **PDF** (`.pdf`) – Fundort ist die Seitennummer
* **Textdateien** (`.txt`, `.md`, `.csv`, `.log`, `.json`, `.xml`, `.html`, Quellcode u. v. m.) – Fundort ist die Zeilennummer
* **Word** (`.docx`) – Fundort ist die Absatznummer
* Weitere Endungen lassen sich im Feld „Weitere Endungen“ ergänzen (werden als Textdateien gelesen)

**Grenze:** Eingescannte PDFs ohne Textebene (reine Bilder) können ohne OCR
nicht durchsucht werden. Solche Dateien werden erkannt und unter „Hinweise“
aufgelistet, damit sie nicht unbemerkt durchrutschen.

## Selbst bauen

Voraussetzung: Python 3.9+ mit `pip`.

```bat
build.bat
```

(oder `powershell -ExecutionPolicy Bypass -File build.ps1`)

Das Ergebnis liegt danach in `dist\PDFSuche.exe`. Zum Entwickeln ohne Build:
`python PDFSuche.py`.

## Projektaufbau

```
PDFSuche.py            Startpunkt (auch PyInstaller-Einstieg)
pdfsuche/search.py     Suchlogik (GUI-frei: Dateien sammeln, Text extrahieren, Treffer finden)
pdfsuche/gui.py        Hauptfenster (Tkinter)
pdfsuche/results.py    Trefferliste
pdfsuche/theme.py      Farben, Schriften, gezeichnete Bedienelemente
PDFSuche.ico           Programmsymbol der EXE
build.bat / build.ps1  Portable EXE bauen
```

Lizenz-Hinweis: Die PDF-Textextraktion nutzt [PyMuPDF](https://pymupdf.readthedocs.io/)
(AGPL bzw. kommerzielle Lizenz von Artifex – für private/interne Nutzung frei).

---

© Lars Hölker · [github.com/NoobKeksTV/PDFSearch](https://github.com/NoobKeksTV/PDFSearch)
