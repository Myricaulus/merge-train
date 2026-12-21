"""Beispiel-Plugin für den Vertragstest (tests/test_gitlab.py, Teil „plugin“): nutzt jeden Teil der Schnittstelle
(docs/plugin-schnittstelle.md) einmal. Der Test kopiert es als plugins/beispiel/ in eine Kopie von src/.

Quelle „beispiel“: ein Waggon je Eintrag der Datei aus der Einstellung [beispiel] datei (JSON-Liste aus
{name, repo, basis, stand}), Diff basis → stand im Repo. Dazu ein Frachtbrief je Waggon, eine Beispiel-Schicht, eine
Seite unter /beispiel/<name>, ein Knopf (POST api/beispiel), JS und CSS."""
import html, json, os, re, threading, time
from ...einstellungen import melden, projektname
from ...waggon import Fehler, KennungArt, von_bis
from ...git import git, stand_mit, aussen_log
from ...akte import akte_bearbeiten, akte_lesen, faeden_zaehlen
from ...seite import commits_html, diff_seite, praefix_json, seite_bauen, seiten_daten, seiten_ordner
from ...quellen import Quelle, faeden_marke, faeden_text, wagen_eintrag
from ...frachtbrief import Frachtbrief
from ...schicht import Schicht
from ...gespraech import faden_senden
from ...server import Antwort, abgelehnt, route
from .. import Plugin


class BeispielArt(KennungArt):
    praefix, titel, ordner = "beispiel:", "Beispiel", "beispiel"


ART = BeispielArt()
_PUFFER = {"eintraege": None, "nr": 0, "geholt": 0, "zeit": 0.0}  # vorher_holen füllt, wagen und seite lesen
_HOLT = threading.Lock()  # gehalten, solange ein Abruf im Hintergrund läuft
FRISCH = 1  # so viele Sekunden gilt der Puffer für zug_nr als aktuell (echte Quellen: einige Sekunden)


def eintraege_lesen():
    try:
        return json.load(open(os.path.expanduser(PLUGIN.einstellung("datei")), encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Fehler(f"Beispiel-Datei nicht lesbar: {e}")


def eintraege():
    if _PUFFER["eintraege"] is None:
        QUELLE.vorher_holen()
    return _PUFFER["eintraege"] or []


def eintrag(name):
    e = next((e for e in eintraege() if e["name"] == name), None)
    if not e:
        raise Fehler(f"Beispiel {name} gibt es nicht")
    return e


class Beispiel(Quelle):
    name, titel, art = "beispiel", "Beispiel", ART
    schaut_nach = "Beispielen"

    def an(self):
        return bool(PLUGIN.einstellung("datei"))

    def ziel(self, waggon):
        return None

    def branch(self, waggon):
        return "beispiel"

    def seite(self, waggon, ansicht=None):
        e = eintrag(waggon.name)
        refs = {"base_sha": e["basis"], "start_sha": e["basis"], "head_sha": e["stand"]}
        praefix = os.path.join(seiten_ordner(ART), f'{waggon.dateiname}-{e["stand"][:12]}-{e["basis"][:12]}')
        pfad, struktur = seite_bauen(waggon.id, e["repo"], refs, praefix, lambda *a: beispiel_html(waggon, *a), ansicht)
        if not ansicht:
            with akte_bearbeiten(waggon) as akte:
                akte["struktur"] = praefix_json(praefix)
        return pfad, struktur

    def wagen(self, akt=None):
        out = []
        for e in eintraege():
            w = ART.waggon(e["name"])
            gs, gs_neu = faeden_zaehlen(w, self.branch(w))
            n = git(e["repo"], "diff", "--numstat", e["basis"], e["stand"]).splitlines()
            out.append(wagen_eintrag(w.id, "◇ " + e["name"], "\n".join(t for t in (e["name"], faeden_text(gs, gs_neu)) if t),
                                     w.url, faeden_marke(gs_neu, "● Beispiel"), dateien=len(n), fassung=e["stand"],
                                     gs=gs, gs_neu=gs_neu))
        return out

    def veraltet(self, waggon, struktur, akte):
        try:
            return eintrag(waggon.name)["stand"] != struktur["refs"]["head_sha"]
        except Fehler:
            return True

    def vorher_holen(self):
        _PUFFER["zeit"] = time.time()
        try:
            neu = eintraege_lesen()
        except Fehler:
            return
        if neu != _PUFFER["eintraege"]:
            _PUFFER["eintraege"] = neu
            _PUFFER["nr"] += 1
        _PUFFER["geholt"] += 1
        aussen_log("beisp", PLUGIN.einstellung("datei"), "lesen", 0.0, f"{len(neu)} Einträge")

    def zug_nr(self):
        """Der Kern fragt draußen nie von selbst nach: Ist der Puffer älter als FRISCH, hier einen Abruf im Hintergrund
        anstoßen (ohne zu warten). Was er findet, zeigt die nächste Abfrage der Seite als neue Nummer."""
        if time.time() - _PUFFER["zeit"] > FRISCH and _HOLT.acquire(blocking=False):
            def holen():
                try:
                    self.vorher_holen()
                finally:
                    _HOLT.release()
            threading.Thread(target=holen, daemon=True).start()
        return _PUFFER["nr"]

    def stand_kurz(self, waggon, branch, head, wurzel):
        return f"Beispiel {waggon.name} · Stand {head[:8]} · Repo {wurzel}"

    def zeilen_stand(self, waggon, head):
        return f"den Stand {head[:8]} des Beispiels."

    def prompt(self, waggon, wurzel):
        return (f"Fragen zum Beispiel {waggon.name} (Repo {wurzel}): `merge-train agent feedback {waggon.id}`, "
                f"antworten mit `merge-train agent antworten <id> \"…\"`.")


def beispiel_html(waggon, dateien, commits, texte, struktur):
    e = html.escape
    return diff_seite(titel=f"Beispiel {e(waggon.name)}", sid=waggon.id, lesen=False,
                      daten=seiten_daten(struktur, len(dateien), projekt=waggon.id), head=struktur["refs"]["head_sha"],
                      dateien=dateien, texte=texte, commits=commits, h1=f"◇ {e(waggon.name)}", commits_titel="Commits",
                      commits_liste=commits_html(commits), sub_vor='<span class="beispiel-sub">Beispiel</span> · ',
                      knoepfe_mehr='<button id="beispiel-knopf" title="Knopf des Beispiel-Plugins">◇ Knopf</button>',
                      liste_mehr='<div class="beispiel-liste">unter der Dateiliste</div>',
                      nach_commits='<div class="beispiel-nach">nach den Commits</div>')


class BeispielBrief(Frachtbrief):
    name, titel = "beispiel", "Beispiel-Brief"

    def frachtbrief(self, waggon):
        if not ART.erkennt(waggon._asdict()):
            return None
        return {"titel": f"Brief zu {waggon.name}", "text": "Text des Briefs", "marke": "✉ Brief", "stand": "offen"}


class BeispielSchicht(Schicht):
    """Beispiel-Schicht (docs/plugin-schnittstelle.md, „Schicht“): Bildchen, Daten, Aktion – neutral, ohne Anbieter."""
    name, titel, logo = "beispiel", "Beispiel-Schicht", "beispiel.svg"

    def extern(self, waggon):
        return {"titel": self.titel, "logo": f"/logo/{self.name}.svg"}

    def daten(self, waggon, ansicht, seite):
        return {"hinweis": f"Daten zu {waggon.name}"}

    def aktion(self, waggon, daten):
        return True, "Aktion erledigt"


BEISPIEL_SCHICHT = BeispielSchicht()

QUELLE = Beispiel()


@route("GET", re.compile(r"beispiel/(.*)", re.S), mit_schluessel=False, quelle=QUELLE)
def beispiel_seite_liefern(anfrage, name):
    from ...seite import startseite
    waggon = ART.aus_kennung(ART.praefix + name)
    try:
        datei, _ = QUELLE.seite(waggon)
    except Fehler as e:
        return Antwort(200, startseite(str(e), waggon.id))
    return Antwort(200, open(datei, "rb").read())


@route("POST", "api/beispiel", waggon=True, quelle=QUELLE)
def beispiel_knopf(anfrage, waggon):
    """Knopf „◇ Knopf“: legt einen Faden mit dem Text aus der Anfrage an und sendet ihn (faden_senden, von der Seite
    anfrage.seite), zählt den Stand mit stand_mit nach und nennt bis des Projekts (von_bis). Ohne Text: abgelehnt."""
    text = str(anfrage.daten.get("text") or "").strip()
    if not text:
        return abgelehnt(400, "Text fehlt")
    e = eintrag(waggon.name)
    gesehen = stand_mit(e["repo"], e["stand"], {}, "Beispiel")  # ohne Fassungen: der Stand selbst
    ok, gesendet = faden_senden(waggon, anfrage.seite, text)
    melden(f"Beispiel {waggon.name}: Knopf")
    return {"ok": ok, "text": gesendet, "faeden": len(akte_lesen(waggon).get("kommentare") or []), "stand": gesehen,
            "bis": von_bis(projektname(e["repo"]))[1]}


@route("GET", "api/beispiel-schicht", waggon=True, quelle=QUELLE)
def beispiel_schicht(anfrage, waggon):
    """Vertragstest: die Hooks der Schicht sind aufrufbar (extern, daten, aktion)."""
    return {"an": BEISPIEL_SCHICHT.an(), "extern": BEISPIEL_SCHICHT.extern(waggon),
            "daten": BEISPIEL_SCHICHT.daten(waggon, anfrage.ansicht, anfrage.seite),
            "aktion": BEISPIEL_SCHICHT.aktion(waggon, {})}


PLUGIN = Plugin(name="beispiel", titel="Beispiel", braucht=(1, 3), einstellungen={"datei": ""}, arten=[ART],
                quellen=[QUELLE], schichten=[BEISPIEL_SCHICHT], frachtbriefe=[BeispielBrief()],
                js=["beispiel.js"], css=["beispiel.css"])
