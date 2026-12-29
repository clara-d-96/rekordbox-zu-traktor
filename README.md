# Rekordbox ↔ Traktor

Überträgt Beatgrids, Cue-Points und Playlists zwischen Rekordbox und Traktor Pro, in beide Richtungen. Mit einfachem Fenster auf Deutsch oder Englisch, ohne zusätzliche Python-Pakete.

*Transfers beatgrids, cue points, loops, keys, ratings and playlists between Rekordbox and Traktor Pro, in both directions. The window is available in German and English: download the Windows app from [Releases](../../releases/latest) or run `python rekordbox_zu_traktor.py`, then pick the language at the top right.*

## Was übertragen wird

| Rekordbox | | Traktor |
|---|---|---|
| Beatgrid und BPM | ↔ | Gridmarker, ab Traktor 4 auch variable Grids |
| Hotcues A–H | ↔ | Hotcues 1–8, mit Namen |
| Hotcues I–P | → | Cues ohne Hotcue-Platz |
| Memory Cues | ↔ | Cues ohne Hotcue-Platz |
| Loops | ↔ | Loops |
| Tonart, Bewertung | ↔ | Tonart, Bewertung |
| Playlists und Ordner | ↔ | Playlists und Ordner |
| Cues mit passender Farbe | ← | Fade-In-, Fade-Out-, Load- und Grid-Cues |

Nicht übertragen werden Wellenformen, die Phrasenanalyse, Smart-Playlists und Streaming-Tracks. Rekordbox-Cue-Farben gehen in Traktor verloren.

## Benutzung

**Windows, ohne Installation:** Unter [Releases](../../releases/latest) die `Rekordbox-Traktor.exe` herunterladen und doppelklicken. Das Programm ist nicht signiert, deshalb kann Windows beim ersten Start warnen.

**Mit Python** (3.8 oder neuer, [Download](https://www.python.org/downloads/)):

```
python rekordbox_zu_traktor.py
```

Unter Windows legt der Knopf „Desktop-Symbol anlegen“ eine Verknüpfung an. Danach startet das Programm per Doppelklick.

Oben im Fenster stellst du Richtung und Sprache ein. „Vorschau“ zeigt, was passieren würde, ohne etwas zu verändern.

### Rekordbox → Traktor

1. In Rekordbox über „Datei“ die Collection im XML-Format exportieren.
2. Traktor schließen.
3. XML-Datei auswählen und auf „Übertragen“ klicken.

### Traktor → Rekordbox

1. Traktor schließen, damit die Collection aktuell ist.
2. Speicherort wählen und auf „Übertragen“ klicken. Es entsteht eine XML-Datei.
3. In Rekordbox zuerst die Bibliothek sichern.
4. In den Voreinstellungen unter „Ansicht > Layout“ den Eintrag „rekordbox xml“ einschalten und unter „Erweitert > Datenbank“ die neue Datei auswählen.
5. Links „rekordbox xml“ aktualisieren, unter „Alle Tracks“ alles markieren und per Rechtsklick in die Collection importieren. Danach die Playlists importieren.

Wichtig ist, in Schritt 5 die Tracks selbst zu markieren: Beim Import einer ganzen Playlist aktualisieren manche Rekordbox-Versionen Tracks nicht, die schon in der Bibliothek sind ([Beschreibung des Fehlers](https://rekord.cloud/blog/the-rekordbox-xml-import-bug)).

### Im Terminal

```
python rekordbox_zu_traktor.py rekordbox.xml collection.nml --vorschau
python rekordbox_zu_traktor.py collection.nml neu.xml --sprache en
```

Alle Optionen zeigt `--help`.

## Schutz der eigenen Daten

- Vor jeder Übertragung nach Traktor wird die alte `collection.nml` im selben Ordner gesichert.
- Tracks mit eigenen Traktor-Cues oder Analysesperre bleiben unverändert, solange das Ersetzen nicht eingeschaltet ist.
- In Richtung Rekordbox wird die Traktor-Collection nur gelesen. Es entsteht eine neue XML-Datei.
- Audiodateien werden nur gelesen.

## Die 26-ms-Korrektur

Manche MP3s beginnen mit einem Info-Frame, den Rekordbox überspringt, Traktor aber als Musik mitzählt. Dadurch sitzen Cues und Grid um etwa 26 ms falsch. Das Programm liest den Anfang jeder MP3, erkennt betroffene Dateien und gleicht den Versatz in beide Richtungen aus. Die Ursache wurde im Projekt [dj-data-converter](https://github.com/digital-dj-tools/dj-data-converter/issues/3) erforscht.

## Stand

- **Rekordbox → Traktor:** erfolgreich eingesetzt mit einer echten Bibliothek in Traktor Pro 4 unter Windows.
- **Traktor → Rekordbox:** erfolgreich mit einigen echten Tracks in Rekordbox unter Windows getestet.

Andere Versionen und macOS sind noch nicht erprobt. Am besten zuerst mit wenigen Tracks ausprobieren.

Tests ausführen:

```
python -m unittest discover -s tests
```

## Hinweise

Entwickelt mit Unterstützung von Claude (Anthropic). Lizenz: [MIT](LICENSE).

Inoffizielles Projekt, nicht verbunden mit AlphaTheta (rekordbox) oder Native Instruments (Traktor).
