# Güterbahnhof – Spec

Der Kopf jeder merge-train-Seite ist ein Umschlagbahnhof für Schüttgut. Der Zug zeigt auf einen Blick, wie viel
Review-Arbeit ansteht und wie viel erledigt ist: Jeder Wagen ist ein MR (lokal: ein Projekt) und wird beim
Abhaken der Dateien mit Schüttgut beladen.

## Stand (Schritt 1, erledigt)

Commits `321af08` … `eba8275` auf `claude`:

- **Kulisse:** `src/merge_train/web/bahnhof.webp` ist das myr-Panorama (7014×775). Die Seite bekommt es als Base64 (`web.py`), und
  `gleise_html` setzt es als `--bild` auf `.szene`. Es füllt die volle Breite, ist aber mindestens 2480 px breit
  (sonst seitlich abgeschnitten). Der Horizont liegt immer auf y=176 (`review.css`, `.szene`).
- **Nacht:** blaues Overlay über der Kulisse, die Fenster leuchten (`prefers-color-scheme: dark`).
- **Anlage:** `anlageZeichnen()` in `src/merge_train/web/zeichnungen.js` zeichnet sie in `#anlage`. Links steht das Verladegebäude: Bandturm
  mit dem Schild „MERGE-TRAIN“, verglaster Leitstand und ein Tor fürs Gleis bei x=28…156. Daraus läuft das
  Förderband als Fachwerkbrücke bis zur Bandmitte `cx` (Bildschirmmitte, mindestens 330), mit Bandkopf, Schurre
  und Strahl über dem Wagen. Dazu kommen Gleis, Schotter und Schwellen. Die Knöpfe sind HTML (`#bahnhof`) im
  Leitstand: GitLab „↻ MRs“ und „↻ MR-Daten“ (ohne glab ausgegraut). Lokale Änderungen und neue Plugin-Wagen erkennt
  der 4-s-Standabruf selbst.
- **Band:** `.szene.laedt` bzw. `.laeuft` lässt es rütteln, das Schüttgut wandert und aus der Schurre rieselt
  es. `#laden` setzt `laedt` dauerhaft.
- **Scrollen:** Der Himmel (`--himmel: 96px`) rutscht weg, Leitstand, Band und Zug bleiben stehen. `kopfHoehe()`
  in `navigation.js` rechnet ihn heraus.
- **Zug:** Der aktuelle Wagen (sonst der letzte) steht unter dem Band, `#zug` scrollt mit Rand `cx` links und
  rechts. Die Wagen sind noch die alten weißen Kästen.

## Schritt 2: Schüttgutwagen

- Alle Wagen sind gleich groß und als offene Schüttgutwagen gezeichnet. Ein Ladezettel trägt Titel, +/− und die
  bisherige Marke (offen, fertig, 💬).
- Ein leerer Wagen hat einen dunklen, deutlich abgesetzten Innenraum, damit man den Füllgrad auf einen Blick
  sieht.
- Die Füllung ist Schüttgut im Stil der Kulisse. Häufchen obendrauf bei 25, 50 und 75 %.
- **Reihenfolge:** Vorne, direkt hinter der Lok, steht der Wagen, der beim ersten Öffnen standardmäßig kommt,
  also der größte. Damit ist die Reihenfolge umgekehrt zu heute. Die Lok (S 3/6) steht immer rechts davor, der
  vorderste bzw. aktuelle Wagen unter dem Bandende.

## Schritt 3: Füllung nach Zeilen

**Stand:** Abhaken und Füllung sind umgesetzt (`abhaken.py`, siehe `docs/funktionen.md`, Abschnitt 4), noch ohne
Band-Animation, Kriechen und Flammen. Abhaken ist ein ☐ im Dateikopf (Zuklappen allein zählt nicht), ein Haken lässt
sich wieder entfernen. Die Füllung steht in der Akte des Waggons. Gilt für lokale Waggons und MRs.

- Füllgrad = Zeilen (+ und −) der fertigen Dateien / Zeilen aller Dateien im MR. Jede Datei zählt mit einer
  Mindestportion.
- Datei abhaken: Die Gutschrift kommt sofort. Das Band rüttelt dabei (`.laeuft`), länger bei großen Dateien,
  aber gedeckelt. Am Wagen häuft es sich vorne bis zur Füllhöhe, und der Zug kriecht pro Befüllung ein Stück
  vor. Es fahren keine Objekte übers Band, ein Abbruch fällt also nicht auf.
- Nur das erste Abhaken zählt. Wieder aufklappen nimmt nichts weg.
- Bei `--seit` sind nur neue Dateien offen. Alte erledigte Dateien zählen weiter als voll: Füllgrad = alle
  Dateien minus die nicht fertigen.
- **Neuer Push ändert eine schon gereviewte Datei:** Ihre Menge verschwindet aus dem Wagen. Der Wagen steht
  kurz in Flammen mit Rauchwölkchen (nice to have), dann sinkt die Füllung.
- **Server:** Er speichert den Zustand jedes Wagens am Zug: Reihenfolge, Füllung pro Datei, erledigt. Bisher
  wird der Zug bei jedem Laden aus der MR-Liste berechnet. Ein Eintrag wird erst gelöscht, wenn der MR gemergt
  und ausrangiert ist. Ein MR, der gestern weggefahren ist und heute neue Änderungen bekommt, kommt teilgefüllt
  wieder.

- **Teilabgabe (lokal, `<von>-wip`), Stand:** umgesetzt (`docs/funktionen.md`, Abschnitt 15). Die Füllung beginnt
  danach für den Rest wieder bei 0. Das Ausblenden nach der Abfahrt und das Abstellgleis als eigene Ansicht fehlen noch.
- **Teilabgabe (lokal, `<von>-wip`):** Ein großer Diff muss nicht auf einmal fertig werden. Klickt man auf
  „abgeben“, wenn erst ein Teil der Dateien abgehakt ist, schreibt merge-train die abgehakten Dateien in der
  Fassung aus `bis` als Commit auf `<von>-wip`, also z. B. `reviewed-wip`. Das geschieht per Plumbing, Arbeitsverzeichnis
  und Index bleiben unberührt. Die Seite zeigt danach `<von>-wip..bis`, also nur noch den Rest.
  Sobald `<von>-wip` denselben Baum hat wie `bis`, wird `von` auf `bis` gesetzt (wie bei „fertig“) und
  `<von>-wip` gelöscht.
- **„abgeben“ statt „fertig“:** Ein abgegebener Teilstand zählt für die Abfahrt, sonst fährt der Zug bei einem
  zu großen MR nie ab. Der Wagen bekommt dafür einen grünen, aber gestrichelten Rahmen. Ist der Zug abgefahren,
  wird der Wagen an diesem Tag nicht mehr angezeigt. Ist sein wip noch offen, kommt er aufs Abstellgleis
  (Schritt 6).

## Schritt 4: Rangieren

- Wird ein anderer MR gewählt (oder ist der vordere fertig), fährt der Zug vor oder zurück, bis der aktuelle
  Wagen unter dem Band steht. Lok und Wagen dürfen dabei aus dem Bild fahren.
- Das Band stoppt währenddessen. Die Gutschrift ist ohnehin schon passiert.
- Nach dem Ankuppeln ist die Reihenfolge fest. Der Zug wird nie umsortiert.

## Schritt 5: Köf, neue Wagen, Abfahrt

- **Rangierlok:** eine Köf. Sie kommt von links aus dem Tor des
  Verladegebäudes und schiebt neue Wagen hinten an. Untereinander sortiert sie sie außerhalb des Bildes, die
  größten zuerst.
- **Wann sie kommt:** beim ersten Start, bei F5 mit `#laden`, wenn der Server keine nicht abgegebenen Wagen
  kennt (Initialzustand oder Seite zuletzt leer geschlossen), und bei jedem neuen MR durch eine Aktualisierung.
  Lokal bringt sie alle auf einmal, und der Knopf schaut nach neuen lokalen Änderungen.
- **Nichts Neues:** Es passiert nichts, keine Leerfahrt.
- **Abfahrt:** Gereviewte Wagen bleiben voll am Zug, bis alle voll sind. Lokal gilt die bestehende Fertig-Regel,
  und zwar für alle Projekte. Bei GitLab müssen zusätzlich alle Kommentare aller Wagen abgegeben sein. Der Zug
  rollt dann rechts raus, und von links kommt eine neue S 3/6 ohne Wagen. Wer zu viele MRs hat, sieht es daran,
  dass der Zug nie abfährt.

## Schritt 6: Abstellgleis

Abgestellt wird zum Parken, rangiert zum Umsortieren (Schritt 4); deshalb heißt es Abstellgleis.

**Stand (Vorläufer, verstecken):** Die Kupplung ⛓ hinter einem Wagen stellt ihn ab: er fährt nach links weg (noch
ohne Köf) und fehlt im Zug. Ein Auge als Fenster über dem Tor des Verladegebäudes zählt die abgestellten Wagen;
offen klappt es die Leiste der abgestellten Wagen auf (6a) mit „⛓ ankuppeln“. Ändert sich ein abgestellter Wagen von
außen (sein Fingerabdruck, `docs/glossar.md`), kuppelt er von selbst an und kommt von links wieder herein. Die Akte
merkt sich das Abstellen mit dem Fingerabdruck (`abgestellt`), die Ansicht unten nutzt später dieselben Daten; aus dem
Auge wird dann das Schild „Abstellgleis“.

Es gibt zwei Ansichten: Das **Auge** öffnet die kompakte Liste (6a), das **Schild** nach links die große Ansicht (6c).
Abstellen ist zum Aufräumen da: gelöscht wird dort nichts.

### 6a Kompakte Liste am Auge (Vorhaben `abstellgleis`, git-bug)

- Das Auge bleibt. Ein Klick klappt unter ihm eine schmale, scrollbare Leiste auf, links an der Seite, auf jeder
  Seite mit Kopf. Darin stehen die abgestellten Wagen untereinander, als dieselben Wagen wie im Zug (gleicher
  Zeichen-Baustein, nicht nachgebaut), dicht gepackt.
- Sortiert: erst die offenen, darunter die fertigen, ganz unten die leeren; je Gruppe nach der Zeit des Abstellens
  (`abgestellt.zeit` in der Akte), die neueste oben.
- Über der Liste: ein Suchfeld (Name, Repo, Branch) und ein Filter nach Repo als Knöpfe bzw. Chips, kein Dropdown.
  Ein Repo-Filter erscheint erst ab zwei Repos.
- Am Wagen in der Liste: „⛓ ankuppeln“ (wie heute am Geisterwagen). Ein Klick auf den Wagen öffnet ihn wie im Zug.
- Die Geisterwagen im Zug entfallen; das Auge zeigt die Leiste statt der Geister.
- **Schild:** Links oben, über dem Verladegebäude, zeigt ein Schild nach links mit „Abstellgleis“, daran hängt ein
  Baustellenschild. Es ist noch ohne Funktion (Titel: „kommt noch“), bis 6c gebaut ist.
- **Weitere inaktive Arten** (6b): abgegebene wip-Wagen und Projekte ohne Änderungen stehen ebenfalls in der
  Liste, jede Art auf einen Blick unterscheidbar.
  - **Abgegeben:** Ein abgegebener Wagen bleibt im Zug, bis der Zug abgefahren ist (kein offener Wagen mehr, der
    weder abgegeben noch abgestellt ist). Dann stellt der Server ihn ab, mit dem Grund „abgegeben“ in der Akte; in der
    Leiste trägt er das Bildchen „abgegeben“. Er kommt wie jeder abgestellte zurück, wenn sich sein Stand ändert.
    Kuppelt man ihn von Hand an, bleibt er an dem Tag im Zug (Akte `abgefahren`).
  - **Fertig:** Ebenso die fertigen Wagen (Grund „fertig“): nach der Abfahrt ist der Zug leer. Auf der Seite fährt
    erst der volle Zug rechts hinaus, dann kommt die leere Lok von links; bis dahin zeichnet die Seite den Zug nicht
    neu (sonst stünde er wieder in der Mitte).
  - **Ohne Änderungen:** Jedes gefundene Repo, dessen Branch keinen Diff hat, steht als leerer Wagen (Status `leer`)
    in der Leiste: blass, gestrichelt, „ohne Änderungen“, ohne „ankuppeln“, unter den abgestellten nach Repo
    sortiert. Ein Klick öffnet die Waggon-Karte (von/bis einstellen). Das Auge zählt nur die abgestellten, zeigt sich
    aber auch, wenn es nur leere gibt.

### 6c Große Ansicht

Die Wagen nach Projekt (Repo) aufgereiht; Weg dorthin über das Schild. Die Effekte unten (Köf, Beamen, Tafel,
Rückweg „beladen“) kommen später.

**6c2 Schwenk:** Hin und zurück (Schild, „→ zum Bahnhof“, Esc) schwenkt die Seite in 1 s: Der Kopf mit dem Zug bleibt
stehen, alles darunter fährt hinaus (zum Abstellgleis nach rechts, zurück nach links) und die andere Ansicht von der
Gegenseite herein. Im Kopf fährt der ganze Bahnhof (Halle, Band, Zug, Stellwerk, Knöpfe) um eine Breite nach rechts
hinaus, und von links kommt die Abstellgleis-Welt herein: ein leeres Gleis, auf dem die Köf später den neuen Zug aus
den unten gewählten Wagen zusammenstellt und beim Wechsel zum Bahnhof hinüberschiebt, rechts oben der Wegweiser
„Bahnhof“ (Knopf zurück). Das Hintergrundbild wandert langsamer mit (Parallaxe), so weit es links über den Rand reicht
(höchstens 40 % der Breite), und bleibt dort, solange das Abstellgleis offen ist. Die Leiste am Auge ist dort zu. Gebaut als View Transition des
Browsers; ohne sie, bei reduzierter Bewegung und nach F5 schaltet die Seite sofort um.

**6c1 (alles außer Effekten):**

- **Weg:** Das Schild „Abstellgleis“ ist ein Knopf (ohne Baustellenschild). Ein Klick tauscht alles unter dem Kopf
  (Frachtbrief, Diff, Listen; auf der Startseite die Übersicht) gegen die große Ansicht; Kopf und Zug bleiben stehen.
  Die Adresse bekommt `#abstellgleis` (mit gewähltem Wagen `#abstellgleis:<Kennung>`), damit F5 dort bleibt.
  Zurück: Knopf „→ zum Bahnhof“, der Wegweiser „Bahnhof“ oder Esc.
- **Gleise:** je Repo ein Gleis mit seinem Namen und der Zahl der Wagen, alphabetisch. Kurze Gleise stehen
  nebeneinander und brechen um, damit auch viele Projekte auf einen Blick passen. Erst die Gleise mit abgestellten
  Wagen, darunter im Abschnitt „ohne Änderungen“ die Repos, deren Gleis nur leere Wagen trägt. Darauf die Wagen wie in der
  Leiste (gleicher Baustein `wagenZeichnen`, mit „⛓ ankuppeln“), auf einer Schiene, die umbricht, wenn die Breite
  nicht reicht. Reihenfolge je Gleis wie in der Leiste: offene, fertige, leere. Darüber ein
  Suchfeld (Name, Repo, Branch).
- **Klick auf einen Wagen** wählt ihn aus (Rahmen) und zeigt rechts seine **Waggon-Details ohne Diff** (auf schmalen
  Seiten darunter); ▸ öffnet wie überall die Waggon-Karte (von/bis). Die Details:
  - Kopf: Name, voller Branch, Repo; Knöpfe „⛓ ankuppeln“ (nicht bei leeren), „Seite öffnen“ (zum Diff des Wagens),
    „von/bis …“ (Waggon-Karte, nur lokale Projekte).
  - **Git-Zustand:** Ort (ausgecheckt/lokal/fern, Pfad), Arbeitsstand (geänderte/neue Dateien), Ziel → Branch,
    Commits voraus/hinter dem Ziel, +/− und Dateien, Basis- und Kopf-Commit, seit wann abgestellt (oder abgegeben).
  - **Commits** (Ziel..Branch), neueste oben: Kurz-SHA, Zeit, Betreff.
  - **Offene Fäden** (nicht erledigt) des Branches: Ort `pfad:zeile`, Stand (wer dran ist), erste Nachricht und die
    letzte, wenn es mehr gibt, darunter der Diff-Kontext: die Zeilen des Diffs um den Ort (3 davor und danach, bei einem
    Bereich Anfang und Ende), der Ort hervorgehoben. Liegt der Ort außerhalb der Änderungen, die Zeilen der Datei;
    ist er nicht mehr zu finden, der Hinweis und der Code von damals.
- Die Details holt die Seite beim Klick (`api/wagendetails`); der Server baut dafür bei Bedarf die Seite des Wagens
  (gecacht wie sonst), damit Fäden und Kontext auf ihrem Stand stehen.

**Konzept:** Eine zweite Ansicht neben dem Bahnhof. Dort stehen die gerade inaktiven Wagen: abgegebene wip-Wagen, Projekte
ohne Änderungen und Wagen, die man herausgenommen hat.

- **Hinweg:** Links oben, über dem Verladegebäude, zeigt ein Schild nach links, darauf der Knopf „Abstellgleis“.
  Ein Klick schwenkt die Seite zügig (etwa 1 s) nach links. Am besten schwenkt die Diff-Ansicht nach rechts
  hinaus und die Abstellgleis-Ansicht herein, mindestens aber der Kopf mit dem Zug. Das Hintergrundbild schwenkt
  dabei schneller (Parallaxe).
- **Auf dem Abstellgleis:**
  - Man kann die inaktiven Wagen ansehen, ihre Branches einstellen (wie mit der Waggon-Karte) und Wagen wieder
    aktiv schalten, z. B. einen abgegebenen wip-Wagen.
  - Links oben steht die Köf. Aktivierte Wagen werden an sie angehängt. Sie materialisieren sich in etwa 0,5 s,
    per Transparenz oder mit einem „Star-Trek-Beam“-Effekt. Ein ✕ wirft sie wieder hinaus.
- **Tafel rechts oben:** Sie zeigt die aktuelle Zuggröße im Bahnhof, symbolisch und nicht als Text. Reicht die
  Breite der Seite nicht, um den ganzen Zug darzustellen, erscheint eine Warnung.
- **Rückweg:** Rechts oben zeigt ein Schild nach rechts, darauf der Knopf „beladen“. Ein Klick lässt die Köf
  langsam losfahren, und das Bild schwenkt zurück zum Bahnhof. Kurz darauf kommt die Köf dort an und hängt die
  Wagen an. Ein aktivierter Wagen steht danach oben im Kopf.

## Schritt 7: Wagen-Gestaltung (Vorhaben `wagen`, git-bug)

Alles Nötige soll am Wagen selbst erkennbar sein, mehr über Bildchen mit Tooltip als über Text. Der Wagen bleibt
170 × 56 px; Zug und Kompakt-Leiste zeichnen ihn mit demselben Baustein (`wagenZeichnen`).

- **Zeile 1:** links das Bildchen der Branch-Art (feature ✦, bugfix 🐞, chore 🧹 …; ohne Art keins, der Text rückt
  nach links), dicht daneben „repo · kern“, fett, bis zum rechten Rand. Zu lang wird hart abgeschnitten, ohne „…“. Zeile 1 gehört
  nur dem Branch, weitere Bildchen kommen nicht hinein. Das ▾ wandert in Zeile 2.
- **Zeile 2:** Bildchen zu je 14 px mit Tooltip: Ort des Remotes, Ticket, MR/PR, 💬 mit Zahl, todo mit Zahl, Stand
  (✓ fertig, ✓ abgegeben gestrichelt). Ganz rechts ▸ für die Waggon-Karte. Platz für etwa 6 Bildchen; weitere Bildchen kommen hierher.
- **Zeile 3:** der Rot-Grün-Balken, etwa 11 px hoch, darin klein „+n“ und „−n“; die Zahl der Dateien im Tooltip.
- Der Tooltip des Wagens nennt den vollen Branch-Namen, Repo samt Remote, Dateien und Commits.

### Branch-Name zerlegen

Ein Branch-Name trägt Art, Ticket und Kern: `feature/JIRA-1234-fix-login-timeout` → Art `feature`, Ticket
`JIRA-1234`, Kern `fix-login-timeout`. Die Zerlegung läuft auf dem Server, der Wagen bekommt `art`, `ticket`, `kern`.

- Die Arten und ihre Bildchen stehen im Code (feature, bugfix, chore, hotfix, release, docs). Welche Präfixe zu welcher
  Art gehören, steht in der Einstellung, mit Standard:
  `[branch_arten]` `feature = ["feature/", "feat/"]`, `bugfix = ["bugfix/", "fix/"]`, `chore = ["chore/"]`,
  `hotfix = ["hotfix/"]`, `release = ["release/"]`, `docs = ["docs/"]`.
- Das Ticket erkennt `ticket_muster` (Liste regulärer Ausdrücke, Standard `[A-Z][A-Z0-9]+-\d+` und `^\d+(?=[-_])`),
  gesucht im Rest nach dem Präfix. Der Treffer fällt samt folgendem `-` oder `_` aus dem Kern.
- Passt nichts: keine Art, kein Ticket, Kern = voller Name. Ein fehlerhaftes Muster wird übersprungen und einmal
  gemeldet. Nichts stürzt ab, auch nicht bei leerem Kern (dann bleibt der volle Name).
- Gilt für alle Repos gleich.

### Remote erkennen

Das erste Bildchen in Zeile 2 zeigt, wo der Branch liegt, und verlinkt dorthin.

- Die Art des Remotes erkennt eine einfache Heuristik am Host von `origin`, gebaut wie die Branch-Arten: Arten und
  Bildchen im Code (gitlab Fuchs, github Katze, gitea Tasse), in der Einstellung je Art eine Liste von Stücken, die im
  Host vorkommen, mit Standard `[remote_arten]` `gitlab = ["gitlab"]`, `github = ["github"]`, `gitea = ["gitea"]`;
  selbst erweiterbar (z. B. `gitea = ["gitea", "git.myrspace.de"]`). Ohne Groß-/Kleinschreibung, längstes Stück gewinnt;
  dieselbe Zuordnungsfunktion wie bei den Branch-Arten (dort Präfix, hier Teil des Hosts).
- Unbekannter Host: neutrales Wolken-Bildchen. Kein Remote: Haus.
- Tooltip: Host/owner/repo. Link auf den Branch: GitHub `/tree/<branch>`, GitLab `/-/tree/<branch>`, Gitea
  `/src/branch/<branch>`, unbekannt die Startseite des Repos; SSH-URLs (`git@host:owner/repo.git`, `ssh://…`) werden zu
  https. Kein Netz beim Erkennen.
- Der Owner steht nicht mehr in Zeile 1, nur im Tooltip.

### Ausgecheckt und Arbeitsstand

Das Remote-Bildchen zeigt zugleich, wie der Branch zum Arbeitsstand seines Repos steht (gleiche Sprache wie beim Ticket:
Hintergrund = Zustand):

- **ausgecheckt** (im Haupt-Klon oder in einem Worktree): kräftiger grüner Hintergrund.
- **ausgecheckt, Arbeitsstand nicht sauber** (geänderte oder neue Dateien): zusätzlich ein oranger Punkt an der Ecke.
- **lokal, nicht ausgecheckt:** kein Hintergrund (Normalfall).
- **nicht lokal** (kein Branch im Klon, etwa ein nie geholter MR): Bildchen blass (40 % Deckkraft).
- Tooltip: Lage, Pfad des Klons bzw. Worktrees, Zahl der geänderten und neuen Dateien.
- Der Server liest je Klon einmal je Bau des Zugs `git status --porcelain`; Felder am Wagen `ort`
  (`ausgecheckt`|`lokal`|`fern`), `ort_pfad`, `geaendert`, `neu`. Sie ersetzen das ⎇ im Titel. Der Arbeitsstand zählt
  nicht in den Fingerabdruck (ein abgestellter Wagen kuppelt nicht an, nur weil im Repo getippt wird).

### Ticket-Bildchen

Das Ticket-Bildchen ist ein Zettel (wie im Prototyp). Das System dahinter ist die unwichtigste Information und wird nur
der **Rahmen**, der Zustand die **Hintergrundfarbe** des Bildchens. So kommt kein Systemzeichen doppelt in Zeile 2 vor.

- Rahmen nach System: Jira blau (#0052cc), GitLab orange (#fc6d26), GitHub dunkelgrau (#24292f, dunkel hellgrau),
  Gitea grün (#609926), git-bug braun (#8b5a2b), unbekannt grau gestrichelt.
- Hintergrund nach Zustand: offen hellgrau, in Bearbeitung gelb, in Review lila, geschlossen grün (je als helle
  Tönung, im Dunkelmodus gedämpft); unbekannt ohne Hintergrund.
- Das System rät der Server, solange kein Ticket-Plugin es sagt: Jira-Schlüssel (`[A-Z][A-Z0-9]+-\d+`) → jira, eine
  reine Nummer → das Issue-System der Remote-Art (gitlab, github, gitea), sonst unbekannt. Den Zustand liefert erst ein
  Ticket-Plugin (Felder `ticket_system`, `ticket_zustand`, `ticket_url`, `ticket_titel` am Wagen); bis dahin unbekannt.
- Tooltip: Nummer · System · Zustand · Titel (was bekannt ist). Klick öffnet `ticket_url`, wenn es eine gibt.

## Schritt 8: Zug nachlädt

Lädt die Seite, während der Server den Zug im Hintergrund neu baut (`nachladen` von `/zug.js`), steht am Eingang –
**nur beim Site-Reload** (der erste Aufruf in einem Tab zählt wie ein Reload; auch die Navigation auf die eigene
Seite ist ein Site-Reload, Glossar „Site-Reload“) – nicht der alte Zug, sondern ein **Lade-Icon**: eine Sprechblase
mit **Mini-Lok** (Seitenansicht, nach rechts), deren runder Hintergrund sich **tortenstück artig** nach dem
Bau-Fortschritt füllt (Sektor von 12 Uhr; Phase und Prozent als Text darunter, Tooltip dasselbe). Gezeichnet
`zugLadeZeichnen` in `web/zug.js`, gefragt wird der Fortschritt alle 300 ms (`api/zug?fortschritt=1`,
`ZUG_FORTSCHRITT` in `quellen.py`). Das Icon steht an der Schurre (`cx` von `App.anlageZeichnen()`), wo der frische
Zug anhält; Bahnhof, Schild und Band stehen dabei – die Kulisse wird mitgezeichnet wie beim Zug.
- **Auge:** Solange das Icon steht und der frische Zug hereinfährt, bleibt `#auge` verborgen (`verhuellt` in
  `web/zug.js`): es läge der Blase über die Titelzeile bzw. den Waggons während der Einfahrt über die Namen. Es
  kommt zurück, wenn der Zug steht (Animation `finished`), oder sogleich, wenn es keine Fahrt gibt oder das
  Nachladen scheitert (`App.zugLadeFehler`).
- **Ankunft:** Nur beim Site-Reload: Ist der frische Zug da, fährt er von links herein (1,5 s, ease-out) statt
  hineinzuploppen; nicht erreichbar ist der Server, steht der alte Zug ohne Spektakel da (`App.zugLadeFehler`).
- **Waggon-Wechsel:** Wechselt die Seite zu einem anderen Waggon (Klick, „n“, `nachVorn`, Sprünge aus dem HUD),
  bleibt der Zug stehen: Er trägt bis zum frischen Zug „wird aktualisiert“, und er fährt zügig zum
  **Ladepunkt** (`zugFahrtZumLadepunkt`): translateX auf `#zug svg`, der Weg ist der Unterschied der
  Scrollstände (`zugZeichnen` setzt `box.scrollLeft` auf den aktiven Waggon), 350–700 ms nach dem Weg,
  ease-in-out. Bei `pagehide` merkt sich `sessionStorage` den vorherigen Waggon, den Pfad und den Scrollstand.
  Kommt der frische Zug während der Fahrt, zeichnet `zugSetzen` erst nach ihr neu (sonst würde der Zug springen).
- **„wird aktualisiert“:** Fragt jemand einen Leitstand-Knopf (`data-g`), oder wartet der Zug beim Waggon-Wechsel
  auf den frischen, trägt jeder Waggon oben rechts ein Zeichen: weißen Grund, drehendes gestricheltes
  Kreissegment. Der frische Zug nimmt es beim Zeichnen mit weg; scheitert die Anfrage, nimmt `web/bahnhof.js` es
  auf Zuruf weg (`App.zugMarkieren`).
- **Reduzierte Bewegung:** Verlangt der Browser weniger Bewegung (Einstellung am Gerät) oder ist es in der Tafel
  angekreuzt, dann fährt nichts herein und hinaus, der Daumen-Regen bleibt aus, der Wirbel steht still und das Band
  des Güterbahnhofs rieselt nicht. Beide Signale landen in der Klasse `html.ruhig`, die ein Inline-Skript im Kopf
  der Seiten setzt – vor dem ersten Malen (`web.py`: `RUHIG_SKRIPT`); `bewegt()` in `web/zug.js` liest sie. Kurze
  Signale bleiben: das Blinken neuer Kommentare und die Torte des Lade-Icons melden etwas, sie unterhalten nicht.

## Bewusst nicht

- Kein Ton (Pfiff, Negativ-Ton): Dafür bräuchte es echte Samples, erst später.
- Keine Wagen in verschiedenen Größen. Die Größe steht als +/− auf dem Ladezettel.

## Werkzeuge

- **Screenshots ohne Node:** Mit dem DevTools-Protokoll wie in `perf/cdp_messung.py` (`Pipe`), Breite per
  `Emulation.setDeviceMetricsOverride` und Dunkelmodus per `Emulation.setEmulatedMedia`
  (`prefers-color-scheme: dark`). Der Chromium-Schalter `--force-dark-mode` greift headless nicht.
- **Bildschirme des Nutzers:** 2560×1440 und 1920×1080.
- **Server auf 8771:** Er beendet sich nach einer Weile ohne Anfragen. Neu starten mit
  `setsid -f merge-train --server`, beenden mit `merge-train --stopp`.
