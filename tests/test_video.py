import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
from bildsortierer import gui, kern  # noqa: E402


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

    def test_standbilder(self):
        a, b = Film(11, 10), Film(12, 10)
        schreibe(self.ordner / "film.mp4", a, 640, 360)
        schreibe(self.ordner / "film-180p.mp4", a, 320, 180)
        schreibe(self.ordner / "tour.mp4", b, 640, 360)

        def bild(name, inhalt):
            Image.fromarray(inhalt[:, :, ::-1]).save(self.ordner / name)
        bild("q7.jpg", a.bild(4.36, 640, 360))             # anderer Name, zwei Größen
        bild("q7-160x90.jpg", a.bild(4.36, 160, 90))
        bild("rund.png", a.bild(7.2, 640, 360)[:, 140:500])  # quadratisch zugeschnitten
        knopf = b.bild(2.0, 320, 180)
        cv2.circle(knopf, (160, 90), 18, (255, 255, 255), -1)
        bild("tour_thumb.jpg", knopf)                      # mit Abspielknopf, Name passt
        bild("foto.jpg", b.bild(5.0, 1600, 900))           # größer als das Video: bleibt Original
        bild("fremd.jpg", Film(13, 5).bild(1, 320, 180))
        ergebnis = kern.analysiere(self.ordner)
        self.assertEqual({o.pfad.name: {v.pfad.name for v in vs} for o, vs in ergebnis.gruppen},
                         {"film.mp4": {"film-180p.mp4", "q7.jpg", "q7-160x90.jpg", "rund.png"},
                          "tour.mp4": {"tour_thumb.jpg"}})
        self.assertEqual({x.pfad.name for x in ergebnis.allein}, {"foto.jpg", "fremd.jpg"})

    def test_gleiche_kulisse_ist_nicht_dasselbe_video(self):
        kulisse = np.random.default_rng(9).integers(0, 256, (6, 9, 3), dtype=np.uint8)
        schreibe(self.ordner / "folge1.mp4", Film(5, 20, kulisse), 640, 360)
        schreibe(self.ordner / "folge2.mp4", Film(6, 8, kulisse), 320, 180)
        schreibe(self.ordner / "folge3.mp4", Film(7, 20, kulisse), 320, 180)
        # Standbild aus einem Video, das nicht dabei ist: gleiche Kulisse, andere Figur
        fremd = Film(5, 20, kulisse)
        fremd.figur[:] = (0.95, 0.05)
        Image.fromarray(fremd.bild(1, 320, 180)[:, :, ::-1]).save(self.ordner / "szene.png")
        self.assertEqual(self.gruppen(), {})

    def test_nach_laenge_in_unterordner(self):
        a, b = Film(21, 9), Film(22, 4)
        schreibe(self.ordner / "lang.mp4", a, 640, 360)
        schreibe(self.ordner / "s" / "x.mp4", a, 320, 180)      # zwei Vorschauen mit gleichem Namen
        schreibe(self.ordner / "m" / "x.mp4", a, 480, 270)
        schreibe(self.ordner / "ausschnitt.mp4", a, 320, 180, teile=[(2, 5)])  # kurz, gehört aber zu lang.mp4
        schreibe(self.ordner / "m" / "allein.mp4", b, 640, 360)
        Image.fromarray(a.bild(4, 320, 180)[:, :, ::-1]).save(self.ordner / "poster.jpg")
        Image.fromarray(Film(23, 4).bild(1, 320, 180)).save(self.ordner / "foto.jpg")

        def dateien():
            return {p.relative_to(self.ordner).as_posix() for p in self.ordner.rglob("*") if p.is_file()}
        vorher = dateien()

        def ordne(grenzen):
            plan = kern.erstelle_plan(kern.analysiere(self.ordner), "o_", "v_", grenzen)
            self.assertFalse([m for m in kern.umbenennen(self.ordner, plan) if m[2]])
            return dateien() - {kern.PROTOKOLL}
        self.assertEqual(ordne([5, 60]), {
            "foto.jpg", "0-5 Sekunden/allein.mp4", "5-60 Sekunden/o_lang.mp4", "5-60 Sekunden/v_x.mp4",
            "5-60 Sekunden/v_x (2).mp4", "5-60 Sekunden/v_ausschnitt.mp4", "5-60 Sekunden/v_poster.jpg"})
        # Zweiter Lauf ändert nichts, andere Stufen sortieren um
        self.assertEqual(kern.erstelle_plan(kern.analysiere(self.ordner), "o_", "v_", [5, 60]), [])
        self.assertIn("0-60 Sekunden/o_lang.mp4", ordne([60]))
        self.assertFalse([m for m in kern.rueckgaengig(self.ordner) if m[2]])
        self.assertEqual(dateien(), vorher)
        self.assertEqual({p.name for p in self.ordner.iterdir() if p.is_dir()}, {"s", "m"})

    def test_laengenstufen_im_fenster(self):
        schreibe(self.ordner / "a.mp4", Film(31, 6), 640, 360)
        schreibe(self.ordner / "a-180p.mp4", Film(31, 6), 320, 180)
        schreibe(self.ordner / "b.mp4", Film(32, 3), 640, 360)
        with mock.patch.object(gui, "EINSTELLUNGEN", self.ordner.parent / "e.json"), \
                mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            f = gui.Fenster()
            fehler = []
            f.report_callback_exception = lambda *a: fehler.append(a)

            def oben():
                f.update()
                return [f.liste.item(z, "text") for z in f.liste.get_children()]
            f.ordner.set(str(self.ordner))
            f.pruefen_knopf.invoke()
            ende = time.time() + 60
            while f.arbeitet and time.time() < ende:
                f.update()
                time.sleep(0.01)
            self.assertEqual((oben(), len(f.plan)), (["Videos 0-60 Sekunden (2)"], 3))
            # Andere Stufen wirken sofort, ohne neue Prüfung
            f.stufen.set("5 s, ")
            self.assertEqual((oben(), f.plan), (["a.mp4", "Ohne Gegenstück (1)"], []))
            f.stufen.set("5 s")
            self.assertEqual(oben(), ["Videos 0-5 Sekunden (1)", "Videos über 5 Sekunden (1)"])
            f.nach_laenge.set("0")
            self.assertEqual((oben(), len(f.plan)), (["a.mp4", "Ohne Gegenstück (1)"], 2))
            f.nach_laenge.set("1")
            f.umbenennen_knopf.invoke()
            f.update()
            self.assertTrue((self.ordner / "über 5 Sekunden" / "vorschau_a-180p.mp4").exists())
            self.assertTrue((self.ordner / "0-5 Sekunden" / "b.mp4").exists())
            # Nach dem Ändern noch einmal umsortieren, dann alles zurück
            f.stufen.set("60")
            self.assertEqual(len(f.plan), 3)
            f.umbenennen_knopf.invoke()
            f.zurueck_knopf.invoke()
            f.update()
            self.assertEqual({p.name for p in self.ordner.iterdir()}, {"a.mp4", "a-180p.mp4", "b.mp4"})
            f.schliessen()
            self.assertEqual(fehler, [])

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
