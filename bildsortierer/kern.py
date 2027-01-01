"""Erkennt Vorschauen und Originale von Bildern und Videos am Inhalt und benennt sie um (ohne Oberfläche)."""
import csv
import os
import re
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import video

ENDUNGEN = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".avif"}
PROTOKOLL = "umbenennung_protokoll.csv"
STANDARD_ORIGINAL = "original_"
STANDARD_VORSCHAU = "vorschau_"
STANDARD_STUFEN = "60 s, 5 min, 20 min"

RASTER = 32              # Bilder werden als 32x32 Graustufen verglichen
MAX_KANTE = 0.9          # Vorschau ist höchstens 90 % so breit und hoch wie das Original
MIN_KORRELATION = 0.985  # ohne passenden Dateinamen: Inhalt muss fast gleich sein
MAX_ABWEICHUNG = 8.0     # mittlere Helligkeitsabweichung (0-255)
MIN_KORRELATION_NAME = 0.80  # bei passendem Dateinamen reicht grobe Ähnlichkeit
MIN_KONTRAST = 4.0       # fast einfarbige Bilder nur über den Namen zuordnen

Image.MAX_IMAGE_PIXELS = 500_000_000

GROESSE_IM_NAMEN = re.compile(r"[-_ ](\d{2,5})x(\d{2,5})$")
WORT = r"(?:thumbnail|thumb|tn|small|preview|vorschau|klein|medium|large|original|orig|full|gross|scaled|poster|cover)"
WORT_VORNE = re.compile(rf"^{WORT}[-_ ]+")
WORT_HINTEN = re.compile(rf"[-_ ]+{WORT}$")


class Abgebrochen(Exception):
    pass


def bild_laden(pfad, kante):
    """Verkleinertes, richtig gedrehtes RGB-Bild und die echte Größe (Breite, Höhe)."""
    with Image.open(pfad) as im:
        breite, hoehe = im.size
        if im.getexif().get(0x0112, 1) in (5, 6, 7, 8):
            breite, hoehe = hoehe, breite
        im.draft("RGB", (kante * 2, kante * 2))  # JPEG gleich verkleinert lesen
        im = ImageOps.exif_transpose(im)
        if im.mode.startswith("I;16"):  # 16-Bit-Graustufen
            im = Image.fromarray((np.asarray(im) >> 8).astype(np.uint8))
        if "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        im = im.convert("RGB")
        im.thumbnail((kante, kante), Image.Resampling.BOX)
        return im, (breite, hoehe)


def namens_schluessel(name, praefixe=()):
    """Dateiname ohne Präfix, Größenangaben und Wörter wie 'thumb'."""
    name = name.lower()
    for praefix in praefixe:
        if name.startswith(praefix.lower()) and len(name) > len(praefix):
            name = name[len(praefix):]
            break
    while True:
        neu = GROESSE_IM_NAMEN.sub("", name)
        neu = WORT_HINTEN.sub("", WORT_VORNE.sub("", neu))
        if neu == name or not neu:
            return name
        name = neu


class Bild:
    def __init__(self, pfad, praefixe=()):
        self.pfad = pfad
        klein, (b, h) = bild_laden(pfad, 128)
        self.klein = klein.convert("L")
        self.breite, self.hoehe = b, h
        self.verhaeltnis = b / h
        treffer = GROESSE_IM_NAMEN.search(pfad.stem)
        # "foto-300x200", und das Bild ist wirklich so groß: eindeutiges Zeichen
        self.groesse_im_namen = bool(treffer) and (
            abs(int(treffer[1]) - b) <= 1 and abs(int(treffer[2]) - h) <= 1)
        self.schluessel = namens_schluessel(pfad.stem, praefixe)

    @property
    def groesse(self):
        return f"{self.breite} × {self.hoehe}"

    def vektor(self, verhaeltnis):
        """32x32-Raster, bei anderem Seitenverhältnis mittig zugeschnitten."""
        kasten = None
        if abs(self.verhaeltnis / verhaeltnis - 1) > 0.03:
            b, h = self.klein.size
            if self.verhaeltnis > verhaeltnis:
                neu = min(b, max(1.0, h * verhaeltnis))
                kasten = ((b - neu) / 2, 0, (b + neu) / 2, h)
            else:
                neu = min(h, max(1.0, b / verhaeltnis))
                kasten = (0, (h - neu) / 2, b, (h + neu) / 2)
        im = self.klein.resize((RASTER, RASTER), Image.Resampling.BILINEAR, box=kasten)
        return np.asarray(im, dtype=np.float32).ravel()


def finde_originale(bilder, fortschritt=lambda fertig, gesamt: None, abbruch=lambda: False):
    """Liefert {Index der Vorschau: Index des größeren Bildes}."""
    if not bilder:
        return {}
    breiten = np.array([b.breite for b in bilder])
    hoehen = np.array([b.hoehe for b in bilder])
    schluessel = np.array([b.schluessel for b in bilder])
    ordner = np.array([str(b.pfad.parent) for b in bilder])

    gruppen = defaultdict(list)
    for i, b in enumerate(bilder):
        gruppen[round(b.verhaeltnis, 2) or 0.01].append(i)

    eltern, fertig = {}, 0
    for verhaeltnis, indizes in gruppen.items():
        if abbruch():
            raise Abgebrochen
        matrix = np.stack([b.vektor(verhaeltnis) for b in bilder])
        zentriert = matrix - matrix.mean(axis=1, keepdims=True)
        kontrast = zentriert.std(axis=1)
        norm = np.linalg.norm(zentriert, axis=1) + 1e-6
        for i in indizes:
            if abbruch():
                raise Abgebrochen
            fertig += 1
            fortschritt(fertig, len(bilder))
            groesser = (breiten * MAX_KANTE >= breiten[i]) & (hoehen * MAX_KANTE >= hoehen[i])
            if not groesser.any():
                continue
            korrelation = zentriert @ zentriert[i] / (norm * norm[i])
            abweichung = np.abs(matrix - matrix[i]).mean(axis=1)
            name_gleich = schluessel == schluessel[i]
            einfarbig = (kontrast < MIN_KONTRAST) | (kontrast[i] < MIN_KONTRAST)

            inhalt = (~einfarbig & (korrelation >= MIN_KORRELATION)
                      & (abweichung <= MAX_ABWEICHUNG))
            name = name_gleich & ((korrelation >= MIN_KORRELATION_NAME)
                                  | (einfarbig & (abweichung <= MAX_ABWEICHUNG)))
            if bilder[i].groesse_im_namen:
                # Zuschnitt kann außermittig sein, dann zählt der Name im selben Ordner
                name |= name_gleich & (ordner == ordner[i])
            kandidaten = np.flatnonzero(groesser & (inhalt | name))
            if len(kandidaten):
                wertung = korrelation[kandidaten] + 0.5 * name_gleich[kandidaten]
                eltern[i] = int(kandidaten[np.argmax(wertung)])
    return eltern


@dataclass
class Ergebnis:
    ordner: Path
    gruppen: list = field(default_factory=list)    # [(Original, [Vorschaubilder])]
    allein: list = field(default_factory=list)     # Bilder und Videos ohne Gegenstück
    unlesbar: list = field(default_factory=list)   # [(Pfad, Grund)]


def ist_video(pfad):
    return pfad.suffix.lower() in video.ENDUNGEN


def standbild(pfad, kante):
    """Verkleinertes Bild für die Anzeige, bei Videos aus der Mitte."""
    return video.standbild(pfad, kante) if ist_video(pfad) else bild_laden(pfad, kante)[0]


def analysiere(ordner, praefixe=(STANDARD_ORIGINAL, STANDARD_VORSCHAU),
               fortschritt=lambda text, fertig, gesamt: None, abbruch=lambda: False):
    ordner = Path(ordner)
    dateien = sorted(p for p in ordner.rglob("*")
                     if p.suffix.lower() in ENDUNGEN | video.ENDUNGEN and p.is_file())
    ergebnis = Ergebnis(ordner)

    def lesen(pfad):
        if abbruch():
            return None, "abgebrochen"
        try:
            if ist_video(pfad):
                schluessel = namens_schluessel(video.zerlege_namen(pfad.stem.lower()), praefixe)
                return video.Video(pfad, schluessel, abbruch), None
            return Bild(pfad, praefixe), None
        except Exception as e:  # kaputte Dateien lösen in Pillow alles Mögliche aus
            return None, "kein lesbares Bild" if isinstance(e, Image.UnidentifiedImageError) else str(e)

    bilder, videos = [], []
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        for nr, (pfad, (bild, fehler)) in enumerate(zip(dateien, pool.map(lesen, dateien)), 1):
            if bild:
                (videos if ist_video(pfad) else bilder).append(bild)
            else:
                ergebnis.unlesbar.append((pfad, fehler))
            fortschritt("Lese Dateien", nr, len(dateien))
    if abbruch():
        raise Abgebrochen

    eltern = finde_originale(bilder, lambda n, g: fortschritt("Vergleiche Bilder", n, g), abbruch)
    _gruppieren(ergebnis, bilder, eltern)
    eltern = video.finde_originale(videos, fortschritt, abbruch)
    if abbruch():
        raise Abgebrochen
    filme = Ergebnis(ordner)
    _gruppieren(filme, videos, eltern)
    _standbilder_zuordnen(ergebnis, filme, fortschritt, abbruch)
    ergebnis.gruppen += filme.gruppen
    ergebnis.allein += filme.allein
    return ergebnis


def _standbilder_zuordnen(ergebnis, filme, fortschritt, abbruch):
    """Verschiebt Bilder, die aus einem Video stammen, samt ihren kleineren Fassungen zu diesem Video."""
    bildgruppen = ergebnis.gruppen + [(b, []) for b in ergebnis.allein]
    filmgruppen = filme.gruppen + [(v, []) for v in filme.allein]
    treffer = video.finde_standbilder([b for b, _ in bildgruppen], [v for v, _ in filmgruppen], fortschritt, abbruch)
    if abbruch():
        raise Abgebrochen
    for i, j in treffer.items():
        bild, kleinere = bildgruppen[i]
        filmgruppen[j][1].extend([bild, *kleinere])
    rest = [g for i, g in enumerate(bildgruppen) if i not in treffer]
    ergebnis.gruppen, ergebnis.allein = [g for g in rest if g[1]], [b for b, k in rest if not k]
    filmgruppen.sort(key=lambda g: g[0].pfad)
    filme.gruppen, filme.allein = [g for g in filmgruppen if g[1]], [v for v, k in filmgruppen if not k]


def _gruppieren(ergebnis, bilder, eltern):
    vorschau_von = defaultdict(list)
    for i, ziel in eltern.items():
        while ziel in eltern:  # mehrere Größen: bis zum größten Bild hochgehen
            ziel = eltern[ziel]
        vorschau_von[ziel].append(i)
    for original in sorted(vorschau_von):
        vorschauen = sorted((bilder[i] for i in vorschau_von[original]), key=lambda b: -b.breite * b.hoehe)
        ergebnis.gruppen.append((bilder[original], vorschauen))
    ergebnis.allein += [b for i, b in enumerate(bilder) if i not in eltern and i not in vorschau_von]


def pruefe_praefixe(original, vorschau):
    """Fehlertext oder None."""
    for praefix in (original, vorschau):
        if not praefix.strip():
            return "Bitte beide Präfixe ausfüllen."
        if re.search(r'[<>:"/\\|?*\x00-\x1f]', praefix) or praefix != praefix.lstrip():
            return f"Das Präfix „{praefix}“ enthält Zeichen, die in Dateinamen nicht erlaubt sind."
    a, b = original.lower(), vorschau.lower()
    if a.startswith(b) or b.startswith(a):
        return "Die beiden Präfixe müssen sich klar unterscheiden."
    return None


def neuer_pfad(pfad, praefix, praefixe):
    """Zielpfad oder None, wenn schon ein Präfix davorsteht."""
    if pfad.name.lower().startswith(tuple(p.lower() for p in praefixe)):
        return None
    return pfad.with_name(praefix + pfad.name)


def lies_stufen(text):
    """Grenzen in Sekunden aus einer Eingabe wie „60 s, 5 min, 1 h“; ohne Einheit sind es Sekunden."""
    grenzen = []
    for teil in re.split(r"[,;]", text):
        treffer = re.fullmatch(r"\s*(\d{1,6})\s*(s|sek|sekunden?|m|min|minuten?|h|std|stunden?)?\.?\s*", teil.lower())
        if not treffer:
            raise ValueError("Längenstufen bitte so eingeben: 60 s, 5 min, 20 min")
        einheit = (treffer[2] or "s")[:2]
        grenzen.append(int(treffer[1]) * (3600 if einheit in ("h", "st") else 60 if einheit[0] == "m" else 1))
    if grenzen[0] <= 0 or any(a >= b for a, b in zip(grenzen, grenzen[1:])):
        raise ValueError("Die Längenstufen müssen von kurz nach lang aufsteigen.")
    return grenzen


def stufen_namen(grenzen):
    """Ordnernamen zu den Grenzen, einer mehr als es Grenzen gibt."""
    def in_minuten(sekunden):
        return sekunden > 60 and sekunden % 60 == 0

    namen = []
    for von, bis in zip([0, *grenzen], grenzen):
        if not in_minuten(bis):
            namen.append(f"{von}-{bis} Sekunden")
        elif von % 60 == 0:
            namen.append(f"{von // 60}-{bis // 60} Minuten")
        else:
            namen.append(f"{von} Sekunden bis {bis // 60} Minuten")
    letzte = grenzen[-1]
    return [*namen, f"über {letzte // 60} Minuten" if in_minuten(letzte) else f"über {letzte} Sekunden"]


def stufe(film, grenzen):
    """Nummer der Längenstufe; gerundet wie in der Anzeige, 1:00 zählt also noch zu 0-60 Sekunden."""
    return bisect_left(grenzen, round(film.dauer))


def _freier_pfad(ziel, belegt):
    """Hängt „ (2)“ usw. an, wenn der Name im Zielordner schon vergeben ist."""
    frei, nr = ziel, 1
    while frei.exists() or str(frei).lower() in belegt:
        nr += 1
        frei = ziel.with_name(f"{ziel.stem} ({nr}){ziel.suffix}")
    return frei


def erstelle_plan(ergebnis, original, vorschau, grenzen=None):
    """[(alter Pfad, neuer Pfad)]; mit Grenzen kommen Videos samt Vorschauen in Ordner nach Länge."""
    plan, belegt = [], set()
    namen = stufen_namen(grenzen) if grenzen else []
    for bild, vorschauen in [*ergebnis.gruppen, *((b, None) for b in ergebnis.allein)]:
        ordner = ergebnis.ordner / namen[stufe(bild, grenzen)] if grenzen and ist_video(bild.pfad) else None
        for b, praefix in [(bild, original), *((v, vorschau) for v in vorschauen or [])]:
            ziel = b.pfad
            if vorschauen is not None:
                ziel = neuer_pfad(b.pfad, praefix, (original, vorschau)) or b.pfad
            if ordner and ordner != b.pfad.parent:
                ziel = _freier_pfad(ordner / ziel.name, belegt)  # gleiche Namen aus verschiedenen Ordnern
            if ziel != b.pfad:
                belegt.add(str(ziel).lower())
                plan.append((b.pfad, ziel))
    return plan


def _leeren_ordner_entfernen(pfad):
    try:
        pfad.rmdir()  # klappt nur, wenn nichts mehr drin ist
    except OSError:
        pass


def _grund(fehler):
    if isinstance(fehler, PermissionError):
        return "kein Zugriff, vielleicht in einem anderen Programm geöffnet"
    return fehler.strerror or str(fehler)


def umbenennen(ordner, plan):
    """Benennt um, verschiebt und liefert [(alter Pfad, neuer Pfad, Fehlertext oder None)]."""
    protokoll = Path(ordner) / PROTOKOLL
    neu = not protokoll.exists()
    meldungen = []
    # Ohne Protokoll kein Umbenennen: scheitert das Öffnen, ist noch nichts geändert
    with open(protokoll, "a", newline="", encoding="utf-8-sig" if neu else "utf-8") as f:
        schreiber = csv.writer(f, delimiter=";")
        if neu:
            schreiber.writerow(["alt", "neu"])
        for alt, ziel in plan:
            if ziel.exists():
                meldungen.append((alt, ziel, f"{ziel.name} gibt es schon"))
                continue
            neuer_ordner = not ziel.parent.exists()
            try:
                ziel.parent.mkdir(exist_ok=True)
                alt.rename(ziel)
            except OSError as e:
                if neuer_ordner:
                    _leeren_ordner_entfernen(ziel.parent)
                meldungen.append((alt, ziel, _grund(e)))
                continue
            schreiber.writerow([alt.relative_to(ordner), ziel.relative_to(ordner)])
            f.flush()
            meldungen.append((alt, ziel, None))
    if neu and all(fehler for _, _, fehler in meldungen):
        protokoll.unlink()
    return meldungen


def rueckgaengig(ordner):
    """Gibt allen Dateien aus dem Protokoll ihren alten Namen und Platz zurück."""
    ordner = Path(ordner)
    protokoll = ordner / PROTOKOLL
    with open(protokoll, newline="", encoding="utf-8-sig") as f:
        zeilen = [z for z in list(csv.reader(f, delimiter=";"))[1:] if len(z) == 2]
    offen, meldungen = [], []
    for alt, neu in reversed(zeilen):
        quelle, ziel = ordner / neu, ordner / alt
        fehler = None
        if not quelle.exists():
            fehler = "Datei ist nicht mehr da"
        elif ziel.exists():
            fehler = f"{ziel.name} gibt es schon"
        else:
            try:
                ziel.parent.mkdir(parents=True, exist_ok=True)
                quelle.rename(ziel)
                if quelle.parent not in (ziel.parent, ordner):
                    _leeren_ordner_entfernen(quelle.parent)
            except OSError as e:
                fehler = _grund(e)
        if fehler:
            offen.append((alt, neu))
        meldungen.append((quelle, ziel, fehler))
    if offen:
        with open(protokoll, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter=";").writerows([("alt", "neu"), *reversed(offen)])
    else:
        protokoll.unlink()
    return meldungen
