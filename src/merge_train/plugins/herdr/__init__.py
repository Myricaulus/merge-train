"""Plugin herdr: die offenen Terminals dieser herdr-App als Waggons im Zug und als eine Website ohne Navigation
(README.md daneben). Ein Server (die Haupt-Instanz), eine Website (/herdr): links die offenen Terminals, rechts der
Diff des gewählten (Arbeitsverzeichnis gegen HEAD). Der Wechsel lädt die Seite nie neu (Teile-Tausch über api/diff,
wie web/tausch.js beim neuen Stand); alle paar Sekunden fragt die Seite api/herdr/wagen – ändert sich die fassung
des aktiven Wagens, holt sie seinen neuen Stand nach, kommt ein Terminal dazu oder fährt eines ab, rückt die Liste
nach. Die Waggons stehen außerdem im Zug des Güterbahnhofs: kommt ein Wagen mit neuer fassung dazu oder ändert sie
sich, holen offene Seiten ihn nach vorn (nachVorn)."""
import os, re
from ...quellen import Quelle, wagen_eintrag
from ...server import Antwort, route
from ...seite import startseite
from ...waggon import Fehler, KennungArt
from .. import Plugin
from . import herdr
from .seite import herdr_seite

ZUSTAND = {"working": "⚙ arbeitet", "blocked": "⚠ wartet auf dich", "done": "✓ fertig", "idle": "● untätig"}


class HerdrArt(KennungArt):
    """Ein offenes Terminal der herdr-App: Kennung „herdr:<adresse>“ (die Adresse aus hc ls, über Versionen gleich)."""
    praefix, titel, ordner = "herdr:", "herdr", "herdr"
    MUSTER = r"[\w][\w.-]*"  # Adressen wie t3, t1k


ART = HerdrArt()


class HerdrQuelle(Quelle):
    name, titel, art = "herdr", "herdr", ART
    schaut_nach = "offenen Terminals"

    def an(self):
        return herdr.befehl_da()

    def kann(self, waggon):
        return {"review": False, "fertig": False, "committen": False, "schicht": False}

    def branch(self, waggon):
        """Fäden (Gespräch, „An Agent senden“) hängen am Terminal, nicht am Branch: die Adresse ist über
        Repo-Wechsel und neue Fassungen gleich – wie „myrling“ bei myrbote."""
        return waggon.name

    def seite(self, waggon, ansicht=None):
        return herdr_seite(waggon, ART, ansicht=ansicht)

    def wagen(self, akt=None):
        return wagen_liste()

    def vorher_holen(self):
        herdr.vorholen()

    def zug_nr(self):
        return herdr.liste_nr()

    def veraltet(self, waggon, struktur, akte):
        """Hat sich das Arbeitsverzeichnis oder der Agent dieses Terminals seit dem Bau der Seite bewegt?"""
        merkmal = (akte.get("herdr") or {}).get("merkmal")
        if merkmal is None:
            return True
        t = herdr.terminal_von(waggon.name)
        if t is None:
            return False  # das Terminal ist nicht mehr offen: die Seite darf stehen
        wurzel = herdr.repo_wurzel(t.get("cwd") or "")
        if not wurzel:
            return False
        return herdr.fingerabdruck(wurzel, t) != merkmal


QUELLE = HerdrQuelle()


def wagen_liste():
    """Ein Wagen je offenem Terminal: Repo und Branch aus seinem Ordner, Zahlen aus dem Arbeitsverzeichnis gegen
    HEAD, fassung = Fingerabdruck (Head, Arbeitsverzeichnis, Agent-Zustand). Ein Terminal, dessen Repo sich nicht
    lesen lässt (kein Commit, defekt), wird zum „fehlt"-Wagen und bringt die ganze Liste nicht um."""
    try:
        liste = herdr.jetzt()
    except Fehler as e:
        return [wagen_eintrag("herdr:", "herdr", str(e), "/herdr", "⚠ Fehler", zeile2="hc ls --json scheitert",
                              status="fehlt", quelle="herdr")]
    wagen = []
    for t in liste:
        adresse = str(t.get("address") or "")
        try:
            waggon = ART.waggon(adresse)
        except Fehler:
            continue  # eine Adresse, die nicht ins Muster passt, wird kein Wagen
        try:
            wagen.append(wagen_fuer(waggon, t))
        except Fehler as e:
            wagen.append(wagen_eintrag(waggon.id, f"🖥 {adresse}", str(e), waggon.url, "⚠ Fehler", status="fehlt",
                                       fassung=herdr.fingerabdruck(None, t), quelle="herdr"))
    return wagen


def wagen_fuer(waggon, t):
    """Der Wagen eines Terminals; Fehler, wenn sein Ordner kein lesbares Repo hat (dann markiert es der Aufrufer)."""
    cwd = str(t.get("cwd") or "")
    wurzel = herdr.repo_wurzel(cwd)
    zustand = ZUSTAND.get(str(t.get("status") or ""), "")
    agent = str(t.get("agent") or "")
    if not wurzel:
        return wagen_eintrag(waggon.id, f"🖥 {waggon.name}", f"Kein Git-Repo: {cwd or '(kein Ordner)'}",
                             waggon.url, "⚠ kein Repo", status="fehlt",
                             fassung=herdr.fingerabdruck(None, t), quelle="herdr")
    head, status = herdr.stand(wurzel)
    plus, minus, dateien = herdr.zahlen(wurzel, head, status)
    repo = os.path.basename(wurzel)
    marke = zustand or ("" if not dateien else "● geändert")
    titel = "\n".join(x for x in (
        f"{repo}: {herdr.zweig_von(wurzel, head)}",
        f"Agent {agent}" + (f" · {zustand}" if zustand else "") if agent else "",
        f"Ordner {cwd}",
    ) if x)
    return wagen_eintrag(waggon.id, f"🖥 {waggon.name} · {repo}", titel, waggon.url, marke,
                         zeile2=None if not dateien else
                         (f"+{plus} −{minus}" if plus + minus else f"{dateien} Datei(en)"),
                         plus=plus, minus=minus, dateien=dateien,
                         status="leer" if not dateien else "offen",
                         fassung=herdr.fingerabdruck(wurzel, t, head, status), quelle="herdr")


@route("GET", "herdr", mit_schluessel=False, quelle=QUELLE)
def herdr_view(anfrage):
    """Die eine Website der herdr-App (/herdr): die Seite des ersten Terminals mit einem Repo (oder von ?t=<adresse>).
    herdr.js wechselt von da an innerhalb der Seite (Teile-Tausch über api/diff); die Seite lädt nie neu."""
    try:
        liste = herdr.jetzt()
    except Fehler as e:
        return Antwort(200, startseite(str(e)))
    if not liste:
        return Antwort(200, startseite("Kein Terminal ist offen – die herdr-App hat keine Terminals."))
    name = str(anfrage.daten.get("t") or "")
    kandidaten = [x for x in liste if name and str(x.get("address") or "") == name] or liste
    for t in kandidaten:  # das erste Terminal, dessen Seite sich bauen lässt (ein Terminal ohne Repo scheitert schnell)
        try:
            waggon = ART.waggon(str(t.get("address") or ""))
            datei, _ = QUELLE.seite(waggon)
        except Fehler:
            continue
        return Antwort(200, open(datei, "rb").read())
    return Antwort(200, startseite("Kein offenes Terminal hat ein Git-Repo, das sich zeigen lässt."))


@route("GET", re.compile(r"herdr/(.*)", re.S), mit_schluessel=False, quelle=QUELLE)
def herdr_waggon_seite(anfrage, wo):
    """Seite eines Terminals (herdr/<adresse>); steht das Terminal nicht mehr da: Güterbahnhof mit dem Grund."""
    try:
        waggon = ART.aus_kennung(ART.praefix + wo)
        datei, _ = QUELLE.seite(waggon)
    except Fehler as e:
        return Antwort(200, startseite(str(e)))
    return Antwort(200, open(datei, "rb").read())


@route("GET", "api/herdr/wagen", mit_schluessel=False, quelle=QUELLE)
def api_herdr_wagen(anfrage):
    """Die Wagen der offenen Terminals für die Liste in /herdr (alle paar Sekunden; kein Neuladen)."""
    return {"ok": True, "nr": herdr.liste_nr(), "wagen": wagen_liste()}


PLUGIN = Plugin(name="herdr", titel="herdr", braucht=(1, 2), arten=[ART], quellen=[QUELLE],
                js=["herdr.js"], css=["herdr.css"])