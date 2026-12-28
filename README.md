<div align="center">

<img src="docs/logo.png" width="112" alt="Logo von PDFSuche: ein Blatt mit gelb markierter Textzeile">

# PDFSuche

**Findet ein Stichwort in allen PDFs eines Ordners und zeigt, auf welcher Seite es steht.**

[![Download](https://img.shields.io/badge/Download-PDFSuche.exe-2541b2?style=for-the-badge)](https://github.com/NoobKeksTV/PDFSearch/releases/latest/download/PDFSuche.exe)

![Windows 10 und 11](https://img.shields.io/badge/Windows-10%20%7C%2011-556078)
![Portabel](https://img.shields.io/badge/Installation-nicht%20n%C3%B6tig-556078)
![Python ab 3.9](https://img.shields.io/badge/Python-ab%203.9-556078)

[Funktionen](#funktionen) | [Loslegen](#loslegen) | [Suchmodi](#suchmodi) | [Selbst bauen](#selbst-bauen) | [Alle Versionen](https://github.com/NoobKeksTV/PDFSearch/releases)

<img src="docs/screenshot.png" alt="PDFSuche mit Treffern für „Rechnung“, nach Datei gruppiert und gelb markiert">

</div>

## Funktionen

- **Durchsucht ganze Ordner** samt Unterordnern: PDF, Word (`.docx`) und Textdateien.
- **Nennt die genaue Stelle:** Seite im PDF, Absatz in Word, Zeile in Textdateien.
- **Treffer auf einen Blick:** nach Datei gruppiert, der Suchbegriff steht immer an derselben Stelle.
- **Springt zur Seite:** öffnet das PDF im Browser direkt auf der Trefferseite.
- **Vier Suchmodi:** genaue Wortgruppe, alle Wörter, eines der Wörter, regulärer Ausdruck.
- **Findet getrennte Wörter:** „Rech-⏎nung“ am Zeilenende zählt als „Rechnung“.
- **CSV-Export** für Excel.
- **Bleibt auf deinem PC:** Die Suche läuft vollständig lokal, es werden keine Dateien hochgeladen.

## So sieht das aus

<div align="center">
<img src="docs/demo.gif" alt="Animation: Suchbegriff eintippen, Treffer durchgehen, sortieren und Suchmodus wechseln">
</div>

## Loslegen

1. [**PDFSuche.exe herunterladen**](https://github.com/NoobKeksTV/PDFSearch/releases/latest/download/PDFSuche.exe) und starten, auch direkt vom USB-Stick.
2. Suchbegriff eingeben und Ordner auswählen.
3. **Suchen** klicken oder Enter drücken.

> [!NOTE]
> Die EXE ist nicht signiert. Zeigt Windows beim ersten Start „Der Computer wurde
> durch Windows geschützt“, geht es über **Weitere Informationen** und
> **Trotzdem ausführen** weiter.

Die Einstellungen merkt sich das Programm in `pdfsuche_einstellungen.json` neben der EXE.

### Bedienung

| Aktion | So geht es |
| --- | --- |
| Alle Fundstellen einer Zeile sehen | Zeile anklicken |
| Datei öffnen | Doppelklick oder Enter |
| PDF auf der Trefferseite öffnen | **Seite im Browser öffnen** |
| Weitere Aktionen, z. B. Pfad kopieren | Rechtsklick |
| Durch die Treffer gehen | Pfeiltasten, Bild auf/ab, Pos1, Ende |
| Laufende Suche abbrechen | Esc |
| Übersprungene Dateien ansehen | **Hinweise** |

## Suchmodi

| Modus | Findet | Beispiel |
| --- | --- | --- |
| **Wortgruppe (genau)** | die Wörter genau in dieser Reihenfolge | `kleine Rechnung` |
| **Alle Wörter (UND)** | Seiten, auf denen alle Wörter stehen | `Rechnung 2024` |
| **Eines der Wörter (ODER)** | jede Stelle mit einem der Wörter | `Aufzug Fahrstuhl Lift` |
| **Regulärer Ausdruck** | ein Muster | `\b\d{5}\b` |

<div align="center">
<img src="docs/suchmodi.png" width="820" alt="Suche nach „Mieter“ oder „Kundennummer“ im Modus „Eines der Wörter“">
</div>

<details>
<summary><b>Alle Modi und Optionen im Detail</b></summary>

### Wortgruppe (genau)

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

</details>

## Dateitypen

| Typ | Endungen | Fundort |
| --- | --- | --- |
| PDF | `.pdf` | Seite |
| Word | `.docx` | Absatz |
| Text | `.txt`, `.md`, `.csv`, `.log`, `.json`, `.xml`, `.html`, Quellcode u. v. m. | Zeile |

Weitere Endungen lassen sich im Programm ergänzen und werden als Text gelesen.

> [!IMPORTANT]
> Eingescannte PDFs ohne Textebene bestehen nur aus Bildern und lassen sich ohne
> OCR nicht durchsuchen. PDFSuche erkennt sie und listet sie unter **Hinweise** auf.

## Selbst bauen

Voraussetzung ist Python ab 3.9.

```bat
git clone https://github.com/NoobKeksTV/PDFSearch.git
cd PDFSearch
build.bat
```

Danach liegt das Programm in `dist\PDFSuche.exe`. Ohne Build starten:

```bat
pip install -r requirements.txt
python PDFSuche.py
```

### Neue Version veröffentlichen

GitHub baut die EXE selbst und hängt sie an den Release. Dafür die Versionsnummer in
`pdfsuche/__init__.py` erhöhen, committen und einen passenden Tag pushen:

```bat
git tag v1.2.0
git push origin main v1.2.0
```

Der Download-Link oben zeigt danach automatisch auf die neue Version.

<details>
<summary><b>Projektaufbau</b></summary>

```
PDFSuche.py            Startpunkt (auch PyInstaller-Einstieg)
pdfsuche/search.py     Suchlogik ohne Oberfläche
pdfsuche/gui.py        Hauptfenster (Tkinter)
pdfsuche/results.py    Trefferliste
pdfsuche/theme.py      Farben, Schriften, gezeichnete Bedienelemente
PDFSuche.ico           Programmsymbol der EXE
docs/                  Bilder für diese README
build.bat / build.ps1  Portable EXE bauen
.github/               Automatischer Windows-Build und Release-Texte
```

</details>

## Lizenz-Hinweis

© Lars Hölker. Die PDF-Textextraktion nutzt [PyMuPDF](https://pymupdf.readthedocs.io/)
(AGPL oder kommerzielle Lizenz von Artifex).
