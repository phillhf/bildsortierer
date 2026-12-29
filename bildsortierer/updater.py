"""Sucht auf GitHub nach einer neuen Version und startet deren Setup."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from dataclasses import dataclass

from . import __version__

API_URL = "https://api.github.com/repos/phillhf/bildsortierer/releases/latest"
SETUP = re.compile(r"^Bildsortierer-Setup-[\d.]+\.exe$")


@dataclass
class Release:
    version: str
    url: str
    name: str
    digest: str


def version_tupel(text):
    zahlen = [int(n) for n in re.findall(r"\d+", text)[:3]]
    return tuple(zahlen + [0] * (3 - len(zahlen)))


def _anfrage(url):
    return urllib.request.Request(url, headers={"User-Agent": f"Bildsortierer/{__version__}"})


def lies_release(daten, aktuell=__version__):
    """Das Release, falls es neuer ist und ein Setup mit Prüfsumme hat, sonst None."""
    if version_tupel(daten.get("tag_name", "")) <= version_tupel(aktuell):
        return None
    for datei in daten.get("assets", []):
        if SETUP.match(datei.get("name", "")) and (datei.get("digest") or "").startswith("sha256:"):
            return Release(daten["tag_name"].lstrip("v"), datei["browser_download_url"], datei["name"], datei["digest"])
    return None


def suche():
    with urllib.request.urlopen(_anfrage(API_URL), timeout=15) as antwort:
        return lies_release(json.load(antwort))


def lade(release, fortschritt=lambda fertig, gesamt: None):
    ziel = os.path.join(tempfile.mkdtemp(prefix="bildsortierer-update-"), release.name)
    pruefsumme, geladen = hashlib.sha256(), 0
    with urllib.request.urlopen(_anfrage(release.url), timeout=60) as antwort, open(ziel, "wb") as f:
        gesamt = int(antwort.headers.get("Content-Length") or 0)
        while block := antwort.read(256 * 1024):
            f.write(block)
            pruefsumme.update(block)
            geladen += len(block)
            fortschritt(geladen, gesamt)
    if release.digest != f"sha256:{pruefsumme.hexdigest()}":
        os.remove(ziel)
        raise ValueError("die Prüfsumme des Downloads stimmt nicht")
    return ziel


def starte_setup(pfad):
    """Das Setup wartet, bis das Programm beendet ist, und startet danach die neue Version."""
    # Sonst hält sich das neu gestartete Programm für einen Unterprozess des alten
    umgebung = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([pfad, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RESTARTAPP=1"], env=umgebung,
                     close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
