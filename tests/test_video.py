import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from bildsortierer import kern  # noqa: E402


class Film:
    """Erfundener Film: Szenen aus wandernden Farbflächen, zu jeder Sekunde abrufbar."""

    def __init__(self, saat, dauer, kulisse=None):
        zufall = np.random.default_rng(saat)
        self.dauer = dauer
        self.szenen = [zufall.integers(0, 256, (12, 30, 3), dtype=np.uint8) for _ in range(int(dauer // 3) + 1)]
        self.figur = zufall.uniform(0.1, 0.9, (int(dauer) + 2, 2))
        self.kulisse = kulisse

    def bild(self, t, b, h):
        if self.kulisse is not None:  # feste Kamera, nur eine kleine Figur bewegt sich
            bild = cv2.resize(self.kulisse, (640, 360), interpolation=cv2.INTER_CUBIC)
            x, y = self.figur[int(t)] + (self.figur[int(t) + 1] - self.figur[int(t)]) * (t % 1)
            cv2.circle(bild, (int(x * 640), int(y * 360)), 55, (255, 255, 255), -1)
        else:
            szene = cv2.resize(self.szenen[int(t // 3)], (1200, 480), interpolation=cv2.INTER_CUBIC)
            x = int(t % 3 / 3 * 500)
            bild = szene[60:420, x:x + 640]
        return cv2.resize(bild, (b, h), interpolation=cv2.INTER_AREA)


def schreibe(pfad, film, b, h, fps=25, codec="mp4v", teile=None):
    pfad.parent.mkdir(exist_ok=True)
    ausgabe = cv2.VideoWriter(str(pfad), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*codec), fps, (b, h))
    assert ausgabe.isOpened(), pfad
    for von, bis in teile or [(0, film.dauer)]:
        for n in range(int((bis - von) * fps)):
            ausgabe.write(film.bild(von + n / fps, b, h))
    ausgabe.release()


class Videos(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name) / "Vidéos äöü"
        self.ordner.mkdir()

    def gruppen(self):
        ergebnis = kern.analysiere(self.ordner)
        self.assertEqual(ergebnis.unlesbar, [])
        return {o.pfad.name: {v.pfad.name for v in vs} for o, vs in ergebnis.gruppen}

    def test_kleinere_fassungen(self):
        a, b = Film(1, 12), Film(2, 12)
        schreibe(self.ordner / "urlaub.mp4", a, 640, 360)
        schreibe(self.ordner / "klein" / "xyz.webm", a, 320, 180, fps=15, codec="VP80")  # Name, Format, Bildrate anders
        schreibe(self.ordner / "urlaub_quadrat.mp4", a, 240, 240)  # verzerrt: darf nicht stören
        schreibe(self.ordner / "fest.mp4", b, 640, 360)
        schreibe(self.ordner / "fest-180p.avi", b, 320, 180, codec="MJPG")
        gruppen = self.gruppen()
        gruppen["urlaub.mp4"].discard("urlaub_quadrat.mp4")
        self.assertEqual(gruppen, {"urlaub.mp4": {"xyz.webm"}, "fest.mp4": {"fest-180p.avi"}})

    def test_gekuerzte_fassungen(self):
        a = Film(3, 24)
        schreibe(self.ordner / "lang.mp4", a, 640, 360)
        schreibe(self.ordner / "abc.mp4", a, 320, 180, teile=[(7.3, 12.3)])
        schreibe(self.ordner / "schnitt.mp4", a, 320, 180, teile=[(1.1, 3.1), (10.4, 12.4), (19.7, 21.7)])
        schreibe(self.ordner / "lang_teaser.mp4", a, 640, 360, teile=[(4.2, 9.2)])  # gleich groß, Name passt
        schreibe(self.ordner / "fremd.mp4", Film(4, 6), 320, 180)
        self.assertEqual(self.gruppen(), {"lang.mp4": {"abc.mp4", "schnitt.mp4", "lang_teaser.mp4"}})

    def test_gleiche_kulisse_ist_nicht_dasselbe_video(self):
        kulisse = np.random.default_rng(9).integers(0, 256, (6, 9, 3), dtype=np.uint8)
        schreibe(self.ordner / "folge1.mp4", Film(5, 20, kulisse), 640, 360)
        schreibe(self.ordner / "folge2.mp4", Film(6, 8, kulisse), 320, 180)
        schreibe(self.ordner / "folge3.mp4", Film(7, 20, kulisse), 320, 180)
        self.assertEqual(self.gruppen(), {})

    def test_kaputt_und_umbenennen(self):
        a = Film(8, 6)
        schreibe(self.ordner / "a.mp4", a, 640, 360)
        schreibe(self.ordner / "b.mp4", a, 320, 180)
        (self.ordner / "kaputt.mp4").write_bytes(b"nix")
        ergebnis = kern.analysiere(self.ordner)
        self.assertEqual([(p.name, g) for p, g in ergebnis.unlesbar], [("kaputt.mp4", "kein lesbares Video")])
        self.assertEqual(kern.standbild(self.ordner / "a.mp4", 100).size, (100, 56))
        meldungen = kern.umbenennen(self.ordner, kern.erstelle_plan(ergebnis, "original_", "vorschau_"))
        self.assertEqual([m[2] for m in meldungen], [None, None])  # keine Datei bleibt geöffnet
        self.assertTrue((self.ordner / "vorschau_b.mp4").exists())


if __name__ == "__main__":
    unittest.main()
