"""Fenster des Bildsortierers."""
import ctypes
import json
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from PIL import ImageTk

from . import __version__, kern, updater

EINSTELLUNGEN = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Bildsortierer" / "einstellungen.json"

GRUND, KARTE, RAND = "#f3f5f8", "#ffffff", "#d5dbe3"
TEXT, LEISE = "#1d2733", "#5c6978"
AKZENT, AKZENT_DUNKEL = "#1f6feb", "#1858c0"
GRUEN, ROT = "#1a7f45", "#b3261e"


class Fenster(tk.Tk):
    def __init__(self):
        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except OSError:
                pass
        super().__init__()
        self.title(f"Bildsortierer {__version__}")
        self.faktor = self.winfo_fpixels("1i") / 96
        self.geometry(f"{self.px(1120)}x{self.px(720)}")
        self.minsize(self.px(860), self.px(560))
        self.configure(bg=GRUND)
        symbol = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent / "installer")) / "app.ico"
        if symbol.exists() and sys.platform == "win32":
            self.iconbitmap(default=str(symbol))

        gespeichert = self.lade_einstellungen()
        self.ordner = tk.StringVar(value=gespeichert.get("ordner", ""))
        self.original = tk.StringVar(value=gespeichert.get("original", kern.STANDARD_ORIGINAL))
        self.vorschau = tk.StringVar(value=gespeichert.get("vorschau", kern.STANDARD_VORSCHAU))
        self.nach_laenge = tk.StringVar(value=gespeichert.get("nach_laenge", "1"))
        self.stufen = tk.StringVar(value=gespeichert.get("stufen", kern.STANDARD_STUFEN))
        self.meldung = tk.StringVar(value="Wähle den Ordner mit deinen Bildern und Videos und klicke auf „Prüfen“.")

        self.ergebnis = None
        self.plan = []
        self.zeilen = {}    # Zeile der Liste -> (Bild, Original dazu oder None)
        self.zeile_von = {}  # Pfad -> Zeile
        self.warteschlange = queue.Queue()
        self.abbruch = threading.Event()
        self.arbeitet = False
        self.neu_zeichnen = None
        self.fotos = []     # Tk hält selbst keine Referenz auf Bilder

        self.stile()
        self.aufbau()
        for variable in (self.ordner, self.original, self.vorschau):
            variable.trace_add("write", lambda *_: self.eingabe_geaendert())
        for variable in (self.nach_laenge, self.stufen):
            variable.trace_add("write", lambda *_: self.stufen_geaendert())
        self.zeige_stufen()
        self.release = None
        self.update_schlange = queue.Queue()
        self.knoepfe()
        self.protocol("WM_DELETE_WINDOW", self.schliessen)
        if getattr(sys, "frozen", False):
            self.after(500, self.suche_update, True)

    def px(self, wert):
        return round(wert * self.faktor)

    # ---- Aufbau

    def stile(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        normal = font.nametofont("TkDefaultFont")
        normal.configure(family="Segoe UI", size=10)
        font.nametofont("TkTextFont").configure(family="Segoe UI", size=10)
        fett = ("Segoe UI Semibold", 10)
        s.configure(".", background=GRUND, foreground=TEXT, font="TkDefaultFont", bordercolor=RAND,
                    lightcolor=KARTE, darkcolor=KARTE, focuscolor=AKZENT)
        s.configure("Karte.TFrame", background=KARTE)
        s.configure("Karte.TLabel", background=KARTE)
        s.configure("Leise.TLabel", background=KARTE, foreground=LEISE)
        s.configure("Titel.TLabel", font=("Segoe UI Semibold", 18))
        s.configure("Unter.TLabel", foreground=LEISE)
        s.configure("Kopf.TLabel", background=KARTE, font=fett)
        s.configure("TCheckbutton", background=KARTE)
        s.map("TCheckbutton", background=[("active", KARTE)])
        s.configure("TEntry", fieldbackground=KARTE, padding=self.px(6))
        s.map("TEntry", bordercolor=[("focus", AKZENT)])
        s.configure("TButton", background=KARTE, padding=(self.px(14), self.px(6)), relief="raised")
        s.map("TButton", background=[("disabled", GRUND), ("active", "#e8edf4")],
              foreground=[("disabled", "#8a94a1")])
        s.configure("Akzent.TButton", background=AKZENT, foreground="white", bordercolor=AKZENT,
                    lightcolor=AKZENT, darkcolor=AKZENT, font=fett)
        s.map("Akzent.TButton", background=[("disabled", "#dfe4eb"), ("active", AKZENT_DUNKEL)],
              foreground=[("disabled", "#6f7a88")], bordercolor=[("disabled", RAND)],
              lightcolor=[("disabled", "#dfe4eb")], darkcolor=[("disabled", "#dfe4eb")])
        s.configure("Treeview", background=KARTE, fieldbackground=KARTE, borderwidth=0,
                    rowheight=normal.metrics("linespace") + self.px(8))
        s.map("Treeview", background=[("selected", "#d9e7ff")], foreground=[("selected", TEXT)])
        s.configure("Treeview.Heading", background=GRUND, foreground=LEISE, relief="flat", padding=self.px(6))
        s.configure("Horizontal.TProgressbar", background=AKZENT, troughcolor="#dfe4eb", bordercolor=GRUND,
                    lightcolor=AKZENT, darkcolor=AKZENT, thickness=self.px(6))

    def karte(self, eltern):
        rahmen = tk.Frame(eltern, bg=RAND)
        innen = ttk.Frame(rahmen, style="Karte.TFrame", padding=self.px(14))
        innen.pack(fill="both", expand=True, padx=1, pady=1)
        return rahmen, innen

    def aufbau(self):
        p = self.px
        aussen = ttk.Frame(self, padding=(p(20), p(14)))
        aussen.pack(fill="both", expand=True)

        kopf = ttk.Frame(aussen)
        kopf.pack(fill="x")
        ttk.Label(kopf, text="Bildsortierer", style="Titel.TLabel").pack(side="left")
        self.update_knopf = ttk.Button(kopf, text="Nach Updates suchen", command=self.update_geklickt)
        self.update_knopf.pack(side="right")
        self.update_text = ttk.Label(kopf, text=f"Version {__version__}", style="Unter.TLabel")
        self.update_text.pack(side="right", padx=p(10))
        ttk.Label(aussen, text="Findet zu jeder Vorschau das Original, bei Bildern und Videos, und setzt ein Präfix davor.",
                  style="Unter.TLabel").pack(anchor="w", pady=(0, p(12)))

        rahmen, k = self.karte(aussen)
        rahmen.pack(fill="x")
        k.columnconfigure(1, weight=1)
        ttk.Label(k, text="Ordner", style="Karte.TLabel").grid(row=0, column=0, sticky="w", padx=(0, p(12)))
        self.ordner_feld = ttk.Entry(k, textvariable=self.ordner)
        self.ordner_feld.grid(row=0, column=1, sticky="ew")
        self.waehlen_knopf = ttk.Button(k, text="Ordner wählen …", command=self.waehlen)
        self.waehlen_knopf.grid(row=0, column=2, sticky="ew", padx=(p(10), 0))
        ttk.Label(k, text="Präfixe", style="Karte.TLabel").grid(row=1, column=0, sticky="w", pady=(p(10), 0))
        zeile = ttk.Frame(k, style="Karte.TFrame")
        zeile.grid(row=1, column=1, sticky="w", pady=(p(10), 0))
        self.praefix_felder = []
        for beschriftung, variable in (("Original", self.original), ("Vorschau", self.vorschau)):
            ttk.Label(zeile, text=beschriftung, style="Leise.TLabel").pack(side="left", padx=(0, p(6)))
            feld = ttk.Entry(zeile, textvariable=variable, width=16)
            feld.pack(side="left", padx=(0, p(18)))
            self.praefix_felder.append(feld)
        self.pruefen_knopf = ttk.Button(k, text="Prüfen", style="Akzent.TButton", command=self.pruefen)
        self.pruefen_knopf.grid(row=1, column=2, sticky="ew", padx=(p(10), 0), pady=(p(10), 0))

        zeile = ttk.Frame(k, style="Karte.TFrame")
        zeile.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(p(10), 0))
        ttk.Label(k, text="Videos", style="Karte.TLabel").grid(row=2, column=0, sticky="w", pady=(p(10), 0))
        self.laenge_haken = ttk.Checkbutton(zeile, text="nach Länge in Unterordner, Stufen bis",
                                            variable=self.nach_laenge, onvalue="1", offvalue="0")
        self.laenge_haken.pack(side="left", padx=(0, p(6)))
        self.stufen_feld = ttk.Entry(zeile, textvariable=self.stufen, width=22)
        self.stufen_feld.pack(side="left", padx=(0, p(12)))
        self.stufen_text = ttk.Label(k, style="Leise.TLabel")
        self.stufen_text.grid(row=3, column=1, columnspan=2, sticky="w", pady=(p(4), 0))

        # Fußzeile zuerst packen, damit sie in kleinen Fenstern sichtbar bleibt
        fuss = ttk.Frame(aussen)
        fuss.pack(side="bottom", fill="x", pady=(p(12), 0))
        self.umbenennen_knopf = ttk.Button(fuss, text="Umbenennen", style="Akzent.TButton", command=self.umbenennen)
        self.umbenennen_knopf.pack(side="right")
        self.zurueck_knopf = ttk.Button(fuss, text="Rückgängig machen", command=self.rueckgaengig)
        self.zurueck_knopf.pack(side="right", padx=p(10))
        self.meldung_feld = ttk.Label(fuss, textvariable=self.meldung)
        self.meldung_feld.pack(side="left", fill="x", expand=True)
        self.meldung_feld.bind("<Configure>", lambda e: self.meldung_feld.configure(wraplength=e.width))
        self.balken = ttk.Progressbar(aussen, maximum=1.0)

        mitte = self.mitte = ttk.Frame(aussen)
        mitte.pack(fill="both", expand=True, pady=(p(12), 0))
        mitte.columnconfigure(0, weight=1)
        mitte.rowconfigure(0, weight=1)

        rahmen, k = self.karte(mitte)
        rahmen.grid(row=0, column=0, sticky="nsew")
        k.configure(padding=0)
        k.columnconfigure(0, weight=1)
        k.rowconfigure(0, weight=1)
        self.liste = ttk.Treeview(k, columns=("groesse", "neu", "status"), selectmode="browse")
        for spalte, titel, breite in (("#0", "Datei", 250), ("groesse", "Größe", 145),
                                      ("neu", "Neuer Name", 215), ("status", "Status", 130)):
            self.liste.heading(spalte, text=titel, anchor="w")
            self.liste.column(spalte, width=p(breite), minwidth=p(60), stretch=spalte != "groesse", anchor="w")
        self.liste.tag_configure("original", font=("Segoe UI Semibold", 10))
        self.liste.tag_configure("leise", foreground=LEISE)
        self.liste.tag_configure("fertig", foreground=GRUEN)
        self.liste.tag_configure("fehler", foreground=ROT)
        self.liste.grid(row=0, column=0, sticky="nsew")
        leiste = ttk.Scrollbar(k, command=self.liste.yview)
        leiste.grid(row=0, column=1, sticky="ns")
        self.liste.configure(yscrollcommand=leiste.set)
        self.liste.bind("<<TreeviewSelect>>", lambda _: self.zeige_auswahl())

        rahmen, k = self.karte(mitte)
        rahmen.grid(row=0, column=1, sticky="nsew", padx=(p(12), 0))
        rahmen.configure(width=p(290))
        rahmen.pack_propagate(False)
        k.columnconfigure(0, weight=1)
        self.ansichten = []
        for nr, titel in enumerate(("Original", "Vorschau")):
            ttk.Label(k, text=titel, style="Kopf.TLabel").grid(row=nr * 3, column=0, sticky="w")
            halter = tk.Frame(k, bg=GRUND, height=p(40))
            halter.grid(row=nr * 3 + 1, column=0, sticky="nsew", pady=(p(4), p(2)))
            k.rowconfigure(nr * 3 + 1, weight=1, uniform="bild")
            halter.pack_propagate(False)
            bild = tk.Label(halter, bg=GRUND, fg=LEISE)
            bild.pack(fill="both", expand=True)
            text = ttk.Label(k, style="Leise.TLabel", wraplength=p(255))
            text.grid(row=nr * 3 + 2, column=0, sticky="w", pady=(0, p(8)))
            self.ansichten.append((bild, text))
        halter.bind("<Configure>", lambda _: self.groesse_geaendert())
        self.zeige_auswahl()

    # ---- Einstellungen und Zustand

    def lade_einstellungen(self):
        try:
            daten = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
            return {k: v for k, v in daten.items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            return {}

    def speichere_einstellungen(self):
        try:
            EINSTELLUNGEN.parent.mkdir(parents=True, exist_ok=True)
            EINSTELLUNGEN.write_text(json.dumps({
                "ordner": self.ordner.get(), "original": self.original.get(),
                "vorschau": self.vorschau.get(), "nach_laenge": self.nach_laenge.get(),
                "stufen": self.stufen.get()}, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass  # Einstellungen sind nur Bequemlichkeit

    def ordner_pfad(self):
        text = self.ordner.get().strip().strip('"')
        return Path(text) if text and Path(text).is_dir() else None

    def knoepfe(self):
        ordner = self.ordner_pfad()
        self.pruefen_knopf.configure(text="Abbrechen" if self.arbeitet else "Prüfen")
        self.pruefen_knopf.state(["!disabled" if ordner or self.arbeitet else "disabled"])
        if self.arbeitet:
            self.balken.pack(side="bottom", fill="x", pady=(self.px(10), 0), before=self.mitte)
        else:
            self.balken.pack_forget()
        frei = "disabled" if self.arbeitet else "!disabled"
        for feld in (self.ordner_feld, self.waehlen_knopf, *self.praefix_felder, self.laenge_haken):
            feld.state([frei])
        self.stufen_feld.state([frei if self.nach_laenge.get() == "1" else "disabled"])
        protokoll = ordner and (ordner / kern.PROTOKOLL).exists()
        self.zurueck_knopf.state(["!disabled" if protokoll and not self.arbeitet else "disabled"])
        anzahl = len(self.plan)
        self.umbenennen_knopf.configure(text="1 Datei ändern" if anzahl == 1 else
                                        f"{anzahl} Dateien ändern" if anzahl else "Ändern")
        self.update_knopf.state([frei])
        self.umbenennen_knopf.state(["!disabled" if anzahl and not self.arbeitet else "disabled"])

    def eingabe_geaendert(self):
        # Eine Liste zu anderen Eingaben wäre irreführend
        if self.ergebnis:
            self.leeren()
            self.meldung.set("Eingaben geändert. Klicke noch einmal auf „Prüfen“.")
        self.knoepfe()

    def grenzen(self):
        """Längenstufen in Sekunden, None wenn nicht sortiert wird; ValueError bei falscher Eingabe."""
        return kern.lies_stufen(self.stufen.get()) if self.nach_laenge.get() == "1" else None

    def zeige_stufen(self):
        try:
            grenzen = self.grenzen()
            text = "Ordner: " + "  |  ".join(kern.stufen_namen(grenzen)) if grenzen else \
                "Videos bleiben in ihrem Ordner."
            self.stufen_text.configure(text=text, foreground=LEISE)
        except ValueError as e:
            self.stufen_text.configure(text=str(e), foreground=ROT)

    def stufen_geaendert(self):
        """Ordnet die vorhandene Liste neu, die Dateien müssen dafür nicht noch einmal gelesen werden."""
        self.zeige_stufen()
        if self.ergebnis and not self.arbeitet:
            ergebnis = self.ergebnis
            self.leeren()
            self.zeige_ergebnis(ergebnis)
        self.knoepfe()

    def leeren(self):
        self.ergebnis, self.plan = None, []
        self.zeilen.clear()
        self.zeile_von.clear()
        self.liste.delete(*self.liste.get_children())
        self.balken["value"] = 0
        self.zeige_auswahl()

    def schliessen(self):
        self.abbruch.set()
        self.speichere_einstellungen()
        if self.neu_zeichnen:
            self.after_cancel(self.neu_zeichnen)
        self.destroy()

    # ---- Prüfen

    def waehlen(self):
        auswahl = filedialog.askdirectory(parent=self, title="Ordner mit den Bildern und Videos",
                                          initialdir=self.ordner_pfad() or None)
        if auswahl:
            self.ordner.set(str(Path(auswahl)))

    def pruefen(self):
        if self.arbeitet:
            self.abbruch.set()
            self.meldung.set("Wird abgebrochen …")
            return
        fehler = kern.pruefe_praefixe(self.original.get(), self.vorschau.get())
        try:
            self.grenzen()
        except ValueError as e:
            fehler = fehler or str(e)
        if fehler:
            messagebox.showwarning("Bildsortierer", fehler, parent=self)
            return
        self.leeren()
        self.speichere_einstellungen()
        self.abbruch = threading.Event()
        self.arbeitet = True
        self.knoepfe()
        self.meldung.set("Suche Bilder und Videos …")
        threading.Thread(target=self.arbeit, daemon=True, args=(
            self.ordner_pfad(), (self.original.get(), self.vorschau.get()), self.abbruch, self.warteschlange)).start()
        self.after(50, self.abholen)

    @staticmethod
    def arbeit(ordner, praefixe, abbruch, warteschlange):
        """Läuft im Hintergrund und fasst deshalb kein Tk an."""
        try:
            ergebnis = kern.analysiere(ordner, praefixe, lambda *stand: warteschlange.put(("stand", stand)),
                                       abbruch.is_set)
            warteschlange.put(("fertig", ergebnis))
        except kern.Abgebrochen:
            warteschlange.put(("abgebrochen", None))
        except Exception as e:
            warteschlange.put(("fehler", str(e)))

    def abholen(self):
        stand = None
        while True:
            try:
                art, inhalt = self.warteschlange.get_nowait()
            except queue.Empty:
                break
            if art == "stand":
                stand = inhalt
                continue
            self.arbeitet = False
            self.balken["value"] = 0
            if art == "fertig":
                self.zeige_ergebnis(inhalt)
            elif art == "abgebrochen":
                self.meldung.set("Abgebrochen. Es wurde nichts geändert.")
            else:
                self.meldung.set(f"Prüfen nicht möglich: {inhalt}")
            self.knoepfe()
            return
        if stand and not self.abbruch.is_set():
            text, fertig, gesamt = stand
            self.meldung.set(f"{text}: {fertig} von {gesamt}")
            self.balken["value"] = fertig / max(gesamt, 1)
        self.after(50, self.abholen)

    def zeige_ergebnis(self, ergebnis):
        self.ergebnis = ergebnis
        try:
            grenzen, falsch = self.grenzen(), None
        except ValueError as e:
            grenzen, falsch = None, str(e)
        self.plan = [] if falsch else kern.erstelle_plan(
            ergebnis, self.original.get(), self.vorschau.get(), grenzen)
        ziele = dict(self.plan)

        def zeile(eltern, bild, original, tag=""):
            ziel = ziele.get(bild.pfad)
            if not ziel:
                neu, status = "", "hat schon ein Präfix" if original else "bleibt unverändert"
            else:  # der Zielordner steht in der Überschrift
                neu = ziel.name
                status = "wird umbenannt" if ziel.parent == bild.pfad.parent else "wird verschoben"
            nummer = self.liste.insert(
                eltern, "end", text=str(bild.pfad.relative_to(ergebnis.ordner)), open=True, tags=(tag,),
                values=(bild.groesse, neu, status))
            self.zeilen[nummer] = (bild, original)
            self.zeile_von[bild.pfad] = nummer
            return nummer

        def gruppe(eltern, original, vorschauen):
            oben = zeile(eltern, original, original, "original")
            for v in vorschauen:
                zeile(oben, v, original)

        def ueberschrift(text):
            return self.liste.insert("", "end", text=text, open=True, tags=("original",))

        def nach_laenge(b):
            return bool(grenzen) and kern.ist_video(b.pfad)

        for original, vorschauen in ergebnis.gruppen:
            if not nach_laenge(original):
                gruppe("", original, vorschauen)
        for nr, name in enumerate(kern.stufen_namen(grenzen) if grenzen else []):
            filme = [(o, v) for o, v in [*ergebnis.gruppen, *((b, None) for b in ergebnis.allein)]
                     if nach_laenge(o) and kern.stufe(o, grenzen) == nr]
            if filme:
                oben = ueberschrift(f"Videos {name} ({len(filme)})")
                for film, vorschauen in sorted(filme, key=lambda g: g[0].dauer):
                    if vorschauen:
                        gruppe(oben, film, vorschauen)
                    else:
                        zeile(oben, film, None)
        allein = [b for b in ergebnis.allein if not nach_laenge(b)]
        if allein:
            oben = ueberschrift(f"Ohne Gegenstück ({len(allein)})")
            for b in allein:
                zeile(oben, b, None, "leise")
        if ergebnis.unlesbar:
            oben = self.liste.insert("", "end", text=f"Nicht lesbar ({len(ergebnis.unlesbar)})", open=True,
                                     tags=("original",))
            for pfad, grund in ergebnis.unlesbar:
                self.liste.insert(oben, "end", text=str(pfad.relative_to(ergebnis.ordner)), tags=("fehler",),
                                  values=("", "", grund))

        vorschauen = sum(len(v) for _, v in ergebnis.gruppen)
        if not (ergebnis.gruppen or ergebnis.allein or ergebnis.unlesbar):
            self.meldung.set("In diesem Ordner sind keine Bilder oder Videos.")
        elif falsch:
            self.meldung.set(falsch)
        elif not (ergebnis.gruppen or self.plan):
            self.meldung.set("Keine zusammengehörenden Dateien gefunden, es gibt nichts zu ändern.")
        else:
            text = f"Originale: {len(ergebnis.gruppen)}, Vorschauen: {vorschauen}, " \
                   f"ohne Gegenstück: {len(ergebnis.allein)}. "
            self.meldung.set(text + ("Bitte kurz durchsehen, dann ändern." if self.plan
                                     else "Alles ist schon benannt und einsortiert."))
        if self.zeilen:  # gleich eine Vorschau neben ihrem Original zeigen
            self.liste.selection_set(next((z for z, (b, o) in self.zeilen.items() if o and b is not o),
                                          next(iter(self.zeilen))))

    def groesse_geaendert(self):
        if self.neu_zeichnen:
            self.after_cancel(self.neu_zeichnen)
        self.neu_zeichnen = self.after(120, self.zeige_auswahl)

    def zeige_auswahl(self):
        if self.neu_zeichnen:
            self.after_cancel(self.neu_zeichnen)
            self.neu_zeichnen = None
        auswahl = self.liste.selection()
        if auswahl and "fehler" in self.liste.item(auswahl[0], "tags"):  # in der Spalte ist dafür kaum Platz
            self.meldung.set(f"{self.liste.item(auswahl[0], 'text')}: {self.liste.set(auswahl[0], 'status')}")
        bild, original = self.zeilen.get(auswahl[0], (None, None)) if auswahl else (None, None)
        if original and bild is original:  # beim Original die größte Vorschau danebenstellen
            kinder = self.liste.get_children(auswahl[0])
            bild = self.zeilen[kinder[0]][0] if kinder else None
        self.fotos = []
        for (feld, text), b, leer in zip(self.ansichten, (original, bild), ("kein Original gefunden", "")):
            hinweis = "" if bild is None and original is None else leer
            foto = None
            if b:
                try:
                    klein = kern.standbild(b.pfad, self.px(255))
                    klein.thumbnail((self.px(255), max(feld.master.winfo_height(), self.px(40))))
                    foto = ImageTk.PhotoImage(klein, master=self)
                    self.fotos.append(foto)
                except (OSError, ValueError):
                    hinweis = "lässt sich nicht anzeigen"
            feld.configure(image=foto or "", text=hinweis)
            text.configure(text=f"{b.pfad.name}\n{b.groesse}" if b else "")

    # ---- Update

    def im_hintergrund(self, arbeit, fertig):
        """Führt arbeit(melde) in einem Thread aus und ruft fertig(Ergebnis, Fehler) im Fenster auf."""
        def lauf():
            try:
                self.update_schlange.put((fertig, (arbeit(lambda *s: self.update_schlange.put((self.lade_stand, s))),
                                                   None)))
            except Exception as e:  # kein Netz, GitHub nicht erreichbar, Datenträger voll …
                self.update_schlange.put((fertig, (None, e)))

        def abholen():
            zuletzt = None
            while not self.update_schlange.empty():
                funktion, werte = zuletzt = self.update_schlange.get()
                funktion(*werte)
            if not (zuletzt and zuletzt[0] == fertig):
                self.after(100, abholen)

        threading.Thread(target=lauf, daemon=True).start()
        self.after(100, abholen)

    def suche_update(self, still=False):
        self.update_knopf.configure(text="Suche …", command=lambda: None)

        def fertig(release, fehler):
            self.release = release
            self.update_knopf.configure(text="Nach Updates suchen", command=self.update_geklickt)
            if release:
                self.update_text.configure(text=f"Version {release.version} ist da, du hast {__version__}")
                self.update_knopf.configure(text="Jetzt aktualisieren", style="Akzent.TButton")
            elif fehler and not still:
                self.update_text.configure(text=f"Version {__version__}, GitHub ist gerade nicht erreichbar")
            elif not fehler:
                self.update_text.configure(text=f"Version {__version__} ist aktuell")
        self.im_hintergrund(lambda _: updater.suche(), fertig)

    def update_geklickt(self):
        if not self.release:
            self.suche_update()
            return
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Update", "Aus dem Quelltext gestartet: bitte mit git aktualisieren.", parent=self)
            return
        if not messagebox.askyesno("Update", f"Version {self.release.version} laden und installieren?\n\n"
                                   "Der Bildsortierer schließt sich dabei und startet danach neu.", parent=self):
            return
        self.arbeitet = True  # währenddessen nichts anderes anfangen
        self.knoepfe()
        self.pruefen_knopf.state(["disabled"])
        self.im_hintergrund(lambda melde: updater.lade(self.release, melde), self.update_geladen)

    def lade_stand(self, fertig, gesamt):
        self.meldung.set(f"Lade Update: {fertig / 1e6:.0f} von {gesamt / 1e6:.0f} MB")
        self.balken["value"] = fertig / max(gesamt, 1)

    def update_geladen(self, setup, fehler):
        if not fehler:
            try:
                updater.starte_setup(setup)
                self.schliessen()
                return
            except OSError as e:
                fehler = e
        self.arbeitet = False
        self.meldung.set(f"Update nicht installiert: {fehler}. Es wurde nichts geändert.")
        self.knoepfe()

    # ---- Umbenennen und zurück

    def umbenennen(self):
        ordner = self.ergebnis.ordner
        verschoben = sum(alt.parent != neu.parent for alt, neu in self.plan)
        text = f"{len(self.plan)} Dateien in\n{ordner}\numbenennen?\n\n"
        if verschoben:
            text = f"{len(self.plan)} Dateien in\n{ordner}\nändern?\n\n" \
                   f"Davon werden {verschoben} in Unterordner nach Videolänge verschoben.\n\n"
        if not messagebox.askyesno("Dateien ändern", text + "Mit „Rückgängig machen“ bekommst du die alten Namen "
                                   "und Plätze zurück.", parent=self):
            return
        try:
            meldungen = kern.umbenennen(ordner, self.plan)
        except OSError as e:
            messagebox.showerror("Bildsortierer", f"Nichts geändert, in den Ordner lässt sich nicht schreiben:\n{e}",
                                 parent=self)
            return
        bilder = {bild.pfad: bild for bild, _ in self.zeilen.values()}
        self.plan = []
        fehlgeschlagen = 0
        for alt, neu, fehler in meldungen:
            nummer = self.zeile_von[alt]
            if fehler:
                fehlgeschlagen += 1
                self.liste.set(nummer, "status", f"nicht geändert: {fehler}")
                self.liste.item(nummer, tags=("fehler",))
            else:
                bilder[alt].pfad = neu
                self.liste.item(nummer, text=str(neu.relative_to(ordner)), tags=("fertig",))
                self.liste.set(nummer, "status", "umbenannt" if alt.parent == neu.parent else "verschoben")
        verschoben = sum(alt.parent != neu.parent for alt, neu, fehler in meldungen if not fehler)
        text = f"{len(meldungen) - fehlgeschlagen} Dateien geändert, alle liegen in {ordner}"
        text += f", davon {verschoben} in den Ordnern nach Videolänge." if verschoben else "."
        if fehlgeschlagen:
            text += f" {fehlgeschlagen} nicht geändert, der Grund steht rot in der Liste."
        self.zeige_auswahl()
        self.meldung.set(text)
        self.knoepfe()

    def rueckgaengig(self):
        ordner = self.ordner_pfad()
        if not messagebox.askyesno("Rückgängig machen", f"Allen geänderten Dateien in\n{ordner}\n"
                                   "ihren alten Namen und Platz zurückgeben?", parent=self):
            return
        try:
            meldungen = kern.rueckgaengig(ordner)
        except (OSError, ValueError) as e:
            messagebox.showerror("Bildsortierer", f"Rückgängig machen nicht möglich:\n{e}", parent=self)
            self.knoepfe()
            return
        self.leeren()
        fehler = [(quelle, grund) for quelle, _, grund in meldungen if grund]
        for quelle, grund in fehler:
            self.liste.insert("", "end", text=str(quelle.relative_to(ordner)), tags=("fehler",),
                              values=("", "", f"nicht zurückgesetzt: {grund}"))
        text = f"{len(meldungen) - len(fehler)} Dateien haben wieder ihren alten Namen und Platz."
        if fehler:
            text += f" {len(fehler)} nicht, der Grund steht in der Liste."
        self.meldung.set(text)
        self.knoepfe()


def main():
    Fenster().mainloop()
