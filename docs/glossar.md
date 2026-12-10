# merge-train · Glossar

*Angelegt am 22.11.2026. Damit alle, Mensch und KI, dieselbe Sprache sprechen.*

**Regeln**
- **Ein Wort, eine Bedeutung.** Was hier steht, meint in Doku, Code, Ausgaben von `merge-train agent` und auf der Seite
  genau das. Wer ein Wort anders braucht, nimmt ein anderes oder klärt es zuerst hier.
- **Neues Wort → zuerst hier eintragen**, mit Quelle. Noch nicht entschiedene Vorschläge tragen „Vorschlag“.
- **Nicht hier:** wo eine Funktion im Code steht und wie man sie erweitert (`docs/funktionen.md`), das Format der
  Review-JSON (`docs/agent-hinweise.md`), die Zeichnung des Güterbahnhofs im Einzelnen (`docs/gueterbahnhof.md`).
  Begriffe aus MyrSpace (Myrling, Lauf, Sichtung …) meinen dasselbe wie in `~/Projects/myrspace/GLOSSAR.md`.
- **Spalte „Seite“:** wie es auf der Seite heißt, wenn das anders ist. Code-Namen stehen in `Schreibmaschine`.
- Quellen kurz: **R** = `README.md`, **A** = `AGENTS.md`, **F** = `docs/funktionen.md`, **H** = `docs/agent-hinweise.md`,
  **G** = `docs/gueterbahnhof.md`, **S** = `skill/merge-train/SKILL.md`, **P** = `docs/plugin-schnittstelle.md`,
  **I** = `docs/ideen.md`. Begriffe eines Plugins stehen im README seines Ordners.

---

## 1 · Grundbegriffe

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **merge-train** | Code-Review im Browser aus dem lokalen Klon: ein Python-Skript ohne Abhängigkeiten, gebaut aus `src/`, mit kleinem Server auf `127.0.0.1:8771`. | | R |
| **Zug** | Alle Waggons aller eingeschalteten Quellen, im Kopf jeder Seite. Zeigt auf einen Blick, was ansteht. | | R, F 14 |
| **Lade-Icon** | Sprechblase mit Mini-Lok am Zug-Eingang, solange der Server den Zug im Hintergrund neu baut: der runde Hintergrund füllt sich tortenstück artig nach dem Bau-Fortschritt (Phase und Prozent als Text). Es steht an der Schurre, wo der frische Zug anhält; Bahnhof und Schild stehen dabei. Ist der frische Zug da, fährt er von links herein – aber nur beim Site-Reload (siehe „Einfahrt (Zug)“); das Auge (`#auge`) bleibt bis dahin verborgen, damit es der Blase bzw. den Waggonnamen nicht über den Kopf fällt. `zugLadeZeichnen`, `ZUG_FORTSCHRITT` | „Zug lädt …“ | F 14, G 8 |
| **Einfahrt (Zug)** | Der frische Zug fährt von links herein, am Eingang steht das Lade-Icon – **nur beim Site-Reload**: der erste Aufruf in einem Tab zählt wie ein Reload, auch die Navigation auf die eigene Seite (Glossar „Site-Reload“); ein Waggon-Wechsel ist kein Site-Reload. Beim Waggon-Wechsel bleibt der Zug stehen und fährt zügig zum Ladepunkt. `siteReload`, `zugAnkommen` (web/zug.js) | | F 14, G 8 |
| **Ladepunkt** | Die Stelle unter der Schurre (Bandkopf), an der der Zug beim Waggon-Wechsel anhält: Er fährt (translateX auf `#zug svg`, der Weg ist der Unterschied der Scrollstände, höchstens ~700 ms), bis der neue aktive Waggon dort steht. `zugFahrtZumLadepunkt` | | F 14, G 8 |
| **wird aktualisiert** | Zeichen an jedem Waggon (drehendes Kreissegment), solange ein Knopf im Leitstand eine Quelle fragt oder der Zug beim Waggon-Wechsel auf den frischen wartet; die Zeichnung des frischen Zugs nimmt es mit weg. `App.zugMarkieren` | Tooltip am Waggon | F 14, G 8 |
| **Komfort-Einstellung** | Browserseitige Einstellung, die merge-train allein entscheiden darf: Default **unbekannt**, „aus“ = defensive, sichere Einstellung, „ein“ = mehr Komfort, aber mehr Vertrauen in die Software. Unbekannt zeigt sich als aus; den Wert nehmen nur das Komfort-Popup (bis zum nächsten Site-Reload, wenn Komfort zählt) oder ein expliziter Klick auf ein Häkchen an. Heute: sofort senden, direkt veröffentlichen. `komfortOffen`, `komfortPopup` | Schalter in der Schalttafel, Häkchen im Dialog | F 10 |
| **Optionen-Schalttafel** | Tafel hinter ⚙ unter der Stellwerk-Kabine (ist sie zu schmal, in der Leitstand-Reihe): Komfort-Einstellungen und Bewegung („weniger Bewegung“: die Klasse `html.ruhig` wirkt sofort, ohne Neuladen). `web/hud.js` | „Optionen“ | F 17 |
| **Waggon** | Ein Branch eines Repos (Kennung `repo@branch`, mit oder ohne MR) oder ein Waggon einer Plugin-Art (etwa ein Lauf des Myrlings), verglichen mit seinem Ziel. Schlüssel für alles andere (Seite, Akte, Fäden). `Waggon` | | F, `docs/branch-waggon.md` |
| **Repo-Kennung** | Wer ein Repo ist: der Projektpfad aus origin, klein geschrieben, ohne Host (`gruppe/projekt`); ohne origin der Name des Ordners. Alle Klone und Worktrees mit diesem origin sind dasselbe Repo. `repo_kennung` | | `docs/branch-waggon.md` |
| **Haupt-Klon** | Der eine Klon eines Repos, aus dem der Arbeitsstand kommt: der Eintrag in `[repos]`, sonst das Repo unter `projekte`, das kein Worktree ist, sonst der erste gefundene. Andere Klone zeigen den Commit-Stand. `haupt_klon` | | `docs/branch-waggon.md` |
| **Wagen** | Die Zeichnung eines Waggons im Zug: Schüttgutwagen mit Ladezettel und Füllung. `wagen_fuer`, `alle_wagen` | | G, F 14 |
| **Ticket-System** | Wo das Ticket eines Wagens liegt: jira, gitlab, github, gitea oder git-bug; am Ticket-Bildchen der Rahmen. Der Server rät es (Jira-Schlüssel → jira, reine Nummer → Remote-Art des Wagens), ein Ticket-Plugin kann es setzen. Am Wagen `ticket_system`. `ticket_system_raten` | | F 14 |
| **Ticket-Zustand** | Wie weit ein Ticket ist: `offen`, `in_arbeit`, `review`, `zu`; am Ticket-Bildchen die Hintergrundfarbe, unbekannt (None) ohne Hintergrund. Setzt nur ein Ticket-Plugin, am Wagen `ticket_zustand`. | | F 14 |
| **Quelle** | Woher Waggons kommen: die Branches der Klone (`Branch`) und die Quellen der geladenen Plugins. Schaltbar: **lokal**, **GitLab** (Einstellung), eine Plugin-Quelle mit ihrem Plugin. `Quelle`, `Schalter` | | R, F 1, P |
| **Schicht** | Was ein Git-Anbieter auf einen Branch legt: bei GitLab der MR mit Diskussionen, Agent-Hinweisen, Review-Kommentaren und „Review abschließen“ (geplant GitHub). Als Plugin-Art ist sie Schnittstelle 1.3 (`Schicht`, vorläufig, `schicht.py`); im Kern selbst ist GitLab eine solche Schicht (`schicht_gitlab.py`, GL2) – der Kern redet GitLab nur über `extern_von`/`daten_von`/`aktion_von`. Kommt erst mit den geholten MR-Daten, Feld `gitlab` der Branch-Akte. `mr_von` | | `docs/branch-waggon.md` |
| **Plugin** | Ein eigener Ordner (`src/merge_train/plugins/<name>/`) mit Code, Seite, Tests und Doku, der dem Kern über die **Plugin-Schnittstelle** Waggon-Arten, Quellen, Schichten und Frachtbriefe beisteuert; geladen über `plugins` in der Einstellung. Lebt auf seinem **Plugin-Branch** (heißt wie das Plugin). Erstes: myrbote (Läufe des Myrlings, Branch `myrbote`). `Plugin`, `plugins.laden` | | P, `docs/plugins.md` |
| **Plugin-Schnittstelle** | Was ein Plugin vom Kern nutzen darf: Hooks, Plätze auf der Seite, Bausteine. Version `SCHNITTSTELLE`; ein Plugin nennt, was es braucht (`braucht`), passt die erste Zahl nicht, lädt es nicht. | | P |
| **Beispiel-Plugin** | `tests/plugin_beispiel/`: nutzt jeden Teil der Schnittstelle einmal, Vertragstest im Teil `plugin` von `test_gitlab.py`. | | P |
| **Abstellgleis** | Wo ein Waggon steht, an dem gerade nichts weitergeht: abgestellt fehlt er im Zug, bis sich sein Stand von außen ändert (Fingerabdruck), dann kuppelt er von selbst an. Abstellen mit der Kupplung am Wagen, ansehen mit dem Auge im Gebäude (klappt die Leiste der abgestellten Wagen auf, neueste oben, mit Suche und Repo-Filter). Dort stehen auch die **leeren Wagen** (Projekte ohne Änderungen, Status `leer`) und nach der **Abfahrt** die abgegebenen und fertigen. Die **große Ansicht** (Schild „Abstellgleis“) zeigt sie statt des Diffs je Repo auf einem Gleis, mit den **Waggon-Details** (Git-Zustand, Commits, offene Fäden mit Diff-Kontext). Nicht „Rangiergleis“: rangiert wird zum Umsortieren, abgestellt zum Parken. `abstellen`, `abstell_stand`, `abfahrt_abstellen`, `wagen_details` | ⛓, Auge, Schild | G 6, F 14 |
| **Branch-Art** | Was der Präfix eines Branch-Namens sagt (feature, bugfix, chore, hotfix, release, docs); welche Präfixe zu welcher Art gehören, steht in `[branch_arten]`. Am Wagen das Feld `art`, daneben `ticket`. `branch_zerlegen` | | F 14 |
| **Kern** (eines Branch-Namens) | Der Name ohne Art-Präfix und Ticket: `feature/JIRA-1234-fix-login` → Kern `fix-login`. Passt nichts, ist er der volle Name. Am Wagen das Feld `kern`. `branch_zerlegen` | | F 14 |
| **Remote-Art** | Wo der Branch eines Wagens liegt, erkannt ohne Netz am Host von `origin`: gitlab, github, gitea oder fremd; welche Host-Stücke zu welcher Art gehören, steht in `[remote_arten]`. Kein origin: kein Remote (Haus). Am Wagen `remote_art`, `remote_url` (Link auf den Branch), `remote_name` (host/owner/repo). `remote_zerlegen` | Fuchs, Katze, Tasse, Wolke, Haus | F 14 |
| **Ort** (eines Wagens) | Wo der Branch eines Wagens liegt: `ausgecheckt` (im Haupt-Klon oder einem Worktree; dann `ort_pfad` und der Arbeitsstand als `geaendert` und `neu`), `lokal` (lokaler Branch, nirgends ausgecheckt) oder `fern` (kein lokaler Branch, nur im Remote). Am Remote-Bildchen: grüner Hintergrund, nichts, blass; oranger Punkt bei Arbeitsstand. `wagen_ort` | grün, orange | F 14 |
| **Fingerabdruck** (eines Wagens) | Kurzer Hash seines Stands von außen: Branch-Stand und Zahlen, bei einem MR Push, `state` und Beiträge anderer, bei einem Plugin die `fassung`; dazu die Nachrichten des Agenten. Was der Nutzer auf der Seite tut, ändert ihn nicht. `fingerabdruck` | | F 14 |
| **neu angemeldet** | Ein offener Wagen einer Quelle von außen, der mit seiner `fassung` neu in den Zug kommt oder dessen `fassung` sich geändert hat. Eine offene Seite holt ihn nach vorn (wechselt zu ihm); tippt die Person gerade, blinkt er nur. `nachVorn` | | P, F 14 |
| **Frachtbrief** | Was ein Waggon mitführt, ohne selbst Diff zu sein: Ticket (Jira), Anlass eines Laufs, todo-Eintrag. Steht über dem Diff, seine Marke als zweite Zeile am Wagen. `Frachtbrief` | | `docs/plugins.md`, F 14 |
| **Art** (eines Waggons) | Wie ein Waggon gebaut ist: Kennung, Seite, Dateiname, Akten-Ordner. Ein Branch ist `repo` + `branch`, jede andere Art (aus einem Plugin) eine Kennung mit ihrem Präfix (etwa `myrling:…`, Feld `Waggon.kennung`). `BranchArt`, `KennungArt` | | F 1 |
| **Fähigkeit** | Was ein Waggon kann: `review` (Kommentare nach GitLab), `fertig` (Ziel-Branch setzen), `committen` (Agent darf umsetzen statt nur antworten), `schicht` (kann eine Schicht tragen, „↻ MR-Daten“). `kann` | | F 2 |
| **Akte** | JSON-Datei je Waggon (siehe Branch-Akte) mit Kommentaren, Fäden, Hinweis-Status und Abhaken. Liegt im Aktenschrank. `akte.py` | | F, R „Wo liegt was“ |
| **Branch-Akte** | Die eine Akte eines Branches, `zweige/<repo>/<branch>.json`, für alle Klone und Worktrees des Repos. Die MR-Schicht liegt darin (`gitlab`, `meta`, Diskussionen …); kommt ein neuer MR für denselben Branch, geht die alte Schicht nach `archiv/`, die Fäden bleiben. `akte_datei`, `zweig_datei` | | F, R „Wo liegt was“, `docs/branch-waggon.md` |
| **Projekt-Akte** | `lokal/<projekt>.json`: nur was zum Projekt (Ordner) gehört, das Feld `zweige` mit dem auf der Seite gewählten von/bis. `projekt_akte_lesen` | | F |
| **Aktenschrank** | `~/.local/share/merge-train/`, im Repo als Symlink `aktenschrank`. | | R |
| **Einstellung** | `~/.config/merge-train/config.toml`, im Repo als Symlink `config`. | | R |
| **Nutzer** (du) | Der Mensch, der reviewt, entscheidet und freigibt. Auf der Seite „du“, Symbol `ich_symbol` (🤓). | 🤓 | A, R |
| **Agent** | Ein KI-Harness mit Namen (Claude, Copilot …), der Fragen beantwortet, Hinweise schreibt oder umsetzt. Stellt sich vor (Umgebung, sonst mit dem Modell: `--als "Sonnet 4.5"`, `MERGE_TRAIN_AGENT`). | 🤖 | R „Wer schreibt“ |

## 2 · Vergleich und Diff

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **von, bis** | Lokal verglichene Branches: `bis` gegen `von`, Standard `claude` → `reviewed`. Je Projekt änderbar (`[zweige]`, Waggon-Karte). | | R, F 3 |
| **Branches `claude`, `reviewed`, `main`** | Stand des Agenten, vom Nutzer gereviewter Stand, deployter Stand. Gleicher Commit heißt nur: alles gereviewt und deployt. | | A |
| **Arbeitsstand** | `bis = "arbeitsstand"`: das Arbeitsverzeichnis samt nicht Committetem. „fertig“ gibt es dann nicht. | | R, F 3 |
| **Quell-Branch, Ziel-Branch** | Bei einem MR: der Branch des MR und der, in den er soll. Verglichen wird gegen den gemeinsamen Vorgänger. | | R |
| **Basis** | Wogegen verglichen wird: `von`, der gemeinsame Vorgänger; bei einer Plugin-Quelle, was sie nennt (beim Myrling je Datei die zuletzt angesehene Fassung). | | R |
| **Stand** (eines Waggons) | Der Commit, der gezeigt wird (`bis`, Quell-Branch oder Stand des Laufs). | | R |
| **Ansicht** | Sicht auf denselben Vergleich: `alles`, `commit:<sha>` („nur dieser“, nur lesen; auch außerhalb des Review-Bereichs, dann ohne Fäden), `seit:<sha>` („seit diesem“). `merge-train --commit` öffnet eine `commit:`-Ansicht von der Kommandozeile. | nur dieser, seit diesem | F 5, R |
| **Darstellung** (des Diff) | Wie die Dateien angezeigt werden: nebeneinander (zwei Spalten) oder inline (eine Zeile je Zeile). Taste `i` schaltet um, die Wahl bleibt für den Browser gemerkt (`localStorage.inline`); der Start-Default ist die Einstellung `darstellung` (Vorgabe: inline). | | R, F 4 |
| **Kontext** | Ausgeblendete Zeilen zwischen den Hunks, nachladbar (▼ 20 / ▲ 20 / alle) und kommentierbar. | | R |
| **Vorschau** (einer Markdown-Datei) | Gerenderte Ansicht einer geänderten `.md`-Datei statt des Quelltext-Diffs: gelöschter Text rot durchgestrichen, neuer grün unterlegt. Umschalter im Kopf, Taste `m`; die Wahl gilt für alle Markdown-Dateien und bleibt gemerkt. Relative Links springen ins Diff, sonst öffnet das Popup die ganze Datei. `md_diff.py`, `md_vorschau` | ⌨ Quelltext, 📄 Vorschau | F 4, R |
| **Popup** | Code an einem Verweis (`pfad:zeile`, Siehe-auch, Vergleich): Diff der Datei, sonst ihr Inhalt. Der Link in der Markdown-Vorschau (F 4) öffnet immer die ganze Datei. | | R, F 7 |
| **Siehe-auch** | Verweis in einem Hinweis oder Thread auf eine weitere Stelle. Gehört nie zum GitLab-Kommentar. `see_also`, `--siehe` | Siehe auch | R, H |
| **Vergleich** (⇄) | Zwei Stellen nebeneinander, auch aus verschiedenen Ständen (`@ref`). `--vergleich A B` | ⇄ | F 7 |
| **Mitwandern** | Fäden und Hinweise folgen ihrer Zeile über neue Commits. Wurde die Zeile selbst geändert, stehen sie unter dem Dateinamen. `zeilen.py` | | R, F 6 |
| **Anker** | Woran ein Kommentar aus einer Quelle hängt: Stand der Quelle, Zeile und Code der Zeile. Von dort wird er auf den gezeigten Stand umgerechnet. | | `docs/ein-waggon.md` |
| **lokal geändert** | Marke an einem Kommentar aus einer Quelle, dessen Zeile im Arbeitsstand geändert oder weg ist. Er steht dann etwa an seiner Stelle, mit dem damaligen Code. | lokal geändert | `docs/ein-waggon.md` |
| **passt hier** | Der Nutzer bestätigt eine unsichere Zuordnung: der Ort wird der neue Anker, die Marke verschwindet. | passt hier | `docs/ein-waggon.md` |
| **Beobachten** | Eigene Instanz für einen Ordner, die den Arbeitsstand live zeigt und bei Änderung zum Neuen scrollt. `--beobachten` | | R, F 16 |
| **Tausch** (je Datei) | Neuer Stand auf der offenen Seite ohne Neuladen: nur Dateien mit neuem Datei-Schlüssel kommen neu, die übrigen bleiben. `App.neuHolen`, `api/diff` | geändert (wartet) | R, F 4 |
| **Datei-Schlüssel** | Kennung, die gleich bleibt, solange eine Datei des Diffs gleich aussieht (Pfade, Status, Blobs). `datei_schluessel`, `data-schluessel` | | F 4 |
| **Seiten-Schlüssel** | Kennung der Struktur, die eine gebaute Seite zeigt; der Server rechnet gegen sie. `MR.seite`, `seiten_schluessel` | | F 4 |

## 3 · Gespräch mit Agenten

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **Faden** (Thread) | Gespräch mit einem Agenten an einer Zeile, einem Bereich, einem GitLab-Kommentar oder allgemein. Gehört zum Branch, auf dem er entstand. Geht nie nach GitLab. | KI-Thread | R, F 8 |
| **Nachricht** | Ein Beitrag in einem Faden. | | R |
| **Bereich** | Faden über mehrere Zeilen (Umschalt-Klick), links lila markiert. | | R |
| **Entwurf** (eines Fadens) | Nachricht, die noch nicht an den Agenten gesendet ist. | orange ○ | R |
| **senden** | „An Agent senden“ schickt alle Entwürfe ab. ✓ gesendet, ✓✓ abgeholt. | An Agent senden | R |
| **abholen** | Der Agent liest gesendete Nachrichten mit `agent feedback` oder `agent horchen`. | ✓✓ | R |
| **horchen** (zuhören) | Eine Session wartet mit `agent horchen` auf gesendete Nachrichten. | 🎧 … hört zu | R, F 9 |
| **Zustellweg** | Wie gesendete Nachrichten zum Agenten kommen: horchen, todo-Eintrag oder eigener Befehl. `zustellweg` | | F 9 |
| **Startprompt** | Was ein gestarteter Agent als ersten Auftrag bekommt. Die letzten fünf zeigt „📨“. | 📨 | R |
| **status** | Einstieg des Agenten: Branch, Änderungen, Fäden und was jetzt zu tun ist. `merge-train status` | | S, F 8 |
| **erledigt** | Faden abgeschlossen, vom Nutzer („✓ erledigt“) oder vom Agenten (`--erledigt`). | grüner ✓ | R |
| **Kontext-Füllstand** | Wie voll das Kontextfenster der zuhörenden Session ist, aus deren Transcript. | „34 % ctx“ | R |

## 4 · GitLab-Review

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **MR** | GitLab-Merge-Request: die Schicht auf seinem Quell-Branch, kein eigener Waggon. Ein zugewiesener MR, dessen Branch nirgends ausgecheckt ist, steht trotzdem im Zug; der ausgecheckte hat am Remote-Bildchen einen grünen Hintergrund. `MrRef` | | R, `docs/branch-waggon.md` |
| **eigener MR** | MR, dessen Autor der Nutzer ist (MR-Liste oder Autor der MR-Daten). Ist sein Quell-Branch im Haupt-Klon ausgecheckt, zeigt der Waggon den Arbeitsstand, der Agent darf umsetzen. `eigener_mr` | | `docs/ein-waggon.md` |
| **MR erstellen** | Knopf auf der Seite eines Branches ohne MR mit GitLab-Origin: pusht den Branch und legt nach einer Rückfrage den MR an (gibt es schon einen, wird er übernommen). Danach trägt der Branch die MR-Schicht eines eigenen MR. `mr_planen`, `mr_erstellen` | MR erstellen | `docs/ein-waggon.md` |
| **fremder MR** | MR eines anderen, den der Nutzer reviewt. Der Agent antwortet nur. Auch ausgecheckt zeigt der Waggon den Commit-Stand. | | `docs/ein-waggon.md` |
| **nicht ausgecheckt** | Der Quell-Branch eines MR steht nicht im Klon: Die Seite liest nur aus den Refs, ein Hinweis nennt den Grund und bietet „auschecken“ an (nur bei sauberem Stand). `auscheck_hinweis` | auschecken | `docs/ein-waggon.md` |
| **Review-JSON** | Datei eines Review-Agenten (`tasks/<KEY>-review-markers.json`) mit Findings als Markern. | | H |
| **Marker** | Ein Eintrag der Review-JSON: Ort (needle, `line`), Text, Siehe-auch. | | H |
| **Agent-Hinweis** | Ein Marker an seiner Zeile, lila, noch nicht übernommen. = Stufe **draft**. | lila Hinweis | R, A |
| **Agent-Entwurf** | Agent-Hinweis aus `agent kommentar` (neu formuliert, Antwortentwurf): steht in der Akte (`agent_entwuerfe`), nicht in der Review-JSON; fester key, verschwindet beim Übernehmen. | lila Hinweis | A |
| **Review-Kommentar** | Eigener oder übernommener Kommentar, der nach GitLab geht. | GitLab-Kommentar | R |
| **draft / staged / sent** | Stufen eines GitLab-Kommentars: Agent-Hinweis · übernommen, wird gesendet · in GitLab. staged entsteht nur durch den Nutzer. | siehe A | A |
| **übernehmen, verwerfen** | Agent-Hinweis wird Review-Kommentar bzw. ausgeblendet. Nur der Nutzer. | übernehmen, anpassen & übernehmen | R |
| **Draft-Note** | GitLabs Entwurf eines Kommentars im MR (stage **sent**, unveröffentlicht). Nicht dasselbe wie draft. | in GitLab (Entwurf), ➜ | A, R |
| **Review abschließen** | Gleicht die staged Kommentare mit GitLab ab, veröffentlicht auf Wunsch und setzt das Urteil. | Review abschließen → GitLab | R, F 10 |
| **Urteil** | Kommentieren, Genehmigen (Approve) oder Ändern lassen (Request changes). | ▾ am Knopf | R, F 10 |
| **Diskussion** | Veröffentlichter Kommentar samt Antworten in GitLab, auch fremde. | GitLab-Diskussion | R, F 12 |
| **abwarten** | Ball in einer Diskussion ohne Antwort abgeben, nur in merge-train. | ☑ abwarten | R |
| **GitLab-Stand** | Commit, auf dem GitLab den MR zuletzt hatte, verglichen mit dem Klon. | rote Meldung | R, F 13 |
| **Klon** | Lokales Repo (oder Worktree), aus dem Diff und Dateien kommen. Gefunden unter `projekte`, `[repos]`, `klon_ordner`, in Akten gemerkt und per `git worktree list`. `repo_klone` | | R |
| **MR-Daten** | Titel, Beschreibung, Branches, Diskussionen, GitLab-Stand eines MR. Nur auf Knopfdruck geholt. | ↻ MR-Daten | R, F 13 |

## 5 · Wer ist dran (Stände der Listen)

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **Liste** | „GitLab-Kommentare“, „GitLab-Diskussionen“, „KI-Threads“, links über den Dateien. | | R, F |
| **`stand`** | Wer bei einem Eintrag jetzt dran ist: `entwurf`, `dran`, `gitlab_entwurf`, `wartet`, `erledigt`. | ○ ● ➜ ○ ✓ | F „Stände“ |
| **`wer`** | Wer zuletzt gehandelt hat: `du`, `agent`, `extern`. | 🤓 🤖 Logo | F „Stände“ |
| **extern** | Von außen aus der Quelle. Ob ein Mensch schrieb, weiß man nicht sicher. | Logo der Quelle | F „Stände“ |
| **Marke** | Zeichen am Wagen: „💬 n neu“, „● n dran“, „✓ erledigt“ … | | R, F 14 |

## 6 · Abhaken und fertig (lokal)

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **abhaken** | Eine Datei als gesehen markieren (☐ im Dateikopf), je Stand der Datei. Füllt den Wagen. `abhaken.py` | ☐ | F 4, G |
| **Füllung** (Füllgrad) | Zeilen der abgehakten Dateien / Zeilen aller Dateien, jede mit Mindestportion. | Schüttgut | G |
| **fertig** | Setzt `von` auf den gesehenen Stand (`git push .`, nur Fast-Forward) und räumt erledigte Fäden weg. | fertig ✓ | R, F 15 |
| **abgeben** | Nur die abgehakten Dateien als Commit auf den **Teilstand** `<von>-wip`. | abgeben | F 15 |
| **Runde** | Was heute fertig oder abgegeben ist, zählt für die **Abfahrt** des Zugs. `runde_eintragen` | | F 15 |

## 7 · Plugins

Begriffe eines Plugins (myrbote: Myrling, Lauf, Begleitdateien, Lauf-Hash, Lauf-Stand) stehen im README seines Ordners
auf seinem Branch. Die Plugin-Begriffe des Kerns stehen in Abschnitt 1 (Plugin, Plugin-Schnittstelle, Beispiel-Plugin,
Frachtbrief).

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **Plugin-Branch** | Branch eines Plugins (`myrbote`): `claude` und der Ordner des Plugins. Commits dort ändern nur diesen Ordner (Wache in `./testen`), den Kern holt `git rebase claude`. | | A, `docs/plugins.md` |

## 8 · Seite und Betrieb

| Begriff | Bedeutung | Seite | Quelle |
|---|---|---|---|
| **Güterbahnhof** | Kopf der Seite: Kulisse, Verladegebäude, Förderband, Gleis, Zug. | | G |
| **Leitstand** | Knöpfe aller Quellen im Verladegebäude („↻ MRs“, „↻ MR-Daten“, „↻ Änderungen“). | | R, G |
| **Stellwerk** (HUD) | Anzeige rechts: LED des Servers, Stand von merge-train, Zuhörer, Zähler, Kontext-Füllstand. | | R, F 17 |
| **Toast, Glocke** | Meldung des Servers (10 s), die letzten 50 unter 🔔. | 🔔 | R |
| **Leerlauf** | Sekunden ohne Anfrage, nach denen sich der Server beendet. | | R |
| **Vorfall** | Bericht eines Agenten, wo merge-train in die Irre führte (`--art bug\|wunsch`). | | A, R |
| **bauen** | `./bauen`: `src/` → `merge-train`. | | A |
| **Site-Reload** | Das komplette Neuladen der Seite (`location.reload()` bzw. Navigation auf die eigene Seite). Abgrenzung: Das Neuholen einzelner Komponenten — Pollen alle 4 s (`api/stand`, `api/review`), **Tausch** geänderter Dateien, gezielte DOM-Änderungen — ist kein Site-Reload und darf häufig sein. Ein Site-Reload ist nur bei **Versionswechsel** zulässig: merge-train wurde neu gebaut (`./bauen`), weicht die Version der Seite von der des Servers ab (Meldung „merge-train wurde aktualisiert – Seite neu geladen“). Sonst kommt alles dynamisch. | | A, R, F 4 |
| **Zugeklappt (Datei)** | Datei steht in der Dateiliste, ihr Diff wartet auf „Diff laden“ — erst bei Klick, automatisch wenn ein Kommentar oder Hinweis darin liegt. Gründe: generiert, großer Diff, Treffer in `spaeter_globs`. Gilt für jede Datei, auch die, die erst nachgeladen werden. | | R, F 4 |
| **Rest nachladen** | Bei vielen geänderten Dateien (> `ERSTE_DATEIEN`, 20) steht nur ein Teil sofort im HTML; der Rest lädt nach, sobald die Seite gerendert ist (`#rest-hinweis`, Route `api/rest`, `rest_daten`), chargenweise. | | R, F 4 |
| **Teil** (eines Testlaufs) | Was `./testen` einzeln auswählt: `./pruefen`, Smoke, Klassen der Einheitentests, Teile von `test_gitlab.py`, UI-Teile. | | A, F 21 |
| **voll** | Testlauf mit allen Teilen samt UI-Tests (`--voll`, Takt im pre-commit, pre-push). | | A |
| **pruefen** | `./pruefen`: JS und CSS lintet Biome, Zusammenhang über `App`. | | R |

---

## 9 · Noch mehrdeutig

Wörter, die in merge-train heute zwei oder mehr Bedeutungen haben. Bis entschieden ist, gilt die Unterscheidung rechts.

| Wort | Bedeutungen | Vorschlag |
|---|---|---|
| **Stand** | Commit eines Waggons · `stand` (wer ist dran) · GitLab-Stand · Lauf-Stand · Stand von merge-train im HUD | nie allein: **Waggon-Stand**, **Listen-Stand** (`stand`), **GitLab-Stand**, **Lauf-Stand**; „wer ist dran“ beim Reden |
| **Entwurf** | Faden-Nachricht, nicht gesendet · staged Kommentar („Entwurf (lokal)“) · Draft-Note in GitLab | in Doku: **ungesendet** (Faden), **staged**, **Draft-Note**; Seiten-Labels bleiben |
| **Quelle** | Quelle von Waggons (lokal, GitLab, Plugins) · Quell-Branch („Quelle → Ziel“) | „Quelle“ nur für die Waggon-Quelle, sonst immer **Quell-Branch** |
| **Faden / Thread** | dasselbe, Seite sagt „KI-Thread“, Doku „Faden“, CLI `thread` | Vorschlag: **Faden** in Doku, „Thread“ nur in Seite und CLI |
| **Hinweis** | Agent-Hinweis (draft) · Meldung oben („sagt das ein Hinweis oben“) | „Hinweis“ nur für Agent-Hinweise, sonst **Meldung** |
| **prüfen** | `agent pruefen` (Review-JSON anmelden) · `./pruefen` (Lint) · Lauf, der „auf eine Prüfung wartet“ | Myrling: **Sichtung** (wie MyrSpace); die beiden Befehle behalten ihren Namen |
| **Waggon / Wagen** | Vergleich (Daten) · seine Zeichnung im Zug | so lassen, aber streng trennen |
| **Schlüssel** | Server-Schlüssel der Seiten (`k`, `schluessel()`) · Datei-Schlüssel · Seiten-Schlüssel | nie allein: **Server-Schlüssel**, **Datei-Schlüssel**, **Seiten-Schlüssel** |

---

## 10 · Verhältnis zu MyrSpace

merge-train wird fester Bestandteil der **Sichtung** in MyrSpace: zuerst beim Prüfen einer **sudo-Anfrage** (der Myrling
liefert den Unterschied aus seinem Lauf-Repo, merge-train zeigt ihn und meldet „gesehen“ mit dem Lauf-Hash), später
beim **Einlass einer Myrte** (nur das Neue gegen den letzten Befund sichten). Vorgemerkt in I, Grundlage in MyrSpace
`ausweise/FORMATE.md` 7.5, 7.6 und `UseCases.md` U32, U4G, U4H.

**Festgelegt**

| Begriff | Bedeutung |
|---|---|
| **Agent-Hinweis** und **Befund** | Zwei Ebenen. Ein Agent-Hinweis ist ein einzelner Vorschlag eines Agenten. Ein **Befund** (MyrSpace) ist das Ergebnis der Arbeit des Nutzers mit den Agent-Hinweisen und dem Code. merge-train behält „Agent-Hinweis“. |
| **Nutzer** und **PO** | Derselbe Mensch in zwei Rollen: in merge-train der Nutzer des Werkzeugs, in MyrSpace der PO des Projekts. Beide Wörter bleiben. |
| **Myrling** | merge-train spricht nur vom Myrling, und nur im Plugin myrbote. Welcher Befehl ihn vertritt, steht in dessen Einstellung. |
| **Lauf, Begleitdateien, Lauf-Hash** | Wie in MyrSpace (README des Plugins myrbote). |

**Offen** (Kollisionen, werden später aufgeräumt; bis dahin gilt die Unterscheidung rechts)

| Wort | merge-train | MyrSpace | Bis dahin |
|---|---|---|---|
| **Prüfung / Sichtung** | Lauf „wartet auf eine Prüfung“ | **Sichtung**: ein Mensch sieht einen Lauf oder ein Bündel an; „Prüfung“ ist dort weiter (Prüfart, Prüfweg) | im Gespräch mit MyrSpace „Sichtung“ |
| **Quelle** | woher Waggons kommen, dazu „Quelle → Ziel“ (Quell-Branch) | Adresse und Commit des Quelltexts im Bündel | in merge-train „Waggon-Quelle“ oder „Quell-Branch“ |
| **Hinweis** | Agent-Hinweis (draft) | Warnung in der Anzeige: unsichtbare Zeichen, Bidi, „angegeben“ statt „geprüft“ (soll merge-train bei der Sichtung auch zeigen) | in merge-train immer „Agent-Hinweis“, die Anzeige-Warnungen „Zeichen-Warnung“ |
| **voll** | Testlauf mit allen Teilen samt UI-Tests | Teststufe 4 (VMs); UseCases.md nennt dabei „Stufen 1–3 wie bei merge-train“, merge-train hat aber Teile, keine Stufen | „voller Testlauf“ (merge-train), „Teststufe 4“ (MyrSpace) |
| **Stufe** | Stufen eines GitLab-Kommentars (draft, staged, sent) | Schutzstufe, Teststufe | immer mit Zusatz: „Kommentar-Stufe“ |
| **Art** | Waggon-Art, `vorfall --art bug\|wunsch` | Art eines Briefs oder Ausweises | mit Zusatz: „Waggon-Art“, „Vorfall-Art“ |
| **Vorfall** | Bericht, wo merge-train in die Irre führte | Zweck `vorfall` eines Befunds | so lassen, verschiedene Ebenen |
