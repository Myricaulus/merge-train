# Typisierung des Python-Codes: Plan in drei Phasen

Arbeitsplan für einen Agenten. Ein zweiter Agent reviewt jede Phase, bevor die nächste beginnt. Wenn alles abgenommen
ist, fliegt diese Datei raus. Was dauerhaft gilt (Regeln, Befehle), steht dann in AGENTS.md und README.

## Ausgangslage

- `src/merge_train/`: rund 9.200 Zeilen in 26 Modulen, 625 Funktionen, keine davon annotiert.
- Die Daten laufen fast überall als rohe dicts aus der Akten-JSON (Akte, Kommentar, Diskussion, Hinweis, Faden).
- `pyright src/merge_train` meldet heute rund 170 Fehler. Die häufigsten: `.get` auf einem Wert, der kein dict sein
  muss, Zugriffe auf möglicherweise `None` (`.strip`, Subscript) und Variablen, die möglicherweise ungebunden sind.
- Anlass: In einer Funktion wurde eine bestehende Variable (`eigene`, ein dict) durch ein set überschrieben. Die Tests
  haben es gefangen, pyright hätte es ohne jede Annotation schon im Editor gemeldet.

## Ziel

Fehler dieser Art fallen beim Commit auf und nicht erst im Test. Neuer und geänderter Code ist typisiert, alter Code
wird typisiert, wenn er angefasst wird. **Am Verhalten ändert sich nichts.**

## Regeln für die Arbeit (alle Phasen)

- AGENTS.md gilt vollständig: nur `src/` ändern (und die hier genannten Werkzeug- und Konfigurationsdateien),
  committen auf `claude`, `reviewed` und `main` nicht anfassen, nicht pushen. Kein `--no-verify`.
- **Keine Laufzeit-Abhängigkeit.** merge-train bleibt ohne Abhängigkeiten außerhalb der Standardbibliothek: kein
  `typing_extensions`, kein `mypy_extensions`. Der Typchecker ist ein Entwicklungswerkzeug wie Biome.
- Annotationen müssen auf der Mindestversion von Python laufen (siehe offene Entscheidung unten). Deshalb in jedem
  Modul, das Annotationen bekommt, `from __future__ import annotations`. Dann gehen `X | None` und `list[str]` in
  Annotationen auch auf älteren Versionen. `NotRequired` gibt es erst ab 3.11; stattdessen `TypedDict` mit
  `total=False` bzw. eine Basisklasse mit den Pflichtfeldern.
- Keine Verhaltensänderung unter dem Vorwand der Typen. Findet der Checker einen **echten Bug**, wird er in einem
  **eigenen Commit** behoben, mit einem Satz zur Wirkung in der Commit-Nachricht. Nicht im selben Commit wie Annotationen.
- `# type: ignore` bzw. `# pyright: ignore[regel]` nur mit Regelname und kurzem Grund in derselben Zeile, und nur, wenn
  die Alternative den Code schlechter lesbar macht. `cast()` ebenso sparsam.
- `Any` ist erlaubt, wo die Struktur wirklich offen ist (rohe GitLab-Antworten), nicht als Ausweg.
- Kleine Commits: ein Modul bzw. ein Thema je Commit. Jeder Commit läuft durch den pre-commit-Hook.
- Commits: Author- und Committer-Datum nach 18:00, nie in der Zukunft (`GIT_AUTHOR_DATE` und `GIT_COMMITTER_DATE`
  setzen; vor 18:00 auf den Vorabend datieren). Keine `Co-Authored-By`-Zeile.
- Am Ende jeder Phase: in merge-train mit `merge-train status` eine kurze Zusammenfassung als Faden hinterlassen (was
  gemacht, Zahl der Befunde vorher/nachher, offene Punkte), damit das Review dort ansetzen kann.

## Offene Entscheidung vor Phase 1: Mindestversion von Python

`install.idem.sh` verlangt Python ≥ 3.8, `hinweise.py` nutzt aber schon `str.removeprefix`, und das gibt es erst ab 3.9.
Der Checker braucht eine feste `pythonVersion`.

- **Vorschlag: 3.9.** Das ist der heutige tatsächliche Stand. Dann `install.idem.sh` auf 3.9 anheben und README
  angleichen, falls sie eine Version nennt.
- Alternative: bei 3.8 bleiben und `removeprefix` ersetzen.

Der Agent entscheidet das nicht selbst, sondern fragt den Nutzer in merge-train und wartet die Antwort ab.

## Phase 1: Checker mit Baseline in `./pruefen`

Ziel: Neue Typfehler machen den Commit rot, die bestehenden sind eingefroren. Noch keine Änderung am Code in `src/`.

1. **Werkzeug: basedpyright** (Fork von pyright, kann eine Baseline schreiben). Aufruf `basedpyright` im PATH oder
   `uvx basedpyright`; Installation wie bei Biome im Kopfkommentar von `./pruefen` nennen (`uv tool install
   basedpyright` bzw. `pip install --user basedpyright`).
2. **Konfiguration** `pyrightconfig.json` im Wurzelordner:
   - `include`: `src/merge_train` (samt Plugins); `exclude`: `__pycache__`, `tests` der Plugins.
   - `pythonVersion`: nach der offenen Entscheidung.
   - `typeCheckingMode`: `"standard"`. Nicht der Standard von basedpyright (`"recommended"`/`"all"`): der ist ohne
     Annotationen zu laut. Strenger wird es erst in Phase 3.
   - Baseline in `.basedpyright/baseline.json` (Standardort), eingecheckt.
3. **Baseline schreiben**: `basedpyright --writebaseline`. Die Zahl der eingefrorenen Befunde in die Commit-Nachricht.
4. **`./pruefen` erweitern**: nach `app_pruefen` und Biome auch basedpyright laufen lassen. Ausgabe im Stil der
   übrigen Befunde (`datei:zeile  regel  text`), Exit 1 bei neuen Befunden. Ist basedpyright nicht da: Hinweis
   ausgeben und überspringen, wie bei Biome (Exit wie bisher). Den Docstring von `./pruefen` anpassen.
5. **`./testen` erweitern**: `pruefen` läuft heute nur bei Änderungen an `web/`, `pruefen`, `biome.json` und
   `werkzeug/`. Neu: auch bei jeder Änderung an `src/merge_train/**/*.py`, `pyrightconfig.json` und der Baseline.
   Laufzeit messen; dauert der Checker im pre-commit mehr als etwa 10 s, nur die geänderten Dateien prüfen und im
   `--voll`-Lauf alles. Dafür die Auswahl in `auswahl()` erweitern, nicht daneben eine zweite bauen (DRY).
6. **Doku**: AGENTS.md, Abschnitt „Tests“: ein Satz, dass `./pruefen` auch die Python-Typen prüft und neue Befunde den
   Commit stoppen; die Baseline wird nur in Phase 2 kleiner geschrieben, nie größer. `docs/funktionen.md` nur, falls
   dort `./pruefen` beschrieben ist.

**Abnahme Phase 1** (prüft der Reviewer):
- `./pruefen` ist auf dem Stand grün. Ein absichtlich eingebauter Fehler (z. B. eine Variable mit anderem Typ
  überschreiben) wird gemeldet und macht den Commit rot. Danach den Fehler wieder entfernen, nicht committen.
- Ohne basedpyright im PATH bricht nichts, es erscheint ein Hinweis.
- In `src/merge_train/` hat sich keine Zeile geändert (`git diff <start>..HEAD --stat -- src/` leer).

## Phase 2: Baseline abbauen

Ziel: Die eingefrorenen Befunde sind abgearbeitet, echte Bugs behoben. Die Baseline ist am Ende leer oder enthält nur
noch begründete Reste.

Reihenfolge nach Nutzen:

1. **`None`-Zugriffe** (`reportOptionalMemberAccess`, `reportOptionalSubscript` u. Ä.). Hier stecken am ehesten echte
   Bugs. Je Befund entscheiden:
   - kann zur Laufzeit wirklich `None` sein → **Bug**, eigener Commit mit Wirkung in der Nachricht, wenn möglich mit
     einem Test, der den Fall abdeckt;
   - kann nicht `None` sein, der Checker weiß es nur nicht → kleinste lesbare Änderung (frühes `return`, `assert`
     mit Begründung, engerer Typ der Quelle).
2. **„possibly unbound“**: meist Variablen, die nur in einem Zweig gesetzt werden. Vorher setzen, nicht ignorieren.
3. **`.get` auf falschem Typ** und Ähnliches: Ursache ist fast immer ein zu offener Rückgabetyp. Dort annotieren, wo
   der Wert entsteht, nicht an jeder Verwendung.
4. Der Rest.

Arbeitsweise: je Modul ein Commit, nach jedem Commit die Baseline neu schreiben (`--writebaseline`), damit sie nur
kleiner wird. Echte Bugs als eigene Commits davor. Am Ende eine Liste der gefundenen Bugs (Commit, Modul, Wirkung) im
Abschlussfaden.

**Abnahme Phase 2:**
- Baseline leer oder jeder Rest mit Grund im Abschlussfaden.
- Bug-Commits sind von reinen Typ-Commits getrennt; reine Typ-Commits ändern kein Verhalten (beim Review
  stichprobenartig geprüft).
- Voller Testlauf grün (`./testen --voll` läuft beim Push ohnehin; hier einmal ausdrücklich nach dem letzten Commit).

## Phase 3: Kernstrukturen typisieren, Regel für neuen Code

Ziel: Die Daten, die durch alle Module laufen, haben Typen. Neuer Code ist typisiert.

1. **Neues Modul `src/merge_train/typen.py`** mit `TypedDict`s für die Kernstrukturen, aus dem Code abgeleitet, nicht
   erfunden. Die Felder stehen heute im Docstring von `akte.py` (Kopf: „Akte …“): Akte, Kommentar (Review-Kommentar
   der Akte), Diskussion (aus „MR-Daten“), Antwort, Hinweis (aus der Review-JSON), Faden, Nachricht. Optionale Felder
   über `total=False`. Den Docstring in `akte.py` danach auf einen Verweis auf `typen.py` kürzen, damit die Felder nur
   an einer Stelle stehen.
   - Neues Modul: in `MODUL_TEILE` in `./testen` eintragen (AGENTS.md).
   - Kein Umbau auf Klassen oder dataclasses: die dicts bleiben dicts (JSON rein, JSON raus), sie bekommen nur Typen.
2. **Signaturen** in dieser Reihenfolge: `akte.py`, `review.py`, `gespraech.py`, `agent_cli.py`, dann der Rest.
   Je Modul ein Commit. Öffentliche Funktionen (von anderen Modulen gerufen) vollständig, interne Helfer nur dort, wo
   der Typ nicht offensichtlich ist.
3. **Strenger werden, Modul für Modul**: ist ein Modul fertig typisiert, kommt es in eine Liste strenger geprüfter
   Dateien (`strict` in `pyrightconfig.json`). Nicht global umschalten.
4. **Regel für die Zukunft** in AGENTS.md, Abschnitt „Code“: neue und geänderte Funktionen bekommen Signaturen;
   Strukturen aus der Akte über die Typen aus `typen.py`; neue Felder zuerst dort eintragen (wie neue Begriffe im
   Glossar). `docs/funktionen.md`: Eintrag für `typen.py`.

**Abnahme Phase 3:**
- `typen.py` deckt die Felder ab, die die vier Kernmodule tatsächlich lesen und schreiben (stichprobenweise gegen
  den Code geprüft: kein Feld erfunden, keins vergessen, das benutzt wird).
- Die vier Kernmodule stehen auf `strict` und sind grün.
- `./testen --voll` grün, `merge-train` startet und die Seite lädt (`python3 src --beobachten`, eigene Instanz, danach
  mit `merge-train --beobachten --stopp` beenden).

## Nicht Teil dieses Plans

- JavaScript (`web/*.js`): bleibt bei Biome. JSDoc-Typen oder TypeScript wären ein eigener Plan.
- `tests/`, `werkzeug/`, `perf/`: erst wenn `src/` fertig ist, und nur auf Wunsch.
- mypy zusätzlich: nein, ein Checker genügt.
