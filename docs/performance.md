# Performance: Messungen an einem großen MR

Gemessen am 9.11.2026 an `gruppe/projekt/quelle!161` (PROJ-824): 140–142 Dateien, darunter Integrationstests mit
1.734 neuen Zeilen, zwei generierte EF-Migrationsdateien und ein SQL-Ausgabe-Dump mit 1 MB. Rechner: Laptop, WSL2.
Browser für die Messung: Playwright-Chromium (`chrome-headless-shell`, Revision 1228) in WSL, ohne GPU.
Mit Firefox unter Windows ist nicht gemessen, dort fühlt es sich flüssig an.

## Ergebnis

| | vorher (GitLab-API) | lokal, erster Stand | lokal, jetzt |
|---|---|---|---|
| Dateien mit Diff | 86 von 140 (54 „collapsed“/„too_large“) | 142 | 142 |
| Seite erzeugen, kalt | 4,7 s | 4,3 s | 2,7–3,2 s |
| `agent pruefen`, Seite im Cache | 1,3 s | 1,4 s | 1,1 s |
| Seite abrufen, Cache | 0,5 s | – | 0,6 s (davon ~0,5 s GitLab: aktueller MR-Stand) |
| HTML-Größe | 2,0 MB | 9,6 MB | 3,8 MB |
| DOM fertig (Server-Antwort ~0,6 s) | – | 4,5 s | 2,5 s (frischer Browser), 0,2 s (weitere Ladevorgänge) |
| Inline-Ansicht (`i`) | im HTML | im HTML | 0,2 s (anfangs 4,4 s, siehe unten) |
| Kontext nachladen | – | – | 0,1–0,2 s |
| große Datei nachladen | – | – | 0,07–0,2 s |
| `/api/review` (warm) | – | – | 7 ms, Zeichnen 7 ms |

## Was die Zeit gekostet hat und was geholfen hat

Profil des Seitenaufbaus im lokalen Modus (cProfile, 7,4 s mit Profiler-Overhead):

1. **Lexer-Suche, 1,8 s**: `pygments.get_lexer_for_filename` durchsucht bei jedem Aufruf alle Plugin-Entry-Points
   (~6 ms), 284 Aufrufe. Jetzt einmal pro Dateiendung (`_LEXER`).
2. **Token-Klassen, 1,6 s**: `klasse(tt)` für über 300.000 Tokens, jedes Mal eine Kette von `in`-Prüfungen.
   Jetzt pro Token-Typ gemerkt (`_KLASSE`).
3. **Jede Zeile doppelt im HTML**: Die Tabellen nebeneinander und inline standen beide in der Seite.
   Jetzt baut der Browser die Inline-Tabelle beim ersten `i` (`inlBauen`). Die Seite ist damit nur noch halb so groß.
4. **Riesen-Dateien**: Generierte Dateien (`*.Designer.cs`, `*ModelSnapshot.cs`, Lockfiles, `.min.js`, `.snap`) und
   Diffs über 3.000 Zeilen oder 300 KB werden erst auf Klick geladen (`/api/datei`). Liegt ein Hinweis oder
   Kommentar darin, lädt die Datei automatisch. Allein der SQL-Dump hatte 2,15 MB HTML.
5. **Alle Dateiinhalte mit einem Aufruf**: `git cat-file --batch` statt einzelner `git show`.

Im Browser:

6. **`content-visibility:auto` auf `.datei`**: Nur sichtbare Dateien werden gerendert, gesucht wird trotzdem
   überall, Strg+F funktioniert. Jede Datei bekommt eine geschätzte Höhe (`contain-intrinsic-size`,
   19 px pro Diffzeile, seit 2 px mehr Zeilenabstand 21 px), damit Scrollbalken und Sprünge über die Dateiliste stimmen (gemessen: 8 px Abstand = `scroll-margin`).
   Datei-Variante der Seite: DOM fertig 0,8–2,8 s → 0,2 s (beim wiederholten Laden im selben Browser).
7. **MR-Zug blockierte den Seitenaufbau**: `<script src="/mrzug.js">` im `<head>` wartete auf zwei GitLab-Abfragen.
   Jetzt per `fetch` nach dem Aufbau. Bis die Antwort da ist, zeichnet die Seite den zuletzt gesehenen Zug aus
   `localStorage`, und `#zug` hält 92 px frei, damit nichts springt.
8. **Inline-Ansicht 4,4 s → 0,2 s**: Nach jeder der 139 gebauten Tabellen lief ein komplettes `zeichnen()`.
   Jetzt einmal am Ende, und die Zeilen werden als ein HTML-String pro Tabelle gebaut statt Zeile für Zeile.

## Synthetische MRs unter Linux (9.11.2026, Desktop, 24 Kerne, CachyOS)

Erzeugt mit echtem Code (Python aus `/usr/lib/python3*`, C# aus mono-source-libs, Markdown aus `/usr/share`),
jeweils ~+16.000/−2.800. Browser: Chromium 156 headless, frisches Profil je Runde (`perf/cdp_messung.py`).

| Projekt | Dateien | HTML | Seite bauen, kalt: vorher → jetzt | DOM fertig (frischer Browser) |
|---|---|---|---|---|
| groß: 130 C#, 6 große `.md` | 136 | 4,3 MB | 3,2 s → 0,7 s | 0,48 s |
| gemischt: 100 geändert, 40 neu (Python) | 140 | 4,9 MB | 2,5 s → 0,6 s | 0,45 s |
| klein: 600 Dateien à ~30 Zeilen | 600 | 8,3 MB | 2,8 s → 0,7 s | 0,69 s |
| groß: 6 Dateien à ~2.800 neue Zeilen | 6 | 0,6 MB | 0,2 s | 0,52 s |
| merge-train selbst (+3.100/−1.800) | 39 | 1,8 MB | 0,7 s → 0,4 s | 0,45 s |

Firefox headless (Start + Screenshot, frisches Profil): merge-train-Seite ~0,4 s länger als eine leere Seite.

- **Im Browser ist es unter Linux schnell** (0,45–0,7 s). Die ~2 s unten treten also unter WSL/Software-Rendering auf,
  nicht wegen der Seite an sich.
- **Gekostet hat der Seitenaufbau kalt** (also nach jedem neuen Commit): 90 % Pygments, das ganze Dateien lext.
  Jetzt lexen bis zu 16 Prozesse parallel (`vorab_lexen`, fork, nur Nummern reisen zu den Kindern), ab 300 KB Text.
  Die alte Seite wird nur noch gelext, wenn die Datei gelöschte Zeilen hat. Kontextzeilen nehmen links das Ergebnis von rechts.
- **CLI**: `merge-train [projekt]` hat vor dem Öffnen alle offenen Projektseiten gebaut (hier 1,5 s kalt). Jetzt öffnet es
  sofort, der Server baut die Seite beim Abruf und die übrigen offenen danach im Hintergrund (`vorbauen`).

Projekte erzeugen: Skripte im Stil von `erzeugen.py` (je ein Repo mit `reviewed`/`claude`), dann eigene Einstellung mit
`projekte = "<ordner>"`, `port = 8797` und `python3 perf/cdp_messung.py http://127.0.0.1:8797/<projekt>.html --runden 3`.

## Riesige Diffs: die ersten 20 Dateien sofort, der Rest nach (myrspace, 19.12.2026)

myrspace als lokales Projekt, `reviewed` ist leer → der Diff ist das ganze Repo: 1083 Dateien, 499 Commits,
73 000 Zeilen neu. Browser: Chromium headless, frisches Profil je Runde (`perf/cdp_messung.py`, je 3 Runden),
je Isolier-Instanz (eigenes XDG, eigener Port), beide Stände am selben Tag auf demselben Rechner gemessen
(`claude` gegen `qwen` mit `ERSTE_DATEIEN`).

| | vorher (alles im HTML) | jetzt (erste 20, Rest nach) |
|---|---|---|
| Erstes HTML | 19,4 MB, 1083 Dateien | 2,2 MB, 20 Dateien |
| load (kalt, incl. Seitenbau) | 3,5 s | 1,1 s |
| load (warm) | 1,6 s | 0,5 s |
| Erstes inhaltliches Malen (warm) | 0,2 s | 0,2 s |
| Der Rest (1063 Dateien) | – | nach dem load: Server baut ihn einmal in 2,3 s (je Stand cache, dann 0,4 s), die Seite ist 4,4 s nach Navigieren komplett |

Die Seite ist nach ~0,5 s nutzbar — Dateiliste, Commits, Kommentare an den ersten 20 Dateien; der Rest lädt im
Hintergrund chargenweise (`REST_CHARGE`, 100), die Oberfläche bleibt dabei bedienbar. Die Regel „erst auf Klick
laden“ (groß, generiert, `spaeter_globs`) gilt für jede Datei – auch für den nachgeladenen Rest.

## Offen: ~2 s beim ersten Laden in einem frischen Browser

Beim ersten Laden in einem frisch gestarteten Headless-Chromium vergehen zwischen dem Eintreffen des HTML
(~0,6 s) und „DOM fertig“ etwa 1,9 s. Jeder weitere Ladevorgang derselben Seite im selben Browser braucht ~0,2 s.

Was der Trace zeigt (`perf/trace.mjs`): fast die ganze Zeit ist **ein einziger `Layout`-Block (~1,6 s)**,
`ParseHTML` nur ~50 ms.

Was es **nicht** ist (je ein frischer Browser pro Messung, `perf/frisch.mjs` / `perf/erstladen.mjs`):

| Variante | DOM fertig |
|---|---|
| Seite wie ausgeliefert | 1.958 / 2.003 ms |
| ohne `content-visibility` | 2.755 / 2.660 ms |
| ohne jedes Skript | 1.987 / 2.069 ms |
| Skript erst nach dem ersten Frame | 1.996 / 1.970 ms |
| Dateien ab der 4. zuerst `content-visibility:hidden` | 2.050 / 2.076 ms |
| vorher eine Aufwärmseite mit `⋯ → − ✎ 🤖 💬` (Schrift-Fallback) | 3.752 ms |

- Skripte (erzwungenes Layout durch `kh()`/`markiere()`) sind es nicht: ohne Skript gleich lang.
- Schrift-Fallback für Sonderzeichen ist es vermutlich nicht. Die Aufwärmseite hat aber womöglich nie gerendert
  (data:-URL, 7 ms), also nicht ganz sicher.
- `content-visibility` hilft nur wenig (2,7 → 2,0 s). Selbst `hidden` ab der 4. Datei ändert nichts.
  Das spricht dafür, dass nicht das Layout der Diff-Tabellen die Zeit kostet.

Ideen für die weitere Suche:

- Im Trace die `Layout`-Events genauer ansehen (`args.beginData`/`endData`: `dirtyObjects`, `totalObjects`, welcher Root).
- Gleiche Messung mit einem Chromium **mit** GPU bzw. direkt unter Windows (Firefox-Profiler), um WSL/Software-Rendering
  auszuschließen. Unter WSL bindet `~/.config/fontconfig/fonts.conf` `/mnt/c/Windows/Fonts` über 9p ein. Der erste
  Zugriff auf eine Schrift kann dort teuer sein. Test: `FONTCONFIG_FILE` auf eine Konfiguration ohne die Windows-Schriften setzen.
- Halbieren: die linke Dateiliste (142 Links) und den Kopf ohne die Dateien laden. Bleibt die Zeit, liegt es am Anlaufen des Browsers.

## Messskripte

`perf/cdp_messung.py` braucht nur Python und Chromium (DevTools über `--remote-debugging-pipe`, mit `--trace`
für die Summe der längsten Event-Arten, `--fenster` mit GPU). Die `.mjs`-Skripte nutzen das Puppeteer aus der npx-Installation von `chrome-devtools-mcp` und Playwrights
Headless-Shell (nur WSL-Laptop: dort ist die npx-Installation, auf dem Hauptrechner ist npx nicht erlaubt).
Pfade über `PUPPETEER` (Pfad zu `…/chrome-devtools-mcp/build/src/third_party/index.js`) und
`CHROME` (Browser-Binary) überschreibbar.

`perf/vergleich.py ALT NEU` misst nach, ob eine Änderung die Seite langsamer macht (Ladezeit, Bedienung,
Ruckler) – der Reviewer ruft es bei jedem Commit auf, der die Seite betrifft. ALT/NEU: Git-Ref (per
`git archive` + `bauen` in einen Temp-Ordner gebaut) oder Ordner mit `src/` + `bauen` (aus dem nur
`src/` und `bauen` in den Temp-Ordner kopiert und dort gebaut – der Ordner selbst bleibt unverändert,
`HEAD .` misst also den Arbeitsstand, ohne ihn anzufassen). Nur Python + Chromium, feste Test-Repos
(klein wie `test_repo`, groß mit 250 Dateien, damit
`ERSTE_DATEIEN` und `restLaden` greifen), je Stand ein eigener Server auf eigenem freiem Port (nie 8771,
nie die echten Daten), frisches Browser-Profil je Runde, Median über `--runden` (Standard 5); dazu
`--fall klein|gross|beides`, `--chrome PFAD`, `--json`. Messwerte je Fall: load kalt/warm, erstes
inhaltliches Malen (warm), bis die Seite in Ruhe ist (kein `#rest-hinweis`, kein Lade-Icon, keine laufende
Animation und keine vom Beobachter gezählte Fahrt in `#zug`), Layout-/Script-Summe aus dem Trace der
Kalt-Fahrt, lange Tasks (> 50 ms, Hauptthread), Ruckler (Anteil Frames > 33 ms während der Zug-Einfahrt),
Bedienung `i` (Inline bauen), Scrollen auf 60 %, Waggon-Wechsel bis Ladung (⚠) und die Fahrt bis Ruhe
danach (Bericht, kein ⚠: Zug-Fahrt und Nachladen hängen an Server-Bau und Rechnerlast, nicht am Stand).
Ausgabe: Tabelle Messwert | alt |
neu | Δ; ⚠ erst ab +15 % **und** +50 ms (bei Frame-Anteilen ab +10 Prozentpunkten; lange Tasks und die
Fahrt nach dem Waggon-Wechsel sind nur Bericht). Exit 0 ohne ⚠, 1 mit ⚠, 2 bei Fehler.

```sh
python3 perf/vergleich.py HEAD~1 HEAD                  # macht der nächste Commit die Seite langsamer?
python3 perf/vergleich.py HEAD .                       # macht der Arbeitsstand die Seite langsamer? (Ordner bleibt unverändert)
python3 perf/vergleich.py claude qwen --runden 7 --fall gross
```

```sh
merge-train agent zeigen tasks/PROJ-824-review-markers.json --nicht-oeffnen    # Server starten, Seite erzeugen
URL=http://127.0.0.1:8771/mr/gitlab.example.com/gruppe/projekt/quelle/161
node perf/browser-messung.mjs $URL       # Ladezeit + Funktionsprobe (Kontext, Inline, Popup, große Datei, Sprung/Sticky, JS-Fehler)
node perf/trace.mjs $URL /tmp/trace.json # Trace aufnehmen, Summe der langen Events
node perf/erstladen.mjs ~/.cache/merge-train/mr/<seite>.html /tmp/varianten   # Varianten ohne/mit verschobenem Skript
node perf/frisch.mjs /tmp/varianten aktuell ohneSkript                          # jede Variante in frischem Browser
```

Die Skripte lesen nur. Sie legen keine Kommentare an und ändern keinen Review-Stand.
Seitenaufbau in Python profilieren:

```python
import importlib.util, importlib.machinery, cProfile, pstats
loader = importlib.machinery.SourceFileLoader("mt", "merge-train")
spec = importlib.util.spec_from_loader("mt", loader); m = importlib.util.module_from_spec(spec); loader.exec_module(m)
mr = m.mr_vollstaendig(m.mr_ref("https://gitlab.example.com/gruppe/projekt/quelle/-/merge_requests/161"))
cProfile.run("m.mr_seite(mr)", sort="cumulative")   # vorher den Cache ~/.cache/merge-train/mr/*161* löschen
```
