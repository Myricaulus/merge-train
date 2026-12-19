# Schnittstellen (Aufrufe von außen)

Was merge-train von außerhalb anbietet. Die Kommandozeile ist die dokumentierte Schnittstelle; der lokale
Server (`127.0.0.1:<Port aus der Einstellung>`) antwortet nur dem eigenen Browser und ist keine.

## `merge-train --commit [REV] [ordner]`

Die Änderungen eines einzelnen Commits in merge-train lesen – meist die des letzten (`HEAD`), auch wenn auf
dem Branch gerade nichts zu reviewen ist (z. B. `claude` = `reviewed`). Für Aufrufer wie die herdr-Mod in
`~/Projects/newterminal/hauptrechner/herdr`.

- `REV` ist alles, was `git rev-parse` als Commit kennt (Standard `HEAD`); `ordner` wie beim Aufruf ohne
  Option (Ordner oder Name unter `~/Projects`, Standard: aktueller Ordner).
- Öffnet die Seite im Browser; mit `--nur-datei` nur die URL auf stdout (eine Zeile, sonst nichts).
- Exit 0: Seite offen bzw. URL ausgegeben.
- Exit 2: Aufruf falsch (argparse) – auch `--commit` mit `--beobachten`, `--mrs` oder `--stopp`.
- Exit 1: kein Git-Repo oder Commit unbekannt – eine Zeile Fehlertext auf stderr, der mit `merge-train:` beginnt.
- `merge-train --help` nennt `--commit`: daran erkennt ein Aufrufer, ob es die Option gibt.

Die Seite zeigt den Commit gegen seinen ersten Vorgänger, **nur lesen**: keine Kommentare, kein „fertig“,
der Zug und das Abhaken bleiben unverändert. Liegt der Commit außerhalb des Review-Bereichs des Waggons,
aber vom Kopf des Branches aus erreichbar, steht im Hinweistext „Commit außerhalb des Review-Bereichs ·
nur lesen“; Fäden gehören zum Bereich des Waggons und werden dort nicht zugeordnet. Nicht erreichbar
(oder `seit:`-Ansicht außerhalb): Fehlermeldung wie bisher.

Ziel-Waggon (deren Seite den Commit trägt): der Branch, den der Ordner gerade zeigt; bei losgelöstem HEAD
der des Haupt-Klons des Projekts. Gibt es keinen, Exit 1.

## Übrige Kommandozeile

`merge-train [ziel]` und die übrigen Optionen (Projekt, MR, `--beobachten`, `--stopp`, `agent …`) sind in
der README („Aufruf“) und in `docs/funktionen.md` Abschnitt 19 beschrieben.
