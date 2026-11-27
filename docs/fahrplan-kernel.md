# Fahrplan: Kernel-Reviews mit merge-train

*Entwurf von Claude (Session myrspace), 27.11.2026, auf Wunsch des Nutzers. Noch nicht abgenommen.*

## Ziel

merge-train so weit bringen, dass Reviewer im Kernel damit Patch-Serien von der Mailingliste und Pulls an Linus im
Browser lesen, mit dem eigenen Agenten an der Zeile besprechen und ihre Kommentare als ordentliche Antwort-Mail auf die
Liste bringen. Der Nutzer selbst beurteilt keinen C-Code: Er baut das Werkzeug, trägt Tests bei (`Tested-by`) und
gewinnt Pilotnutzer. Erst wenn das eine Weile im echten Einsatz läuft, wird es der Kernel-Community gezeigt (Stufe 6).

**Anlass:** Linus Torvalds hat in Linux 7.4-rc5 einen ext4-Pull mit gut 41.000 Zeilen nur unter Protest angenommen.
Die meisten Zeilen waren KI-erzeugte KUnit-Tests und Fixes (Video von SavvyNik, 25.11.2026). KI macht Patches billig,
Review bleibt teuer, und Reviewer hören auf (Lorenzo Stoakes). Bots für KI-Review gibt es im Kernel schon (Sashiko, die
Arbeit von Chris Mason). Was fehlt, ist die Seite des Menschen, und dafür ist merge-train gebaut: Der Reviewer fragt
seinen Agenten an der Zeile, Findings sind nur Vorschläge, und nach außen geht nur, was er freigibt.

## Leitlinien

- **Jede Stufe ist für sich nützlich.** Schon nach Stufe 1 gibt es etwas zu zeigen, schon nach Stufe 3 kann der Nutzer
  Serien testen und `Tested-by` auf die Liste schicken.
- **Nach außen geht nur, was der Nutzer freigibt**, wie bei den GitLab-Entwürfen. merge-train schickt keine Mail selbst.
- **Kein KI-Müll aus merge-train.** Was auf die Liste geht, hat ein Mensch geschrieben oder umgeschrieben und
  verantwortet. Agent-Hinweise gehen nie mit. Gerade als Neuling in der Community ist das entscheidend: Ein Reviewer, der
  ungeprüfte KI-Findings weiterreicht, wäre selbst das Problem.
- **Keine eigenen KI-Patches an den Kernel.** Der Beitrag des Nutzers sind das Werkzeug, Tests (`Tested-by`) und
  Rückmeldungen von Pilotnutzern, kein Urteil über C-Code.
- **Fremde Werkzeuge über ihre Schnittstelle**, nicht nachbauen: `git`, `b4`, `lei`, `checkpatch.pl`. Sie sind optional
  wie `glab`, merge-train bleibt ein Skript ohne Python-Abhängigkeiten.
- **Waggon = Branch, die Liste ist eine Schicht**, genau wie ein GitLab-MR (`ein-waggon.md`, `branch-waggon.md`). Eine
  Patch-Serie wird auf einen Branch angewendet, der Thread auf lore liefert Diskussionen und das Ziel für die Antwort.
- **Englisch nur, was rausgeht:** Mails sofort, README und Demo ab Stufe 6. Die Oberfläche darf bis dahin deutsch bleiben.

## Stufen

### 0 · Der Kernel als Messlatte (klein)

- Kernel-Klon anlegen (`git clone --filter=blob:none`, Linus' Baum, dazu ein Subsystem-Baum als Remote).
- Messen wie in `performance.md`: Zug öffnen, ein Diff mit 40.000 Zeilen, Kontext nachladen, Beobachter auf rund
  90.000 Dateien (inotify-Grenzen), `git`-Aufrufe je Seite.
- **Fertig, wenn** ein Kernel-Diff so schnell aufgeht wie ein kleiner, oder die Engpässe benannt sind.

### 1 · Ein Pull an Linus als Branch-Waggon (ohne neue Quelle)

- Ein `[GIT PULL]` ist ein Tag. Holen, und `von` = gemeinsamer Vorgänger mit `master`, `bis` = Tag. Das sollte mit dem
  Branch-Waggon aus Schritt 5 schon gehen, sonst ist das die erste Lücke.
- **Aufteilung nach Art** (Wunsch `2026-11-27-merge-train-wunsch-grosser-branch-zeilen`): Zeilen nach Code, Tests,
  Doku, Erzeugtem, je Commit, Filter „nur Code“, **„bis hier annehmen“** an einem Commit. Pfadmuster für den Kernel:
  `*/tests/*`, `*_test.c`, `*-test.c`, `*kunit*`, `tools/testing/`, `Documentation/`.
- **Verschwundene oder abgeschwächte Tests** oben markieren (Wunsch `2026-11-27-merge-train-wunsch-sichtung-verschwunden`).
- **Mechanische Hinweise:** `scripts/checkpatch.pl` über die Commits, als Agent-Hinweise an der Zeile, gekennzeichnet
  als Werkzeug, nicht als KI.
- **Demo-Fall:** genau der ext4-Pull aus 7.4-rc5. Bildschirmfotos und ein kurzes Video entstehen schon hier.
- **Fertig, wenn** der ext4-Pull aufgeht, „Code 3.000 / Tests 38.000“ oben steht und „bis hier annehmen“ geht.

### 2 · Quelle „Liste“ (lore), nur lesen

- **Eingabe:** lore-URL oder Message-ID, etwa `merge-train https://lore.kernel.org/…/<msgid>/`.
- **Anwenden mit `b4`** (`b4 shazam` bzw. `b4 am`) auf den `base-commit` der Serie, in einen Worktree auf einem Branch
  wie `review/<kurz>-v3`. Danach ist es ein gewöhnlicher Branch-Waggon.
- **Schicht „Liste“:** Cover Letter = Beschreibung, jeder Patch = Commit (die Commit-Ansichten gibt es schon). Antworten
  im Thread (`t.mbox.gz` von lore) erscheinen als Diskussionen. Zitierte Zeilen aus den Antworten werden den Zeilen im
  Diff zugeordnet, mit denselben Ankerregeln wie bei GitLab („passt hier“). Trailer (`Reviewed-by:`, `Acked-by:`,
  `Tested-by:`) stehen sichtbar beim Patch.
- **Versionen:** Kommt v4, zeigt der Waggon den Unterschied zur zuletzt gesehenen Version (`b4 diff` oder
  `git range-diff`). Alte Fäden rücken nach den Ankerregeln mit.
- **Beiträge an b4:** b4 ist Python, also Gelände des Nutzers. Was beim Anbinden fehlt oder hakt (etwa eine Ausgabe,
  die ein Programm lesen kann, statt Text für Menschen, Serien in einen Worktree anwenden, den Thread mit Zuordnung der
  Antworten zu den Patches holen), wird nicht in merge-train umgangen, sondern als Patch an b4 geschickt (Liste
  `tools@kernel.org`, Betreuer Konstantin Ryabitsev; vorher prüfen, ob das noch der Weg ist). Das ist ein echter
  Beitrag zur Kernel-Werkzeugkette ohne C und bringt den Nutzer zu den Leuten, denen er in Stufe 6 das Ergebnis zeigt.
  Auch hier gilt: Der Nutzer versteht und testet jeden Patch selbst, bevor er rausgeht.
- **Fertig, wenn** eine echte Serie mit Diskussion und zwei Versionen lesbar ist und die Antworten an den richtigen
  Zeilen stehen.

### 3 · Antworten als Mail-Entwurf („Review abschließen“ für die Liste)

- **Je Patch eine Antwort:** Zitiert werden nur die kommentierten Stellen, der Kommentar steht direkt darunter
  (interleaved, kein Top-Posting). Klartext, Zeilen bis 72 Zeichen, `Re:` im Betreff, `In-Reply-To`/`References`
  richtig, An und Cc wie im Original (Reply-All ist dort üblich).
- **Trailer nur per Knopf:** `Reviewed-by: Name <adresse>` und `Tested-by: Name <adresse>` setzt nur der Nutzer, nie
  der Agent. Die Antwort-Mail nennt, was getestet wurde (Kernel-Stand, Konfiguration, Hardware oder VM, welche Tests).
- **Prüfung vor der Ausgabe:** HTML, Top-Posting, zu lange Zitate, zu lange Zeilen, leere Antworten.
- **Ausgabe als Entwurf**, versendet wird von Hand: `.eml` in den Entwurfsordner des Mailprogramms, oder eine Datei für
  `git send-email`. Welcher Weg, ist offen (unten).
- **Fertig, wenn** der Nutzer eine Antwort aus merge-train abgeschickt hat und sie auf lore richtig im Thread hängt.

### 4 · Agenten für den Kernel

- **Eigener Review-Agent** über die CLI (Schritt 4b, `2026-11-26-merge-train-ein-waggon-je-branch-schritt-3`), mit
  Hinweisen an der Zeile. Öffentliche Prompts für Kernel-Review gibt es (Chris Mason), vorher prüfen, was davon passt.
- **Mechanisch zuerst, KI danach:** `checkpatch.pl`, `sparse`, Bauen der berührten Dateien, KUnit des Subsystems. Jeder
  Hinweis nennt seine Art (Werkzeug, Test, KI), wie die Befunde in MyrSpace.
- **Fremde Befunde einlesen**, wenn es eine Schnittstelle gibt: Sashiko, Checks aus Patchwork (netdev), KernelCI. Erst
  nachsehen, was abrufbar ist.
- **Fertig, wenn** zu einer Serie die mechanischen Hinweise von selbst da sind und der Agent auf Fragen an der Zeile
  mit Kernel-Kontext antwortet.

### 5 · Testen und Pilotnutzer

- **Testen statt Code beurteilen:** ein Subsystem, das sich hier testen lässt (naheliegend btrfs mit xfstests in den
  VMs von myrvm, dazu echte Hardware: NAS mit btrfs, Laptop mit NVIDIA-Karte). Serie per Stufe 2 holen, bauen, starten,
  passende Tests laufen lassen, Ergebnis als `Tested-by`-Antwort (Stufe 3). Die KI hilft beim Wie, das Urteil
  „läuft/läuft nicht“ ist ehrlich und braucht kein C.
- **Zahlen aus dem eigenen Team:** Der Nutzer ist in einem kleinen Team der Hauptreviewer und hat dort dieselbe
  KI-Flut. Dort reviewt er wirklich (GitLab, eigene Sprache). Messen: Zeit je Review, Hinweise übernommen oder
  verworfen, was sich durch merge-train geändert hat. Keine Namen und keine Interna aus der Firma in öffentlichen
  Texten.
- **Pilotnutzer im Kernel:** ein bis zwei Reviewer über `workflows@vger.kernel.org` gewinnen, die es ausprobieren. Ihre
  Rückmeldung ersetzt eigene Kernel-Reviews.
- **Fertig, wenn** es einige Wochen `Tested-by` mit echten Serien gibt, Zahlen aus dem Team und mindestens eine
  Rückmeldung von einem Reviewer aus dem Kernel.

### 6 · Zeigen

- **Die Geschichte:** Hauptreviewer in einem kleinen Team mit KI-Flut, dazu Tests im Kernel und Pilotnutzer – nicht
  „ich reviewe Kernel-Code“.
- README auf Englisch (mindestens Überblick, Installation, Kernel-Ablauf), Demo-Video mit dem ext4-Pull und einem
  `Tested-by` aus Stufe 5.
- Eine kurze Mail an `workflows@vger.kernel.org` (Liste für Werkzeuge der Kernel-Entwicklung) mit Link, Video und den
  Zahlen aus Stufe 5, mit Verweis auf die Beiträge an b4. Linus erfährt es dann auf dem üblichen Weg. Vielleicht später ein Vortrag bei den Linux Plumbers.
- MyrSpace höchstens als Ausblick in einem Satz.

## Bezug zur laufenden Arbeit

- Grundlage ist **Schritt 5 „Eine Art Branch“** (gebaut, Test auf dem Laptop offen,
  `2026-11-27-merge-train-schritt-5-eine-art-branch-mr`).
- Stufe 4 braucht **Schritt 4b** (Agent-Hinweise über die CLI).
- Die Quelle „Liste“ ist eine Schicht wie GitHub (Wunsch `2026-11-26-merge-train-wunsch-github-pull-requests`). Beide
  sollten dieselbe Schnittstelle für Schichten nutzen, dann wird keine zum Sonderfall.

## ❓ Offen

- **Mailversand:** Entwurf ins Mailprogramm (welches?), `git send-email` oder `b4`? merge-train selbst versendet nichts.
- **Welches Subsystem zum Testen** in Stufe 5 (btrfs?)?
- **Wo liegt der Kernel-Klon**, und taucht er im lokalen Zug auf (er hat keine `claude`/`reviewed`-Branches)?
- Bieten Sashiko oder Patchwork die Ergebnisse über eine Schnittstelle an?
- `b4` und `lei` sind auf diesem Rechner noch nicht installiert.

## Quellen

- Video: SavvyNik, „Linus Torvalds Snaps Over AI-Generated Linux Patch“, 25.11.2026
  (https://www.youtube.com/watch?v=LS21_S7gPwA). Den Thread auf lore noch heraussuchen.
- The Register, 26.03.2026: Kroah-Hartman zu KI-Review auf fast allen Patches
  (https://www.theregister.com/software/2026/03/26/linux-kernel-czar-says-ai-bug-reports-arent-slop-anymore/5226256)
- Patch „docs: netdev: document AI-assisted review tooling“ zu Sashiko (https://lkml.iu.edu/2604.0/08451.html)
- Lorenzo Stoakes zieht sich aus Reviews zurück
  (https://www.archyde.com/lorenzo-stoakes-pulls-back-from-linux-kernel-patch-reviews-due-to-ai-code/)
