import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).parent.parent))
from bildsortierer import gui, kern  # noqa: E402

O, V = "original_", "vorschau_"


def testbilder(ordner):
    """Legt Bilder an und liefert {Dateiname: erwartetes Präfix}."""
    zufall = np.random.default_rng(1)
    erwartet = {}

    def foto(b, h):
        a = zufall.integers(0, 256, (7, 9, 3), dtype=np.uint8)
        return Image.fromarray(a).resize((b, h), Image.Resampling.BICUBIC)

    def lege_an(bild, name, praefix, **optionen):
        (ordner / name).parent.mkdir(exist_ok=True)
        bild.save(ordner / name, **optionen)
        erwartet[name] = praefix

    a = foto(3000, 2000)
    lege_an(a, "strand.jpg", O)
    lege_an(a.resize((300, 200)), "strand-300x200.jpg", V, quality=50)
    lege_an(ImageOps.fit(a, (150, 150)), "strand-150x150.jpg", V)
    lege_an(ImageOps.fit(a, (160, 160), centering=(0, .5)), "strand-160x160.jpg", V)  # außermittig
    lege_an(a.resize((1024, 683)), "strand-1024x683.jpg", V)
    b = foto(1600, 1200)
    lege_an(b, "IMG_1.png", O)
    lege_an(b.resize((200, 150)), "thumbs/x8f3a.jpg", V)  # ganz anderer Name
    lege_an(ImageOps.fit(b, (120, 120)), "thumbs/zz.webp", V)
    c = foto(2000, 1500)
    exif = Image.Exif()
    exif[0x112] = 6  # Handyfoto, nur per EXIF gedreht
    lege_an(c, "handy.jpg", O, exif=exif)
    lege_an(c.rotate(-90, expand=True).resize((150, 200)), "h_klein.jpg", V)
    lege_an(foto(1800, 1200), "allein.jpg", "")
    lege_an(foto(150, 100), "kleinallein.jpg", "")
    lege_an(Image.new("RGB", (900, 900), "white"), "weiss.png", "")
    lege_an(Image.new("RGB", (90, 90), "white"), "leer.png", "")
    (ordner / "kaputt.jpg").write_bytes(b"nix")
    erwartet["kaputt.jpg"] = ""
    return erwartet


class Basis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name) / "bilder"
        self.ordner.mkdir()

    def namen(self):
        return {p.relative_to(self.ordner).as_posix() for p in self.ordner.rglob("*")
                if p.is_file() and p.name != kern.PROTOKOLL}

    @staticmethod
    def mit_praefix(erwartet, o=O, v=V):
        tausch = {O: o, V: v, "": ""}
        return {(Path(n).parent / (tausch[p] + Path(n).name)).as_posix() for n, p in erwartet.items()}


class Kern(Basis):
    def test_erkennen_umbenennen_und_zurueck(self):
        erwartet = testbilder(self.ordner)
        ergebnis = kern.analysiere(self.ordner)
        self.assertEqual([p.name for p, _ in ergebnis.unlesbar], ["kaputt.jpg"])
        meldungen = kern.umbenennen(self.ordner, kern.erstelle_plan(ergebnis, O, V))
        self.assertFalse([m for m in meldungen if m[2]])
        self.assertEqual(self.namen(), self.mit_praefix(erwartet))
        # Zweiter Lauf setzt kein Präfix doppelt
        self.assertEqual(kern.erstelle_plan(kern.analysiere(self.ordner), O, V), [])
        kern.rueckgaengig(self.ordner)
        self.assertEqual(self.namen(), set(erwartet))
        self.assertFalse((self.ordner / kern.PROTOKOLL).exists())

    def test_vorhandene_datei_wird_nicht_ueberschrieben(self):
        testbilder(self.ordner)
        plan = kern.erstelle_plan(kern.analysiere(self.ordner), O, V)
        (self.ordner / "original_strand.jpg").write_bytes(b"wichtig")
        fehler = [alt.name for alt, _, grund in kern.umbenennen(self.ordner, plan) if grund]
        self.assertEqual(fehler, ["strand.jpg"])
        self.assertEqual((self.ordner / "original_strand.jpg").read_bytes(), b"wichtig")

    def test_rueckgaengig_behaelt_offene_eintraege(self):
        testbilder(self.ordner)
        kern.umbenennen(self.ordner, kern.erstelle_plan(kern.analysiere(self.ordner), O, V))
        (self.ordner / "strand.jpg").write_bytes(b"neu")
        fehler = [m for m in kern.rueckgaengig(self.ordner) if m[2]]
        self.assertEqual(len(fehler), 1)
        (self.ordner / "strand.jpg").unlink()
        self.assertEqual([m[2] for m in kern.rueckgaengig(self.ordner)], [None])

    def test_abbruch(self):
        testbilder(self.ordner)
        with self.assertRaises(kern.Abgebrochen):
            kern.analysiere(self.ordner, abbruch=lambda: True)

    def test_leerer_ordner(self):
        self.assertEqual(kern.analysiere(self.ordner).gruppen, [])

    def test_stufen(self):
        self.assertEqual(kern.stufen_namen(kern.lies_stufen(kern.STANDARD_STUFEN)),
                         ["0-60 Sekunden", "1-5 Minuten", "5-20 Minuten", "über 20 Minuten"])
        self.assertEqual(kern.stufen_namen(kern.lies_stufen("30; 5 Min, 1 h")),
                         ["0-30 Sekunden", "30 Sekunden bis 5 Minuten", "5-60 Minuten", "über 60 Minuten"])
        self.assertEqual(kern.stufen_namen([60]), ["0-60 Sekunden", "über 60 Sekunden"])
        film = mock.Mock()
        for dauer, nr in ((0.4, 0), (60.3, 0), (61, 1), (300, 1), (1201, 3)):
            film.dauer = dauer
            self.assertEqual(kern.stufe(film, [60, 300, 1200]), nr, dauer)
        for text in ("", "abc", "5 min, 60 s", "60, 60", "0", "60,,120", "1.5 min"):
            with self.assertRaises(ValueError, msg=text):
                kern.lies_stufen(text)

    def test_praefixe(self):
        self.assertIsNone(kern.pruefe_praefixe(O, V))
        for o, v in (("", V), ("a/", V), ("x_", "X_"), ("a_", "a_b")):
            self.assertTrue(kern.pruefe_praefixe(o, v), (o, v))


class Oberflaeche(Basis):
    def test_ganzer_ablauf(self):
        erwartet = testbilder(self.ordner)
        einstellungen = self.ordner.parent / "einstellungen.json"
        with mock.patch.object(gui, "EINSTELLUNGEN", einstellungen), \
                mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            f = gui.Fenster()
            fehler = []
            f.report_callback_exception = lambda *a: fehler.append(a)
            f.ordner.set(str(self.ordner))
            f.original.set("gross-")
            f.pruefen_knopf.invoke()
            ende = time.time() + 60
            while f.arbeitet and time.time() < ende:
                f.update()
                time.sleep(0.01)
            f.update()
            self.assertEqual(len(f.plan), 10)
            self.assertEqual(len(f.fotos), 2)
            f.umbenennen_knopf.invoke()
            f.update()
            self.assertEqual(self.namen(), self.mit_praefix(erwartet, "gross-"))
            for zeile in f.zeilen:  # jede Zeile muss sich anzeigen lassen
                f.liste.selection_set(zeile)
                f.update()
            f.zurueck_knopf.invoke()
            f.update()
            self.assertEqual(self.namen(), set(erwartet))
            f.schliessen()
            self.assertEqual(fehler, [])
            self.assertIn("gross-", einstellungen.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
