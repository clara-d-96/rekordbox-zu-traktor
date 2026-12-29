# Rekordbox → Traktor

Überträgt Beatgrids, Cue-Points und Playlists aus Rekordbox in die Collection von Traktor Pro. Mit einfachem Fenster, ohne zusätzliche Python-Pakete.

*Transfers beatgrids, cue points, loops, keys, ratings and playlists from a Rekordbox XML export into a Traktor Pro collection. The interface is in German.*

## Was übertragen wird

| Rekordbox | Traktor |
|---|---|
| Beatgrid und BPM | Gridmarker, ab Traktor 4 auch variable Grids |
| Hotcues A–H | Hotcues 1–8, mit Namen |
| Hotcues I–P | Cues ohne Hotcue-Platz |
| Memory Cues | Cues, auf Wunsch auf freien Hotcue-Plätzen |
| Loops | Loops |
| Tonart, Bewertung | Tonart, Bewertung |
| Playlists und Ordner | im Ordner „Rekordbox Import“ |

Nicht übertragen werden Wellenformen, Cue-Farben, die Phrasenanalyse und Streaming-Tracks.

## Benutzung

Benötigt wird [Python](https://www.python.org/downloads/) 3.8 oder neuer.

1. In Rekordbox über „Datei“ die Collection im XML-Format exportieren.
2. Traktor schließen.
3. Programm starten:

   ```
   python rekordbox_zu_traktor.py
   ```

4. XML-Datei auswählen, „Vorschau“ ansehen, dann „Übertragen“.

Ohne Fenster geht es auch:

```
python rekordbox_zu_traktor.py rekordbox.xml collection.nml --vorschau
```

Alle Optionen zeigt `--help`.

## Schutz der eigenen Daten

- Vor jeder Übertragung wird die alte `collection.nml` im selben Ordner gesichert.
- Tracks mit eigenen Traktor-Cues oder Analysesperre bleiben unverändert, solange das Ersetzen nicht eingeschaltet ist.
- Audiodateien werden nur gelesen.

## Die 26-ms-Korrektur

Manche MP3s beginnen mit einem Info-Frame, den Rekordbox überspringt, Traktor aber als Musik mitzählt. Dadurch sitzen Cues und Grid um etwa 26 ms falsch. Das Programm liest den Anfang jeder MP3, erkennt betroffene Dateien und gleicht den Versatz aus. Die Ursache wurde im Projekt [dj-data-converter](https://github.com/digital-dj-tools/dj-data-converter/issues/3) erforscht.

## Stand

Erfolgreich eingesetzt mit einer echten Bibliothek in Traktor Pro 4 unter Windows. Andere Versionen und macOS sind noch nicht erprobt, dort am besten zuerst mit wenigen Tracks ausprobieren.

Tests ausführen:

```
python -m unittest discover -s tests
```

## Hinweise

Entwickelt mit Unterstützung von Claude (Anthropic). Lizenz: [MIT](LICENSE).

Inoffizielles Projekt, nicht verbunden mit AlphaTheta (rekordbox) oder Native Instruments (Traktor).
