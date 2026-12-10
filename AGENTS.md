# Hinweise für Agenten

## Branches

| Branch | Stand | Wer setzt ihn |
|---|---|---|
| `claude` | neuer Stand vom Agenten | Agent: hier committen (und pushen, wenn gewünscht) |
| `reviewed` | vom Nutzer gereviewter Stand | Nutzer, per merge-train „fertig“ – Agent fasst ihn nicht an |
| `main` | deployter Stand (GitHub-Standard-Branch, holt der WSL-Rechner per `git pull`) | Nutzer: `git push origin reviewed:main` – Agent nur auf ausdrückliche Bitte |

Dass die drei Branches gerade auf denselben Commit zeigen, heißt nur, dass alles gereviewt und deployt ist.
Nicht als Hinweis lesen, dass `reviewed` und `main` dasselbe wären.

## Begriffe: Stufen eines GitLab-Kommentars

Nur für die Entwicklung (Doku, Code-Kommentare, Skill, Ausgaben von `merge-train agent`). Die Seite behält ihre Labels.

| Stufe | Bedeutung | Seite | Code |
|---|---|---|---|
| **draft** | Agent-Hinweis aus der Review-JSON oder Agent-Entwurf aus `agent kommentar` (Akte), noch nicht übernommen. Darf noch geändert werden (auch vom Agenten). | lila Hinweis, „übernehmen“ | Hinweis-Status `offen` |
| **staged** | übernommen bzw. selbst geschrieben, wird mit „Review abschließen“ gesendet | „Entwurf (lokal)“, „geändert – wird aktualisiert“, „wird in GitLab gelöscht“ | `kommentar_status`: `neu`, `geaendert`, `loeschen` |
| **sent** | als Draft-Note in GitLab bzw. dort veröffentlicht – mit „direkt veröffentlichen“ (Standard) gleich beim Abschließen (in GitLab verworfene werden wieder staged) | „in GitLab (Entwurf)“, „in GitLab veröffentlicht“ | `kommentar_status`: `uebertragen`, `weg` |

**staged entsteht nur durch den Nutzer**: Klick auf „übernehmen“ (oder ein selbst geschriebener Kommentar). Der Agent legt
nie Review-Kommentare an. Er ändert nur drafts und legt sonst einen neuen draft daneben an (`merge-train agent kommentar`,
als Agent-Entwurf in der Akte des MR, nicht in der Review-JSON: die gehört dem Review-Agenten und der Story).
Achtung: GitLab nennt auch sent-Kommentare „draft notes“; „draft“ meint hier immer den Agent-Hinweis.
Davon getrennt zeigt die Seite je Eintrag, wer dran ist (`stand`) und wer zuletzt gehandelt hat (`wer`), siehe
„Stände der Listen“ in [`docs/funktionen.md`](docs/funktionen.md).

## Glossar

Welches Wort was meint, steht in [`docs/glossar.md`](docs/glossar.md). Neue Begriffe zuerst dort eintragen.

## Funktionen und DRY

Vor jeder Änderung in [`docs/funktionen.md`](docs/funktionen.md) nachsehen, ob es die Funktion oder einen passenden
Baustein schon gibt. Wenn ja, diesen erweitern statt daneben etwas Neues zu bauen: DRY bleiben. Fällt bei einer
geplanten Änderung schon bestehende Duplikation im Code auf, sie gleich mit beseitigen, sofern sie zur geplanten
Änderung passt (gleiche Stelle, gleicher Baustein). Sonst nur benennen. Die Datei beim Ändern mitpflegen: neue
Funktion = neuer Eintrag, neue Variante = ein Wort in ihrer Achse.
Duplikate messen statt raten: `python3 werkzeug/dubletten.py [--diff REV] [--min N] [--funktionen]` meldet
ähnliche Code-Blöcke (siehe `werkzeug/dubletten.py`); `--funktionen` zeigt an, wenn eine Seite des Paares in
einem Baustein aus docs/funktionen.md („Querschnitt") liegt.

## Code

Änderungen nur in `src/` (Python-Module in `src/merge_train/`, `src/merge_train/web/*.css|js`), danach `./bauen`. `merge-train` ist das gebaute
Ergebnis: nicht eingecheckt, nie direkt bearbeiten. Die Tests bauen zuerst.

**Hooks bauen automatisch nach:** `post-checkout`, `post-merge` und `post-rewrite` (aus `install.idem.sh`) führen `./bauen`
aus. Ein `git checkout <branch>` stellt also nicht nur den Quelltext um, sondern auch die (gitignored) `merge-train` auf den
ausgecheckten Stand — der mtime-Watcher startet den Server dabei mit der neuen Version neu (docs/funktionen.md 18). Ein
manuelles `./bauen` nach einem Checkout ist entbehrlich; um eine alte Version zu testen, genügt es, ihren Branch
aus/zuchecken. Umgekehrt bleibt die gebaute Datei nie auf einem alten Branch stehen.

**Nie die ganze Seite neu laden** (`location.reload()`), außer wenn sich die Version von merge-train geändert hat.
Alles andere (neuer Stand, Knöpfe, Kopf, Ergebnis einer Aktion) kommt dynamisch: per Tausch (`App.neuHolen`,
`tausch.js`, Teile über `teil()` in `seite.py`) oder durch gezieltes Ändern im DOM. Ein neuer Knopf, der sich mit dem
Stand ändert, gehört in einen Tausch-Teil und wird danach neu verdrahtet.

## Tests

**Keine eigenen Testläufe: ändern → committen.** Der pre-commit-Hook ruft `./testen` auf, das nur prüft, was die
Änderungen betreffen; der erste Commit des Tages und danach höchstens alle 2 h und 5 Commits laufen voll (samt
UI-Tests, dauert länger). Der pre-push-Hook (auch `git push .` von „fertig“) ruft `./testen --push` auf: Stände, die noch
nicht voll getestet sind, laufen voll. Ein Commit, der scheitert (Exit ≠ 0), zeigt die
Fehler: beheben, wieder committen. Nicht `--no-verify`. Den Auto-Neustart und das Neuladen der Seite nicht prüfen, die
sieht der Nutzer im HUD. Eigene Läufe nur auf Anfrage oder beim Arbeiten an den Tests selbst
(`./testen --liste` zeigt die Auswahl, `python3 tests/test_gitlab.py <teil>` einen Teil). Die UI-Tests im echten Browser
(`tests/test_ui.py`, Teile wie `senden`) laufen nur mit `--voll` (pre-push, Takt im pre-commit); neue Knöpfe dort mit einem Teil abdecken.
Einzelne UI-Teile von Hand: kein `timeout N … | tail` (dann liefert `tail` den Exit-Code, und die Ausgabe fehlt), sondern
`python3 tests/test_ui.py mr:optionen > log 2>&1; echo EXIT $?; tail log`. Ein Hänger endet selbst nach höchstens
`MT_UI_FRIST` (180 s) als ✗ mit Stack; wie lange ein Teil zuletzt brauchte, zeigt `./testen --liste`.

Neues Modul in `src/merge_train/`: in `MODUL_TEILE` in `testen` eintragen. Die Einzeltests rufen Funktionen beim Namen auf,
`test_gitlab.py` über `alles_laden` auch: beim Umbenennen mitziehen. `biome lint src/merge_train/web` nicht direkt
aufrufen (`App` und `MR` sind Globale aus dem Bündel), sondern `./pruefen`. Den Server des Nutzers (Port 8771) nur mit
`merge-train --stopp` beenden, eine eigene Instanz mit `merge-train --beobachten --stopp [ordner]`.

Toter Code: `python3 werkzeug/tot_finden.py [--diff REV]` meldet Python-Definitionen, deren Name sonst nirgends
vorkommt; `werkzeug/app_pruefen.py [--diff REV]` meldet ungelesene `App.x` und JS-Funktionen ohne zweite Erwähnung.
In `./pruefen` zählen solche Funde als Befund (Exit 1). Einzeltests: `TotFindenTest`.

## Gespräch im lokalen Modus

Der Nutzer stellt Fragen und Wünsche zum Code direkt in merge-train (siehe README, „Gespräch mit Claude“).
Abholen mit `merge-train agent feedback`, antworten mit `merge-train agent antworten <id> "…"` (`--erledigt`, wenn
umgesetzt). Soll die Session zuhören: `merge-train agent horchen` im Hintergrund starten und nach jeder Ausgabe neu starten.

## Vorfälle

Neue Berichte legen Agenten mit `merge-train agent vorfall` an: hier als todo-Eintrag im Projekt merge-train, auf Rechnern ohne `todo` als GitHub-Issue (über `gh api`, nur mit der Einstellung `vorfall_github`), sonst in `vorfaelle/` (gitignored). Abgearbeitete Dateien mit dem Block „Umgesetzt“ in `vorfaelle/erledigt/`
(ebenfalls gitignored, siehe [`docs/vorfaelle/README.md`](docs/vorfaelle/README.md)).
