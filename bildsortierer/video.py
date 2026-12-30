"""Erkennt, welches Video die kleinere oder gekürzte Fassung eines anderen ist und welches Bild ein Standbild daraus."""
import os
import re
from collections import defaultdict

# Vor dem Import: keine Decoder-Meldungen
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "OFF")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

ENDUNGEN = {".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ogv", ".3gp"}

RASTER = 32
MAX_KANTE = 0.9
STELLEN = 12                  # so viele Einzelbilder vertreten ein Video
MIN_BILDER = 4                # so viele davon müssen genug Inhalt haben
MIN_KONTRAST = 4.0
MIN_KORRELATION = 0.97        # gleiche Länge, kleinere Auflösung
MIN_KORRELATION_NAME = 0.90   # dasselbe bei passendem Dateinamen
MIN_KORRELATION_AUSSCHNITT = 0.985  # gekürzte Fassung: strenger, ähnliche Szenen sind häufig
MIN_KORRELATION_STANDBILD = 0.985
MIN_KORRELATION_STANDBILD_NAME = 0.90  # bei passendem Namen, etwa mit aufgemaltem Abspielknopf
MAX_ABWEICHUNG_STANDBILD = 12.0  # mittlere Helligkeitsabweichung (0-255)
ABSTAND = 0.12                # Sekunden zwischen den Bildern bei der Suche nach Ausschnitten
MAX_DICHT = 36000             # so viele Bilder höchstens, begrenzt den Speicher bei langen Videos

ZUSATZ = re.compile(r"[-_ .]+(?:\d{3,4}p|sd|hd|fhd|uhd|4k|low|high|web|mobile|teaser|trailer|clip|short|kurz)$")


def zerlege_namen(name):
    """Dateiname ohne Zusätze wie '-720p' oder '_teaser'."""
    while (neu := ZUSATZ.sub("", name)) != name and neu:
        name = neu
    return name


class _Offen:
    def __init__(self, pfad):
        self.cap = cv2.VideoCapture(str(pfad), cv2.CAP_FFMPEG)

    def __enter__(self):
        if not self.cap.isOpened():
            self.cap.release()
            raise ValueError("kein lesbares Video")
        return self.cap

    def __exit__(self, *_):
        self.cap.release()


def _bild_bei(cap, sekunde):
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, sekunde) * 1000)
    ok, bild = cap.read()
    return bild if ok else None


def _klein(bild, kante=128):
    """Graustufen, längste Kante 128; reicht für jeden Zuschnitt auf 32x32."""
    faktor = kante / max(bild.shape[:2])
    if faktor < 1:
        groesse = (max(1, round(bild.shape[1] * faktor)), max(1, round(bild.shape[0] * faktor)))
        bild = cv2.resize(bild, groesse, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(bild, cv2.COLOR_BGR2GRAY)


def _raster(klein, verhaeltnis):
    """Mittig auf das Seitenverhältnis zugeschnittenes 32x32-Raster."""
    h, b = klein.shape
    if abs(b / h / verhaeltnis - 1) > 0.03:
        if b / h > verhaeltnis:
            neu = max(1, round(h * verhaeltnis))
            klein = klein[:, (b - neu) // 2:(b - neu) // 2 + neu]
        else:
            neu = min(h, max(1, round(b / verhaeltnis)))
            klein = klein[(h - neu) // 2:(h - neu) // 2 + neu]
    return cv2.resize(klein, (RASTER, RASTER), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()


def _normiert(raster):
    """Vergleichbarer Vektor oder None bei zu wenig Inhalt."""
    v = raster - raster.mean()
    if v.std() < MIN_KONTRAST:
        return None
    return v / np.linalg.norm(v)


def _vektor(klein, verhaeltnis):
    return _normiert(_raster(klein, verhaeltnis))


def _dauer_zaehlen(cap, abbruch):
    """Für Dateien ohne Längenangabe, etwa aus Browser-Aufnahmen."""
    ende = 0.0
    while cap.grab():
        ende = max(ende, cap.get(cv2.CAP_PROP_POS_MSEC) / 1000)
        if abbruch():
            break
    return ende


class Video:
    def __init__(self, pfad, schluessel, abbruch=lambda: False):
        self.pfad = pfad
        self.schluessel = schluessel
        with _Offen(pfad) as cap:
            ok, erstes = cap.read()
            if not ok:
                raise ValueError("kein lesbares Video")
            self.hoehe, self.breite = erstes.shape[:2]  # schon richtig gedreht
            fps = cap.get(cv2.CAP_PROP_FPS)
            anzahl = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            self.dauer = anzahl / fps if fps > 0 and anzahl > 0 else 0
            if not 0 < self.dauer < 1e6:
                self.dauer = _dauer_zaehlen(cap, abbruch)
        self.verhaeltnis = self.breite / self.hoehe
        self.zeiten = [self.dauer * (0.05 + 0.9 * i / (STELLEN - 1)) for i in range(STELLEN)]
        self.bilder = []
        with _Offen(pfad) as cap:
            for zeit in self.zeiten:
                if abbruch():
                    break
                bild = _bild_bei(cap, zeit)
                self.bilder.append(None if bild is None else _klein(bild))
        self._dicht = None

    @property
    def abstand(self):
        return max(ABSTAND, self.dauer / MAX_DICHT)

    @property
    def groesse(self):
        sekunden = round(self.dauer)
        return f"{self.breite} × {self.hoehe}, {sekunden // 60}:{sekunden % 60:02d} min"

    def vektoren(self, verhaeltnis):
        return [None if b is None else _vektor(b, verhaeltnis) for b in self.bilder]

    def dicht(self, abbruch, fortschritt):
        """[(Sekunde, kleines Bild)] durch das ganze Video, wird für weitere Vergleiche behalten."""
        if self._dicht is None:
            liste, naechste = [], 0.0
            with _Offen(self.pfad) as cap:
                while cap.grab():
                    if abbruch():
                        return []
                    zeit = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    if zeit >= naechste:
                        ok, bild = cap.retrieve()
                        if ok:
                            liste.append((zeit, _klein(bild, 64)))
                        naechste = zeit + self.abstand
                        fortschritt(min(1.0, zeit / self.dauer) if self.dauer else 0)
            self._dicht = liste
        return self._dicht

    def vergiss(self):
        self._dicht = None


def _gleiche_laenge(a, b):
    return abs(a.dauer - b.dauer) <= max(0.5, 0.02 * max(a.dauer, b.dauer))


def _kleiner(a, b):
    return a.breite <= b.breite * MAX_KANTE and a.hoehe <= b.hoehe * MAX_KANTE


def _gleicher_inhalt(klein, gross):
    """Korrelation im Mittel über dieselben Stellen beider Videos, 0 wenn nicht vergleichbar."""
    paare = [float(a @ b) for a, b in zip(klein.vektoren(klein.verhaeltnis), gross.vektoren(klein.verhaeltnis))
             if a is not None and b is not None]
    return float(np.median(paare)) if len(paare) >= MIN_BILDER else 0.0


def _ist_ausschnitt(kurz, lang, abbruch, fortschritt):
    """Kommt fast jedes Bild des kurzen Videos irgendwo im langen vor? Auch für Zusammenschnitte."""
    gesucht = [v for v in kurz.vektoren(kurz.verhaeltnis) if v is not None]
    if len(gesucht) < MIN_BILDER:
        return False
    stellen = [(zeit, v) for zeit, klein in lang.dicht(abbruch, fortschritt)
               if (v := _vektor(klein, kurz.verhaeltnis)) is not None]
    if not stellen:
        return False
    aehnlich = np.stack(gesucht) @ np.stack([v for _, v in stellen]).T
    if np.median(aehnlich.max(axis=1)) < 0.7:  # grob schon zu verschieden
        return False
    abstand = lang.abstand * 1.5
    erlaubt = len(gesucht) // 5  # Überblendungen dürfen danebenliegen
    fehlschlaege = 0
    with _Offen(lang.pfad) as cap:
        for v, zeile in zip(gesucht, aehnlich):
            bester = float(zeile.max())
            # Das genaue Bild liegt zwischen den Stichproben: um die besten Stellen herum jedes ansehen
            for stelle in np.argsort(-zeile)[:3]:
                if bester >= MIN_KORRELATION_AUSSCHNITT or abbruch():
                    break
                mitte = stellen[stelle][0]
                bild = _bild_bei(cap, mitte - abstand)
                while bild is not None and bester < MIN_KORRELATION_AUSSCHNITT:
                    w = _vektor(_klein(bild), kurz.verhaeltnis)
                    if w is not None:
                        bester = max(bester, float(v @ w))
                    ok, bild = cap.read()
                    if not ok or cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 > mitte + abstand:
                        break
            if bester < MIN_KORRELATION_AUSSCHNITT:
                fehlschlaege += 1
                if fehlschlaege > erlaubt:
                    return False
    return True


def finde_originale(videos, fortschritt=lambda text, fertig, gesamt: None, abbruch=lambda: False):
    """Liefert {Index der Vorschau: Index des Originals}."""
    eltern = {}
    for i, v in enumerate(videos):
        if abbruch():
            return {}
        beste = 0.0
        for j, w in enumerate(videos):
            if i == j or not _kleiner(v, w) or not _gleiche_laenge(v, w):
                continue
            name = v.schluessel == w.schluessel
            wert = _gleicher_inhalt(v, w)
            if wert >= (MIN_KORRELATION_NAME if name else MIN_KORRELATION) and wert + 0.5 * name > beste:
                beste, eltern[i] = wert + 0.5 * name, j

    # Gekürzte Fassungen nur gegen das jeweils größte Video suchen, das ist die langsame Arbeit
    offen = [i for i in range(len(videos)) if i not in eltern]
    for i in offen:
        kurz = videos[i]
        kandidaten = []
        for j in offen:
            lang = videos[j]
            name = kurz.schluessel == lang.schluessel
            if (kurz.dauer < lang.dauer and not _gleiche_laenge(kurz, lang)
                    and kurz.breite <= lang.breite and kurz.hoehe <= lang.hoehe
                    # Gleich große, verschieden lange Videos sind meist einfach zwei Videos
                    and (name or _kleiner(kurz, lang))):
                kandidaten.append((not name, j))
        for _, j in sorted(kandidaten):
            if abbruch():
                return {}
            text = f"Suche {kurz.pfad.name} in {videos[j].pfad.name}, Prozent"
            fortschritt(text, 0, 100)
            if _ist_ausschnitt(kurz, videos[j], abbruch, lambda teil: fortschritt(text, round(teil * 100), 100)):
                eltern[i] = j
                break
    return eltern


def finde_standbilder(bilder, videos, fortschritt=lambda text, fertig, gesamt: None, abbruch=lambda: False):
    """Liefert {Index des Bildes: Index des Videos, aus dem es stammt}."""
    beste = {}  # Bild -> (Wertung, Video)
    for j, v in enumerate(videos):
        # Größer als das Video: dann ist das Bild das Original, etwa ein Foto in einer Diaschau
        gruppen = defaultdict(list)
        for i, b in enumerate(bilder):
            if b.breite <= v.breite * 1.02 and b.hoehe <= v.hoehe * 1.02:
                gruppen[round(b.verhaeltnis, 2) or 0.01].append(i)
        if not gruppen:
            continue
        text = f"Suche Standbilder in {v.pfad.name}, Prozent"
        fortschritt(text, 0, 100)
        dicht = v.dicht(abbruch, lambda teil: fortschritt(text, round(teil * 100), 100))
        with _Offen(v.pfad) as cap:
            for verhaeltnis, indizes in gruppen.items():
                stellen = [(zeit, w) for zeit, klein in dicht if (w := _vektor(klein, verhaeltnis)) is not None]
                if not stellen:
                    continue
                matrix = np.stack([w for _, w in stellen])
                for i in indizes:
                    if abbruch():
                        return {}
                    raster = _raster(np.asarray(bilder[i].klein), verhaeltnis)
                    gesucht = _normiert(raster)
                    if gesucht is None:
                        continue
                    name = bilder[i].schluessel == v.schluessel
                    aehnlich = matrix @ gesucht
                    if aehnlich.max() < (0.7 if name else 0.85):
                        continue
                    wert = _bestes_bild(cap, v, raster, gesucht, verhaeltnis,
                                        [stellen[s][0] for s in np.argsort(-aehnlich)[:3]], name)
                    if wert and wert + 0.5 * name > beste.get(i, (0,))[0]:
                        beste[i] = (wert + 0.5 * name, j)
        v.vergiss()
    return {i: j for i, (_, j) in beste.items()}


def _bestes_bild(cap, video, raster, gesucht, verhaeltnis, zeiten, name):
    """Beste Übereinstimmung rund um die Stellen oder 0, wenn keine reicht."""
    bester = 0.0
    for mitte in zeiten:
        bild = _bild_bei(cap, mitte - video.abstand * 1.5)
        while bild is not None:
            anderes = _raster(_klein(bild), verhaeltnis)
            w = _normiert(anderes)
            if w is not None:
                wert = float(gesucht @ w)
                if name and wert >= MIN_KORRELATION_STANDBILD_NAME or (
                        wert >= MIN_KORRELATION_STANDBILD
                        and np.abs(anderes - raster).mean() <= MAX_ABWEICHUNG_STANDBILD):
                    bester = max(bester, wert)
            ok, bild = cap.read()
            if not ok or cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 > mitte + video.abstand * 1.5:
                break
        if bester:
            break
    return bester


def standbild(pfad, kante):
    """Bild aus der Mitte des Videos für die Anzeige."""
    with _Offen(pfad) as cap:
        fps, anzahl = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        bild = _bild_bei(cap, anzahl / fps / 2) if fps > 0 and anzahl > 0 else None
        if bild is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, bild = cap.read()
            if not ok:
                raise ValueError("kein lesbares Video")
    im = Image.fromarray(cv2.cvtColor(bild, cv2.COLOR_BGR2RGB))
    im.thumbnail((kante, kante), Image.Resampling.BOX)
    return im
