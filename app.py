import sys

from bildsortierer.gui import Fenster, main


def selftest():
    """Prüft im fertigen Paket Bilderkennung und Fenster."""
    import tempfile
    from pathlib import Path

    from PIL import Image

    from bildsortierer import kern
    with tempfile.TemporaryDirectory() as ordner:
        bild = Image.effect_mandelbrot((1200, 800), (-2, -1.2, 1, 1.2), 60).convert("RGB")
        bild.save(Path(ordner, "a.jpg"))
        bild.resize((300, 200)).save(Path(ordner, "b.webp"))
        ergebnis = kern.analysiere(ordner)
        assert len(ergebnis.gruppen) == 1 and not ergebnis.unlesbar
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
