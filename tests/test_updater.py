import hashlib
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
from bildsortierer import gui, updater  # noqa: E402


def daten(version="v9.0.0", name="Bildsortierer-Setup-9.0.0.exe", digest="sha256:ab"):
    return {"tag_name": version, "assets": [{"name": name + ".sha256", "browser_download_url": "x", "digest": "sha256:0"},
                                            {"name": name, "browser_download_url": "u", "digest": digest}]}


class Updater(unittest.TestCase):
    def test_neuere_version(self):
        r = updater.lies_release(daten(), "1.1.0")
        self.assertEqual((r.version, r.url, r.digest), ("9.0.0", "u", "sha256:ab"))
        self.assertIsNone(updater.lies_release(daten("v1.1.0"), "1.1.0"))
        self.assertIsNone(updater.lies_release(daten("v1.9.0"), "1.10.0"))
        self.assertIsNone(updater.lies_release(daten(digest=None), "1.1.0"))
        self.assertIsNone(updater.lies_release({}, "1.1.0"))

    def test_download_prueft_pruefsumme(self):
        with tempfile.TemporaryDirectory() as ordner:
            quelle = Path(ordner, "setup.exe")
            quelle.write_bytes(b"inhalt" * 1000)
            summe = hashlib.sha256(quelle.read_bytes()).hexdigest()
            gut = updater.Release("9.0.0", quelle.as_uri(), "s.exe", f"sha256:{summe}")
            self.assertEqual(Path(updater.lade(gut)).read_bytes(), quelle.read_bytes())
            with self.assertRaises(ValueError):
                updater.lade(updater.Release("9.0.0", quelle.as_uri(), "s.exe", "sha256:falsch"))

    def test_fenster(self):
        release = updater.lies_release(daten())
        with tempfile.TemporaryDirectory() as ordner, \
                mock.patch.object(gui, "EINSTELLUNGEN", Path(ordner, "e.json")), \
                mock.patch.object(gui.messagebox, "askyesno", return_value=True), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(updater, "suche", return_value=release), \
                mock.patch.object(updater, "lade", side_effect=[ValueError("kaputt"), "setup.exe"]) as lade, \
                mock.patch.object(updater, "starte_setup") as starte:
            f = gui.Fenster()
            beendet = []
            f.schliessen = lambda: beendet.append(True)

            def warte(bedingung):
                ende = time.time() + 10
                while not bedingung():
                    self.assertLess(time.time(), ende)
                    f.update()
                    time.sleep(0.01)
            warte(lambda: f.release)  # sucht beim Start von selbst
            self.assertIn("9.0.0", f.update_text["text"])
            f.update_knopf.invoke()
            warte(lambda: "kaputt" in f.meldung.get())
            self.assertFalse(f.arbeitet or starte.called)
            f.update_knopf.invoke()
            warte(lambda: beendet)
            self.assertEqual(lade.call_count, 2)
            starte.assert_called_once_with("setup.exe")
            f.destroy()


if __name__ == "__main__":
    unittest.main()
