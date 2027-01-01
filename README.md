# Bildsortierer

Windows-Programm für heruntergeladene Website-Bilder und -Videos: Es durchsucht einen Ordner, erkennt, welche Datei das **Original** und welche eine **Vorschau** ist, und setzt ein Präfix vor den Dateinamen. Videos sortiert es auf Wunsch nach Länge in Unterordner.

![Bildsortierer](docs/fenster.png)

| Vorher | Nachher |
| --- | --- |
| `strand.jpg` (3000 × 2000) | `original_strand.jpg` |
| `strand-300x200.jpg` | `vorschau_strand-300x200.jpg` |
| `thumbs/x8f3a.jpg` | `thumbs/vorschau_x8f3a.jpg` |
| `film.mp4` (1920 × 1080, 3:20 min) | `1-5 Minuten/original_film.mp4` |
| `film-360p.webm` | `1-5 Minuten/vorschau_film-360p.webm` |
| `film-poster.jpg` | `1-5 Minuten/vorschau_film-poster.jpg` |

## Installation

`Bildsortierer-Setup-x.y.z.exe` aus dem [neuesten Release](https://github.com/phillhf/bildsortierer/releases/latest) herunterladen und starten. Administratorrechte sind nicht nötig, der Ordner ist frei wählbar (Vorgabe `C:\Tools\Bildsortierer`). Das Setup ist nicht signiert, deshalb kann Windows beim ersten Start warnen.

**Aktualisieren:** Beim Start sucht das Programm auf GitHub nach einer neuen Version, oben rechts erscheint dann **Jetzt aktualisieren**. Version 1.0.0 kann das noch nicht, dort einmal das neue Setup starten. Einstellungen bleiben erhalten.

**Deinstallieren:** über „Installierte Apps“ in Windows oder den Eintrag im Startmenü. Bilder und Videos werden dabei nie angefasst.

## Benutzung

1. Ordner wählen, Unterordner werden mit durchsucht.
2. Bei Bedarf die Präfixe und die Längenstufen für Videos ändern.
3. **Prüfen** klicken. Die Liste zeigt jedes Original mit seinen Vorschauen, rechts sind beide zu sehen.
4. **Dateien ändern** klicken. Erst jetzt wird etwas geändert.

**Rückgängig machen** gibt den Dateien ihre alten Namen und Plätze zurück. Dafür liegt im Ordner die Datei `umbenennung_protokoll.csv`.

## Videos nach Länge

- Vorgabe sind die Ordner `0-60 Sekunden`, `1-5 Minuten`, `5-20 Minuten` und `über 20 Minuten`, angelegt im gewählten Ordner. Andere Stufen gibst du als Obergrenzen ein, etwa `30 s, 2 min, 1 h`. Ohne Haken bleiben die Videos, wo sie sind.
- Es zählt die Länge des Originals. Seine Vorschauen und Standbilder kommen in denselben Ordner, auch ein kurzer Ausschnitt aus einem langen Video.
- Videos ohne Gegenstück werden auch einsortiert, aber ohne Präfix. Bilder, die zu keinem Video gehören, bleiben an ihrem Platz.
- Videos aus Unterordnern landen ebenfalls in diesen Ordnern. Gibt es einen Namen dort schon, wird ` (2)` angehängt.

## So wird erkannt

### Bilder

- Verglichen wird der Bildinhalt. Vorschaubilder mit anderem Namen, in anderen Ordnern oder mittig zugeschnitten werden deshalb auch gefunden. Der Dateiname (`-300x200`, `thumb_` …) hilft zusätzlich.
- Das größte Bild einer Gruppe ist das Original, alle kleineren Fassungen sind Vorschaubilder.
- Bei fast gleichen Aufnahmen, etwa Serienbildern, kann ein Vorschaubild dem falschen Original zugeordnet werden.

### Videos

- **Kleinere Fassung:** gleiche Länge, geringere Auflösung und derselbe Inhalt an zwölf Stellen. Name, Format und Bildrate dürfen abweichen.
- **Gekürzte Fassung:** Ausschnitt oder Zusammenschnitt eines längeren Videos. Damit nicht zwei eigenständige Videos verwechselt werden, muss die Auflösung kleiner sein oder der Name passen (`film_teaser.mp4` zu `film.mp4`).
- Gleich große und gleich lange Fassungen in verschiedener Qualität werden nicht unterschieden.
- **Standbild:** ein Bild, das so im Video vorkommt, gilt als Vorschau des Videos, auch zugeschnitten und mit anderem Namen. Mit aufgemaltem Abspielknopf muss der Name passen (`film_thumb.jpg` zu `film.mp4`). Bilder, die größer als das Video sind, bleiben Originale.
- Lange Videos müssen für die Suche nach Ausschnitten und Standbildern einmal ganz gelesen werden, das kann dauern.

### Allgemein

- Bilder ohne Gegenstück und nicht lesbare Dateien bleiben unverändert und werden aufgelistet.
- Vorhandene Dateien werden nie überschrieben.

Formate: JPG, PNG, GIF, WebP, BMP, TIFF, AVIF sowie MP4, M4V, MOV, WebM, MKV, AVI, WMV, FLV, MPG, OGV, 3GP. Alles läuft auf dem eigenen Rechner, Dateien werden nie übertragen. Ins Internet geht nur die Suche nach Updates auf GitHub.

## Entwicklung

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt pyinstaller
python app.py
python -m unittest discover -s tests
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

| Pfad | Inhalt |
| --- | --- |
| `bildsortierer/kern.py` | Bilder erkennen, Umbenennen, Rückgängig |
| `bildsortierer/video.py` | Videos vergleichen (OpenCV) |
| `bildsortierer/updater.py` | Update über GitHub |
| `bildsortierer/gui.py` | Fenster |
| `installer/` | PyInstaller- und Inno-Setup-Bau |

Für ein Release `__version__` in `bildsortierer/__init__.py` und `docs/release-notes.md` anpassen, pushen und den Tag `vX.Y.Z` setzen. GitHub Actions baut, prüft und veröffentlicht das Setup.
