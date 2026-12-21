# Plugin herdr

Die offenen Terminals einer [herdr-App](https://herdr.dev) als Waggons im Zug – und als **eine Website ohne
Navigation** (`/herdr`): links die Spalte der offenen Terminals, rechts der Diff des gewählten.

## Wie es arbeitet

- **Eine Quelle, ein Server, eine Website.** `hc ls --json` (herdr-core) liefert die offenen Terminals
  (Adresse, Ordner, Agent, Zustand). Je Terminal steht ein **Terminal-Waggon** (`herdr:<adresse>`) im Zug des
  Güterbahnhofs und in der Liste von `/herdr`. Die Website gehört zu genau einer herdr-App (diesem Rechner):
  ein Server (die Haupt-Instanz), kein eigener Port.
- **Nie neu laden.** Der Wechsel des Terminals (und damit auch des Verzeichnisses) lädt die Seite nie neu:
  `api/diff` liefert die Teile des neuen Waggons, `herdr.js` tauscht sie an ihrer Stelle – wie der Tausch der
  Diff-Seiten beim neuen Stand (`web/tausch.js`). Auch ein Tab-Wechsel in der herdr-App lädt nichts neu: kommt
  ein Terminal dazu oder fährt eines ab, rückt die Liste nach (alle 3 s `api/herdr/wagen`); ändert sich die
  `fassung` des aktiven Wagens (Head, Arbeitsverzeichnis, Agent-Zustand), holt die Seite seinen neuen Stand nach.
  Neue oder geänderte Wagen holen offene Seiten im Bahnhof nach vorn (`nachVorn`, Schnittstelle 1.2).
- **Der Diff** ist das Arbeitsverzeichnis (auch nicht Committetes) gegen HEAD – derselbe Bau wie bei den
  Branches (`git.arbeitsstand`, `seite_bauen`, `diff_seite`), ohne Commits, nur lesend. merge-train ist beim
  Diffen schnell; Stand, Zahlen und Branch sind je Repo gecacht und werden nur neu gerechnet, wenn sich Head
  oder Arbeitsverzeichnis geändert haben.
- **Platz für den Diff.** „t“ (oder der Knopf ⇤ im Kopf) klappt die linke Spalte ein, der Diff bekommt den
  Platz; die Wahl bleibt im Browser (`localStorage`).

## Einstellungen

Keine. Geladen wird das Plugin wie jedes andere über die Einstellung `plugins = ["herdr"]`.

## Tasten

Siehe Hilfe-Box der Diff-Seite (`j`/`k` Datei, `i` inline, `m` Vorschau, `z` zu/auf) plus **`t`** (Spalte ein/aus).

## Grenzen – bewusst noch nicht

- Kein filewatch: die Liste wird alle 3 s geholt, Git rechnet bei Änderung (Caching dämpft große Repos). Ein
  inotify-Beobachter je Repo wäre die nächste Stufe.
- Kein Rückkanal: Review-Notizen werden noch nicht als Tickets an Agenten gegeben (git-bug-Anbindung ist
  geplant, aber nicht Teil dieses Plugins).
- `hc ls`-Felder `where` (Tab/Space) werden noch nicht gruppiert; die Liste zeigt alle Terminals.