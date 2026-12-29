#!/usr/bin/env python3
"""
Rekordbox -> Traktor

Überträgt Beatgrid, BPM, Tonart, Hotcues, Memory Cues, Loops, Bewertung und
Playlists aus einem Rekordbox-XML-Export in die collection.nml von Traktor.

Start mit Fenster:      python rekordbox_zu_traktor.py
Start im Terminal:      python rekordbox_zu_traktor.py rekordbox.xml collection.nml
Nur Vorschau:           ... --vorschau
Alle Optionen:          ... --help

Benötigt nur Python 3.8 oder neuer, keine weiteren Pakete.
Audiodateien werden ausschließlich gelesen, nie verändert.
"""

import argparse
import datetime as dt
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
from urllib.parse import unquote

ORDNER_NAME = "Rekordbox Import"
MAX_HOTCUES = 8  # Traktor hat 8 Hotcue-Plätze, Rekordbox bis zu 16

# Cue-Typen in Traktor (0-3 sind in beiden Programmen identisch)
TYP_CUE, TYP_GRID, TYP_LOOP = 0, 4, 5
RB_LOOP = 4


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


@dataclass
class Bericht:
    aktualisiert: int = 0
    neu: int = 0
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

    def text(self):
        z = [
            f"Tracks in Traktor aktualisiert:  {self.aktualisiert}",
            f"Tracks neu hinzugefügt:          {self.neu}",
            f"Cue-Points übertragen:           {self.cues}",
            f"Loops übertragen:                {self.loops}",
            f"Playlists übertragen:            {self.playlists}",
            f"MP3s mit Zeitkorrektur (~26 ms): {self.mp3_verschoben}",
        ]
        if self.ohne_hotcue_platz:
            z.append(f"Hotcues I-P, nur als normale Cues gespeichert: {self.ohne_hotcue_platz}")
        for titel, liste in (
            ("Nicht verändert, weil in Traktor schon eigene Cues oder eine Sperre da sind",
             self.geschuetzt),
            ("Übersprungen, weil keine lokale Datei (z. B. Streaming)", self.kein_dateipfad),
            ("Übersprungen, weil die Audiodatei nicht gefunden wurde", self.datei_fehlt),
            ("Ohne Beatgrid in Rekordbox (Traktor analysiert selbst)", self.ohne_grid),
            ("Variables Beatgrid, auf den ersten Marker vereinfacht", self.grid_vereinfacht),
        ):
            if liste:
                z += ["", f"{titel}: {len(liste)}"]
                z += [f"   - {t}" for t in liste[:15]]
                if len(liste) > 15:
                    z.append(f"   ... und {len(liste) - 15} weitere")
        return "\n".join(z)


# --------------------------------------------------------------- Hilfsfunktionen

def zahl(wert, ersatz=0.0):
    try:
        return float(str(wert).replace(",", "."))
    except (TypeError, ValueError):
        return ersatz


def xml_laden(pfad, wurzel, was):
    try:
        root = ET.parse(pfad).getroot()
    except FileNotFoundError:
        raise Fehler(f"Datei nicht gefunden: {pfad}")
    except ET.ParseError as e:
        raise Fehler(f"{was} ist beschädigt oder kein gültiges XML ({e}).")
    if root.tag != wurzel or root.find("COLLECTION") is None:
        raise Fehler(f"Das ist keine gültige {was}: {pfad}")
    return root


def tonart(text):
    """Tonart -> Traktor-Zahl. 0-11 = C-Dur bis H-Dur, 12-23 = c-Moll bis h-Moll."""
    t = (text or "").strip().replace("♯", "#").replace("♭", "b")
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([ABabdmDM])", t)
    if m:
        n, art = int(m[1]), m[2]
        if art in "ABab":                        # Camelot: 8B = C-Dur, 8A = a-Moll
            schritte, moll = n - 8, art in "Aa"
        else:                                    # Open Key: 1d = C-Dur, 1m = a-Moll
            schritte, moll = n - 1, art in "mM"
        ton = ((9 if moll else 0) + 7 * schritte) % 12
        return ton + (12 if moll else 0)
    m = re.fullmatch(r"([A-Ga-g])([#b]?)\s*(m|min|minor|maj|major|)", t)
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
    for t in track.findall("TEMPO"):
        bpm = zahl(t.get("Bpm"))
        if bpm > 0:
            takt = int(zahl((t.get("Metro") or "4/4").split("/")[0], 4)) or 4
            roh.append((zahl(t.get("Inizio")), bpm, int(zahl(t.get("Battito"), 1)) or 1, takt))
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


def analyse_schreiben(eintrag, track, pfad, name, opt, bericht):
    versatz = opt.versatz_ms
    if opt.mp3_korrektur and pfad.lower().endswith(".mp3"):
        try:
            v = mp3_versatz_ms(pfad)
        except (OSError, IndexError):
            v = 0.0
        if v:
            bericht.mp3_verschoben += 1
            versatz += v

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
    per_id = {t.get("TrackID"): t.get("Location") for t in rb.find("COLLECTION")}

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
        for t in node.findall("TRACK"):
            ort = t.get("Key") if node.get("KeyType") == "1" else per_id.get(t.get("Key"))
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


# ------------------------------------------------------------------------ Ablauf

def umwandeln(xml_pfad, nml_pfad, opt):
    """Liest beide Dateien und gibt (geänderte Collection, Bericht) zurück."""
    rb = xml_laden(xml_pfad, "DJ_PLAYLISTS", "Rekordbox-XML-Datei")
    nml = xml_laden(nml_pfad, "NML", "Traktor-Collection")
    sammlung = nml.find("COLLECTION")
    laufwerke = Laufwerke(sammlung)
    vorhanden = {}
    for e in sammlung.findall("ENTRY"):
        if e.find("LOCATION") is not None:
            vorhanden[pfad_key(Laufwerke.von_traktor(e.find("LOCATION")))] = e

    bericht, keys = Bericht(), {}
    for track in rb.find("COLLECTION").findall("TRACK"):
        name = " - ".join(x for x in (track.get("Artist"), track.get("Name")) if x) or "(ohne Titel)"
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


def speichern(nml, ziel):
    """Sicherung anlegen, dann die neue Collection in einem Schritt einsetzen."""
    if traktor_laeuft():
        raise Fehler("Traktor ist noch geöffnet. Bitte erst schließen, sonst überschreibt "
                     "Traktor die Änderungen beim Beenden.")
    ziel = Path(ziel)
    stempel = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    sicherung = ziel.with_name(f"{ziel.stem}_vor_rekordbox_{stempel}.nml")
    temp = ziel.with_name(ziel.name + ".tmp")
    try:
        shutil.copy2(ziel, sicherung)
        with open(temp, "wb") as f:
            f.write(b'<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n')
            f.write(ET.tostring(nml, encoding="utf-8", xml_declaration=False,
                                short_empty_elements=False))
        ET.parse(temp)  # Kontrolle: lässt sich die neue Datei wieder lesen?
        os.replace(temp, ziel)
    except OSError as e:
        raise Fehler(f"Speichern fehlgeschlagen: {e}")
    return sicherung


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


# ----------------------------------------------------------------------- Fenster

def fenster():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("Rekordbox → Traktor")
    root.minsize(720, 640)
    f = ttk.Frame(root, padding=16)
    f.pack(fill="both", expand=True)
    f.columnconfigure(1, weight=1)

    gefunden = collections_finden()
    xml_var = tk.StringVar()
    nml_var = tk.StringVar(value=str(gefunden[0]) if gefunden else "")

    def waehlen(var, titel, muster):
        p = filedialog.askopenfilename(title=titel, filetypes=[muster, ("Alle Dateien", "*.*")])
        if p:
            var.set(p)

    for zeile, (text, var, muster) in enumerate((
            ("Rekordbox-XML", xml_var, ("Rekordbox-XML", "*.xml")),
            ("Traktor-Collection", nml_var, ("Traktor-Collection", "*.nml")))):
        ttk.Label(f, text=text).grid(row=zeile, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=var).grid(row=zeile, column=1, sticky="ew", padx=8)
        ttk.Button(f, text="Auswählen …",
                   command=lambda v=var, t=text, m=muster: waehlen(v, t, m)
                   ).grid(row=zeile, column=2)

    std = Optionen()
    schalter = {}
    for i, (attr, text) in enumerate((
            ("playlists", f"Playlists übertragen (in den Ordner „{ORDNER_NAME}“)"),
            ("sperren", "Analysesperre setzen, damit Traktor das Grid nicht überschreibt"),
            ("mp3_korrektur", "MP3-Zeitkorrektur (~26 ms, nur bei betroffenen Dateien)"),
            ("memory_als_hotcue", "Memory Cues auf freie Hotcue-Plätze legen"),
            ("ueberschreiben", "Auch Tracks ersetzen, die in Traktor schon Cues oder eine "
                               "Sperre haben"))):
        schalter[attr] = tk.BooleanVar(value=getattr(std, attr))
        ttk.Checkbutton(f, text=text, variable=schalter[attr]).grid(
            row=2 + i, column=0, columnspan=3, sticky="w", pady=(10 if i == 0 else 2, 0))

    vz = ttk.Frame(f)
    vz.grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))
    versatz_var = tk.StringVar(value="0")
    ttk.Label(vz, text="Zusätzlicher Versatz in ms (normalerweise 0):").pack(side="left")
    ttk.Entry(vz, textvariable=versatz_var, width=7).pack(side="left", padx=8)

    knoepfe = ttk.Frame(f)
    knoepfe.grid(row=8, column=0, columnspan=3, sticky="w", pady=12)
    ausgabe = tk.Text(f, height=16, wrap="word", state="disabled")
    ausgabe.grid(row=9, column=0, columnspan=3, sticky="nsew")
    f.rowconfigure(9, weight=1)

    def zeigen(text):
        ausgabe.configure(state="normal")
        ausgabe.delete("1.0", "end")
        ausgabe.insert("end", text)
        ausgabe.configure(state="disabled")
        root.update_idletasks()

    def los(schreiben):
        if not xml_var.get() or not nml_var.get():
            messagebox.showinfo("Es fehlt noch etwas", "Bitte beide Dateien auswählen.")
            return
        try:
            versatz = float(versatz_var.get().strip().replace(",", ".") or 0)
        except ValueError:
            messagebox.showinfo("Versatz", "Der Versatz muss eine Zahl sein, z. B. 0 oder -12.")
            return
        opt = Optionen(versatz_ms=versatz, flexibles_grid=kann_flexibles_grid(nml_var.get()),
                       **{k: v.get() for k, v in schalter.items()})
        zeigen("Einen Moment …")
        try:
            nml, bericht = umwandeln(xml_var.get(), nml_var.get(), opt)
            if not schreiben:
                zeigen("VORSCHAU, es wurde nichts verändert\n\n" + bericht.text())
                return
            sicherung = speichern(nml, nml_var.get())
            zeigen("FERTIG\n\n" + bericht.text() + f"\n\nSicherung der alten Collection:\n{sicherung}")
        except Fehler as e:
            zeigen(str(e))
            messagebox.showerror("Das hat nicht geklappt", str(e))
        except Exception as e:  # unerwartet: anzeigen statt still zu scheitern
            zeigen(f"Unerwarteter Fehler: {type(e).__name__}: {e}")

    ttk.Button(knoepfe, text="Vorschau", command=lambda: los(False)).pack(side="left")
    ttk.Button(knoepfe, text="Übertragen", command=lambda: los(True)).pack(side="left", padx=8)
    zeigen("So geht's:\n"
           "1. In Rekordbox: Datei > Collection im xml-Format exportieren\n"
           "2. Traktor schließen\n"
           "3. Oben die XML-Datei auswählen, dann „Vorschau“, dann „Übertragen“\n\n"
           "Vor dem Übertragen wird die alte Collection automatisch gesichert.")
    return root


def main():
    p = argparse.ArgumentParser(description="Überträgt Rekordbox-Analysen und Cues nach Traktor.")
    p.add_argument("xml", nargs="?", help="XML-Export aus Rekordbox")
    p.add_argument("nml", nargs="?", help="collection.nml von Traktor (sonst automatisch gesucht)")
    p.add_argument("--vorschau", action="store_true", help="nur anzeigen, nichts speichern")
    p.add_argument("--ueberschreiben", action="store_true",
                   help="auch Tracks mit vorhandenen Traktor-Cues ersetzen")
    p.add_argument("--memory-als-hotcue", action="store_true")
    p.add_argument("--ohne-playlists", action="store_true")
    p.add_argument("--ohne-mp3-korrektur", action="store_true")
    p.add_argument("--ohne-sperre", action="store_true")
    p.add_argument("--versatz", type=float, default=0.0, metavar="MS")
    a = p.parse_args()
    if not a.xml:
        try:
            fenster().mainloop()
        except ImportError:
            sys.exit("Für das Fenster fehlt tkinter. Im Terminal geht es so:\n"
                     "python rekordbox_zu_traktor.py rekordbox.xml collection.nml")
        return
    try:
        nml_pfad = a.nml or next(iter(collections_finden()), None)
        if not nml_pfad:
            raise Fehler("Keine collection.nml gefunden. Bitte den Pfad mit angeben.")
        opt = Optionen(a.ueberschreiben, a.memory_als_hotcue, not a.ohne_playlists,
                       not a.ohne_mp3_korrektur, not a.ohne_sperre, a.versatz,
                       kann_flexibles_grid(nml_pfad))
        nml, bericht = umwandeln(a.xml, nml_pfad, opt)
        print(f"Collection: {nml_pfad}\n\n{bericht.text()}")
        if a.vorschau:
            print("\nVorschau, es wurde nichts verändert.")
        else:
            print(f"\nSicherung: {speichern(nml, nml_pfad)}")
    except Fehler as e:
        sys.exit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
