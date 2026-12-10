# Funktionen von merge-train (Code-Glossar für Agenten)

Wozu: gegen Duplikation. Vor einer Änderung hier nachsehen, ob es die Funktion oder einen Baustein schon gibt, und dann
diesen erweitern statt daneben etwas Zweites zu bauen. Je Funktion: Zweck in einer Zeile, **Achsen** (wo Varianten
dazukommen), **Ort** im Code, **Erweitern**. Wie sie sich verhält, steht im Docstring der genannten Funktion, oben im
Modul und im README. Welches Wort was meint: [glossar.md](glossar.md).

Beim Ändern mitpflegen: neue Funktion = neuer Eintrag, neue Variante = ein Wort in ihrer Achse. Keine Einzelheiten zum
Verhalten hier, die gehören in den Docstring.

## Funktionen

### 1. Mehrere Quellen für Waggons
Lokale Branches, GitLab-MRs und die Waggons der Plugins (etwa Läufe des Myrlings), alle in einem Zug.
- Achsen: Quelle (lokal, GitLab, Plugins; geplant GitHub), Waggon-Art.
- Ort: `quellen.py` (`Quelle`, `Branch`, `QUELLEN`, `quelle(waggon)`), `waggon.py` (`Art`, `BranchArt`, `KennungArt`,
  `ARTEN`), `gitlab.py`, `cli.py`; Schicht: `schicht.py` (`Schicht`, `extern_von`/`daten_von`/`aktion_von` fragen die
  `SCHICHTEN`), `schicht_gitlab.py` (`GITLAB`, GitLab als Kern-Schicht über `gitlab.py`/`review.py`/`review_gitlab.py`); Plugins:
  `plugins/__init__.py` (`Plugin`, `laden`, `SCHNITTSTELLE`), Vertrag in `docs/plugin-schnittstelle.md`.
- Bausteine: `von_bis(projekt)` für von/bis eines lokalen Projekts, Waggon-Karte `projekt_einstellung`/`projekt_einstellen`.
- Erweitern: Git-Anbieter als Schicht auf `Branch` (`Schicht` in `schicht.py`: `extern`, `daten`, `aktion`;
  1.3, vorläufig), andere Waggon-Art als Plugin: Unterklasse von `Quelle` und
  `KennungArt` (Kennung `<praefix><name>` im Feld `Waggon.kennung`, Akten in ihrem `ordner`, Seiten in
  `seiten_ordner(art)`; `alle_gespraeche` findet sie über `Art.akten`), Hooks der Quelle (`vorher_holen`, `zug_nr`,
  `veraltet`, `schaut_nach`) statt Sonderfällen im Kern.
- Ein Waggon je Branch (`docs/branch-waggon.md`): Kennung `repo@branch` (`BranchArt`), Repo aus origin
  (`repo_kennung`), seine Klone und Worktrees (`repo_klone`, `worktrees`), Haupt-Klon (`haupt_klon`, `git.py`);
  welchen Branch ein Ordner zeigt (`projekt_waggon`, `klon_waggon`), aus welchem Klon ein Branch gezeigt wird
  (`branch_ort`), Projekt seines von/bis (`projekt_von`, alle `zweig.py`). Abkürzungen beim Auflösen einer Kennung:
  `ABKUERZUNGEN` (`waggon.py`), dazu `projekt:<name>` (`zweig.py`) und MR-Kennung/-URL (`mr_waggon`, `gitlab.py`).
  Eine Seite für alle: `branch_seite`, Name des Stands `stand_name` (`seite.py`).
  `branch_wagen` und `branch_wagen_fuer` (`quellen.py`; auch Wagen mit offenen Fäden ohne Diff), Vergleich
  für Wagen und Seite aus `branch_refs` (`zweig.py`), Zählung mit `diff_statistik` (`git.py`). Auschecken:
  `mr_auschecken` (erster Besuch),
  `auschecken_versuchen`, `auscheck_hinweis` (`review_gitlab.py`, über `api/stand`), Aktion `auschecken`, `auscheckHinweis`
  (`web/review_gitlab.js`).
- Eine Akte je Branch: `akte_datei`, `zweig_datei`, `zweig_akten`, `andere_zweig_akten`, `akten_migrieren`
  (vereinigt mit `akten_vereinigen`), neuer MR am selben Branch `akte_archivieren`,
  `projekt_akte_lesen`/`projekt_akte_bearbeiten` (`akte.py`), `zweige_aufraeumen` (`quellen.py`).
  MR-Identität: `MrRef`, `mr_von`, `mr_ref` (`mr_ref.py`, GL3a: Bezug ohne API), `mr_index` (`gitlab.py`), `mr_zu` (`review_gitlab.py`), Metadaten unter `meta`;
  `mr_meta_holen` schreibt in die Akte des Quell-Branches, `alte_mr_akte` holt eine alte MR-Akte dazu; alte Felder liest `mr_schicht_vereinheitlichen`
  (`akte.py`). Eine Akte eines anderen Branches: `pfad=` an `akte_lesen`/`akte_bearbeiten`.
- Branch ohne MR, „MR erstellen“: `mr_quellbranch`, `mr_vorschlag`, `mr_planen`, `mr_erstellen` (`quellen.py`),
  `gitlab_klon`, `mrs_zum_branch`, `mr_anlegen`, `mr_uebernehmen` (`gitlab.py`), `branch_pushen(neu=True)`, Aktionen
  `mrplanen`/`mrerstellen` an `api/gitlab`, Dialog in `web/bahnhof.js`. Weitere Knöpfe einer Quelle im Kopf:
  `knoepfe_mehr` an `diff_seite` (Tausch-Teil; verdrahtet von einer Funktion in `App.knoepfeEinrichten`).

### 2. Fähigkeiten je Waggon (`kann`)
`review`, `fertig`, `committen`, `schicht` (kann eine Schicht tragen: „↻ MR-Daten“).
- Ort: `Waggon.kann` (`waggon.py`) fragt die Quelle: `Quelle.kann`, `Branch.kann` (`quellen.py`); in JS `App.kann`.
- Erweitern: Verhalten, das nur manche Waggons haben, als weitere Fähigkeit.

### 3. Vergleichs-Modi (was gegen was)
- Achsen: lokal, Arbeitsstand, MR, Plugin-Quelle, Beobachten (16).
- Ort: `einstellungen.py` (`VON`, `BIS`, `ARBEITSSTAND`), `git.py` (`arbeitsstand`, `stand_mit`), `Quelle.ort`.

### 4. Diff-Seite (gemeinsam für alle Quellen)
Diff aus dem lokalen Git, Dateiliste, Kontext nachladen, Datei abhaken und filtern, Boxen unter ihrer Zeile.
- Achsen: Dateiart (generiert/groß/`spaeter_globs`), Darstellung (nebeneinander/inline/Vorschau (Markdown); Start-Default
  `darstellung`, browserseitige Wahl `localStorage.inline`), Filter,
  Erst-HTML (erste `ERSTE_DATEIEN` Dateien) gegen Nachladen (der Rest).
- Ort: `seite.py`, `diff_html.py`, `md_diff.py` (Markdown-Vorschau: `md_diff_html`, `md_vorschau`), `syntax.py`,
  `web/diff.js`, `web/navigation.js` (`dateienFiltern`, Sprung zu einer Datei `zuDatei`, nach dem Abhaken
  `naechsteOffene`, Vorschau `mdUmschalten`/`App.mdQuelltext`); abhaken: `abhaken.py`, `App.wagenFuellen`; Boxen:
  `einfuegen` (`web/review.js`); Routen `api/zeilen`, `api/datei`, `api/rest`, `api/abgehakt`. Solange der Rest
  nachlädt, steht unter der Dateiliste ein Fortschritts-Balken: `#liste-fortschritt` (Geschwister-Kind des h2 in
  `diff_seite`, `web/diff.js` färbt ihn pro Charge und nimmt ihn mit dem Rest weg, bei Fehler `.fehl`).
- Bausteine: Jede Seite nennt den Schlüssel ihrer Struktur (`MR.seite`, `seiten_schluessel`); der Server rechnet
  gegen genau diese (`seiten_struktur`, `struktur_der_seite`), die CLI gegen die zuletzt gebaute (`akte.struktur`).
  Ob eine Seite noch aktuell ist: `seite_veraltet` (`beobachter.py`), je Quelle `Quelle.veraltet` (Standard `repo_bewegt`).
  Wie der Diff startet: die Einstellung `darstellung` (Vorgabe `inline`) gibt die body-Klasse vor (`diff_seite`, kein
  Flackern); Taste `i` (`web/navigation.js`) schaltet, baut die Inline-Tabellen (`inlineBauen` über `jedeDatei`) und merkt
  die Wahl in `localStorage.inline` – eine dortige Wahl geht dem Default vor. Einrichtung je Datei (Inline-Tabelle, Knöpfe
  der Lücken, Haken): `App.jedeDatei`, für neue bzw. neu gefüllte Dateien `App.dateiEinrichten`; neuer Diff im DOM:
  `App.dateienNeu` (dieselben Arrays `App.dateien`/`App.dateiLinks`). Neuer Stand ohne Neuladen: `App.neuHolen`
  (`web/tausch.js`, sonst `location.reload`), Route `api/diff` aus den Teilen der Seite (`teil`, `seiten_teile`),
  Schlüssel je Datei `datei_schluessel` (`diff_html.py`), Rahmen `App.einrahmen` (`web/beobachten.js`, `neue_zeilen`).
  Bei vielen Dateien (> `ERSTE_DATEIEN`, 20) schneidet `seite_bauen` die sofort gerenderten Diffs ab (`diff_vorbereiten`
  holt nur ihre Inhalte, `struktur["erste"]` merkt den Schnitt, `bn` fehlt bis dahin); den Rest baut `rest_daten`
  on-demand je Stand (Cache `stamm + ".rest.json"`, Route `api/rest`, Einzelteile wie der Tausch, trägt `bn` in der
  Struktur nach) – der Client lädt ihn, sobald die Seite gerendert ist (`web/diff.js` `restLaden`, chargenweise
  `REST_CHARGE`, Hinweis `#rest-hinweis`, dann `hakenLaden`/`reviewLaden`). Für den Tausch rendert `datei_teil`
  (`review.py`) eine geänderte Datei jenseits des Schnitts einzeln, unveränderte bleiben `None` (die Seite behält sie).
  Freie Plätze für eine Quelle in `diff_seite`: `sub_vor`, `nach_sub`, `nach_commits`, `knoepfe_mehr`, `liste_mehr`
  (unter der Dateiliste), `leer`, `hilfe`. Die Markdown-Vorschau hängt `md_vorschau` (`diff_html.py`) an die Tabelle
  und an die nachgeladene Datei; sichtbar ist je nach Klasse `md-quelltext` am `<details>` eins von beiden, die Wahl
  liegt in `localStorage.mdVorschau` (Taste `m`, Knopf `.md-umschalter`). Relative Links werden im Ordner der
  verlinkten Datei aufgelöst (Klick-Handler in `web/navigation.js`): liegt das Ziel im Diff, springt die Seite hin
  (`zuDatei`), sonst öffnet das Popup (`web/diff.js`, `ganz`) die ganze Datei aus dem Head-Stand. Externe Links
  (http…, mailto…), reine Anker und Klicks mit Modifier-Taste bleiben dem Browser überlassen.
- Erweitern: Filtergruppen (etwa FE/BE) als weitere Zeilen im Filtermenü.

### 5. Ansichten eines Waggons
`alles`, `commit:<sha>`, `seit:<sha>`. Eine `commit:`-Ansicht gilt auch außerhalb des Bereichs des Waggons
(`merge-train --commit`, `cli.py`): nur lesen, ohne Fäden (die gehören zum Bereich), Hinweistext
„Commit außerhalb des Review-Bereichs".
- Ort: `ansichten.py` (`ansicht_aufloesen`, Feld `ausserhalb`), `ansicht_zuordnen` (`review.py`), `web/diff.js`.
- Erweitern: eine neue Sicht auf denselben Vergleich ist eine weitere Ansicht.

### 6. Zeilen umrechnen (alt ↔ neu, Stand ↔ Stand)
Grundlage für mitwandernde Fäden, Commit-Ansichten, fremde Diskussionen.
- Ort: `zeilen.py`; `zeile_ungefaehr`, wenn die Zeile selbst geändert ist (Kommentare der Quellen bleiben etwa an ihrer
  Stelle, Marke `geaendert`, Anker per „passt hier“: `diskussion_anker`, `akte.anker`).
- Erweitern: jede „gehört diese Zeile noch hierher?“-Frage geht über diese Funktionen.

### 7. Code-Verweise und Popup
`pfad:zeile`, Bereiche, Siehe-auch, Vergleiche (⇄) und der Link in der Markdown-Vorschau (F 4, dort die ganze
Datei) öffnen ein Popup. Steht dort ein Faden außerhalb der
Änderungen, springen sie zu ihm und klappen den Kontext auf (`ortZeigen`, `springen`, `zeileZeigen` in `web/diff.js`).
- Achsen: Verweisart, Herkunft (Hinweis, Nachricht, Thread), Stand (`stand_waehlen`, `@ref`), Repo (Hauptrepo, Submodul).
- Ort: `hinweise.py` (`ort_lesen`, `see_also_aufloesen`, `stand_waehlen`), `code_links` (`gespraech.py`),
  `vergleich_daten`/`zeilen_daten` (`review.py`), `inhalt`/`fehlt_grund` (`git.py`), `web/diff.js`;
  Routen `api/zeilen`, `api/vergleich`.
- Erweitern: Dateien aus einem anderen Repo (etwa Begleitdateien eines Laufs) über `inhalt` anschließen.

### 8. Gespräch mit Agenten (Fäden)
Fäden an Zeile, Bereich, GitLab-Kommentar (draft/staged), GitLab-Diskussion (eigene wie fremde) oder allgemein; Agent holt ab, antwortet, legt eigene Threads an.
- Achsen: Quelle (`kann.committen`, `Quelle.prompt`; beim eigenen MR laut `eigener_mr` darf der Agent umsetzen), Agent,
  Faden-Aktion, Ort.
- Ort: `gespraech.py`, `agent_cli.py` (`status_ausgeben`, `feedback`, `antworten`, `thread`, `agent_name`), Route
  `api/gespraech`, `web/review.js`; Faden an Kommentar oder Diskussion (`zu` = `k:`/`h:`/`d:`): `faden_zu`/`faden_ziel`, nach neuem Text eines drafts
  `faeden_umhaengen` (der key hängt am Text).
- Umfang: ohne Angabe der ausgecheckte Branch samt Plugin-Waggons aus dem Klon (`gespraech_ziele`), `--klon` bei
  `feedback`/`horchen` auch die anderen Branches mit MR, `kommentare` immer die MRs des Klons.
- Erweitern: neue Einrichtungs-Prüfung für `status` = Zeile in `einrichtung_teile`; neuer Harness in
  `AGENT_UMGEBUNG`; Befehlsübersicht in `completions/merge-train.fish` mitpflegen.

### 9. Wer hört zu / Agent benachrichtigen
- Achsen: Zustellweg (horchen, todo, eigener Befehl), Agent, Tätigkeit, Ende.
- Ort: `zuhoerer.py` (`zustellweg`, `benachrichtigen`, `prompt_merken`, `kontext`), `entwuerfe_senden` (`akte.py`),
  `horchen` (`agent_cli.py`), `web/hud.js`, `hoererZeichen` (`web/zug.js`).
- Erweitern: ein neuer Zustellweg kommt in `benachrichtigen`, nicht in die Seite.

### 10. GitLab-Review
Kommentare schreiben, „Review abschließen“, Urteil.
- Achsen: Senden (direkt veröffentlichen, nur Entwürfe), Urteil.
- Ort: GitLab-Teil `review_gitlab.py` (`abschluss_planen`, `schritt_ausfuehren`, `URTEILE`, `urteil_senden`; beim
  Veröffentlichen verlorene Entwürfe: `entwuerfe_abgleichen` mit `gerade_veroeffentlicht`), Kern `review.py` (im
  Arbeitsstand eines eigenen MR `auf_gitlab_stand`; Position nur an Dateien im MR-Diff: `position_moeglich`),
  Routen `api/kommentar`, `api/abschliessen`; `glab`/`ich` (`gitlab.py`).
- Erweitern: neue Art der Übertragung als weiterer `Schritt`.
- Komfort (browserseitig, `localStorage`; Schema: Default **unbekannt**, „aus“ = defensive, sichere Einstellung,
  „ein“ = mehr Komfort, aber mehr Vertrauen in die Software): „sofort senden“ (`sofort`) und „direkt
  veröffentlichen“ (`direkt`). Unbekannt zeigt sich als aus; den Wert nehmen nur das Komfort-Popup oder ein
  expliziter Klick auf ein Häkchen an (Dialog-Häkchen, Optionen-Schalttafel). Das Popup kommt, wenn Komfort zählt
  (erster GitLab-Versand mit offener Entscheidung: `kommentarAktion` für neu/antworten/ändern
  und „Review abschließen"; `komfortPopup`), solange nicht geantwortet wurde: Der Merker „schon gefragt" wird nur
  durch eine aktive Handlung gesetzt, ein Site-Reload löscht ihn – nach F5 wird wieder gefragt. Es zeigt die
  Offenen mit Erklärung, Komfort vorausgewählt, „okay" übernimmt, „später entscheiden" (auch Escape) lässt offen –
  gesendet wird in beiden Fällen defensiv, der Versand wartet darauf. Im Header steht kein Häkchen mehr, das im
  Dialog bleibt („immer sehen, was Senden tut").

### 11. Agent-Hinweise (drafts)
Review-JSON eines Agenten, an ihrer Zeile übernehmen oder verwerfen.
- Achsen: Marker-Feld (`reply_to` = Antwortentwurf auf eine GitLab-Diskussion), Prüf-Ergebnis, Zuordnung zum MR
  (`mr_fuer_hinweise`), Herkunft (Review-JSON oder Agent-Entwurf der Akte aus `agent kommentar`: `agent_entwuerfe`,
  fester key, beim Übernehmen entfernt). Ein Marker → Hinweise: `marker_aufloesen`.
- Ort: `hinweise.py` (Prüfung auf Belege ohne Link: `unbelegte_namen`), `agent_cli.py` (`pruefen`, `zeigen`, `kommentar` samt `--loeschen` über `kommentar_aktion`, `kommentare`), `hinweis_aktion` (`review.py`),
  Route `api/hinweis`. Format: `docs/agent-hinweise.md`.

### 12. GitLab-Diskussionen
Lesen, antworten, abwarten, erledigen.
- Ort: `review_gitlab.py` (`diskussionen_abgleichen`, `antwort_senden`, `diskussion_aufloesen`), `diskussion_abgehakt`
  (`akte.py`), `fadenKnoepfe` (`web/review.js`).

### 13. GitLab nur auf Knopfdruck
Seiten fragen GitLab nie selbst (von selbst nur die MR-Liste: `mr_liste_takt` in `server.py`, `mr_liste_faellig`);
Abgleich des Klons mit dem GitLab-Stand.
- Achsen: Stand zu GitLab (`STAND_TEXT`), Klon.
- Ort: `zweig.py` (`branch_ort`, `holen_einmal`), `git.py` (`stand_zu_gitlab`, `branch_aktualisieren`, `branch_pushen`,
  `branch_auschecken`), `review_gitlab.py` (`mr_gitlab_holen`, `mr_daten_holen`), `im_hintergrund` (`server.py`),
  Route `api/gitlab` (`GITLAB_AKTIONEN`, auch „MR erstellen“ und „als bereit markieren“: `bereit_aktion`, `mr_bereit`,
  `ohne_draft`), `web/bahnhof.js` (`gitlabPost`; Knöpfe mit `data-g` brauchen kein eigenes Verdrahten).
- Erweitern: neue GitLab-Daten an einen bestehenden Holen-Knopf hängen, keinen Abruf beim Laden der Seite.

### 14. Zug und Güterbahnhof
- Achsen: Quelle, Marke am Wagen, Knopf im Leitstand, Ladezustand (Lade-Icon, Hereinfahren, Waggon-Wechsel-Fahrt, „wird aktualisiert“).
- Ort: `quellen.py` (`alle_wagen`, `wagen_eintrag`, `faeden_marke`), `seite.py`, `web/zug.js`, `web/bahnhof.js`,
  `web/zeichnungen.js`; Spec: `docs/gueterbahnhof.md`.
- Bausteine: Zug aus dem letzten Bau, neu gebaut im Hintergrund (`zug`, `zug_im_hintergrund` in `server.py`; die Seite
  holt ihn mit `zugHolen(true)`); was eine Quelle vorher von außen holt: Hook `Quelle.vorher_holen`. Solange dieser
  Bau läuft (`nachladen`), steht am Eingang ein Lade-Icon (Sprechblase, Mini-Lok, Torte nach `ZUG_FORTSCHRITT` und
  `api/zug?fortschritt=1`: `zugLadeZeichnen`/`fortschrittFragen` in `web/zug.js`); Lade-Icon und Hereinfahren des
  frischen Zugs von links (`zugAnkommen`) gibt es **nur beim Site-Reload** (`siteReload`: erster Aufruf im Tab zählt
  wie ein Reload, auch die Navigation auf die eigene Seite; verlangt der Browser reduzierte Bewegung, fährt er sofort:
  `bewegt()`). Das Icon steht an der Schurre (`cx` von `App.anlageZeichnen()`, die Kulisse – Bahnhof, Schild, Band –
  wird mitgezeichnet); das Auge (`#auge`) bleibt verborgen (`verhuellt`), solange das Icon steht und der Zug
  hereinfährt (`zugAnkommen`), bis er steht. Schlägt das Nachladen fehl, steht der alte Zug (`App.zugLadeFehler`).
  Beim Waggon-Wechsel bleibt der Zug stehen: bis zum frischen Zug trägt er „wird aktualisiert“, und er fährt zügig
  zum Ladepunkt (`zugFahrtZumLadepunkt`: bei `pagehide` merkt sich `sessionStorage` den vorherigen Waggon, den Pfad
  und den Scrollstand; der frische Zug kommt erst nach der Fahrt (`zugSetzen`, sonst springt der Zug)). Solange ein
  Leitstand-Knopf fragt, trägt jeder Waggon „wird aktualisiert“ (`App.zugMarkieren`, auslösen und wegnehmen in
  `web/bahnhof.js`; die Neuzeichnung nimmt es mit weg). Neue Wagen ohne
  Neuladen: Hook `Quelle.zug_nr`, Summe `zug_nr` (`quellen.py`) in `api/stand`/`api/hud`, `zugNrPruefen` (`web/bahnhof.js`);
  neu angemeldeter Wagen nach vorn: Feld `fassung` (`wagen_eintrag`), `neuAngemeldet`/`nachVorn` (`web/zug.js`).
  MR gemergt/geschlossen: `MR_ENDE`, `mr_offen` (nur geholtes `state` „opened“ ist offen), `mrs_nachholen` (holt „↻ MRs“
  mit, `mr_liste_aktion` in `server.py`; die Details je geändertem MR (`liste_unveraendert`) holt `mr_details_holen` im Hintergrund, `Branch.zug_nr` wächst
  mit `mrliste.json` und jedem fertigen MR, `details` in `api/zug`). MR mit Review-Bericht auch ohne MR-Liste: `mit_bericht`.
  Abstellgleis: `abstellen`/`ankuppeln` (Route `api/abstellen`), Prüfung je Wagen `abstell_stand` über `wagen_akte` (in
  `alle_wagen` und `offene_wagen`; die Akte nennt `akten_waggon`, bei einem MR ohne MR-Daten die seines Quell-Branches aus
  der MR-Liste, `liste_waggon` in `gitlab.py`), Stand von außen als `fingerabdruck` (Quelle setzt ihn am Wagen, Branches
  mit `branch_fingerabdruck`, MRs ohne MR-Daten mit `liste_fingerabdruck`, sonst die `fassung`); leere Wagen (Projekt ohne Änderungen, Status `leer` aus `branch_wagen_fuer`) stehen nur auf dem
  Abstellgleis (`abstell_stand` setzt bei ihnen nur `gleis_namen`); nach der Abfahrt stellt `abfahrt_abstellen` (in
  `alle_wagen`) die abgegebenen und fertigen ab (`abstellen` mit Grund „abgegeben“ bzw. „fertig“, Akte `abgefahren`; die Seite zeichnet erst nach der Ausfahrt neu: `abfahrtFeiern(danach)`, `abfahrend`); auf der Seite Kupplung, `#auge` und die Leiste `#abstell` in `web/zug.js`
  (`imGleis`, `augeSetzen`, `leisteSetzen`/`leisteFuellen`: Reihenfolge `gleisFolge`: offene, fertige, leere, je Gruppe die neueste Abstellzeit oben, Suche, Repo-Chips ab zwei Repos; `abstellen`, `ankunft`);
  den Wagen zeichnet `wagenZeichnen` für Zug und Leiste (Klick: `wagenKlick`; Zeile 1 Art-Bildchen und „repo · kern“ hart abgeschnitten bis zum Rand, Zeile 2 Bildchen mit Tooltip: Remote (Klick öffnet den Branch dort; ein MR-Wagen ohne Klon und ohne `gitlab_host` zeigt den Fuchs ohne Link; Hintergrund und Deckkraft nach `ort`: ausgecheckt grün, dazu ein oranger Punkt bei `geaendert + neu > 0`, lokal ohne, fern 40 %), Ticket (Rahmen nach `ticket_system`, Hintergrund nach `ticket_zustand`, Klick öffnet `ticket_url`; Klick auf Remote und Ticket teilt sich den Zweig `.link` in `wagenKlick`), MR/PR, 💬, todo, Stand, rechts ▸ für die Karte, Zeile 3 Balken mit +n/−n; Plugin-Wagen ohne `kern` behalten ihren Titel; in der Leiste sitzt „ankuppeln“ als ⛓ an der Kupplungsstelle; Bildchen in `BILD`); `abgestellt` am Wagen ist die Zeit des Abstellens
  (`abgestellt_setzen` setzt dazu `repo`/`branch`); das Schild „Abstellgleis“ links oben zeichnet `anlageZeichnen` (`web/zeichnungen.js`).
  Große Ansicht (Knopf `#schild`): `web/gleisansicht.js` (`umschalten` mit Schwenk als View Transition, Kopf als eigene Ebene `kopf`, Hintergrund über `--schwenk`, Bahnhof hinaus und `#abstellwelt` herein über `--szb` in `review.css`, Welt gezeichnet von `abstellweltZeichnen` in `zeichnungen.js`, Knopf `#schild-zurueck`; `wechseln` ohne Schwenk, z. B. nach F5; `zeichnen` je Repo ein Gleis, `gruppen`: belegte Gleise, dann „ohne Änderungen“, je Gruppe nebeneinander umbrechend, `waehlen`; Adresse
  `#abstellgleis[:<Kennung>]`), Bausteine aus `zug.js` über `App.gleis` (`wagenZeichnen` mit `liste` als Text für eigene
  ids, `wagenKlick` ruft dort `App.gleisWaehlen`), neu gezeichnet über `App.gleisNeu` aus `augeSetzen`; Waggon-Details
  ohne Diff: Route `api/wagendetails`, `wagen_details` (`wagendetails.py`: `git_zustand`, `faden_kontext` aus den
  `paare` der Struktur, Fäden aus `gespraech_daten` auf dem Stand der gebauten Seite). Neue Quelle: was sich bei ihr von außen ändert, gehört in ihren Fingerabdruck.
  Branch-Name zerlegen: `branch_zerlegen` (`waggon.py`, Einstellungen `branch_arten`/`ticket_muster`, Muster prüft `muster_fehler`
  für `konfig_maengel`) setzt in `alle_wagen` `art`, `ticket`, `kern` an jeden Wagen mit Branch (bei einem MR der Quell-Branch); `ticket_felder` setzt danach an Wagen mit `ticket` das (geratene, `ticket_system_raten`) `ticket_system` und lässt `ticket_zustand`/`ticket_url`/`ticket_titel` bei None, was eine Quelle gesetzt hat, bleibt.
  Dieselbe Zuordnung „Text → Art über Listen von Stücken“ ist `art_erkennen` (Branch-Arten: Präfix, Remote-Arten: im Host enthalten).
  Ort des Branches: `wagen_ort` (`zweig.py`) setzt je Wagen `ort` (`ausgecheckt`|`lokal`|`fern`), `ort_pfad`, `geaendert`, `neu`; Worktree-Liste je Repo und `git status --porcelain` je Klon einmal je Bau des Zuges (`alle_wagen`); nicht im Fingerabdruck.
  Remote erkennen: `remote_zerlegen` (`waggon.py`, Einstellung `remote_arten`) macht aus der URL von origin (`remote_wagen` in
  `quellen.py` liest sie je Repo einmal je Bau des Zuges) `remote_art`, `remote_url`, `remote_name` am Wagen; Zugangsdaten fallen weg.
  Was ein Waggon mitführt (Ticket, Anlass): `Frachtbrief` in `FRACHTBRIEFE` (`frachtbrief.py`), auf der Seite über dem
  Diff (Teil `frachtbrief`), am Wagen `frachtbrief_wagen` (aus `alle_wagen`).

### 15. „fertig“ / „abgeben“ (lokal)
- Ort: `fertig_moeglich` (`waggon.py`), Route `fertig` (`server.py`), `fertig`, `abgeben`, `runde_eintragen`
  (`quellen.py`), `teil_abgeben` (`abhaken.py`), `wip_name`, `diff_basis` (`git.py`).

### 16. Beobachten (Arbeitsstand live)
- Ort: `instanz.py`, `beobachter.py` (der Watcher gilt für jede lokale Seite: `repo_bewegt`), `web/beobachten.js`.
  Ideen: `docs/ideen.md`.

### 17. Stellwerk (HUD) und Meldungen
- Ort: `web/hud.js`, `web/toasts.js`, Route `api/hud`.
- Bausteine: Optionen-Schalttafel: ⚙ unter der HUD-Kabine, ist das HUD zu schmal zum Zeigen (`body.mit-hud`) ein
  zweites ⚙ in der Leitstand-Reihe; die Tafel `#optionen-tafel` nennt die Komfort-Einstellungen (über
  `App.komfortLesen`/`komfortSetzen`/`komfortFragen` aus `web/review.js`, „Entscheidung jetzt einholen“ holt das
  Popup) und die Bewegung: das Häkchen schreibt `localStorage.bewegung`, die Geräte-Einstellung kommt dazu – aus
  beiden Signalen setzt ein Inline-Skript im Kopf der Seiten (`web.py`: `RUHIG_SKRIPT`) vor dem ersten Malen die
  Klasse `html.ruhig` am `<html>`, an der die CSS-Regeln gegen die Fahrten hängen (basis.css, review.css);
  `bewegt()` in `web/zug.js` liest die Klasse, das Häkchen ruft `window.ruhigSetzen` noch einmal auf.
- Erweitern: neue Anzeigen ins HUD, Meldungen über `App.melden`, keine eigenen Banner.

### 18. Server und Prozess
- Ort: `server.py` (`@route`, `bearbeiten`), `prozess.py` (`server`, `server_bewachen`, `server_sicherstellen`,
  `server_stoppen`, `dateizeiten`).
- Bausteine: `server_sicherstellen` startet den Server ohne Browser (Aufrufe, nach denen der Nutzer gleich auf die
  Seite sieht: `server_wecken` in `agent thread`/`feedback`/`horchen`). Seite öffnen: `zeigen_oder_oeffnen` (auch für
  `--beobachten`-Instanzen); hat eben eine Seite gefragt, wechselt sie zum Ziel (Route `api/zeigen`, `zeigen_abholen`
  in `api/stand`/`api/hud`, `gehZu` in `web/hud.js`), sonst öffnet `oeffnen` einen Tab.
- Lebenszyklus (Autostart bei Änderungen): der Wächter-Thread `server_bewachen` prüft alle 2 s, ob `SKRIPT` (die
  gebaute Datei `merge-train`) oder `KONFIG_DATEI` sich geändert haben (`dateizeiten`, mtime) → `shutdown()`, danach
  **`os.execv`**: der Server startet sich im selben Prozess neu — PID und Startzeit (`ps -o lstart`) bleiben gleich,
  ein Neustart ist an `ps` nicht erkennbar. Welchen Stand der Server wirklich läuft, zeigt das Stellwerk bzw.
  `api/stand` (`version`). Jedes `./bauen` und jeder Testbau des Hooks schreibt die Datei neu → Neustart mit neuer
  VERSION (`seite.py`, beim Import bestimmt: mtime des Skripts + …). Die Seite vergleicht alle 4 s ihre VERSION mit
  der des Servers (`api/stand`) und macht bei Abweichung einen Site-Reload (Glossar: **Site-Reload**): viele offene
  Tabs plus eine große Seite ergeben dabei einen Reload-Sturm. Ohne Anfrage für `LEERLAUF_S` endet der Server; neu
  startet ihn der nächste CLI-Aufruf (`server_sicherstellen`). Beenden: `merge-train --stopp`.
- Erweitern: neue Aktion der Seite = Route mit `waggon=`/`struktur=` (Struktur der Seite aus `anfrage.seite`); Akte nur
  über `akte_bearbeiten`/`aktion_ausfuehren`.

### 19. Kommandozeile
- Ort: `cli.py` (`commit_oeffnen` für `--commit [REV] [ordner]`: den Commit als `commit:`-Ansicht öffnen, Ziel-Waggon
  der Branch des Ordners bzw. bei losgelöstem HEAD der des Haupt-Klons), `agent_cli.py`, MR-Verweise in `gitlab.py`
  (`mr_ref`); ohne Ziel und auf `/` der erste aus `offene_wagen` (`quellen.py`: Plugins vor Branches), mit Kennung
  `schluessel_von`; `agent vorfall`: `vorfall_todo`, `vorfall_issue`, `vorfall_ablegen`. Doku für Agenten:
  `skill/merge-train/SKILL.md`, Vertrag für äußere Aufrufer: `docs/schnittstellen.md`.

### 20. Einstellungen und Installation
- Ort: `einstellungen.py`, `install.idem.sh`.
- Erweitern: neuer Schalter in `einstellungen.py` mit Standard, dazu Zeile in der README-Tabelle und in
  `config.example.toml`.

### 21. Tests (Mini-CI)
`./testen` wählt nach den geänderten Dateien aus; Einzelheiten oben in `testen`.
- Achsen: Auswahl (`--seit`, `--voll`, `--liste`, `--push`), Teil.
- Ort: `testen` (`MODUL_TEILE`, `plugin_tests`, `wache`), `TEILE` in `tests/test_gitlab.py` und `tests/test_ui.py`;
  Vertragstest der Plugin-Schnittstelle: Teil `plugin` mit `tests/plugin_beispiel/`; der Flüssigkeits-Vergleich
  `perf/vergleich.py` (docs/performance.md, „Messskripte“): `tests/test_vergleich.py` – ein Busy-Loop in
  `diff.js` muss ⚠ bei load und Exit 1 bringen, nur mit `--voll` wie `tests/test_ui.py`. Ein Ordner als ALT/NEU
  wird nur src/ + bauen in den Temp-Ordner kopiert und dort gebaut (`seiten_vergleich.bauen(…, quelle=…)`) –
  der Ordner selbst bleibt unverändert (QR11; schnell geprüft in `StandBauenTest`).
- Toter Code (QR8): `werkzeug/tot_finden.py` meldet Python-Definitionen in src/merge_train, deren Name sonst
  nirgends vorkommt (Korpus: src/, tests/, testen, bauen; Einstiegspunkte ausgenommen – Dunder, `@route`,
  Stdlib-Methoden – jede Ausnahme mit Grund). `werkzeug/app_pruefen.py` meldet ungelesene `App.x` und
  JS-Funktionen, die in ihrer Datei nie wieder erwähnt werden. `--diff REV` filtert beide auf Dateien/Namen,
  die der Commit berührt; in `./pruefen` zählen Toter-Code-Funde als Befund (Exit 1). `testen` zieht
  Änderungen an `werkzeug/*.py` zu den Einzeltest-Klassen dazu, die das Skript importieren
  (`TotFindenTest` in `tests/test_einheiten.py`).
- Dubletten (QR9): `werkzeug/dubletten.py` meldet ähnliche Code-Blöcke in src/merge_train (Python per
  `tokenize`, JS per einfachem Tokenizer; Namen und Literale normalisiert, Importzeilen zählen nicht,
  Fenster à `--min` Token). `--diff REV` filtert auf Paare mit Commit-Zeilen, `--funktionen` ordnet Paaren
  die Bausteine aus dem Abschnitt „Querschnitt" zu. Einzeltests: `DublettenTest`.
- Log-Spam (LS1): `werkzeug/log_pruefen.py` prüft ein Server-Log – kein Traceback, keine Zeile öfter als
  `MAX_WIEDERHOLUNGEN`-mal (normalisiert: Zeitstempel, Hosts, shas, Pfade, Zahlen ersetzt), grobe
  Obergrenze `OBERGRENZE_ZEILEN`; `erwartet` (Regex-Muster) lässt Erwartetes durch. Jeder Server-Start
  schreibt sein Log mit: `server_starten`/`server_stop` in `tests/test_gitlab.py` (Datei unter `logs/`,
  Prüfung am Ende jedes Teils), je Fall `server.log` in `tests/test_ui.py`. Teil `logspam` stellt
  Dauerfehler (glab fehlt, glab liefert Fehler, keine Plugins, herdr nicht erreichbar, Client bricht ab)
  mit kurzem Takt (`MT_TAKT_SEKUNDEN` in `server.py`) her und prüft, dass jeder Fehler höchstens einmal
  im Log steht. Einzeltests: `LogPruefenTest`.
- Hänger: `Pipe.FRIST` (CDP-Aufruf ohne Antwort, `perf/cdp_messung.py`) und `TEIL_FRIST` je UI-Teil (`MT_UI_FRIST`)
  werden ein ✗ mit Stack; `tests/test_ui.py` meldet „▶ fall:teil“ vor und „✓ fall:teil (n s)“ nach jedem Teil und
  schreibt die Dauern nach `.git/merge-train-ui-dauer`, `./testen --liste` zeigt sie.
- Erweitern: neues Modul in `MODUL_TEILE`; neuer Teil in `TEILE`, `ALLE_TEILE` und `main()` von `test_gitlab.py`;
  Tests eines Plugins in `plugins/<name>/tests/test_*.py` (findet `testen` selbst), im Browser in
  `plugins/<name>/tests/ui.py` (nimmt `tests/test_ui.py` mit `plugin_faelle` dazu).
  Tests rufen nie das echte `todo`/`notify-send`.

## Stände der Listen (wer ist dran)

Gilt für jeden Eintrag mit Gesprächs- oder Sendestand: die Listen links, das Badge der Thread-Box, die Marke am Waggon.
Eine neue Liste, Eintragsart oder Quelle ordnet sich hier ein, statt eigene Zustände und Zeichen zu erfinden. Beide
Achsen berechnet der Server.

**`stand`: wer jetzt dran ist** (Klasse `s-<stand>`, Filter, Waggon „fertig“)

| id | Zeichen | Bedeutung |
|---|---|---|
| `entwurf` | orange ○ | von dir, noch nicht gesendet |
| `dran` | lila ● | du bist dran |
| `gitlab_entwurf` | orange ➜ | liegt als Entwurf in der Quelle, dort abschicken |
| `wartet` | blauer ○ | die anderen sind dran |
| `erledigt` | grüner ✓ | abgeschlossen |

**`wer`: wer zuletzt gehandelt hat**: `du` (`ich_symbol`), `agent` (🤖), `extern` (Logo der Quelle, `Quelle.logo`).

**Je Eintragsart** eine Funktion, die nur diese ids liefert: `faden_stand`, `diskussion_stand`, `kommentar_stand`,
`hinweis_stand` (`akte.py`). Waggon „fertig“: kein `entwurf`, `dran` oder `gitlab_entwurf` mehr.

**Ort**: `STAENDE`, `WER`, `diskussionen_stand` (`akte.py`); `App.STAENDE`, `App.werZeichen` (`web/review.js`);
`LISTEN_STATI`, `standZeichen` (`web/diff.js`); `extern_von` (`quellen.py`).
- Erweitern: neue Eintragsart = neue `*_stand`-Funktion; neue Quelle = ein `logo`; ein neuer Stand nur, wenn „wer ist
  dran“ ihn nicht ausdrücken kann.

## Querschnitt: Bausteine, die man wiederverwendet statt neu schreibt

| Bedarf | Baustein |
|---|---|
| Daten je Waggon speichern | Akte: `akte_bearbeiten`, `akte_lesen` (`akte.py`); je Projekt statt je Branch: `projekt_akte_bearbeiten` |
| git aufrufen | `git()` (`git.py`) |
| Zeitstempel | `jetzt()` (`einstellungen.py`) |
| GitLab aufrufen | `gitlab.py`, nur auf Knopfdruck |
| Zeile zwischen Ständen zuordnen | `zeilen.py` |
| Code-Stelle verlinken | `pfad:zeile` im Text bzw. `see_also`, Popup aus `web/diff.js` |
| Liste links über den Dateien | `kommentarListe`, `kasten` (`web/diff.js`), neue Liste = Eintrag in `LISTEN_STATI` |
| Stand eines Eintrags anzeigen | `stand`/`wer` vom Server, `App.STAENDE`, `App.werZeichen` |
| Meldung an den Nutzer | `App.melden`, auf Python-Seite `Fehler` |
| Seite auf den neuen Stand bringen | `App.neuHolen` (Tausch je Datei), nie `location.reload` – das nur bei neuer Version |
| Langer Ablauf mit GitLab | planen und ausführen getrennt (`abschluss_planen`/`schritt_ausfuehren`) |
| Agent soll etwas tun | `Quelle.prompt` und `benachrichtigen` (`zuhoerer.py`); eine Nachricht vom Server aus (Begründung u. ä.): `faden_senden` (`gespraech.py`) |
| Basis aus einzelnen Fassungen (je Datei ein Commit oder Blob) | `stand_mit` (`git.py`) |
| Review-Logik einordnen (Kern ↔ GitLab) | Kern `review.py`/`web/review.js` (Fäden, Hinweise, Kommentare, Abhaken, Komfort), GitLab-Teil `review_gitlab.py`/`web/review_gitlab.js` (Draft-Notes, „Review abschließen", Diskussionen, Auschecken) – GL3a; der Kern erreicht GitLab nur über die Schicht |
| Wo ein Eintrag liegt (Ort-Felder) | `ort_felder` (`akte.py`): path, old_path, a, b – gleiche Form für Kommentar, Hinweis, Diskussion und Faden; im Diff zuordnen: `ort_im_diff` (`review.py`) |
| Gemeinsames im JS | nur über `App`, Kopfkommentar „braucht/stellt bereit“ pflegen |
