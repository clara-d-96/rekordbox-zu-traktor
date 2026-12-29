#!/usr/bin/env python3
"""
Rekordbox <-> Traktor

Überträgt Beatgrid, BPM, Tonart, Hotcues, Memory Cues, Loops, Bewertung und
Playlists in beide Richtungen:

  Rekordbox -> Traktor:  XML-Export aus Rekordbox wird in die collection.nml eingefügt
  Traktor -> Rekordbox:  aus der collection.nml entsteht eine XML-Datei zum Import

Start mit Fenster (Deutsch/Englisch):  python rekordbox_zu_traktor.py
Im Terminal, Rekordbox -> Traktor:     python rekordbox_zu_traktor.py rekordbox.xml collection.nml
Im Terminal, Traktor -> Rekordbox:     python rekordbox_zu_traktor.py collection.nml neu.xml
Nur Vorschau:                          ... --vorschau
Alle Optionen:                         ... --help

Benötigt nur Python 3.8 oder neuer, keine weiteren Pakete.
Audiodateien werden ausschließlich gelesen, nie verändert.
"""

import argparse
import datetime as dt
import locale
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote

ORDNER_NAME = "Rekordbox Import"
IST_WINDOWS = os.name == "nt"
MAX_HOTCUES = 8  # Traktor hat 8 Hotcue-Plätze, Rekordbox bis zu 16

# Cue-Typen in Traktor (0-3 sind in beiden Programmen identisch)
TYP_CUE, TYP_GRID, TYP_LOOP = 0, 4, 5
RB_LOOP = 4


# ----------------------------------------------------------------------- Sprache

SPRACHEN = {"de": "Deutsch", "en": "English"}
sprache = "de"

# Deutscher Text -> englischer Text. Fehlt ein Eintrag, erscheint der deutsche.
ENGLISCH = {
    # Bericht
    "Tracks in Traktor aktualisiert": "Tracks updated in Traktor",
    "Tracks neu hinzugefügt": "Tracks added",
    "Tracks exportiert": "Tracks exported",
    "Cue-Points übertragen": "Cue points transferred",
    "Loops übertragen": "Loops transferred",
    "Playlists übertragen": "Playlists transferred",
    "MP3s mit Zeitkorrektur (~26 ms)": "MP3s with time correction (~26 ms)",
    "Hotcues I-P, nur als normale Cues gespeichert": "Hot cues I-P, saved as regular cues only",
    "Nicht verändert, weil in Traktor schon eigene Cues oder eine Sperre da sind":
        "Left unchanged because the track already has its own cues or a lock in Traktor",
    "Übersprungen, weil keine lokale Datei (z. B. Streaming)":
        "Skipped because there is no local file (e.g. streaming)",
    "Übersprungen, weil die Audiodatei nicht gefunden wurde":
        "Skipped because the audio file was not found",
    "Ohne Beatgrid (das Zielprogramm analysiert selbst)":
        "No beatgrid (the target software will analyse the track itself)",
    "Variables Beatgrid, auf den ersten Marker vereinfacht":
        "Variable beatgrid, reduced to its first marker",
    "... und {n} weitere": "... and {n} more",
    "(ohne Titel)": "(untitled)",
    # Fehler
    "Rekordbox-XML-Datei": "Rekordbox XML file",
    "Traktor-Collection": "Traktor collection",
    "Datei nicht gefunden: {pfad}": "File not found: {pfad}",
    "{was}: Die Datei ist beschädigt oder kein gültiges XML ({e}).":
        "{was}: the file is damaged or not valid XML ({e}).",
    "{was}: Das ist nicht die richtige Art von Datei: {pfad}":
        "{was}: this is not the right kind of file: {pfad}",
    "Traktor ist noch geöffnet. Bitte erst schließen, sonst überschreibt Traktor die "
    "Änderungen beim Beenden.":
        "Traktor is still open. Please close it first, otherwise Traktor will overwrite "
        "the changes when it quits.",
    "Speichern fehlgeschlagen: {e}": "Saving failed: {e}",
    "Quelle und Ziel sind dieselbe Datei.": "Source and target are the same file.",
    "Die Zieldatei muss auf .xml enden.": "The target file must end in .xml.",
    "Die Datei gibt es schon: {pfad}": "The file already exists: {pfad}",
    "Keine collection.nml gefunden. Bitte den Pfad mit angeben.":
        "No collection.nml found. Please specify the path.",
    # Fenster
    "Richtung": "Direction",
    "Rekordbox-XML": "Rekordbox XML",
    "Speichern unter": "Save as",
    "Auswählen …": "Browse …",
    "Alle Dateien": "All files",
    "Playlists mit übertragen": "Include playlists",
    "Playlists übertragen (in den Ordner „{ordner}“)":
        "Transfer playlists (into the folder “{ordner}”)",
    "Analysesperre setzen, damit Traktor das Grid nicht überschreibt":
        "Set the analysis lock so that Traktor does not overwrite the grid",
    "MP3-Zeitkorrektur (~26 ms, nur bei betroffenen Dateien)":
        "MP3 time correction (~26 ms, affected files only)",
    "Memory Cues auf freie Hotcue-Plätze legen": "Put memory cues into free hot cue slots",
    "Auch Tracks ersetzen, die in Traktor schon Cues oder eine Sperre haben":
        "Also replace tracks that already have cues or a lock in Traktor",
    "Hotcues zusätzlich als Memory Cues anlegen": "Also create a memory cue for every hot cue",
    "Zusätzlicher Versatz in ms (normalerweise 0):": "Additional offset in ms (normally 0):",
    "Vorschau": "Preview",
    "Übertragen": "Transfer",
    "Desktop-Symbol anlegen": "Create desktop icon",
    "Auf dem Desktop liegt jetzt das Symbol „{name}“. Ein Doppelklick darauf startet das "
    "Programm.\n\nDie Programmdatei muss dafür an ihrem Platz bleiben:\n{pfad}":
        "There is now an icon called “{name}” on your desktop. Double-click it to start the "
        "program.\n\nThe program file has to stay where it is:\n{pfad}",
    "Das Desktop-Symbol konnte nicht angelegt werden: {e}":
        "The desktop icon could not be created: {e}",
    "Es fehlt noch etwas": "Something is missing",
    "Bitte beide Dateien auswählen.": "Please select both files.",
    "Versatz": "Offset",
    "Der Versatz muss eine Zahl sein, z. B. 0 oder -12.":
        "The offset must be a number, e.g. 0 or -12.",
    "Einen Moment …": "One moment …",
    "VORSCHAU, es wurde nichts verändert": "PREVIEW, nothing has been changed",
    "FERTIG": "DONE",
    "Sicherung der alten Collection:": "Backup of the old collection:",
    "Gespeichert unter:": "Saved to:",
    "Datei ersetzen?": "Replace file?",
    "Das hat nicht geklappt": "That did not work",
    "Unerwarteter Fehler: {e}": "Unexpected error: {e}",
    "Hinweis: Traktor ist gerade geöffnet. Änderungen seit dem Start fehlen eventuell, "
    "weil Traktor die Collection beim Beenden speichert.":
        "Note: Traktor is currently open. Changes made since it started may be missing, "
        "because Traktor saves the collection when it quits.",
    "So geht's:\n"
    "1. In Rekordbox: Datei > Collection im xml-Format exportieren\n"
    "2. Traktor schließen\n"
    "3. Oben die XML-Datei auswählen, dann „Vorschau“, dann „Übertragen“\n\n"
    "Vor dem Übertragen wird die alte Collection automatisch gesichert.":
        "How it works:\n"
        "1. In Rekordbox: File > Export Collection in xml format\n"
        "2. Close Traktor\n"
        "3. Select the XML file above, then “Preview”, then “Transfer”\n\n"
        "The old collection is backed up automatically before the transfer.",
    "So geht's:\n"
    "1. Traktor schließen, damit die Collection aktuell ist\n"
    "2. Oben „Vorschau“ und dann „Übertragen“ klicken, es entsteht eine XML-Datei\n"
    "3. Die XML-Datei in Rekordbox importieren (die Schritte stehen danach hier)\n\n"
    "Die Traktor-Collection wird dabei nur gelesen.":
        "How it works:\n"
        "1. Close Traktor so that the collection is up to date\n"
        "2. Click “Preview” and then “Transfer” above to create an XML file\n"
        "3. Import the XML file into Rekordbox (the steps will be shown here)\n\n"
        "The Traktor collection is only read, never changed.",
    "So kommt die Datei in Rekordbox:\n"
    "1. Vorher sichern: Datei > Bibliothek > Bibliothek sichern\n"
    "2. Voreinstellungen > Ansicht > Layout: „rekordbox xml“ einschalten\n"
    "3. Voreinstellungen > Erweitert > Datenbank: unter „rekordbox xml“ diese Datei wählen\n"
    "4. Links „rekordbox xml“ aufklappen und auf das Aktualisieren-Symbol klicken\n"
    "5. „Alle Tracks“ öffnen, alles markieren (Strg+A), Rechtsklick > In Collection importieren\n"
    "6. Danach die Playlists per Rechtsklick importieren\n\n"
    "Achtung: Für importierte Tracks können dabei vorhandene Cues und Grids in Rekordbox "
    "ersetzt werden.":
        "How to get the file into Rekordbox:\n"
        "1. Back up first: File > Library > Backup Library\n"
        "2. Preferences > View > Layout: enable “rekordbox xml”\n"
        "3. Preferences > Advanced > Database: choose this file under “rekordbox xml”\n"
        "4. Expand “rekordbox xml” on the left and click the refresh icon\n"
        "5. Open “All Tracks”, select everything (Ctrl+A), right-click > Import To Collection\n"
        "6. Then import the playlists with a right-click\n\n"
        "Caution: this may replace existing cues and grids in Rekordbox for the imported tracks.",
}


def t(text, **werte):
    """Text in der gewählten Sprache, {platzhalter} werden gefüllt."""
    if sprache == "en":
        text = ENGLISCH.get(text, text)
    return text.format(**werte) if werte else text


def systemsprache():
    try:
        name = (locale.getlocale()[0] or os.environ.get("LANG", "")).lower()
    except ValueError:
        name = ""
    return "de" if name.startswith(("de", "german")) else "en"


def setze_sprache(kuerzel):
    global sprache
    sprache = kuerzel if kuerzel in SPRACHEN else "en"


class Fehler(Exception):
    """Fehler, der dem Nutzer als verständlicher Text gezeigt wird."""


@dataclass
class Optionen:
    ueberschreiben: bool = False       # auch Tracks mit eigenen Traktor-Cues ersetzen
    memory_als_hotcue: bool = False    # Memory Cues in freie Hotcue-Plätze legen
    playlists: bool = True
    mp3_korrektur: bool = True
    sperren: bool = True               # Analysesperre setzen
    versatz_ms: float = 0.0            # zusätzlicher Versatz für alle Tracks
    flexibles_grid: bool = True        # mehrere Gridmarker (ab Traktor 4)
    hotcue_als_memory: bool = False    # nur nach Rekordbox: Memory Cue je Hotcue


@dataclass
class Bericht:
    aktualisiert: int = 0
    neu: int = 0
    exportiert: int = 0
    geschuetzt: list = field(default_factory=list)
    kein_dateipfad: list = field(default_factory=list)
    datei_fehlt: list = field(default_factory=list)
    ohne_grid: list = field(default_factory=list)
    grid_vereinfacht: list = field(default_factory=list)
    mp3_verschoben: int = 0
    cues: int = 0
    loops: int = 0
    ohne_hotcue_platz: int = 0
    playlists: int = 0
    nach_rekordbox: bool = False

    def text(self):
        if self.nach_rekordbox:
            zahlen = [(t("Tracks exportiert"), self.exportiert)]
        else:
            zahlen = [(t("Tracks in Traktor aktualisiert"), self.aktualisiert),
                      (t("Tracks neu hinzugefügt"), self.neu)]
        zahlen += [
            (t("Cue-Points übertragen"), self.cues),
            (t("Loops übertragen"), self.loops),
            (t("Playlists übertragen"), self.playlists),
            (t("MP3s mit Zeitkorrektur (~26 ms)"), self.mp3_verschoben),
        ]
        if self.ohne_hotcue_platz:
            zahlen.append((t("Hotcues I-P, nur als normale Cues gespeichert"),
                           self.ohne_hotcue_platz))
        breite = max(len(name) for name, _ in zahlen) + 2
        z = [f"{name + ':':<{breite}}{wert}" for name, wert in zahlen]
        for titel, liste in (
            (t("Nicht verändert, weil in Traktor schon eigene Cues oder eine Sperre da sind"),
             self.geschuetzt),
            (t("Übersprungen, weil keine lokale Datei (z. B. Streaming)"), self.kein_dateipfad),
            (t("Übersprungen, weil die Audiodatei nicht gefunden wurde"), self.datei_fehlt),
            (t("Ohne Beatgrid (das Zielprogramm analysiert selbst)"), self.ohne_grid),
            (t("Variables Beatgrid, auf den ersten Marker vereinfacht"), self.grid_vereinfacht),
        ):
            if liste:
                z += ["", f"{titel}: {len(liste)}"]
                z += [f"   - {name}" for name in liste[:15]]
                if len(liste) > 15:
                    z.append("   " + t("... und {n} weitere", n=len(liste) - 15))
        return "\n".join(z)


# --------------------------------------------------------------- Hilfsfunktionen

def zahl(wert, ersatz=0.0):
    try:
        return float(str(wert).replace(",", "."))
    except (TypeError, ValueError):
        return ersatz


def xml_laden(pfad, wurzel):
    was = t("Rekordbox-XML-Datei") if wurzel == "DJ_PLAYLISTS" else t("Traktor-Collection")
    try:
        root = ET.parse(pfad).getroot()
    except FileNotFoundError:
        raise Fehler(t("Datei nicht gefunden: {pfad}", pfad=pfad))
    except ET.ParseError as e:
        raise Fehler(t("{was}: Die Datei ist beschädigt oder kein gültiges XML ({e}).",
                       was=was, e=e))
    if root.tag != wurzel or root.find("COLLECTION") is None:
        raise Fehler(t("{was}: Das ist nicht die richtige Art von Datei: {pfad}",
                       was=was, pfad=pfad))
    return root


TONARTEN = ("C Db D Eb E F F# G Ab A Bb B "
            "Cm Dbm Dm Ebm Em Fm F#m Gm Abm Am Bbm Bm").split()


def tonart(text):
    """Tonart -> Traktor-Zahl. 0-11 = C-Dur bis H-Dur, 12-23 = c-Moll bis h-Moll."""
    name = (text or "").strip().replace("♯", "#").replace("♭", "b")
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([ABabdmDM])", name)
    if m:
        n, art = int(m[1]), m[2]
        if art in "ABab":                        # Camelot: 8B = C-Dur, 8A = a-Moll
            schritte, moll = n - 8, art in "Aa"
        else:                                    # Open Key: 1d = C-Dur, 1m = a-Moll
            schritte, moll = n - 1, art in "mM"
        ton = ((9 if moll else 0) + 7 * schritte) % 12
        return ton + (12 if moll else 0)
    m = re.fullmatch(r"([A-Ga-g])([#b]?)\s*(m|min|minor|maj|major|)", name)
    if not m:
        return None
    ton = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m[1].upper()]
    ton = (ton + {"#": 1, "b": -1, "": 0}[m[2]]) % 12
    return ton + (12 if m[3] in ("m", "min", "minor") else 0)


# ------------------------------------------------------------------ Dateipfade

def rb_pfad(location):
    """file://localhost/C:/Musik/a%20b.mp3 -> C:/Musik/a b.mp3 (None bei Streaming)"""
    m = re.match(r"file://(?:localhost)?/(.*)", location or "", re.S)
    if not m:
        return None
    p = unquote(m[1])
    if re.match(r"[A-Za-z]:/", p):
        return p
    # macOS-Pfade beginnen mit bekannten Wurzelordnern; "soundcloud:tracks:1" nicht
    p = "/" + p.lstrip("/")
    return p if re.match(r"/(Users|Volumes|home|tmp|private|Music)/", p) else None


def pfad_key(p):
    return unicodedata.normalize("NFC", p).casefold()


class Laufwerke:
    """Übersetzt zwischen normalen Pfaden und Traktors LOCATION-Schreibweise."""

    def __init__(self, eintraege):
        self.ids = {}
        self.mac_start = None
        for e in eintraege:
            loc = e.find("LOCATION")
            if loc is None:
                continue
            v = loc.get("VOLUME", "")
            self.ids.setdefault(v, loc.get("VOLUMEID", ""))
            if loc.get("DIR", "").startswith("/:Users/:") and not re.fullmatch("[A-Za-z]:", v):
                self.mac_start = v

    def _mac_startvolume(self):
        if self.mac_start is None:
            self.mac_start = "Macintosh HD"
            try:
                for v in Path("/Volumes").iterdir():
                    if v.is_symlink() and os.path.realpath(v) == "/":
                        self.mac_start = v.name
            except OSError:
                pass
        return self.mac_start

    def _id(self, volume):
        if volume not in self.ids:
            wert = volume
            if os.name == "nt":
                import ctypes
                nr = ctypes.c_uint32()
                if ctypes.windll.kernel32.GetVolumeInformationW(
                        volume + "\\", None, 0, ctypes.byref(nr), None, None, None, 0):
                    wert = f"{nr.value:08x}"
            self.ids[volume] = wert
        return self.ids[volume]

    def nach_traktor(self, pfad):
        if re.match(r"[A-Za-z]:/", pfad):
            volume, rest = pfad[:2].upper(), pfad[3:]
        elif pfad.startswith("/Volumes/"):
            volume, _, rest = pfad[len("/Volumes/"):].partition("/")
        else:
            volume, rest = self._mac_startvolume(), pfad[1:]
        teile = [t.replace(":", "//") for t in rest.split("/") if t]
        ordner = "/:" + "".join(t + "/:" for t in teile[:-1])
        return {"DIR": ordner, "FILE": teile[-1], "VOLUME": volume, "VOLUMEID": self._id(volume)}

    @staticmethod
    def von_traktor(loc):
        return loc.get("VOLUME", "") + loc.get("DIR", "") + loc.get("FILE", "")

    def nach_pfad(self, loc):
        """LOCATION -> normaler Dateipfad (None, wenn es keine lokale Datei ist)"""
        volume, ordner, datei = (loc.get(k, "") for k in ("VOLUME", "DIR", "FILE"))
        if not volume or not datei or not ordner.startswith("/:"):
            return None
        teile = [x.replace("//", ":") for x in ordner.split("/:") if x]
        rest = "/".join(teile + [datei.replace("//", ":")])
        if re.fullmatch("[A-Za-z]:", volume):
            return f"{volume}/{rest}"
        if volume == self._mac_startvolume():
            return "/" + rest
        return f"/Volumes/{volume}/{rest}"


# ------------------------------------------------------------- MP3-Zeitkorrektur

def _crc16(daten):
    crc = 0
    for b in daten:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def mp3_versatz_ms(pfad):
    """
    Manche MP3s beginnen mit einem Info-Frame, den Rekordbox überspringt, Traktor
    aber als Musik mitzählt. Dann liegt in Traktor alles um einen Frame (~26 ms)
    später. Hintergrund: github.com/digital-dj-tools/dj-data-converter/issues/3
    """
    with open(pfad, "rb") as f:
        kopf = f.read(10)
        start = 0
        while len(kopf) == 10 and kopf[:3] == b"ID3":
            g = kopf[6:10]
            start += 10 + (g[0] << 21 | g[1] << 14 | g[2] << 7 | g[3])
            if kopf[5] & 0x10:
                start += 10
            f.seek(start)
            kopf = f.read(10)
        f.seek(start)
        d = f.read(65536)

    # ersten gültigen Layer-III-Frame suchen
    for i in range(max(0, len(d) - 200)):
        if d[i] != 0xFF or d[i + 1] & 0xE0 != 0xE0:
            continue
        version, layer = d[i + 1] >> 3 & 3, d[i + 1] >> 1 & 3
        rate, sr = d[i + 2] >> 4, d[i + 2] >> 2 & 3
        if version != 1 and layer == 1 and rate not in (0, 15) and sr != 3:
            break
    else:
        return 0.0

    mpeg1 = version == 3
    mono = d[i + 3] >> 6 == 3
    hz = (44100, 48000, 32000)[sr] // {3: 1, 2: 2, 0: 4}[version]
    frame_ms = (1152 if mpeg1 else 576) / hz * 1000
    x = i + 4 + ((17 if mono else 32) if mpeg1 else (9 if mono else 17))

    if d[x:x + 4] not in (b"Xing", b"Info"):
        return 0.0                                       # Fall A: kein Info-Frame
    flags = d[x + 7]
    lame = x + 8 + 4 * bool(flags & 1) + 4 * bool(flags & 2) \
        + 100 * bool(flags & 4) + 4 * bool(flags & 8)
    if d[lame:lame + 4] != b"LAME":
        return frame_ms                                  # Fall B: Lavc/Lavf oder nur Xing
    crc_pos = lame + 34
    if _crc16(d[i:crc_pos]) != int.from_bytes(d[crc_pos:crc_pos + 2], "big"):
        return frame_ms                                  # Fall C: LAME-Prüfsumme ungültig
    return 0.0                                           # Fall D: alles in Ordnung


# --------------------------------------------------------------------- Beatgrid

def gridmarker(track):
    """
    TEMPO-Elemente -> [(Sekunden, BPM)], jeder Marker auf einer "1".
    Traktor zählt ab dem Marker einen neuen Takt, Rekordbox-Marker dürfen dagegen
    auf jedem Schlag liegen (Battito 1-4).
    """
    roh = []
    for tempo in track.findall("TEMPO"):
        bpm = zahl(tempo.get("Bpm"))
        if bpm > 0:
            takt = int(zahl((tempo.get("Metro") or "4/4").split("/")[0], 4)) or 4
            roh.append((zahl(tempo.get("Inizio")), bpm,
                        int(zahl(tempo.get("Battito"), 1)) or 1, takt))
    roh.sort()
    marker = []          # (Sekunden, BPM, Schlagnummer, gehört BPM zu ganzem Abschnitt?)
    schlag = 0
    for i, (start, bpm, zaehl, takt) in enumerate(roh):
        ende = roh[i + 1][0] if i + 1 < len(roh) else float("inf")
        bis_eins = (1 - zaehl) % takt
        pos = start + bis_eins * 60 / bpm
        if pos < ende - 0.001:
            marker.append([pos, bpm, schlag + bis_eins])
        elif marker:
            marker[-1].append("mittel")   # Abschnitt ohne "1": Tempo mitteln
        if ende != float("inf"):
            schlag += round((ende - start) * bpm / 60)
    if not marker and roh:
        marker = [[roh[0][0], roh[0][1], 0]]

    ergebnis = []
    for i, m in enumerate(marker):
        pos, bpm, nr = m[:3]
        if len(m) > 3 and i + 1 < len(marker):
            dauer, schlaege = marker[i + 1][0] - pos, marker[i + 1][2] - nr
            if dauer > 0 and schlaege > 0:
                bpm = 60 * schlaege / dauer
        if ergebnis:                       # überflüssige Marker weglassen
            p0, b0 = ergebnis[-1]
            takte = (pos - p0) * b0 / 240
            if abs(b0 - bpm) < 0.005 and abs(takte - round(takte)) * 240 / b0 < 0.002:
                continue
        ergebnis.append((pos, bpm))
    return ergebnis


# -------------------------------------------------------------------- Cue-Points

def cue(name, typ, start_ms, laenge_ms=0.0, hotcue=-1, bpm=None):
    e = ET.Element("CUE_V2", {
        "NAME": name or "n.n.", "DISPL_ORDER": "0", "TYPE": str(typ),
        "START": f"{max(0.0, start_ms):.6f}", "LEN": f"{laenge_ms:.6f}",
        "REPEATS": "-1", "HOTCUE": str(hotcue)})
    if bpm is not None:
        ET.SubElement(e, "GRID", {"BPM": f"{bpm:.6f}"})
    return e


def cues_bauen(track, versatz, opt, bericht):
    hot, memory = [], []
    for p in track.findall("POSITION_MARK"):
        typ = int(zahl(p.get("Type")))
        start = zahl(p.get("Start")) * 1000
        laenge = 0.0
        if typ == RB_LOOP:
            typ = TYP_LOOP
            laenge = max(0.0, zahl(p.get("End")) * 1000 - start)
        elif typ not in (0, 1, 2, 3):
            typ = TYP_CUE
        nr = int(zahl(p.get("Num"), -1))
        (hot if nr >= 0 else memory).append((nr, p.get("Name", ""), typ, start, laenge))

    # Memory Cues weglassen, die exakt auf einem gleichartigen Hotcue liegen
    memory = [m for m in memory
              if not any(h[2] == m[2] and abs(h[3] - m[3]) < 1 and abs(h[4] - m[4]) < 1
                         for h in hot)]
    belegt = {h[0] for h in hot if h[0] < MAX_HOTCUES}
    frei = [n for n in range(MAX_HOTCUES) if n not in belegt]

    ergebnis = []
    for nr, name, typ, start, laenge in sorted(hot) + sorted(memory, key=lambda m: m[3]):
        if nr >= MAX_HOTCUES:
            bericht.ohne_hotcue_platz += 1
            nr = -1
        elif nr < 0 and opt.memory_als_hotcue and frei:
            nr = frei.pop(0)
        ergebnis.append(cue(name, typ, start + versatz, laenge, nr))
        if typ == TYP_LOOP:
            bericht.loops += 1
        else:
            bericht.cues += 1
    return ergebnis


# ---------------------------------------------------------------------- Einträge

REIHENFOLGE = ["LOCATION", "ALBUM", "MODIFICATION_INFO", "INFO", "TEMPO", "LOUDNESS",
               "MUSICAL_KEY", "LOOPINFO", "CUE_V2"]


def kind(eintrag, tag):
    """Vorhandenes Unterelement holen oder an der richtigen Stelle anlegen."""
    e = eintrag.find(tag)
    if e is None:
        rang = REIHENFOLGE.index(tag)
        pos = 0
        for i, k in enumerate(eintrag):
            if k.tag in REIHENFOLGE and REIHENFOLGE.index(k.tag) < rang:
                pos = i + 1
        e = ET.Element(tag)
        eintrag.insert(pos, e)
    return e


def neuer_eintrag(track, ort):
    e = ET.Element("ENTRY", {"TITLE": track.get("Name", ""), "ARTIST": track.get("Artist", "")})
    ET.SubElement(e, "LOCATION", ort)
    if track.get("Album"):
        a = ET.SubElement(e, "ALBUM", {"TITLE": track.get("Album")})
        if zahl(track.get("TrackNumber")) > 0:
            a.set("TRACK", track.get("TrackNumber"))
    ET.SubElement(e, "MODIFICATION_INFO", {"AUTHOR_TYPE": "user"})
    info = ET.SubElement(e, "INFO")
    for nml, rb in (("GENRE", "Genre"), ("LABEL", "Label"), ("COMMENT", "Comments"),
                    ("REMIXER", "Remixer"), ("MIX", "Mix"), ("KEY", "Tonality")):
        if track.get(rb):
            info.set(nml, track.get(rb))
    if zahl(track.get("BitRate")) > 0:
        info.set("BITRATE", str(int(zahl(track.get("BitRate")) * 1000)))
    if zahl(track.get("TotalTime")) > 0:
        info.set("PLAYTIME", str(int(zahl(track.get("TotalTime")))))
        info.set("PLAYTIME_FLOAT", f"{zahl(track.get('TotalTime')):.6f}")
    if zahl(track.get("Size")) > 0:
        info.set("FILESIZE", str(int(zahl(track.get("Size")) / 1024)))
    if zahl(track.get("Year")) > 0:
        info.set("RELEASE_DATE", f"{int(zahl(track.get('Year')))}/1/1")
    m = re.match(r"(\d{4})-(\d\d?)-(\d\d?)", track.get("DateAdded", ""))
    if m:
        info.set("IMPORT_DATE", f"{int(m[1])}/{int(m[2])}/{int(m[3])}")
    return e


def ist_geschuetzt(eintrag):
    if eintrag.get("LOCK") == "1":
        return True
    # Traktor legt Gridmarker und auf Wunsch einen Load-Marker selbst an
    return any(c.get("TYPE") not in ("3", "4") for c in eintrag.findall("CUE_V2"))


def mp3_korrektur(pfad, opt, bericht):
    """Um so viele ms liegt dieser Track in Traktor später als in Rekordbox."""
    if not opt.mp3_korrektur or not pfad.lower().endswith(".mp3"):
        return 0.0
    try:
        v = mp3_versatz_ms(pfad)
    except (OSError, IndexError):
        return 0.0
    if v:
        bericht.mp3_verschoben += 1
    return v


def analyse_schreiben(eintrag, track, pfad, name, opt, bericht):
    versatz = opt.versatz_ms + mp3_korrektur(pfad, opt, bericht)

    grid = gridmarker(track)
    if len(grid) > 1 and not opt.flexibles_grid:
        bericht.grid_vereinfacht.append(name)
        grid = grid[:1]
    if grid:
        kind(eintrag, "TEMPO").attrib.update(BPM=f"{grid[0][1]:.6f}", BPM_QUALITY="100.000000")
        grid_cues = [cue("AutoGrid" if i == 0 else "Beat Marker", TYP_GRID,
                         s * 1000 + versatz, bpm=b) for i, (s, b) in enumerate(grid)]
    else:
        bericht.ohne_grid.append(name)
        grid_cues = [c for c in eintrag.findall("CUE_V2") if c.get("TYPE") == "4"]

    k = tonart(track.get("Tonality"))
    if k is not None:
        kind(eintrag, "MUSICAL_KEY").set("VALUE", str(k))
        kind(eintrag, "INFO").set("KEY", track.get("Tonality"))
    if zahl(track.get("Rating")) > 0:
        info = kind(eintrag, "INFO")
        if zahl(info.get("RANKING")) == 0:
            info.set("RANKING", str(int(zahl(track.get("Rating")))))

    neue = cues_bauen(track, versatz, opt, bericht)
    if neue or grid:
        # Ohne Rekordbox-Cues bleiben vorhandene Traktor-Cues stehen
        if not neue:
            neue = [c for c in eintrag.findall("CUE_V2") if c.get("TYPE") != "4"]
        for c in eintrag.findall("CUE_V2"):
            eintrag.remove(c)
        for c in reversed(grid_cues + neue):
            rang = max((i + 1 for i, el in enumerate(eintrag)
                        if el.tag in REIHENFOLGE and el.tag != "CUE_V2"), default=0)
            eintrag.insert(rang, c)

    jetzt = dt.datetime.now()
    eintrag.set("MODIFIED_DATE", f"{jetzt.year}/{jetzt.month}/{jetzt.day}")
    eintrag.set("MODIFIED_TIME", str(jetzt.hour * 3600 + jetzt.minute * 60 + jetzt.second))
    if opt.sperren and grid:
        eintrag.set("LOCK", "1")
        eintrag.set("LOCK_MODIFICATION_TIME", jetzt.strftime("%Y-%m-%dT%H:%M:%S"))


# --------------------------------------------------------------------- Playlists

def playlists_schreiben(rb, nml, keys, bericht):
    quelle = rb.find("PLAYLISTS/NODE")
    if quelle is None:
        return
    per_id = {e.get("TrackID"): e.get("Location") for e in rb.find("COLLECTION")}

    def bauen(node):
        if node.get("Type") == "0":
            ziel = ET.Element("NODE", {"TYPE": "FOLDER", "NAME": node.get("Name", "")})
            sub = ET.SubElement(ziel, "SUBNODES")
            for k in node.findall("NODE"):
                sub.append(bauen(k))
            sub.set("COUNT", str(len(sub)))
            return ziel
        ziel = ET.Element("NODE", {"TYPE": "PLAYLIST", "NAME": node.get("Name", "")})
        pl = ET.SubElement(ziel, "PLAYLIST", {"ENTRIES": "0", "TYPE": "LIST",
                                              "UUID": uuid.uuid4().hex})
        for tr in node.findall("TRACK"):
            ort = tr.get("Key") if node.get("KeyType") == "1" else per_id.get(tr.get("Key"))
            key = keys.get(pfad_key(rb_pfad(ort) or ""))
            if key:
                e = ET.SubElement(pl, "ENTRY")
                ET.SubElement(e, "PRIMARYKEY", {"TYPE": "TRACK", "KEY": key})
        pl.set("ENTRIES", str(len(pl)))
        bericht.playlists += 1
        return ziel

    if not quelle.findall("NODE"):
        return
    ordner = bauen(quelle)
    ordner.set("NAME", ORDNER_NAME)

    wurzel = nml.find("PLAYLISTS")
    if wurzel is None:
        wurzel = ET.SubElement(nml, "PLAYLISTS")
    root = wurzel.find("NODE")
    if root is None:
        root = ET.SubElement(wurzel, "NODE", {"TYPE": "FOLDER", "NAME": "$ROOT"})
    sub = root.find("SUBNODES")
    if sub is None:
        sub = ET.SubElement(root, "SUBNODES")
    for alt in sub.findall("NODE"):
        if alt.get("NAME") == ORDNER_NAME and alt.get("TYPE") == "FOLDER":
            sub.remove(alt)
    sub.append(ordner)
    sub.set("COUNT", str(len(sub)))


# --------------------------------------------------------- Traktor -> Rekordbox

# Rekordbox kennt nur Cues und Loops. Die anderen Traktor-Typen werden zu Cues,
# erkennbar an der Farbe und, falls unbenannt, am Namen.
#          Traktor-Typ: (Name, Farbe)
CUE_ARTEN = {0: ("", (40, 226, 20)), 1: ("Fade In", (222, 68, 207)),
             2: ("Fade Out", (222, 68, 207)), 3: ("Load", (180, 190, 4)),
             4: ("Grid", (255, 255, 255)), 5: ("", (255, 140, 0))}

DATEIARTEN = {".mp3": "MP3 File", ".wav": "WAV File", ".aif": "AIFF File", ".aiff": "AIFF File",
              ".flac": "FLAC File", ".m4a": "M4A File", ".mp4": "M4A File", ".aac": "AAC File"}


def cue_typ(c):
    return int(zahl(c.get("TYPE")))


def tempos_bauen(eintrag, versatz):
    """Traktor-Gridmarker -> TEMPO-Elemente. Jeder Marker ist in Traktor eine "1"."""
    marker = [c for c in eintrag.findall("CUE_V2") if cue_typ(c) == TYP_GRID]
    if any(c.find("GRID") is not None for c in marker):
        # Traktor 4: nur Marker mit GRID bilden das Grid, die übrigen sind Hotcues
        marker = [c for c in marker if c.find("GRID") is not None]
    tempo = eintrag.find("TEMPO")
    standard = zahl(tempo.get("BPM")) if tempo is not None else 0
    werte = set()
    for c in marker:
        g = c.find("GRID")
        # Rekordbox speichert BPM mit zwei Nachkommastellen
        bpm = round((zahl(g.get("BPM")) if g is not None else 0) or standard, 2)
        if bpm > 0:
            werte.add(((zahl(c.get("START")) + versatz) / 1000, bpm))
    ergebnis = []
    for i, (start, bpm) in enumerate(sorted(werte)):
        if i == 0:
            start %= 240 / bpm         # in ganzen Takten an den Track-Anfang rücken
        elif start <= 0:
            continue
        ergebnis.append(ET.Element("TEMPO", {"Inizio": f"{start:.3f}", "Bpm": f"{bpm:.2f}",
                                             "Metro": "4/4", "Battito": "1"}))
    return ergebnis


def marks_bauen(eintrag, versatz, opt, bericht):
    """Traktor-Cues -> POSITION_MARK-Elemente"""
    hot, memory = [], []
    for c in eintrag.findall("CUE_V2"):
        typ, nr = cue_typ(c), int(zahl(c.get("HOTCUE"), -1))
        if typ not in CUE_ARTEN or (typ == TYP_GRID and nr < 0):
            continue
        start = max(0.0, zahl(c.get("START")) + versatz) / 1000
        laenge = zahl(c.get("LEN")) / 1000 if typ == TYP_LOOP else 0
        ersatzname, farbe = CUE_ARTEN[typ]
        name = c.get("NAME", "")
        if name in ("", "n.n.", "AutoGrid", "Beat Marker"):
            name = ersatzname
        werte = {"Name": name, "Type": "0", "Start": f"{start:.3f}"}
        if laenge > 0:
            werte.update(Type=str(RB_LOOP), End=f"{start + laenge:.3f}")
            bericht.loops += 1
        else:
            bericht.cues += 1
        if nr >= 0:
            hot.append((nr, {**werte, "Num": str(nr), "Red": str(farbe[0]),
                             "Green": str(farbe[1]), "Blue": str(farbe[2])}))
        if nr < 0 or opt.hotcue_als_memory:
            memory.append((start, {**werte, "Num": "-1"}))
    return [ET.Element("POSITION_MARK", w)
            for _, w in sorted(memory, key=lambda m: m[0]) + sorted(hot, key=lambda h: h[0])]


def rb_track(eintrag, pfad, nr):
    """Metadaten eines Traktor-Eintrags als TRACK-Element"""
    info, album = ({} if e is None else e.attrib
                   for e in (eintrag.find("INFO"), eintrag.find("ALBUM")))
    w = {"TrackID": str(nr), "Name": eintrag.get("TITLE") or Path(pfad).stem,
         "Artist": eintrag.get("ARTIST", ""), "Album": album.get("TITLE", ""),
         "Genre": info.get("GENRE", ""),
         "Kind": DATEIARTEN.get(os.path.splitext(pfad)[1].lower(), ""),
         "TotalTime": str(int(zahl(info.get("PLAYTIME_FLOAT")) or zahl(info.get("PLAYTIME")))),
         "TrackNumber": str(int(zahl(album.get("TRACK")))),
         "BitRate": str(int(zahl(info.get("BITRATE")) / 1000)),
         "Comments": info.get("COMMENT", ""),
         "PlayCount": str(int(zahl(info.get("PLAYCOUNT")))),
         "Rating": str(min(5, max(0, round(zahl(info.get("RANKING")) / 51))) * 51),
         "Location": "file://localhost/" + quote(pfad.lstrip("/"), safe="/:"),
         "Remixer": info.get("REMIXER", ""), "Label": info.get("LABEL", ""),
         "Mix": info.get("MIX", "")}
    try:
        w["Size"] = str(os.path.getsize(pfad))
    except OSError:
        pass
    m = re.match(r"(\d{4})/", info.get("RELEASE_DATE", ""))
    if m:
        w["Year"] = m[1]
    m = re.match(r"(\d{4})/(\d\d?)/(\d\d?)", info.get("IMPORT_DATE", ""))
    if m:
        w["DateAdded"] = f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}"
    tempo, key = eintrag.find("TEMPO"), eintrag.find("MUSICAL_KEY")
    if tempo is not None and zahl(tempo.get("BPM")) > 0:
        w["AverageBpm"] = f"{zahl(tempo.get('BPM')):.2f}"
    nummer = int(zahl(key.get("VALUE"), -1)) if key is not None else tonart(info.get("KEY"))
    if nummer is not None and 0 <= nummer < 24:
        w["Tonality"] = TONARTEN[nummer]
    return ET.Element("TRACK", w)


def rb_playlists(nml, ids, bericht):
    """Playlist-Baum für Rekordbox. Smart-Playlists haben dort kein Gegenstück."""
    def fuellen(ziel, quelle):
        namen = set()
        for node in quelle.findall("SUBNODES/NODE"):
            typ, basis = node.get("TYPE"), node.get("NAME", "")
            if typ not in ("FOLDER", "PLAYLIST") or basis in ("_LOOPS", "_RECORDINGS"):
                continue
            name, n = basis, 2               # Rekordbox verlangt eindeutige Namen je Ebene
            while name in namen:
                name, n = f"{basis} ({n})", n + 1
            namen.add(name)
            if typ == "FOLDER":
                fuellen(ET.SubElement(ziel, "NODE", {"Name": name, "Type": "0"}), node)
                continue
            pl = ET.SubElement(ziel, "NODE", {"Name": name, "Type": "1", "KeyType": "0"})
            for k in node.findall("PLAYLIST/ENTRY/PRIMARYKEY"):
                nr = ids.get(pfad_key(k.get("KEY", "")))
                if nr:
                    ET.SubElement(pl, "TRACK", {"Key": nr})
            pl.set("Entries", str(len(pl)))
            bericht.playlists += 1
        ziel.set("Count", str(len(ziel)))

    wurzel = ET.Element("NODE", {"Type": "0", "Name": "ROOT", "Count": "0"})
    quelle = nml.find("PLAYLISTS/NODE")
    if quelle is not None:
        fuellen(wurzel, quelle)
    return wurzel


def nach_rekordbox(nml_pfad, opt):
    """Traktor -> Rekordbox. Gibt (XML-Baum, Bericht) zurück, ändert keine Datei."""
    nml = xml_laden(nml_pfad, "NML")
    eintraege = nml.find("COLLECTION").findall("ENTRY")
    laufwerke = Laufwerke(eintraege)
    rb = ET.Element("DJ_PLAYLISTS", {"Version": "1.0.0"})
    ET.SubElement(rb, "PRODUCT", {"Name": "rekordbox-zu-traktor", "Version": "2.0", "Company": ""})
    sammlung = ET.SubElement(rb, "COLLECTION")
    bericht, ids = Bericht(nach_rekordbox=True), {}

    for e in eintraege:
        loc = e.find("LOCATION")
        name = " - ".join(x for x in (e.get("ARTIST"), e.get("TITLE")) if x) \
            or (loc.get("FILE") if loc is not None else "") or t("(ohne Titel)")
        pfad = laufwerke.nach_pfad(loc) if loc is not None else None
        if not pfad:
            bericht.kein_dateipfad.append(name)
            continue
        if not os.path.isfile(pfad):
            bericht.datei_fehlt.append(name)
            continue
        nr = len(sammlung) + 1
        track = rb_track(e, pfad, nr)
        versatz = opt.versatz_ms - mp3_korrektur(pfad, opt, bericht)
        tempos = tempos_bauen(e, versatz)
        if not tempos:
            bericht.ohne_grid.append(name)
        track.extend(tempos)
        track.extend(marks_bauen(e, versatz, opt, bericht))
        sammlung.append(track)
        ids[pfad_key(Laufwerke.von_traktor(loc))] = str(nr)
        bericht.exportiert += 1

    sammlung.set("Entries", str(len(sammlung)))
    playlists = ET.SubElement(rb, "PLAYLISTS")
    if opt.playlists:
        playlists.append(rb_playlists(nml, ids, bericht))
    else:
        ET.SubElement(playlists, "NODE", {"Type": "0", "Name": "ROOT", "Count": "0"})
    return rb, bericht


# ------------------------------------------------------------------------ Ablauf

def umwandeln(xml_pfad, nml_pfad, opt):
    """Rekordbox -> Traktor. Liest beide Dateien und gibt (geänderte Collection, Bericht) zurück."""
    rb = xml_laden(xml_pfad, "DJ_PLAYLISTS")
    nml = xml_laden(nml_pfad, "NML")
    sammlung = nml.find("COLLECTION")
    laufwerke = Laufwerke(sammlung)
    vorhanden = {}
    for e in sammlung.findall("ENTRY"):
        if e.find("LOCATION") is not None:
            vorhanden[pfad_key(Laufwerke.von_traktor(e.find("LOCATION")))] = e

    bericht, keys = Bericht(), {}
    for track in rb.find("COLLECTION").findall("TRACK"):
        name = " - ".join(x for x in (track.get("Artist"), track.get("Name")) if x) \
            or t("(ohne Titel)")
        pfad = rb_pfad(track.get("Location"))
        if not pfad:
            bericht.kein_dateipfad.append(name)
            continue
        ort = laufwerke.nach_traktor(pfad)
        eintrag = vorhanden.get(pfad_key(ort["VOLUME"] + ort["DIR"] + ort["FILE"]))
        if eintrag is None and not os.path.isfile(pfad):
            bericht.datei_fehlt.append(name)
            continue
        if eintrag is not None and not opt.ueberschreiben and ist_geschuetzt(eintrag):
            bericht.geschuetzt.append(name)
        else:
            if eintrag is None:
                eintrag = neuer_eintrag(track, ort)
                sammlung.append(eintrag)
                vorhanden[pfad_key(ort["VOLUME"] + ort["DIR"] + ort["FILE"])] = eintrag
                bericht.neu += 1
            else:
                bericht.aktualisiert += 1
            analyse_schreiben(eintrag, track, pfad, name, opt, bericht)
        keys[pfad_key(pfad)] = Laufwerke.von_traktor(eintrag.find("LOCATION"))

    sammlung.set("ENTRIES", str(len(sammlung.findall("ENTRY"))))
    if opt.playlists:
        playlists_schreiben(rb, nml, keys, bericht)
    return nml, bericht


def traktor_laeuft():
    try:
        if os.name == "nt":
            aus = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                 creationflags=0x08000000).stdout.lower()
            return re.search(rb'^"traktor[^"]*\.exe"', aus, re.M) is not None
        aus = subprocess.run(["ps", "-axo", "comm"], capture_output=True, text=True).stdout
        return any(os.path.basename(z.strip()).lower().startswith("traktor")
                   for z in aus.splitlines())
    except OSError:
        return False


def datei_schreiben(baum, ziel, kopf, kurz):
    """Erst vollständig in eine Nebendatei schreiben und prüfen, dann einsetzen."""
    temp = ziel.with_name(ziel.name + ".tmp")
    with open(temp, "wb") as f:
        f.write(kopf + b"\n")
        f.write(ET.tostring(baum, encoding="utf-8", xml_declaration=False,
                            short_empty_elements=kurz))
    ET.parse(temp)
    os.replace(temp, ziel)


def speichern(nml, ziel):
    """Sicherung anlegen, dann die neue Collection einsetzen."""
    if traktor_laeuft():
        raise Fehler(t("Traktor ist noch geöffnet. Bitte erst schließen, sonst überschreibt "
                       "Traktor die Änderungen beim Beenden."))
    ziel = Path(ziel)
    stempel = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    sicherung = ziel.with_name(f"{ziel.stem}_vor_rekordbox_{stempel}.nml")
    try:
        shutil.copy2(ziel, sicherung)
        datei_schreiben(nml, ziel, b'<?xml version="1.0" encoding="UTF-8" standalone="no" ?>',
                        kurz=False)
    except OSError as e:
        raise Fehler(t("Speichern fehlgeschlagen: {e}", e=e))
    return sicherung


def ziel_pruefen(quelle, ziel):
    """Schützt davor, versehentlich eine Collection zu überschreiben."""
    if os.path.abspath(quelle) == os.path.abspath(ziel):
        raise Fehler(t("Quelle und Ziel sind dieselbe Datei."))
    if Path(ziel).suffix.lower() != ".xml":
        raise Fehler(t("Die Zieldatei muss auf .xml enden."))


def xml_speichern(rb, ziel):
    try:
        datei_schreiben(rb, Path(ziel), b'<?xml version="1.0" encoding="UTF-8"?>', kurz=True)
    except OSError as e:
        raise Fehler(t("Speichern fehlgeschlagen: {e}", e=e))


HINWEIS_TRAKTOR_OFFEN = (
    "Hinweis: Traktor ist gerade geöffnet. Änderungen seit dem Start fehlen eventuell, "
    "weil Traktor die Collection beim Beenden speichert.")
ANLEITUNG_NACH_TRAKTOR = (
    "So geht's:\n"
    "1. In Rekordbox: Datei > Collection im xml-Format exportieren\n"
    "2. Traktor schließen\n"
    "3. Oben die XML-Datei auswählen, dann „Vorschau“, dann „Übertragen“\n\n"
    "Vor dem Übertragen wird die alte Collection automatisch gesichert.")
ANLEITUNG_NACH_REKORDBOX = (
    "So geht's:\n"
    "1. Traktor schließen, damit die Collection aktuell ist\n"
    "2. Oben „Vorschau“ und dann „Übertragen“ klicken, es entsteht eine XML-Datei\n"
    "3. Die XML-Datei in Rekordbox importieren (die Schritte stehen danach hier)\n\n"
    "Die Traktor-Collection wird dabei nur gelesen.")
IMPORT_IN_REKORDBOX = (
    "So kommt die Datei in Rekordbox:\n"
    "1. Vorher sichern: Datei > Bibliothek > Bibliothek sichern\n"
    "2. Voreinstellungen > Ansicht > Layout: „rekordbox xml“ einschalten\n"
    "3. Voreinstellungen > Erweitert > Datenbank: unter „rekordbox xml“ diese Datei wählen\n"
    "4. Links „rekordbox xml“ aufklappen und auf das Aktualisieren-Symbol klicken\n"
    "5. „Alle Tracks“ öffnen, alles markieren (Strg+A), Rechtsklick > In Collection importieren\n"
    "6. Danach die Playlists per Rechtsklick importieren\n\n"
    "Achtung: Für importierte Tracks können dabei vorhandene Cues und Grids in Rekordbox "
    "ersetzt werden.")


def collections_finden():
    """Alle collection.nml in den üblichen Ordnern, neueste Version zuerst."""
    heim = Path.home()
    treffer = set()
    for basis in (heim, heim / "OneDrive"):
        for dok in ("Documents", "Dokumente"):
            treffer.update((basis / dok / "Native Instruments").glob("Traktor*/collection.nml"))
    return sorted(treffer, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)],
                  reverse=True)


def kann_flexibles_grid(nml_pfad):
    """Traktor 3 und älter kennt nur ein festes Grid."""
    m = re.search(r"(\d+)\.", Path(nml_pfad).resolve().parent.name)
    return not (m and int(m[1]) < 4)


# ---------------------------------------------------------------- Desktop-Symbol

SYMBOL_NAME = "Rekordbox - Traktor"


def desktop_symbol():
    """Windows-Verknüpfung auf dem Desktop anlegen, die ohne Konsolenfenster startet."""
    if getattr(sys, "frozen", False):          # läuft als fertige .exe
        programm = start = os.path.abspath(sys.executable)
        argumente = ""
    else:
        programm = os.path.abspath(__file__)
        ohne_konsole = Path(sys.executable).with_name("pythonw.exe")
        start = str(ohne_konsole if ohne_konsole.exists() else sys.executable)
        argumente = f'"{programm}"'
    # Pfade als Umgebungsvariablen, damit Leer- und Sonderzeichen keine Rolle spielen
    werte = {"RZT_START": start, "RZT_ARGUMENTE": argumente, "RZT_ORDNER": os.path.dirname(programm),
             "RZT_NAME": SYMBOL_NAME + ".lnk"}
    skript = ("$ErrorActionPreference = 'Stop'; "
              "$ziel = Join-Path ([Environment]::GetFolderPath('Desktop')) $env:RZT_NAME; "
              "$v = (New-Object -ComObject WScript.Shell).CreateShortcut($ziel); "
              "$v.TargetPath = $env:RZT_START; "
              "$v.Arguments = [string]$env:RZT_ARGUMENTE; "
              "$v.WorkingDirectory = $env:RZT_ORDNER; "
              "$v.Save()")
    try:
        lauf = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", skript],
                              env={**os.environ, **werte}, capture_output=True, timeout=60,
                              creationflags=0x08000000 if IST_WINDOWS else 0)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fehler(t("Das Desktop-Symbol konnte nicht angelegt werden: {e}", e=e))
    if lauf.returncode:
        raise Fehler(t("Das Desktop-Symbol konnte nicht angelegt werden: {e}",
                       e=lauf.stderr.decode(errors="replace").strip()))
    return programm


# ----------------------------------------------------------------------- Fenster

NACH_TRAKTOR, NACH_REKORDBOX = "Rekordbox → Traktor", "Traktor → Rekordbox"


def fenster():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("Rekordbox ↔ Traktor")
    root.minsize(760, 700)

    # Diese Werte bleiben beim Wechsel von Sprache und Richtung erhalten
    gefunden = collections_finden()
    std = Optionen()
    richtung = tk.StringVar(value=NACH_TRAKTOR)
    sprach_var = tk.StringVar(value=SPRACHEN[sprache])
    xml_var = tk.StringVar()
    nml_var = tk.StringVar(value=str(gefunden[0]) if gefunden else "")
    ziel_var = tk.StringVar(value=str(Path.home() / "Downloads" / "traktor_zu_rekordbox.xml"))
    versatz_var = tk.StringVar(value="0")
    schalter = {a: tk.BooleanVar(value=getattr(std, a)) for a in (
        "playlists", "sperren", "mp3_korrektur", "memory_als_hotcue", "ueberschreiben",
        "hotcue_als_memory")}

    def oeffnen(var, titel, endung):
        p = filedialog.askopenfilename(
            title=titel, filetypes=[(titel, "*" + endung), (t("Alle Dateien"), "*.*")])
        if p:
            var.set(p)

    def speichern_unter(var, titel, endung):
        alt = Path(var.get() or "traktor_zu_rekordbox.xml")
        p = filedialog.asksaveasfilename(
            title=titel, defaultextension=endung, initialdir=str(alt.parent),
            initialfile=alt.name, filetypes=[("Rekordbox-XML", "*" + endung)],
            confirmoverwrite=False)      # die Rückfrage kommt beim Übertragen
        if p:
            var.set(p)

    def aufbauen(*_):
        for w in root.winfo_children():
            w.destroy()
        f = ttk.Frame(root, padding=16)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        zurueck = richtung.get() == NACH_REKORDBOX

        ttk.Label(f, text=t("Richtung")).grid(row=0, column=0, sticky="w", pady=(0, 10))
        wahl = ttk.Frame(f)
        wahl.grid(row=0, column=1, sticky="w", padx=8, pady=(0, 10))
        for r in (NACH_TRAKTOR, NACH_REKORDBOX):
            ttk.Radiobutton(wahl, text=r, value=r, variable=richtung,
                            command=aufbauen).pack(side="left", padx=(0, 16))
        sprachwahl = ttk.Combobox(f, textvariable=sprach_var, values=list(SPRACHEN.values()),
                                  state="readonly", width=10)
        sprachwahl.grid(row=0, column=2, sticky="e", pady=(0, 10))

        def sprache_wechseln(_):
            setze_sprache(next(k for k, v in SPRACHEN.items() if v == sprach_var.get()))
            aufbauen()
        sprachwahl.bind("<<ComboboxSelected>>", sprache_wechseln)

        if zurueck:
            felder = ((t("Traktor-Collection"), nml_var, ".nml", oeffnen),
                      (t("Speichern unter"), ziel_var, ".xml", speichern_unter))
            texte = (("playlists", t("Playlists mit übertragen")),
                     ("mp3_korrektur", t("MP3-Zeitkorrektur (~26 ms, nur bei betroffenen Dateien)")),
                     ("hotcue_als_memory", t("Hotcues zusätzlich als Memory Cues anlegen")))
        else:
            felder = ((t("Rekordbox-XML"), xml_var, ".xml", oeffnen),
                      (t("Traktor-Collection"), nml_var, ".nml", oeffnen))
            texte = (("playlists", t("Playlists übertragen (in den Ordner „{ordner}“)",
                                     ordner=ORDNER_NAME)),
                     ("sperren", t("Analysesperre setzen, damit Traktor das Grid nicht "
                                   "überschreibt")),
                     ("mp3_korrektur", t("MP3-Zeitkorrektur (~26 ms, nur bei betroffenen Dateien)")),
                     ("memory_als_hotcue", t("Memory Cues auf freie Hotcue-Plätze legen")),
                     ("ueberschreiben", t("Auch Tracks ersetzen, die in Traktor schon Cues oder "
                                          "eine Sperre haben")))
        for zeile, (text, var, endung, dialog) in enumerate(felder, 1):
            ttk.Label(f, text=text).grid(row=zeile, column=0, sticky="w", pady=4)
            ttk.Entry(f, textvariable=var).grid(row=zeile, column=1, sticky="ew", padx=8)
            ttk.Button(f, text=t("Auswählen …"),
                       command=lambda d=dialog, v=var, x=text, e=endung: d(v, x, e)
                       ).grid(row=zeile, column=2, sticky="e")
        for i, (attr, text) in enumerate(texte):
            ttk.Checkbutton(f, text=text, variable=schalter[attr]).grid(
                row=3 + i, column=0, columnspan=3, sticky="w", pady=(10 if i == 0 else 2, 0))

        vz = ttk.Frame(f)
        vz.grid(row=8, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(vz, text=t("Zusätzlicher Versatz in ms (normalerweise 0):")).pack(side="left")
        ttk.Entry(vz, textvariable=versatz_var, width=7).pack(side="left", padx=8)
        knoepfe = ttk.Frame(f)
        knoepfe.grid(row=9, column=0, columnspan=3, sticky="w", pady=12)
        ausgabe = tk.Text(f, height=16, wrap="word", state="disabled")
        ausgabe.grid(row=10, column=0, columnspan=3, sticky="nsew")
        f.rowconfigure(10, weight=1)

        def zeigen(*absaetze):
            ausgabe.configure(state="normal")
            ausgabe.delete("1.0", "end")
            ausgabe.insert("end", "\n\n".join(a for a in absaetze if a))
            ausgabe.configure(state="disabled")
            root.update_idletasks()

        def los(schreiben):
            quelle, ziel = felder[0][1].get().strip(), felder[1][1].get().strip()
            if not quelle or not ziel:
                messagebox.showinfo(t("Es fehlt noch etwas"), t("Bitte beide Dateien auswählen."))
                return
            try:
                versatz = float(versatz_var.get().strip().replace(",", ".") or 0)
            except ValueError:
                messagebox.showinfo(t("Versatz"),
                                    t("Der Versatz muss eine Zahl sein, z. B. 0 oder -12."))
                return
            opt = Optionen(versatz_ms=versatz, flexibles_grid=kann_flexibles_grid(nml_var.get()),
                           **{k: v.get() for k, v in schalter.items()})
            zeigen(t("Einen Moment …"))
            try:
                if zurueck:
                    ziel_pruefen(quelle, ziel)
                    baum, bericht = nach_rekordbox(quelle, opt)
                else:
                    baum, bericht = umwandeln(quelle, ziel, opt)
                offen = t(HINWEIS_TRAKTOR_OFFEN) if zurueck and traktor_laeuft() else ""
                if not schreiben:
                    zeigen(t("VORSCHAU, es wurde nichts verändert"), bericht.text(), offen)
                elif zurueck:
                    if os.path.exists(ziel) and not messagebox.askyesno(
                            t("Datei ersetzen?"), t("Die Datei gibt es schon: {pfad}", pfad=ziel)
                            + "\n\n" + t("Datei ersetzen?")):
                        zeigen(t(ANLEITUNG_NACH_REKORDBOX))
                        return
                    xml_speichern(baum, ziel)
                    zeigen(t("FERTIG"), t("Gespeichert unter:") + "\n" + ziel, offen,
                           t(IMPORT_IN_REKORDBOX), bericht.text())
                else:
                    sicherung = speichern(baum, ziel)
                    zeigen(t("FERTIG"), bericht.text(),
                           t("Sicherung der alten Collection:") + f"\n{sicherung}")
            except Fehler as e:
                zeigen(str(e))
                messagebox.showerror(t("Das hat nicht geklappt"), str(e))
            except Exception as e:  # unerwartet: anzeigen statt still zu scheitern
                zeigen(t("Unerwarteter Fehler: {e}", e=f"{type(e).__name__}: {e}"))

        ttk.Button(knoepfe, text=t("Vorschau"), command=lambda: los(False)).pack(side="left")
        ttk.Button(knoepfe, text=t("Übertragen"), command=lambda: los(True)
                   ).pack(side="left", padx=8)

        def symbol():
            try:
                pfad = desktop_symbol()
            except Fehler as e:
                messagebox.showerror(t("Das hat nicht geklappt"), str(e))
                return
            zeigen(t("Auf dem Desktop liegt jetzt das Symbol „{name}“. Ein Doppelklick darauf "
                     "startet das Programm.\n\nDie Programmdatei muss dafür an ihrem Platz "
                     "bleiben:\n{pfad}", name=SYMBOL_NAME, pfad=pfad))

        if IST_WINDOWS:
            ttk.Button(knoepfe, text=t("Desktop-Symbol anlegen"), command=symbol
                       ).pack(side="left", padx=(24, 0))
        zeigen(t(ANLEITUNG_NACH_REKORDBOX if zurueck else ANLEITUNG_NACH_TRAKTOR))

    aufbauen()
    return root


def main():
    p = argparse.ArgumentParser(
        description="Überträgt Analysen, Cues und Playlists zwischen Rekordbox und Traktor. "
                    "Die Richtung ergibt sich aus der ersten Datei (.xml oder .nml).")
    p.add_argument("quelle", nargs="?", help="XML-Export aus Rekordbox oder collection.nml")
    p.add_argument("ziel", nargs="?",
                   help="collection.nml (sonst automatisch gesucht) oder neue XML-Datei "
                        "(sonst traktor_zu_rekordbox.xml)")
    p.add_argument("--vorschau", action="store_true", help="nur anzeigen, nichts speichern")
    p.add_argument("--ueberschreiben", action="store_true",
                   help="nach Traktor: auch Tracks mit vorhandenen Cues ersetzen; "
                        "nach Rekordbox: vorhandene XML-Datei ersetzen")
    p.add_argument("--memory-als-hotcue", action="store_true",
                   help="nach Traktor: Memory Cues in freie Hotcue-Plätze legen")
    p.add_argument("--hotcue-als-memory", action="store_true",
                   help="nach Rekordbox: Hotcues zusätzlich als Memory Cues anlegen")
    p.add_argument("--ohne-playlists", action="store_true")
    p.add_argument("--ohne-mp3-korrektur", action="store_true")
    p.add_argument("--ohne-sperre", action="store_true")
    p.add_argument("--versatz", type=float, default=0.0, metavar="MS")
    p.add_argument("--sprache", choices=SPRACHEN, default=systemsprache(),
                   help="Sprache von Fenster und Ausgabe / language of window and output")
    a = p.parse_args()
    setze_sprache(a.sprache)
    if not a.quelle:
        try:
            fenster().mainloop()
        except ImportError:
            sys.exit("Für das Fenster fehlt tkinter. Im Terminal geht es so:\n"
                     "python rekordbox_zu_traktor.py rekordbox.xml collection.nml")
        return
    opt = Optionen(ueberschreiben=a.ueberschreiben, memory_als_hotcue=a.memory_als_hotcue,
                   hotcue_als_memory=a.hotcue_als_memory, playlists=not a.ohne_playlists,
                   mp3_korrektur=not a.ohne_mp3_korrektur, sperren=not a.ohne_sperre,
                   versatz_ms=a.versatz)
    try:
        if a.quelle.lower().endswith(".nml"):
            ziel = a.ziel or "traktor_zu_rekordbox.xml"
            ziel_pruefen(a.quelle, ziel)
            if os.path.exists(ziel) and not (a.vorschau or a.ueberschreiben):
                raise Fehler(t("Die Datei gibt es schon: {pfad}", pfad=ziel))
            baum, bericht = nach_rekordbox(a.quelle, opt)
            print(bericht.text())
            if traktor_laeuft():
                print("\n" + t(HINWEIS_TRAKTOR_OFFEN))
            if not a.vorschau:
                xml_speichern(baum, ziel)
                print(f"\n{t('Gespeichert unter:')} {ziel}\n\n{t(IMPORT_IN_REKORDBOX)}")
        else:
            ziel = a.ziel or next(iter(collections_finden()), None)
            if not ziel:
                raise Fehler(t("Keine collection.nml gefunden. Bitte den Pfad mit angeben."))
            opt.flexibles_grid = kann_flexibles_grid(ziel)
            baum, bericht = umwandeln(a.quelle, ziel, opt)
            print(f"{t('Traktor-Collection')}: {ziel}\n\n{bericht.text()}")
            if not a.vorschau:
                print(f"\n{t('Sicherung der alten Collection:')} {speichern(baum, ziel)}")
        if a.vorschau:
            print("\n" + t("VORSCHAU, es wurde nichts verändert"))
    except Fehler as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
