import sys

from bildsortierer.gui import Fenster, main


def selftest():
    """Prüft im fertigen Paket Erkennung, Video-Decoder, Verbindung zu GitHub und Fenster."""
    import tempfile
    import urllib.error
    from pathlib import Path

    import cv2
    import numpy as np
    from PIL import Image

    from bildsortierer import kern, updater
    try:
        updater.suche()
    except urllib.error.HTTPError:  # Anfragelimit auf Build-Rechnern; die Antwort beweist die Zertifikate
        pass
    with tempfile.TemporaryDirectory() as ordner:
        bild = Image.effect_mandelbrot((1200, 800), (-2, -1.2, 1, 1.2), 60).convert("RGB")
        bild.save(Path(ordner, "a.jpg"))
        bild.resize((300, 200)).save(Path(ordner, "b.webp"))
        breit = np.asarray(bild.resize((1200, 360)))
        for name, groesse in (("c.mp4", (640, 360)), ("d.mp4", (320, 180))):
            film = cv2.VideoWriter(str(Path(ordner, name)), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*"mp4v"), 25, groesse)
            for x in range(0, 500, 5):
                film.write(cv2.resize(breit[:, x:x + 640], groesse))
            film.release()
        ergebnis = kern.analysiere(ordner)
        assert len(ergebnis.gruppen) == 2 and not ergebnis.unlesbar
        fenster = Fenster()
        fenster.zeige_ergebnis(ergebnis)
        fenster.update()
        assert len(fenster.fotos) == 2
        fenster.destroy()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        main()
