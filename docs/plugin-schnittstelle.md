# Plugin-Schnittstelle 1.3

Was ein Plugin vom Kern nutzen darf. Alles, was hier nicht steht, ist kein Vertrag und kann sich ohne neue Version
ändern. Warum es Plugins gibt und wie Kern und Plugin-Branches nebeneinander leben: [`plugins.md`](plugins.md).
Jeder Teil hier (außer „Tests“) ist im **Beispiel-Plugin** [`tests/plugin_beispiel/`](../tests/plugin_beispiel/__init__.py)
einmal benutzt; der Teil `plugin` von `tests/test_gitlab.py` prüft ihn (Vertragstest).

## Version

`SCHNITTSTELLE = (1, 3)` in `src/merge_train/plugins/__init__.py`. Ein Plugin nennt, was es braucht (`braucht=(1, 3)`).
Es lädt, wenn die erste Zahl gleich ist und der Kern mindestens die zweite hat.

- **Zweite Zahl hoch:** Neues mit Standard (Hook, Platz auf der Seite, Baustein, Feld von `Plugin`).
- **Erste Zahl hoch:** was ein Plugin brechen kann (Hook umbenannt, Signatur anders, Baustein weg).

| Version | dazu |
|---|---|
| 1.0 | Laden, `PLUGIN`, Waggon-Art, Quelle, Frachtbrief, Plätze, Bausteine |
| 1.1 | Bausteine `von_bis`, `abgelehnt`; Felder von `Anfrage`; Tests eines Plugins im Browser (`tests/ui.py`) |
| 1.2 | Feld `fassung` von `wagen_eintrag`: neu angemeldete Wagen kommen in offenen Seiten nach vorn |
| 1.3 | Feld `schichten` von `Plugin`: Schicht (`extern`, `daten`, `aktion`), Logo unter `/logo/<name>.svg` |

Braucht ein Plugin etwas Neues, kommt es zuerst auf `claude`: Schnittstelle, diese Datei, Beispiel-Plugin und
Vertragstest. Danach `git rebase claude` auf dem Plugin-Branch.

## Ort und Laden

Ein Plugin ist der Ordner `src/merge_train/plugins/<name>/` (`<name>` aus `a–z` und `_`) mit `__init__.py`, das
`PLUGIN` bereitstellt, dazu JS, CSS, `README.md` (Begriffe, Einstellungen) und `tests/test_*.py`. `./bauen` bündelt den
Ordner ohne `tests/`.

Geladen wird nur, was in der Einstellung steht:

```toml
plugins = ["myrbote"]

[myrbote]          # Abschnitt des Plugins, Standardwerte aus Plugin(einstellungen=…)
befehl = "myrbote"
```

Der Import von `merge_train.plugins` lädt sie (`laden`). Ein Plugin, das nicht lädt (Ordner fehlt, Fehler beim Import,
`braucht` passt nicht), hält nichts auf: Seine Routen werden zurückgenommen, der Grund steht im HUD (⚠ am Stand von
merge-train), in `merge-train status` und im Log des Servers.

## `PLUGIN`

```python
from .. import Plugin

PLUGIN = Plugin(
    name="beispiel", titel="Beispiel", braucht=(1, 3),
    einstellungen={"datei": ""},     # Standardwerte von [beispiel]; lesen mit PLUGIN.einstellung("datei")
    arten=[ART],                     # Unterklassen von KennungArt
    quellen=[QUELLE],                # Unterklassen von Quelle
    schichten=[BeispielSchicht()],   # Unterklassen von Schicht (ihr logo liest der Lader aus dem Ordner)
    frachtbriefe=[BeispielBrief()],  # Unterklassen von Frachtbrief
    js=["beispiel.js"], css=["beispiel.css"],  # aus dem Ordner, hinter das Bündel der Diff-Seiten
)
```

Routen trägt das Modul beim Import ein: `server.route(methode, pfad, …, quelle=QUELLE)`. Mit `quelle=` antwortet die
Route nur, solange die Quelle an ist. Pfade beginnen mit dem Namen der Art (`beispiel/…`) oder `api/<name>`.

Der Handler bekommt `anfrage` (`server.Anfrage`), mit `waggon=True` dazu den Waggon aus dem Feld `mr`. Vertrag sind
`anfrage.daten` (GET: Query-Parameter, POST: JSON-Rumpf) und `anfrage.seite` (Schlüssel der Seite, von der die
Anfrage kommt, `MR.seite`; leer: die zuletzt gebaute). Rückgabe: ein dict (JSON 200), eine `Antwort` oder
`abgelehnt(status, text)` (JSON `{ok: false, text}` mit diesem Status).

## Waggon-Art (`KennungArt`, `waggon.py`)

Der Waggon ist seine Kennung `<praefix><name>` im Feld `Waggon.kennung`; `Waggon.name` ist der Teil hinter dem Präfix.

| Attribut | Bedeutung |
|---|---|
| `praefix` | `"<art>:"`, eindeutig unter allen Arten |
| `titel` | Name für Menschen |
| `ordner` | Akten unter `DATEN/<ordner>/`, Seiten unter `seiten_ordner(art)` (Cache) |
| `MUSTER` | Regex für den Namen (Standard `[\w][\w.+-]*`); `..` ist nie erlaubt |

Daraus folgen Kennung, URL (`/<art>/<name>`), Dateiname (`quote`), Akten-Ordner. `art.waggon(name)` baut einen Waggon
und prüft den Namen.

**Von außen auf den Waggon zeigen:** Ein Werkzeug, das einen Waggon anmeldet, ruft danach
`merge-train <praefix><name> --nur-datei`. Das stellt den Server sicher und gibt die URL der Seite aus (falsche
Kennung oder Plugin nicht geladen: Exit ≠ 0, Grund auf stderr). `merge-train` ohne Ziel und die Startseite `/` zeigen
offene Waggons der Plugins vor den Branches (`offene_wagen`, `quellen.py`); `--nur-datei` ohne offenen Waggon gibt die
URL des Zugs aus.

## Quelle (`Quelle`, `quellen.py`)

Pflicht:

| Hook | Bedeutung |
|---|---|
| `name`, `titel`, `art` | Name (im Zug `quelle`), Titel, ihre `KennungArt` |
| `wagen(akt)` | Wagen im Zug: Liste aus `wagen_eintrag(…)`, mit `fassung=` für einen Stand von außen (siehe unten); nur Gepuffertes lesen |
| `seite(waggon, ansicht)` | Seite bauen (`seite_bauen` + `diff_seite`), `akte["struktur"]` setzen; Rückgabe `(html-pfad, struktur)` |
| `branch(waggon)` | woran Fäden hängen (ein fester Name, wenn es keinen Branch gibt) |
| `ziel(waggon)` | Ref des Ziels für `see_also` oder `None` |
| `stand_kurz(waggon, branch, head, wurzel)` | Kopf von `agent feedback` |
| `zeilen_stand(waggon, head)` | „Code-Zeilen beziehen sich auf …“ in `agent feedback` |
| `prompt(waggon, wurzel)` | Prompt an den Agenten, wenn niemand zuhört |

Mit Standard:

| Hook | Standard | Bedeutung |
|---|---|---|
| `an()` | `True` | eingeschaltet (etwa: Befehl vorhanden) |
| `kann(waggon)` | `review`/`fertig`/`schicht` aus, `committen` an | Fähigkeiten (`Waggon.kann`) |
| `ort(waggon)` | aus der zuletzt gebauten Seite | `(Klon, Stand)` |
| `veraltet(waggon, struktur, akte)` | `repo_bewegt` | hat sich der Waggon seit dem Bau der Seite bewegt? |
| `vorher_holen()` | nichts | im Hintergrund vor dem Zugbau (beim Laden einer Seite, `zug.js`): Daten von außen holen und puffern |
| `zug_nr()` | `0` | wächst, wenn sich ihre Wagen von außen ändern; die Seiten holen dann den Zug (siehe unten) |
| `schaut_nach` | `None` | Text für „↻ Änderungen“ im Leitstand (Dativ: „nach neuen Läufen“) |

**Neue Wagen ohne Neuladen:** Der Kern fragt draußen nie von selbst nach. `vorher_holen` läuft nur, wenn eine Seite
lädt. `zug_nr()` dagegen fragt jede offene Seite alle 4 s (über `api/stand` bzw. `api/hud`, als Summe aller Quellen).
Soll eine Quelle neue Wagen bringen, während Seiten offen sind, stößt sie deshalb in `zug_nr()` selbst einen Abruf im
Hintergrund an, wenn ihr Puffer älter als ein paar Sekunden ist, höchstens einen zugleich und ohne zu warten, und gibt
den Zähler zurück. Findet der Abruf etwas Neues, wächst der Zähler, und die nächste Abfrage holt den Zug
(`App.zugNrPruefen`). Das Beispiel-Plugin zeigt das Muster (`FRISCH`, `_HOLT`).

**Neu angemeldet nach vorn:** Gibt eine Quelle ihrem Wagen `fassung=` mit (ein Kennzeichen des angemeldeten Stands,
etwa sein Hash), holt eine offene Seite einen offenen Wagen nach vorn, sobald er mit fassung neu in den Zug kommt oder
sich seine fassung ändert: Sie wechselt zu seiner Seite. Tippt die Person gerade (Eingabefeld, Dialog) oder hat ein
anderer Tab diese Fassung schon geholt, blinkt der Wagen nur, mit Meldung. Auslöser ist die neue Nummer aus `zug_nr()`;
ein Werkzeug, das den Waggon anmeldet, braucht dafür nichts weiter zu tun und öffnet keinen neuen Tab. Der eigene Wagen
einer Seite kommt über `veraltet` neu.

**Abstellgleis:** Die `fassung` ist zugleich der Stand von außen, gegen den ein abgestellter Wagen geprüft wird
(`abstell_stand` in `quellen.py`): Ändert sie sich, kuppelt er von selbst wieder an. Ein Wagen ohne fassung kuppelt
nur bei einer neuen Antwort des Agenten in seinen Fäden an.

Ein Waggon, der kein Branch ist und dessen Seite aus einem Klon gebaut wurde, gehört zu den Gesprächen dieses Klons
(`agent feedback` ohne Kennung).

**Ticket-Felder am Wagen:** Ein Wagen mit `ticket` (Nummer aus dem Branch-Namen) trägt vier Felder für das Ticket-Bildchen.
Eine Quelle oder ein Ticket-Plugin darf sie in `wagen_eintrag` setzen; vorhandene Werte überschreibt der Kern nie:

| Feld | Wert |
|---|---|
| `ticket_system` | `jira`, `gitlab`, `github`, `gitea`, `git-bug` oder `None`; fehlt es, rät der Kern es (Jira-Schlüssel, sonst Remote-Art bei reiner Nummer) |
| `ticket_zustand` | `offen`, `in_arbeit`, `review`, `zu` oder `None` (unbekannt) |
| `ticket_url` | `http(s)://`-Adresse des Tickets (Klick auf das Bildchen) oder `None`; andere Schemata ignoriert die Seite |
| `ticket_titel` | Titel für den Tooltip oder `None` |

## Frachtbrief (`Frachtbrief`, `frachtbrief.py`)

`frachtbrief(waggon)` → `None` oder `{titel, text, link, stand, marke, leer}`; nur `titel` muss sein. Läuft bei jedem
Zug- und Seitenbau: nur Gepuffertes lesen. `an()` mit Standard `True`.

## Schicht (`Schicht`, `schicht.py`)

**1.3, vorläufig – wird mit dem zweiten Anbieter (GitHub) geschärft.** Die Hooks legen wenig fest; die eigentliche
Fläche (Kommentare senden, Diskussion beantworten und auflösen, Liste, anlegen) bleibt ungeregelt. Niemand soll die
Schnittstelle für stabil halten, solange nur ein Anbieter dafür spricht.

Was ein Anbieter auf einen Branch legt ([`plugins.md`](plugins.md), „Plugin-Arten“): das Bildchen auf der Branch-Seite,
die Daten des Anbieters auf der Seite, Aktionen darauf. Ein Geber ist eine Unterklasse von `Schicht`,
`Plugin(schichten=[…])` trägt sie. Der Lader liest `logo` aus dem Plugin-Ordner ein (fehlt die Datei, lädt das
Plugin nicht), die Route `/logo/<name>.svg` liefert sie.

| Hook | Standard | Bedeutung |
|---|---|---|
| `name`, `titel` | `None` | Name (eindeutig wie bei Quellen), Titel für Menschen |
| `logo` | `None` | SVG-Datei im Plugin-Ordner (Dateiname); ohne: kein Bildchen-Logo |
| `an()` | `True` | eingeschaltet |
| `extern(waggon)` | `None` | das Bildchen auf der Branch-Seite („wer“ = extern in den Listen): `None` oder `{titel, logo}` (logo: URL). Läuft bei jedem Seitenbau: nur Gepuffertes lesen (holen ist Sache der Quelle) |
| `daten(waggon, ansicht, seite)` | `None` | die Daten des Anbieters auf der Seite: `None` oder dict |
| `aktion(waggon, daten)` | `None` | eine Aktion auf der Seite: `(ok, text)` oder `None`, wenn sie nicht möglich ist |

Das Beispiel-Plugin zeigt eine Beispiel-Schicht (`BeispielSchicht`); seine Route `api/beispiel-schicht` ruft die Hooks
auf (Vertragstest). Welcher Anbieter welche Hooks braucht, zeigt der zweite.

## Seite

`diff_seite(…)` mit den Plätzen `h1`, `sub_vor`, `nach_sub`, `nach_h1`, `nach_commits`, `unter_commits`,
`knoepfe_mehr` (Knöpfe im Kopf, Tausch-Teil), `liste_mehr` (unter der Dateiliste), `leer`, `hilfe`. Die Frachtbriefe
setzt der Kern über den Diff.

JS: jede Datei in einer eigenen Funktion, spricht nur über `App`, Kopfkommentar „Braucht von App: …“ (`./pruefen`
prüft das Bündel je Plugin). Knöpfe aus `knoepfe_mehr` verdrahtet eine Funktion, die sich in `App.knoepfeEinrichten`
einträgt und einmal selbst läuft. Kein Kern-Skript nennt eine Funktion eines Plugins.

## Bausteine

| Baustein | Modul |
|---|---|
| `KONF`, `ORDNER`, `DATEN`, `ersetzen`, `melden`, `projektname` | `einstellungen` |
| `Fehler`, `Ungueltig`, `KennungArt`, `von_bis` (von/bis eines Projekts) | `waggon` |
| `git`, `stand_mit`, `aussen_log`, `kurzpfad`, `git_commits` | `git` |
| `akte_lesen`, `akte_bearbeiten`, `faeden_zaehlen` | `akte` |
| `seite_bauen`, `diff_seite`, `seiten_daten`, `commits_html`, `praefix_json`, `seiten_ordner`, `startseite` | `seite` |
| `Quelle`, `wagen_eintrag`, `faeden_marke`, `faeden_text` | `quellen` |
| `Frachtbrief` | `frachtbrief` |
| `Schicht` | `schicht` |
| `faden_senden` | `gespraech` |
| `route`, `Antwort`, `abgelehnt` | `server` |
| `Plugin` | `plugins` |

## Tests

Kein Teil des Vertragstests: Das Beispiel-Plugin liegt nicht unter `plugins/`, `./testen` findet seine Tests nicht.

| Datei im Plugin | läuft | Umgebung |
|---|---|---|
| `tests/test_*.py` | bei jeder Änderung im Ordner des Plugins (pre-commit), mit `--voll` alle | eigener Prozess, `MERGE_TRAIN_SKRIPT` = der Bau samt Plugin; ohne: selbst bauen (`./bauen --ziel …`). Eigene Einstellung mit `plugins = ["<name>"]`, eigene Daten (`XDG_*`), nie die des Nutzers |
| `tests/ui.py` | nur mit `--voll`, in `tests/test_ui.py` (echter Browser) | stellt `FAELLE`, `TEILE`, `NUR_TEILE` bereit (je Fall seine Teile); Helfer mit `from test_ui import …` (`Browser`, `Fall`, `seite`) und aus `werkzeug/seiten_vergleich.py` (`Server`, `bauen`, `git`) |

Attrappen (etwa eines Befehls, den das Plugin ruft) liegen in `tests/` des Plugins. `./bauen` lässt `tests/` weg.
