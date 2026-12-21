# Bauplan: Plugins (zuerst myrbote), Allgemeines aus dem Branch `myrbote` in den Kern

*Entwurf vom 04.12.2026. Grundlage: Branch `myrbote` (Stand `633a37f`) gegen `claude` (`4a1eb65`).*

## Ziel

1. Was der Branch `myrbote` gebaut hat und jeder Quelle nützt, kommt in den Kern (Branch `claude`).
2. Die Quelle Myrling wird das **Plugin `myrbote`**, benannt nach dem Werkzeug, mit dem es spricht: ein eigener
   Ordner mit Python, JS, CSS, Doku und Tests, eingeschaltet über die Einstellung. Der Kern enthält kein Wort
   „Myrling“ oder „myrbote“, keine Route, keinen Knopf und keine Einstellung davon.
3. **Kern und Plugin leben nebeneinander, ohne Konflikte:** Am Kern wird auf `claude` weitergebaut, ohne dass
   `myrbote` gepusht oder gemergt sein muss. Änderungen auf `myrbote` berühren nur den Ordner des Plugins. Die
   Grenze ist eine festgeschriebene, versionierte Schnittstelle (`docs/plugin-schnittstelle.md`, entsteht in
   Schritt 3).
4. Die Schnittstelle trägt drei Arten von Plugins (siehe „Plugin-Arten“): myrbote jetzt, Jira bald, GitLab in Arbeit
   (GL2–GL4; die Schicht als Plugin-Art kam mit Schnittstelle 1.3).
5. Der Vertrag mit myrbote (`~/Projects/myrspace/ausweise/DIFF-WERKZEUG.md`, Abschnitt „myrbote“, Format 1) bleibt
   unverändert. Das Plugin ist die einzige Stelle, die myrbote aufruft.

## Plugin-Arten

| Art | steuert bei | Beispiel |
|---|---|---|
| **Quelle** | eigene Waggons im Zug, mit eigener Seite (Basis, Stand, Knöpfe) | myrbote: ein Waggon je Lauf des Myrlings |
| **Schicht** | was ein Anbieter auf einen Branch legt: Review nach außen, Diskussionen, MR-Liste, MR erstellen | GitLab, später GitHub |
| **Frachtbrief** | was ein bestehender Waggon mitführt, ohne selbst Diff zu sein: Titel, Text, Link, Stand, Marke am Wagen; dazu Fäden oder Kommentare nach außen, wenn die Quelle das kann | Jira: das Ticket zum Branch (Schlüssel aus Branch-Name, MR-Titel oder Commits); todo-Eintrag; Anlass eines Laufs |

Ein Plugin kann mehrere Arten zugleich beisteuern. Jira braucht keinen eigenen Waggon: Der Branch `DEMO-1-…` ist schon
einer, Jira legt den Frachtbrief dazu (Ticket-Text über dem Diff, Status am Wagen, „im Ticket kommentieren“ als Weg
nach außen). Der Anlass eines myrbote-Laufs ist derselbe Platz: Darum kommt der Frachtbrief in den Kern
(Schritt 1 f), statt als Sonderfall im Plugin zu bleiben.

## Nebeneinander ohne Konflikte: die Regeln

**Branches:**

| Branch | enthält | wer ändert was |
|---|---|---|
| `claude` | Kern, Plugin-Mechanik, GitLab, ein Beispiel-Plugin für die Tests | nur Kern; kein `plugins/myrbote/` |
| `myrbote` | `claude` + `src/merge_train/plugins/myrbote/` | nur `plugins/myrbote/` |
| später `jira` | `claude` + `src/merge_train/plugins/jira/` | nur `plugins/jira/` |

Ein Plugin-Branch heißt wie sein Plugin. Er holt den Kern mit `git rebase claude`, wann immer es passt: So bleiben die
Commits des Plugins getrennt obenauf, ohne Merge-Commits dazwischen. Das bleibt konfliktfrei, weil beide Seiten
verschiedene Dateien ändern. `claude` braucht keinen Plugin-Branch: Der Kern baut,
testet und deployt ohne sie (`main` auf dem WSL-Rechner sieht myrbote gar nicht).

**Was dafür im Kern gelten muss:**

1. **Keine zentrale Liste von Plugins.** Der Kern findet Plugins über den Ordner `src/merge_train/plugins/*/` und
   lädt die, die in der Einstellung stehen (`plugins = ["myrbote"]`). Ein neues Plugin ändert keine Kern-Datei.
2. **Alles des Plugins liegt in seinem Ordner:** Code, JS, CSS, Tests samt Attrappe (`fake-myrbote`), Doku
   (`README.md`, Begriffe), Beispiel-Einstellung. Gemeinsame Dateien (`glossar.md`, `funktionen.md`, `README.md`,
   `config.example.toml`, `testen`) verweisen nur allgemein auf `plugins/*/`. Den Verweis legt `claude` einmal an.
3. **`testen` findet die Tests der Plugins selbst** (`plugins/*/tests/`) und ordnet geänderte Dateien unter
   `plugins/<name>/` dessen Tests zu. Kein Eintrag in `MODUL_TEILE`.
4. **Versionierte Schnittstelle:** Der Kern nennt `SCHNITTSTELLE = (1, 0)`, das Plugin, was es braucht
   (`braucht=(1, 0)`). Neue Hooks mit Standard erhöhen die zweite Zahl. Was ein Plugin brechen würde (Hook
   umbenannt, Signatur anders), erhöht die erste Zahl. Passt die erste Zahl nicht, lädt der Kern das Plugin nicht
   und sagt es im HUD und im Log, statt mit einem Fehler zu starten.
5. **Vertragstest auf `claude`:** Ein Beispiel-Plugin unter `tests/plugin_beispiel/` steuert je eine Quelle, eine
   Schicht und einen Frachtbrief bei, mit einer Route, einem Knopf und jedem Hook einmal. Es läuft in den
   Kern-Tests. Wer am Kern die Schnittstelle bricht, merkt es auf `claude`, ohne Plugin-Branch.
6. **Wache auf Plugin-Branches:** Auf einem Branch, der wie ein Plugin heißt, bricht `testen` ab, wenn ein Commit
   Dateien außerhalb von `plugins/<branch>/` ändert. Es zeigt dann den Weg: Kern-Änderung auf `claude` committen
   (eigener Worktree), danach `git rebase claude`.

**Braucht ein Plugin etwas Neues vom Kern** (einen Hook, einen Platz auf der Seite): zuerst auf `claude` in die
Schnittstelle (zweite Zahl hoch, Beispiel-Plugin und `plugin-schnittstelle.md` mitziehen), dann den
Plugin-Branch auf `claude` rebasen und dort benutzen.

## Befund 1: was `myrbote` an allgemeinen Stellen ändert

| Änderung | Commit(s) | Allgemein? | Ziel im Kern |
|---|---|---|---|
| `finde_repos` kurz merken (Zugbau 1,5 s → 0,26 s) | `47a8816` | ja | schon auf `claude` (`d861135`) |
| Tausch: fehlt der Seite eine Datei, alle holen (`alle=1`) statt neu laden | `b6742db` | ja, ganz | so übernehmen (cherry-pick) |
| Zug sofort aus dem letzten Bau, neu gebaut im Hintergrund (`_ZUG`, `zug_im_hintergrund`) | `fff5394` | ja, aber mit `MYRLING.an()`/`anstehend()` verdrahtet | Hook je Plugin: `vorher_holen()` läuft im Hintergrund vor dem Zugbau |
| Neue Läufe ohne Neuladen in den Zug (`liste_nr` in `api/stand`/`api/hud`, `myrlingNr` in `review.js`/`hud.js`) | `e16ce69` | ja, ist aber nur für den Myrling gebaut | **Zug-Nummer** aus allen Plugins (`zug_nr()`, Standard 0). Ändert sie sich, holt die Seite den Zug (`zugHolen`). Davon hätten auch MR-Listen, Ticket-Stände und neue lokale Branches etwas |
| Knöpfe einer Quelle im Kopf als Tausch-Teil (`<span id="knoepfe-mehr">`, `teil("knoepfe_mehr")`) | `85b9b5b` | ja | in `diff_seite`; statt `App.laufEinrichten` in `tausch.js` eine Liste `App.knoepfeEinrichten` (jedes Plugin trägt sich ein) |
| `liste_mehr` unter der Dateiliste | `befdf13` | ja (ein freier Platz wie `nach_commits`) | in `diff_seite` |
| `seite_veraltet` fragt beim Lauf myrbote (`if waggon.myrling: lauf_veraltet`) | `85b9b5b` | Muster ja, Code nein | `Quelle.veraltet(waggon, struktur, akte)`: Standard `repo_bewegt`, das Plugin überschreibt |
| `stand_mit` nimmt neben Commits auch Blobs (`("blob", sha)`) | `13fc0b0` | ja | in `git.py` |
| Kennung mit `/` (`gerät/kennung`), Dateiname per `quote` | `5f3b2cb` | ja | Standard in `Art.dateiname` (`quote(…, safe="")`) |
| „✗ ablehnen …“: Begründung als allgemeiner Faden anlegen und gleich senden | `69740fe` | ja (Faden + `feedback_senden`) | Baustein `faden_senden(waggon, seite, text)` in `gespraech.py` |
| Anlass sichtbar vor dem Diff (`anlass_html`) | `5f3b2cb` | ja: derselbe Platz wie ein Jira-Ticket | **Frachtbrief** im Kern (Hook `frachtbrief(waggon)`, Platz über dem Diff, Zeile am Wagen) |
| Befehl im Hintergrund starten, Ausgabe live unter dem Kopf (`api/laufausgabe`, `start_stand`) | `633a37f` | vielleicht (etwa Tests eines Branches laufen lassen) | vorerst im Plugin; erst in den Kern, wenn ein zweites Plugin es braucht |
| Alles in `myrling.py`, `lauf.js`, `myrling_seite`/`myrling_html`, `lauf_*` in `quellen.py`, `api/lauf`, CSS `.lauf-*` | alle | nein | ins Plugin |

## Befund 2: wo der Myrling heute fest verdrahtet ist

Gezählt auf `myrbote` (`git grep -i myrling`, ohne `myrling.py`): `quellen.py` 70, `seite.py` 68, `server.py` 42,
`waggon.py` 19, `review.css` 14, `agent_cli.py` 13, `review.js` 12, dazu einzelne Stellen in `beobachter.py`,
`gespraech.py`, `akte.py`, `einstellungen.py`, `tausch.js`, `hud.js`, `bahnhof.js`, `zug.js`, `web.py`, `testen`.

Jede Gruppe braucht im Kern eine Schnittstelle statt eines Namens:

| Gruppe | heute | Schnittstelle |
|---|---|---|
| Waggon | Feld `Waggon.myrling`, `MYRLING_ART` in `ARTEN` | allgemeines Feld (siehe unten), Arten aus den Plugins |
| Quelle | `MYRLING` in `QUELLEN`, `quelle(waggon)` | Quellen aus den Plugins |
| Seite | `myrling_seite`, `myrling_html`, `MYRLING_ORDNER` in `SEITEN_ORDNER` | `Quelle.seite` (gibt es), Seiten-Ordner je Art |
| Routen | `myrling/…`, `api/lauf`, `api/laufausgabe` | das Plugin trägt sie mit `route(…, quelle=…)` ein |
| Zug | `MYRLING.an()` und `anstehend()` in `zug`, `liste_nr` in `api/stand`/`api/hud` | `vorher_holen`, `zug_nr` |
| Veraltet | `if waggon.myrling` in `seite_veraltet` | `Quelle.veraltet` |
| Gespräche | `alle_gespraeche` sucht in `MYRLING_ART.ordner` | in den Ordnern aller Arten |
| Agent | `gespraech_ziele`: `waggon.myrling or …` | `not waggon.branch`: jeder Waggon einer anderen Art, dessen Seite aus diesem Klon gebaut ist |
| JS/CSS | `lauf.js` in `JS_DATEIEN`, `.lauf-*` in `review.css`, Regex `/^(projekt\|myrling):/` in `bahnhof.js` | Bündel aus Kern + geladenen Plugins; statt der Regex `App.kann.schicht` |
| Einstellung | `myrling`, `myrling_befehl` in `STANDARD` | Abschnitt `[myrbote]` des Plugins |
| Tests | Teil `myrling` in `test_gitlab.py`, `tests/fake-myrbote`, `MODUL_TEILE` | im Plugin-Ordner, `testen` findet sie |

## Die Plugin-Schnittstelle (Version 1.1)

Gebaut in Schritt 3, festgeschrieben in [`plugin-schnittstelle.md`](plugin-schnittstelle.md) (Ort, Laden, `PLUGIN`,
Waggon-Art, Hooks der Quelle, Frachtbrief, Plätze auf der Seite, Bausteine, Tests). Hier nur, was für myrbote daraus
folgt und wo der Bau vom ersten Entwurf abweicht. Version 1.1 kam mit Schritt 4: Was myrbote dort zusätzlich braucht
(`von_bis`, `abgelehnt`, `anfrage.daten`/`seite`, Browser-Tests aus `tests/ui.py`), war bis dahin kein Vertrag.

**myrbote einschalten:**

```toml
plugins = ["myrbote"]

[myrbote]
befehl = "myrbote"
```

Das Plugin heißt `myrbote`, die Waggon-Art bleibt der **Lauf des Myrlings** (Begriff aus MyrSpace): eine
`KennungArt` mit Präfix `myrling:`, Kennung `myrling:<gerät>/<kennung>`, Akten-Ordner `myrling/`. Für Schritt 4:

- Ältere Akten nennen den Lauf im Feld `{"myrling": …}` statt `{"kennung": "myrling:…"}`: Die Art des Plugins liest
  beides (`erkennt`, `aus_dict` überschreiben).
- `myrling = true` und `myrling_befehl` meldet `merge-train status` als unbekannte Einstellung; das Plugin kann
  `myrling_befehl` eine Übergangszeit lang als Ersatz für `[myrbote] befehl` lesen.
- Ist das Plugin geladen, aber sein Befehl fehlt, ist die Quelle aus (`Quelle.an`).

**Abweichungen vom Entwurf:**

- Der Lader ist das Paket `plugins/__init__.py` (ein Modul `plugins.py` neben dem Ordner `plugins/` ginge nicht).
- `vorher_holen` und `zug_nr` hängen an der Quelle, nicht am Plugin; dazu `schaut_nach` für den Leitstand.
- Das Feld `schichten` von `Plugin` kam mit Schnittstelle 1.3 (vorläufig geschnitten: wird mit dem zweiten Anbieter
  geschärft, siehe „GitLab als Plugin“).
- Den Hook `gespraech_im_klon` braucht es nicht: Jeder Waggon, der kein Branch ist und dessen Seite aus dem Klon
  gebaut wurde, gehört zu den Gesprächen des Klons.
- `VERSION` hängt schon an der ganzen Einstellung, also auch an `plugins`.
- Ein Einzeltest (`test_kern_ohne_plugin_namen`) stellt sicher, dass `git grep -i -E "myrling|myrbote"` in
  `src/merge_train` außerhalb von `plugins/*/` nichts findet.

## Schritte

Jeder Schritt ist ein Commit (bzw. einer je Teil) und läuft durch den pre-commit-Hook.

1. **Allgemeines aus `myrbote` nach `claude`** (ohne Myrling-Code):
   - a) `b6742db` (Tausch `alle=1`) übernehmen.
   - b) Zug sofort + Hintergrundbau mit `vorher_holen` (nachgebaut nach `fff5394`).
   - c) `zug_nr` in `api/stand`/`api/hud`, `zugHolen` in `review.js`/`hud.js` (nachgebaut nach `e16ce69`).
   - d) `knoepfe_mehr` als Tausch-Teil, `liste_mehr`, `App.knoepfeEinrichten`.
   - e) `Quelle.veraltet` in `seite_veraltet`; `stand_mit` mit Blobs; `Art.dateiname` per `quote`; `faden_senden`.
   - f) Frachtbrief: Platz über dem Diff und Zeile am Wagen, Hook `frachtbrief(waggon)` (nach `anlass_html`).
2. **Waggon und Register allgemein:** Feld `kennung` statt `myrling` (`KennungArt`); `alle_gespraeche` über die Akten aller Arten (`Art.akten`);
   `bahnhof.js` fragt `App.kann.schicht` statt Präfixe.
3. **Plugin-Mechanik:** `plugins/__init__.py`, `SCHNITTSTELLE`, Einstellung `plugins` und Abschnitte, JS/CSS-Bündel, Version,
   `testen` findet Plugin-Tests und hat die Wache, Beispiel-Plugin mit Vertragstest, `docs/plugin-schnittstelle.md`.
   Allgemeine Verweise in Glossar, `funktionen.md`, README, `config.example.toml` auf `plugins/*/`.
   **Der alte Myrling (`nas-lauf`) verlässt den Kern:** Er ist durch myrbote abgelöst, `claude` hat danach keine
   Quelle Myrling mehr.
4. **myrbote umziehen, auf `myrbote`:** einmal `git merge claude`. Die Konflikte dieses einen Merges löst man so:
   Kern-Dateien nach `claude`, der Myrling-Code von `myrbote` (`myrling.py`, `lauf_*` und `Myrling` aus `quellen.py`,
   `myrling_seite`/`myrling_html`/`lauf_stand` aus `seite.py`, die Routen aus `server.py`, `lauf.js`, `.lauf-*`-CSS,
   `fake-myrbote`, die Tests, die Doku-Abschnitte) nach `src/merge_train/plugins/myrbote/`; der Anlass geht über
   den Frachtbrief. Danach ist `git diff claude myrbote` nur noch dieser Ordner.
5. **Ab dann:** myrbote auf `myrbote`, Kern auf `claude`, Abgleich mit `git rebase claude`.
   Ob und wann `myrbote` nach `claude` kommt, entscheidet nur, ob das Plugin im Kern-Build dabei ist. Die Arbeit am Kern hängt nicht davon ab.
6. **Jira** auf einem Branch `jira`, nur in `plugins/jira/`, als Frachtbrief (Ticket zum Branch). Was dabei an Hooks
   fehlt, kommt nach der Regel oben zuerst auf `claude`.

## GitLab als Plugin

**Ja, Kandidat, und er bleibt auf `claude`** (Standard an, denn für die Arbeit ist GitLab der Hauptfall). GitLab ist
aber anders verwoben als myrbote: kein eigener Waggon, sondern eine **Schicht** auf dem Branch. Das Wort
„gitlab“/„glab“ steht in 20 Kern-Dateien, allein 133-mal in `review.py`, 60-mal in `review.js`, 41-mal in
`agent_cli.py`, 31-mal in `akte.py`. Dort mischt sich allgemeines Review (staged Kommentare, Agent-Hinweise,
Diskussionen als Threads, Abhaken) mit Aufrufen der GitLab-API (Draft-Notes, `bulk_publish`, `approve`, Diskussionen
holen, MR-Liste, MR erstellen).

Die **Schicht** ist seit Schnittstelle 1.3 Teil der Plugin-Schnittstelle (`schicht.py`: `extern`, `daten`, `aktion`,
Logo) – vorläufig geschnitten, wird mit dem zweiten Anbieter geschärft. GitLab zieht in Arbeit als Plugin um
(GL2–GL4; GL1 war die Schicht als Grundlage, der Kern fragt weiter GitLab fest ab). GitHub und git-bug können
dieselben Hooks nutzen.

Vorschlag in zwei Stufen:

- **Stufe A, nach Schritt 3 (mechanisch):** `plugins/gitlab/` nimmt, was schon getrennt ist: `gitlab.py`, die
  Routen `api/gitlab` und `mr-oeffnen`, das Logo, die Einstellungen (`gitlab_host`, `glab`, `mr_liste`),
  `Schalter("gitlab")`. Der Review-Kern ruft GitLab danach nur noch über wenige Funktionen des Plugins (MR-Daten
  holen, Kommentare senden, Diskussion beantworten/auflösen, Urteil senden, MR-Liste, MR erstellen), noch ohne
  festen Vertrag.
- **Stufe B, mit GitHub:** Erst mit dem zweiten Anbieter (todo „GitHub-Pull-Requests als Quelle“) zeigt sich, was in
  `review.py`, `akte.py` und `review.js` wirklich GitLab ist und was Review. Dann zeigt sich auch, ob die
  Schicht-Hooks (1.3) halten oder ob die Schnittstelle tiefer umgeschnitten werden muss (1.x → 2.0, falls Namen wie
  `ziel: "gitlab"` oder `kliste-gl` anbieterneutral werden müssen).
  Aus nur einem Anbieter geraten, wäre die Schnittstelle falsch geschnitten.

## Weitere Kandidaten

| Kandidat | heute im Kern | warum abkoppeln | Art, Hook |
|---|---|---|---|
| **Jira** | – | kommt bald; Tickets gehören zum Branch, nicht in den Kern | Frachtbrief; später vielleicht „im Ticket kommentieren“ als Weg nach außen |
| **todo** | Zustellweg, wenn niemand zuhört (`zustellweg` → `todo`); `todo erledigt` nach „fertig“ (`quellen.py`) und wenn alle Fragen beantwortet sind (`agent_cli.py`); Vorfall als todo-Eintrag; „▶ Session starten“ (`todo los`) | `todo` ist ein eigenes Werkzeug des Nutzers. Andere (etwa Pilotnutzer aus `fahrplan-kernel.md`) haben es nicht. Heute fängt das `shutil.which("todo")` an vier Stellen ab | Hooks `zustellweg` (Agent erreichen), `erledigt_melden`, `vorfall_ablegen`, `session_starten`; der verknüpfte todo-Eintrag als Frachtbrief |
| **Harness** | `AGENT_UMGEBUNG` (Agent-Name aus der Umgebung), Kontext-Füllstand aus dem Transcript von Claude Code (`transcript_stand`, `kontext`) | Das Transcript-Format gehört Claude Code und ändert sich mit ihm. Copilot oder Cursor bräuchten je eine eigene Lesart | Hook `harness`: Name erkennen, Füllstand lesen |
| **Vorfall nach GitHub** | `vorfall_issue` über `gh api` | klein und allgemein | bleibt im Kern, hinter demselben Hook `vorfall_ablegen` |

**Nicht abkoppeln:** Diff-Seite, Fäden und Gespräch, Agent-Hinweise, Abhaken und Runde, Beobachten, Tausch. Das ist,
was merge-train ist. Braucht ein Plugin dort etwas anderes, bekommt es einen Hook, keinen eigenen Code darin.

Empfohlene Reihenfolge: myrbote (Schritte 1–5) → Jira (Schritt 6, prüft den Frachtbrief an einem zweiten Fall) →
todo → GitLab Stufe A → Harness → GitLab Stufe B mit GitHub.

## Entschieden (Nutzer, 04.12.2026)

- Plugins liegen im Repo von merge-train. Ein eigenes Repo lohnt erst, wenn andere Plugins schreiben.
- Der Kern wird ohne Plugin-Branch weiterentwickelt; ein Plugin-Branch ändert nur seinen Ordner.
- Das Plugin für den Myrling heißt `myrbote`.
- Plugins werden nur über die Einstellung geladen, nicht auf der Seite geschaltet: Das Bündel wird dafür neu gebaut,
  ein Schalter auf der Seite brächte nur Aufwand. Eine geladene Quelle lässt sich auf der Seite schalten wie heute.
- `claude` verliert den alten Myrling in Schritt 3; zurück kommt er nur als Plugin über `myrbote`.
- Jira kommt später. Die Schnittstelle berücksichtigt es (Frachtbrief), gebaut wird es erst mit Schritt 6. Dann
  klären: Woher kommt der Ticket-Schlüssel (Branch-Name, MR-Titel, Commits), und wie spricht das Plugin mit Jira
  (CLI wie `glab` oder REST mit Token aus der Einstellung)?
