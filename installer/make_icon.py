"""Zeichnet installer/app.ico: ein großes Bild und davor sein kleines Vorschaubild."""
from pathlib import Path

from PIL import Image, ImageDraw

bild = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
d = ImageDraw.Draw(bild)
d.rounded_rectangle((60, 100, 900, 780), 90, fill="#1f6feb")
d.ellipse((190, 210, 340, 360), fill="#ffd45e")
d.polygon([(130, 700), (400, 380), (560, 570), (670, 450), (840, 700)], fill="white")
d.rounded_rectangle((520, 540, 1000, 940), 80, fill="white")
d.rounded_rectangle((556, 576, 964, 904), 52, fill="#17a673")
d.ellipse((620, 630, 700, 710), fill="#ffd45e")
d.polygon([(596, 868), (730, 716), (806, 802), (860, 744), (930, 868)], fill="white")
bild.resize((256, 256), Image.Resampling.LANCZOS).save(
    Path(__file__).with_name("app.ico"), sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
