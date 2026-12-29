import ast
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rekordbox_zu_traktor as rzt

RB = """<?xml version="1.0" encoding="UTF-8"?>
<DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="3">
<TRACK TrackID="1" Name="Eins" Location="file://localhost/C:/Musik/Gr%C3%B6%C3%9Fe%20%261.wav" Tonality="8A" Rating="204">
  <TEMPO Inizio="0.5" Bpm="140.00" Metro="4/4" Battito="1"/>
  <POSITION_MARK Name="Drop" Type="0" Start="1.0" Num="0"/>
  <POSITION_MARK Name="" Type="0" Start="1.0" Num="-1"/>
  <POSITION_MARK Name="Mem" Type="0" Start="1.5" Num="-1"/>
  <POSITION_MARK Name="Loop" Type="4" Start="2.0" End="2.5" Num="3"/>
</TRACK>
<TRACK TrackID="2" Name="Zwei" Location="file://localhost/C:/Musik/eigene.wav">
  <POSITION_MARK Name="Neu" Type="0" Start="1.0" Num="0"/>
</TRACK>
<TRACK TrackID="3" Name="Stream" Location="file://localhost/soundcloud:tracks:99"/>
</COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT" Count="1">
<NODE Name="Bounce" Type="1" KeyType="0" Entries="3"><TRACK Key="2"/><TRACK Key="1"/><TRACK Key="3"/></NODE>
</NODE></PLAYLISTS></DJ_PLAYLISTS>"""

NML = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="20"><COLLECTION ENTRIES="2">
<ENTRY TITLE="Eins"><LOCATION DIR="/:Musik/:" FILE="Größe &amp;1.wav" VOLUME="C:" VOLUMEID="abc"></LOCATION></ENTRY>
<ENTRY TITLE="Zwei"><LOCATION DIR="/:Musik/:" FILE="eigene.wav" VOLUME="C:" VOLUMEID="abc"></LOCATION>
<CUE_V2 NAME="Meins" TYPE="0" START="9" LEN="0" REPEATS="-1" HOTCUE="1"></CUE_V2></ENTRY>
</COLLECTION><PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="0"></SUBNODES></NODE></PLAYLISTS></NML>"""


def grid(*tempos):
    t = ET.Element("TRACK")
    for start, bpm, schlag in tempos:
        ET.SubElement(t, "TEMPO", Inizio=str(start), Bpm=str(bpm), Metro="4/4", Battito=str(schlag))
    return rzt.gridmarker(t)


class Tonart(unittest.TestCase):
    def test_schreibweisen(self):
        for text, wert in {"C": 0, "8B": 0, "1d": 0, "Am": 21, "8A": 21, "1m": 21,
                           "F#m": 18, "Bbm": 22, "12d": 5, "": None, "?": None}.items():
            with self.subTest(text):
                self.assertEqual(rzt.tonart(text), wert)


class Grid(unittest.TestCase):
    def test_marker_rutscht_auf_die_eins(self):
        (start, bpm), = grid((0.1, 120, 3))
        self.assertAlmostEqual(start, 1.1)
        self.assertEqual(bpm, 120)

    def test_ueberfluessige_marker_entfallen(self):
        self.assertEqual(len(grid((0, 120, 1), (8, 120, 1))), 1)

    def test_tempowechsel_bleibt(self):
        self.assertEqual(grid((0, 120, 1), (8, 125, 1)), [(0, 120), (8, 125)])


class Mp3(unittest.TestCase):
    def versatz(self, encoder, crc_ok=True):
        kopf = b"\xff\xfb\x90\x00" + bytes(32)           # MPEG1, 44,1 kHz, Stereo
        if encoder is not None:
            kopf += b"Info" + b"\0\0\0\x0f" + bytes(112) + encoder.ljust(34, b"\0")
            crc = rzt._crc16(kopf)
            kopf += (crc if crc_ok else crc ^ 1).to_bytes(2, "big")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.mp3")
            p.write_bytes(kopf + bytes(1000))
            return rzt.mp3_versatz_ms(p)

    def test_alle_faelle(self):
        self.assertEqual(self.versatz(None), 0)
        self.assertAlmostEqual(self.versatz(b"Lavc60"), 26.12, 2)
        self.assertAlmostEqual(self.versatz(b"LAME3.100", crc_ok=False), 26.12, 2)
        self.assertEqual(self.versatz(b"LAME3.100"), 0)


class Umwandlung(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xml, self.nml = Path(tmp.name, "rb.xml"), Path(tmp.name, "collection.nml")
        self.xml.write_text(RB, encoding="utf-8")
        self.nml.write_text(NML, encoding="utf-8")

    def lauf(self, **opt):
        nml, bericht = rzt.umwandeln(self.xml, self.nml, rzt.Optionen(**opt))
        return nml, nml.findall("COLLECTION/ENTRY"), bericht

    @staticmethod
    def cues(eintrag):
        return [(c.get("NAME"), c.get("TYPE"), float(c.get("START")), c.get("HOTCUE"))
                for c in eintrag.findall("CUE_V2")]

    def test_cues_grid_und_metadaten(self):
        _, (eins, _), bericht = self.lauf()
        self.assertEqual(self.cues(eins), [
            ("AutoGrid", "4", 500, "-1"), ("Drop", "0", 1000, "0"),
            ("Loop", "5", 2000, "3"), ("Mem", "0", 1500, "-1")])
        self.assertEqual(eins.find("MUSICAL_KEY").get("VALUE"), "21")
        self.assertEqual(eins.find("INFO").get("RANKING"), "204")
        self.assertEqual(eins.get("LOCK"), "1")
        self.assertEqual(bericht.kein_dateipfad, ["Stream"])

    def test_eigene_cues_sind_geschuetzt(self):
        self.assertEqual(self.cues(self.lauf()[1][1])[0][0], "Meins")
        self.assertEqual(self.cues(self.lauf(ueberschreiben=True)[1][1])[0][0], "Neu")

    def test_memory_cue_auf_freiem_platz(self):
        _, (eins, _), _ = self.lauf(memory_als_hotcue=True)
        self.assertIn(("Mem", "0", 1500, "1"), self.cues(eins))

    def test_playlist_reihenfolge(self):
        nml, _, _ = self.lauf()
        self.assertEqual([k.get("KEY") for k in nml.iter("PRIMARYKEY")],
                         ["C:/:Musik/:eigene.wav", "C:/:Musik/:Größe &1.wav"])

    def test_speichern_mit_sicherung(self):
        vorher = self.nml.read_bytes()
        nml, _, _ = self.lauf()
        with mock.patch.object(rzt, "traktor_laeuft", return_value=False):
            sicherung = rzt.speichern(nml, self.nml)
        self.assertEqual(sicherung.read_bytes(), vorher)
        self.assertEqual(ET.parse(self.nml).getroot().find("COLLECTION").get("ENTRIES"), "2")

    def test_nicht_speichern_wenn_traktor_laeuft(self):
        nml, _, _ = self.lauf()
        with mock.patch.object(rzt, "traktor_laeuft", return_value=True):
            with self.assertRaises(rzt.Fehler):
                rzt.speichern(nml, self.nml)


class NachRekordbox(unittest.TestCase):
    NML = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="20"><COLLECTION ENTRIES="3">
<ENTRY TITLE="Eins" ARTIST="A"><LOCATION DIR="/:Musik/:Sub Ordner/:" FILE="Größe &amp;1#.mp3" VOLUME="C:" VOLUMEID="abc"></LOCATION>
<INFO BITRATE="320000" RANKING="204" IMPORT_DATE="2026/1/5" RELEASE_DATE="2024/3/1"></INFO>
<TEMPO BPM="120.000000"></TEMPO><MUSICAL_KEY VALUE="21"></MUSICAL_KEY>
<CUE_V2 NAME="AutoGrid" TYPE="4" START="10100" LEN="0" HOTCUE="-1"><GRID BPM="120.000000"></GRID></CUE_V2>
<CUE_V2 NAME="Beat Marker" TYPE="4" START="20100" LEN="0" HOTCUE="-1"><GRID BPM="125.000000"></GRID></CUE_V2>
<CUE_V2 NAME="AutoGrid" TYPE="4" START="10100" LEN="0" HOTCUE="0"></CUE_V2>
<CUE_V2 NAME="Drop" TYPE="0" START="30000" LEN="0" HOTCUE="1"></CUE_V2>
<CUE_V2 NAME="n.n." TYPE="5" START="40000" LEN="2000" HOTCUE="2"></CUE_V2>
<CUE_V2 NAME="n.n." TYPE="3" START="50" LEN="0" HOTCUE="-1"></CUE_V2></ENTRY>
<ENTRY TITLE="Weg"><LOCATION DIR="/:Musik/:" FILE="weg.wav" VOLUME="C:" VOLUMEID="abc"></LOCATION></ENTRY>
<ENTRY TITLE="Stream"><LOCATION DIR="" FILE="" VOLUME="" VOLUMEID=""></LOCATION></ENTRY>
</COLLECTION><PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="4">
<NODE TYPE="PLAYLIST" NAME="_LOOPS"><PLAYLIST ENTRIES="0" TYPE="LIST"></PLAYLIST></NODE>
<NODE TYPE="FOLDER" NAME="Sets"><SUBNODES COUNT="1"><NODE TYPE="PLAYLIST" NAME="Bounce"><PLAYLIST ENTRIES="2" TYPE="LIST">
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="C:/:Musik/:weg.wav"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="C:/:Musik/:Sub Ordner/:Größe &amp;1#.mp3"></PRIMARYKEY></ENTRY></PLAYLIST></NODE></SUBNODES></NODE>
<NODE TYPE="PLAYLIST" NAME="X"><PLAYLIST ENTRIES="0" TYPE="LIST"></PLAYLIST></NODE>
<NODE TYPE="PLAYLIST" NAME="X"><PLAYLIST ENTRIES="0" TYPE="LIST"></PLAYLIST></NODE>
</SUBNODES></NODE></PLAYLISTS></NML>"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ordner = Path(tmp.name)
        self.nml = self.ordner / "collection.nml"
        self.nml.write_text(self.NML, encoding="utf-8")
        for name, ersatz in (("os.path.isfile", lambda p: "weg" not in str(p)),
                             ("rekordbox_zu_traktor.mp3_versatz_ms", lambda p: 26.0)):
            m = mock.patch(name, side_effect=ersatz)
            m.start()
            self.addCleanup(m.stop)

    def lauf(self, **opt):
        rb, bericht = rzt.nach_rekordbox(self.nml, rzt.Optionen(**opt))
        return rb, rb.findall("COLLECTION/TRACK"), bericht

    def test_metadaten_und_pfad(self):
        _, (e,), bericht = self.lauf()
        self.assertEqual(e.get("Location"),
                         "file://localhost/C:/Musik/Sub%20Ordner/Gr%C3%B6%C3%9Fe%20%261%23.mp3")
        self.assertEqual([e.get(k) for k in ("Tonality", "Rating", "BitRate", "DateAdded", "Year")],
                         ["Am", "204", "320", "2026-01-05", "2024"])
        self.assertEqual((bericht.datei_fehlt, bericht.kein_dateipfad), (["Weg"], ["Stream"]))

    def test_grid_beginnt_am_track_anfang(self):
        _, (e,), _ = self.lauf()
        self.assertEqual([(x.get("Inizio"), x.get("Bpm")) for x in e.findall("TEMPO")],
                         [("0.074", "120.00"), ("20.074", "125.00")])

    def test_cues(self):
        _, (e,), _ = self.lauf()
        self.assertEqual([(m.get("Name"), m.get("Type"), m.get("Start"), m.get("End"), m.get("Num"))
                          for m in e.findall("POSITION_MARK")],
                         [("Load", "0", "0.024", None, "-1"), ("Grid", "0", "10.074", None, "0"),
                          ("Drop", "0", "29.974", None, "1"), ("", "4", "39.974", "41.974", "2")])
        _, (e,), _ = self.lauf(hotcue_als_memory=True)
        self.assertEqual(len(e.findall("POSITION_MARK")), 7)

    def test_playlists(self):
        rb, _, _ = self.lauf()
        wurzel = rb.find("PLAYLISTS/NODE")
        self.assertEqual([n.get("Name") for n in wurzel], ["Sets", "X", "X (2)"])
        self.assertEqual([k.get("Key") for k in wurzel.iter("TRACK")], ["1"])

    def test_hin_und_zurueck(self):
        """Traktor -> Rekordbox -> Traktor ergibt wieder dieselben Zeiten."""
        rb, _, _ = self.lauf()
        xml = self.ordner / "rb.xml"
        rzt.xml_speichern(rb, xml)
        nml, _ = rzt.umwandeln(xml, self.nml, rzt.Optionen(ueberschreiben=True))
        cues = nml.find("COLLECTION/ENTRY").findall("CUE_V2")
        zeiten = {(c.get("TYPE"), c.get("HOTCUE")): float(c.get("START")) for c in cues
                  if c.get("TYPE") != "4"}
        self.assertEqual(zeiten, {("0", "0"): 10100, ("0", "1"): 30000, ("5", "2"): 40000,
                                  ("0", "-1"): 50})

    def test_ziel_ist_geschuetzt(self):
        for ziel in (self.nml, self.ordner / "andere.nml"):
            with self.assertRaises(rzt.Fehler):
                rzt.ziel_pruefen(self.nml, ziel)


class DesktopSymbol(unittest.TestCase):
    def test_verknuepfung_zeigt_auf_das_programm(self):
        with mock.patch.object(rzt.subprocess, "run") as run:
            run.return_value.returncode = 0
            rzt.desktop_symbol()
            self.assertIn("rekordbox_zu_traktor.py", run.call_args[1]["env"]["RZT_ARGUMENTE"])
            with mock.patch.object(sys, "frozen", True, create=True):
                self.assertEqual(rzt.desktop_symbol(), rzt.os.path.abspath(sys.executable))
            self.assertEqual(run.call_args[1]["env"]["RZT_ARGUMENTE"], "")

    def test_fehler_wird_gemeldet(self):
        with mock.patch.object(rzt.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = b"kaputt"
            with self.assertRaisesRegex(rzt.Fehler, "kaputt"):
                rzt.desktop_symbol()

    @unittest.skipUnless(rzt.IST_WINDOWS, "nur unter Windows")
    def test_verknuepfung_wirklich_anlegen(self):
        with mock.patch.object(rzt, "SYMBOL_NAME", "rzt-test-" + rzt.uuid.uuid4().hex):
            rzt.desktop_symbol()
            datei = rzt.SYMBOL_NAME + ".lnk"
            aus = rzt.subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "$p = Join-Path ([Environment]::GetFolderPath('Desktop')) '" + datei + "'; "
                 "(New-Object -ComObject WScript.Shell).CreateShortcut($p).Arguments; "
                 "Remove-Item $p"], capture_output=True, text=True).stdout
        self.assertIn("rekordbox_zu_traktor.py", aus)


class Sprache(unittest.TestCase):
    def tearDown(self):
        rzt.setze_sprache("de")

    def test_alle_texte_sind_uebersetzt(self):
        baum = ast.parse(Path(rzt.__file__).read_text(encoding="utf-8"))
        texte = [n.args[0].value for n in ast.walk(baum)
                 if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "t"
                 and isinstance(n.args[0], ast.Constant)]
        texte += [rzt.HINWEIS_TRAKTOR_OFFEN, rzt.ANLEITUNG_NACH_TRAKTOR,
                  rzt.ANLEITUNG_NACH_REKORDBOX, rzt.IMPORT_IN_REKORDBOX]
        self.assertGreater(len(texte), 40)
        self.assertEqual([x for x in texte if x not in rzt.ENGLISCH], [])

    def test_umschalten(self):
        rzt.setze_sprache("en")
        self.assertEqual(rzt.t("Vorschau"), "Preview")
        self.assertIn("Tracks added", rzt.Bericht().text())


if __name__ == "__main__":
    unittest.main()
