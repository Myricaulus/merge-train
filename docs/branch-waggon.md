# Eine Art „Branch“ (Schritt 5 aus `ein-waggon.md`)

*Mit dem Nutzer abgestimmt und gebaut am 27.11.2026. Enthält auch die Akte je Branch aus Schritt 4a.*

## Ziel

merge-train kennt für Code nur noch **eine** Art Waggon: einen Branch eines Repos. Ein GitLab-MR (später ein GitHub-PR)
ist eine **Schicht** auf diesem Branch: Er bringt Diskussionen, Agent-Hinweise, Review-Kommentare und „Review
abschließen“ mit. Ohne MR bleibt es beim Diff, den Fäden und „fertig“. Ob ein Branch einen MR hat, weiß merge-train
erst, wenn MR-Daten geholt sind („↻ MRs“, „MR-Daten holen“, `agent zeigen`): Dann schaltet die Akte des Quell-Branches
die Kommentare der Quelle frei. Der Myrling (Plugin myrbote) bleibt eine eigene Art (Läufe sind
Skripte, keine Branches).

Warum: Zwei Arten für denselben Branch brauchen Code, der sie wieder zusammenführt (zusammenlegen, ausblenden, Verweis,
Seiten-Felder tauschen, Fäden umziehen, zwei Seiten, zwei Zug-Bauer). Das bläht das Projekt auf und macht jede Änderung
doppelt.

## Regeln

- **Ein Repo ist sein origin.** Repo-Kennung = Projektpfad aus origin (`gruppe/projekt`, ohne Host: SSH-Aliasse und
  https nennen den Host verschieden, GitLab nennt ihn noch einmal anders). Ohne origin: der Projektname des Ordners.
- **Waggon = (Repo, Branch).** Kennung `gruppe/projekt@branch`, Name `projekt@branch`, Seite `/b/<Kennung>`.
- **Ein Branch ist eine Akte**, in allen Klonen und Worktrees desselben Repos. Klone eines Repos: die Repos unter
  `projekte`, `[repos]`, `klon_ordner`, die in Akten gemerkten und ihre Worktrees (`git worktree list`).
- **Im Zug** steht jeder Branch einmal: je Projekt der Branch, den es zeigt, dazu die Quell-Branches der MRs aus der
  MR-Liste. Ein zugewiesener MR, dessen Branch nirgends ausgecheckt ist, ist so ein eigener Waggon; der im Haupt-Klon
  ausgecheckte hat am Remote-Bildchen einen grünen Hintergrund.
- **Arbeitsstand nur aus dem Haupt-Klon** des Repos: dem Eintrag in `[repos]`, ohne ihn dem Repo unter `projekte`
  (kein Worktree), sonst dem ersten gefundenen. Ist der Branch dort ausgecheckt, gelten die Arbeitsstand-Regeln aus
  `ein-waggon.md`. Sonst zeigt der Waggon den Commit-Stand: aus dem Haupt-Klon, wenn er den Branch hat (lokal, sonst
  `origin/<branch>`), sonst aus dem ersten Klon oder Worktree, der ihn hat.
- **Abkürzungen** (Eingabe, alte Links), alle lösen auf einen Branch-Waggon auf:
  - `projekt:<name>` und `/<name>.html`: der Branch, den das Projekt (der Ordner) gerade zeigt (bis bzw. beim
    Arbeitsstand der ausgecheckte).
  - MR-Kennung `host/gruppe/projekt/42`, MR-URL, `!42`, `/mr/…`: der Branch, dessen Akte diesen MR trägt (`gitlab`).
    Trägt ihn noch keine, bietet der Güterbahnhof „MR-Daten holen“ an. Das Holen liefert den Quell-Branch und
    schreibt die MR-Daten gleich in dessen Akte (es gibt keine Akte je MR).
- **von:** mit MR der Ziel-Branch, sonst `von` des Projekts (pro Ordner, `lokal/<projekt>.json`).
- **kann:** `review` = hat einen MR; `fertig` = kein MR, bis des Projekts ist dieser Branch, von ist ein lokaler Branch, kein
  Arbeitsstand;
  `committen` = kein MR oder eigener MR.

## Ablage

- `zweige/<quote(repo)>/<quote(branch)>.json` (`quote(…, safe="")`): **die** Akte des Branches, `mr` = `{repo, branch}`.
  Die MR-Schicht liegt flach darin (`meta`, `diskussionen`, Review-Kommentare, `hinweise`, `details_stand` = GitLabs
  `updated_at`, mit dem MR-Daten und Diskussionen zuletzt geholt sind …), dazu `gitlab` =
  `{host, projekt, iid}` des aktuellen MR. Titel, URL und Ziel-Branch stehen nur in `meta`, der Quell-Branch in der
  Waggon-Kennung.
- Neuer MR für denselben Branch (anderer iid): Die Akte geht als Kopie nach `zweige/<repo>/archiv/`, die Felder der
  alten Schicht (`SCHICHT_FELDER`) werden geleert, die Fäden bleiben.
- Begleitdateien (`.horcht`, `.prompt`, `.seite`, `.agent`) neben der Akte des Branches: ein Zuhörer je Branch.
- `lokal/<projekt>.json` ist die Projekt-Akte des Ordners: nur `zweige` (von/bis auf der Seite gewählt).
- `reviews/<mr>.json`: nur alte MR-Akten ohne MR-Daten (Quell-Branch unbekannt). Das nächste „MR-Daten holen“ nimmt
  Hinweis-Status und angemeldete Review-JSONs in die Akte des Branches mit (`alte_mr_akte`).

**Migration** (`akten_migrieren`, einmal beim ersten Zugriff, Marker `DATEN/.schritt5`): Vorher eine Kopie nach
`DATEN/vor-schritt-5/`. Dann gehen die alten Akten je Projekt bzw. ihre Branch-Akten aus 4a und jede MR-Akte mit
Quell-Branch nach `zweige/<repo>/<branch>.json`; liegt derselbe Branch mehrfach vor, werden die Fäden nach id vereinigt.
Ein Rückweg ist nicht eingebaut.

**Aufräumen** (`zweige_aufraeumen`, beim Zug, höchstens alle 10 min je Repo): Akten von Branches, die weder der
aktuelle des Projekts, von, bis noch in einem Worktree ausgecheckt sind, keinen offenen MR haben (auch keinen in der
MR-Liste, dessen MR-Daten fehlen: seine Akte hält schon das Abstellgleis) und weg sind (weder
`refs/heads/<b>` noch `refs/remotes/origin/<b>`) oder in von gemergt, gehen nach
`zweige/<repo>/archiv/<name>-<zeit>.json`. Achtung: Ein Branch ohne eigene Commits gilt als gemergt, sobald er nicht
mehr der aktuelle ist.

**Lesen über Branches hinweg**: „fremde Fäden“ (`gespraech_daten`) sind die Fäden aus den Akten der anderen Branches
desselben Repos (`andere_zweig_akten`). `faden_antworten` sucht auch dort (der Agent antwortet, nachdem der Nutzer den
Branch gewechselt hat). `agent feedback` und `horchen` bleiben beim Branch, den der Klon zeigt.

**Tests**: `branch_akte_test` in `tests/test_gitlab.py` (Teil `gemischt`, eigener Datenordner: Migration, fremde
Fäden, Antwort auf einen anderen Branch, Aufräumen ins Archiv), `WaggonTest` in `tests/test_einheiten.py`
(Kennungen, Abkürzungen, Klone), UI-Teil `mrerstellen`.

## Auf dem Laptop testen

Der Laptop holt `main`: erst über `reviewed` nach `main`. Vorher `DATEN/` sichern (die Migration legt zusätzlich
`DATEN/vor-schritt-5/` an). Rückmeldungen als Faden in merge-train oder in den todo-Eintrag zu Schritt 5.

- *Migration:* Ein Projekt mit Fäden auf mehreren Branches und ein MR mit Fäden öffnen. Alle Fäden sind noch da, jeder
  bei seinem Branch (eigene oder „fremde Fäden“), keiner doppelt. Die Akten liegen unter `DATEN/zweige/<repo>/`,
  `DATEN/lokal/<projekt>.json` enthält nur noch `zweige`.
- *Zug:* Jeder Branch steht einmal da, auch wenn er in zwei Klonen liegt oder einen MR hat. Zugewiesene MRs, die nicht
  ausgecheckt sind, stehen als eigene Waggons da; der ausgecheckte trägt ⎇.
- *Alte Lesezeichen* (`/<projekt>.html`, `/mr/…`, MR-URL oder `!N` in `merge-train agent …`) landen auf dem Branch.
- *Eigener MR, Branch im Haupt-Klon ausgecheckt:*
  - Die Seite zeigt den Arbeitsstand; eine nicht committete Änderung erscheint nach kurzer Zeit, ohne Neuladen.
  - Im Klon zeigen `merge-train status` und `thread` auf `repo@branch`.
  - Eine GitLab-Diskussion an einer lokal geänderten Zeile ist „lokal geändert“ markiert und zeigt den damaligen Code.
    Nach „passt hier“ verschwindet die Marke, auch nach dem Neuladen.
  - An einer lokal geänderten Zeile gibt es keinen GitLab-Kommentar, nach dem Push schon. Antworten auf Diskussionen
    gehen immer.
- *Branch ohne MR:*
  - Keine GitLab-Kommentare. „MR erstellen“ zuerst auf einem Branch, der in GitLab schon einen MR hat: merge-train
    übernimmt ihn, ohne einen zweiten anzulegen.
  - Dann echt anlegen, mit „als Entwurf“: Ziel-Branch-Vorschlag (`von` bzw. Standard-Branch von origin), Titel und
    Beschreibung aus den Commits, der Hinweis sagt, was gepusht wird, der MR in GitLab heißt „Draft: …“. Danach zeigt
    die Seite denselben Branch mit MR-Schicht, die Fäden sind noch da.
- *Fremder MR:*
  - Mit sauberem Arbeitsverzeichnis öffnen: Der Quell-Branch wird ausgecheckt, der Agent darf nur antworten.
  - Im Klon selbst auf einen anderen Branch wechseln: Unter den Commits steht „nur lesen“ mit „auschecken“. Mit offenen
    Änderungen lehnt „auschecken“ ab und nennt den Grund, sonst checkt es aus, und die Seite lädt neu.
  - Mehrere Tabs auf denselben MR: Die Branches springen nicht hin und her (ausgecheckt wird nur beim ersten Öffnen).
- *Worktree oder zweiter Klon* desselben Repos: dieselben Fäden; den Arbeitsstand zeigt nur der Haupt-Klon (`[repos]`).
- *MR-Daten:* Für einen Branch ohne geholte MR-Daten gibt es keine GitLab-Kommentare; nach „↻ MRs“ bzw. „MR-Daten
  holen“ sind sie da, die Fäden bleiben. Ein neuer MR für einen Branch, der schon einen hatte: Fäden bleiben, die alten
  Diskussionen liegen im Archiv.
- *Branch wechseln:* Der Agent antwortet auf einen Faden, nachdem du den Branch gewechselt hast. Die Antwort landet am
  richtigen Faden.
- *Aufräumen:* Einen Branch mit Fäden löschen, einen anderen nach `von` mergen. Spätestens 10 min danach (Seite neu
  laden) sind beide aus „fremde Fäden“ verschwunden und liegen in `DATEN/zweige/<repo>/archiv/`. Ein MR behält seine
  Fäden, solange er offen ist.
- *Gespräch:* `merge-train agent horchen` im Klon wacht bei einem neuen Faden auf, auch auf einem Branch mit MR.
