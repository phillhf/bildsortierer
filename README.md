# Bildsortierer

Windows-Programm für heruntergeladene Website-Bilder: Es durchsucht einen Ordner, erkennt, welches Bild das **Original** und welches ein **Vorschaubild** ist, und setzt ein Präfix vor den Dateinamen.

![Bildsortierer](docs/fenster.png)

| Vorher | Nachher |
| --- | --- |
| `strand.jpg` (3000 × 2000) | `original_strand.jpg` |
| `strand-300x200.jpg` | `vorschau_strand-300x200.jpg` |
| `thumbs/x8f3a.jpg` | `thumbs/vorschau_x8f3a.jpg` |

## Installation

`Bildsortierer-Setup-x.y.z.exe` aus dem [neuesten Release](https://github.com/phillhf/bildsortierer/releases/latest) herunterladen und starten. Administratorrechte sind nicht nötig, der Ordner ist frei wählbar (Vorgabe `C:\Tools\Bildsortierer`). Das Setup ist nicht signiert, deshalb kann Windows beim ersten Start warnen.

**Aktualisieren:** das neue Setup starten, Einstellungen bleiben erhalten.

**Deinstallieren:** über „Installierte Apps“ in Windows oder den Eintrag im Startmenü. Bilder werden dabei nie angefasst.

## Benutzung

1. Bilderordner wählen, Unterordner werden mit durchsucht.
2. Bei Bedarf die Präfixe ändern.
3. **Bilder prüfen** klicken. Die Liste zeigt jedes Original mit seinen Vorschaubildern, rechts sind beide Bilder zu sehen.
4. **Dateien umbenennen** klicken. Erst jetzt wird etwas geändert.

**Rückgängig machen** gibt den Dateien ihre alten Namen zurück. Dafür liegt im Bilderordner die Datei `umbenennung_protokoll.csv`.

## So wird erkannt

- Verglichen wird der Bildinhalt. Vorschaubilder mit anderem Namen, in anderen Ordnern oder mittig zugeschnitten werden deshalb auch gefunden. Der Dateiname (`-300x200`, `thumb_` …) hilft zusätzlich.
- Das größte Bild einer Gruppe ist das Original, alle kleineren Fassungen sind Vorschaubilder.
- Bilder ohne Gegenstück und nicht lesbare Dateien bleiben unverändert und werden aufgelistet.
- Vorhandene Dateien werden nie überschrieben.
- Bei fast gleichen Aufnahmen, etwa Serienbildern, kann ein Vorschaubild dem falschen Original zugeordnet werden.

Formate: JPG, PNG, GIF, WebP, BMP, TIFF, AVIF. Alles läuft auf dem eigenen Rechner, es werden keine Bilder übertragen.

## Entwicklung

```powershell
python -m pip install -r requirements.txt pyinstaller
python app.py
python -m unittest discover -s tests
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

| Pfad | Inhalt |
| --- | --- |
| `bildsortierer/kern.py` | Erkennen, Umbenennen, Rückgängig |
| `bildsortierer/gui.py` | Fenster |
| `installer/` | PyInstaller- und Inno-Setup-Bau |

Für ein Release `__version__` in `bildsortierer/__init__.py` und `docs/release-notes.md` anpassen, pushen und den Tag `vX.Y.Z` setzen. GitHub Actions baut, prüft und veröffentlicht das Setup.
