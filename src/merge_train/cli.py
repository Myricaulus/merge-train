"""Aufruf von der Kommandozeile."""
import argparse, os, sys
from .einstellungen import ARBEITSSTAND, BIS, KONF, KONFIG_DATEI, VON, dateiname, projektname
from .waggon import Fehler, Waggon, von_bis
from .git import ANLASS, fehlende_zweige, finde_repos, git, haupt_klon, projekt_ordner, repo_kennung, statistik
from .gitlab import ausgecheckt, mr_meta_holen, mr_vollstaendig
from .mr_ref import ist_mr_ref, mr_ref
from .quellen import offene_wagen, schluessel_von
from .zweig import klon_waggon
from .prozess import im_browser, server, server_stoppen
from .instanz import beobachten_starten, zur_instanz
from .agent_cli import agent_main

def commit_oeffnen(rev, ordner, nur_datei):
    """„merge-train --commit [REV] [ordner]“: die Änderungen eines Commits als commit:-Ansicht öffnen – auch wenn auf
    dem Branch gerade nichts zu reviewen ist. Exit 1 (Text auf stderr) ohne Git-Repo, ohne bekannten Commit oder
    ohne Waggon; der Commit selbst wird auf der Seite geprüft (außerhalb des Bereichs: nur lesen)."""
    if not ordner:
        ordner = os.getcwd()
    elif not os.path.isdir(ordner):  # im Projektordner ist „merge-train“ auch die gebaute Datei; sonst ein Name unter ~/Projects
        ordner = projekt_ordner(ordner)
    wurzel = (git(ordner, "rev-parse", "--show-toplevel", check=False) or "").strip() or None
    if not wurzel:
        sys.exit(f"merge-train: kein Git-Repo: {ordner}")
    sha = (git(wurzel, "rev-parse", "--verify", "-q", rev + "^{commit}", check=False) or "").strip()
    if not sha:
        sys.exit(f"merge-train: Commit {rev} gibt es nicht in {ordner}")
    w = klon_waggon(wurzel)  # der Branch, den der Ordner zeigt
    if w is None or w.branch == "HEAD":  # losgelöster HEAD: der Haupt-Klon zeigt, was der Ordner nicht kann
        haupt = haupt_klon(repo_kennung(wurzel))
        b = ausgecheckt(haupt) if haupt else None
        w = Waggon(repo=repo_kennung(wurzel), branch=b) if b else None
    if not w:
        sys.exit(f"merge-train: {ordner}: losgelöster HEAD und kein Haupt-Branch – einen Branch auschecken")
    return im_browser(w.url + f"?commit={sha}", nur_datei)


def main():
    ANLASS.name = ("cli " + " ".join(sys.argv[1:3]))[:32]
    if len(sys.argv) > 1 and sys.argv[1] in ("agent", "status"):  # „merge-train status“ = „merge-train agent status“
        zur_instanz(sys.argv[1:])  # läuft für dieses Repo eine --beobachten-Instanz: dort weiter
        sys.exit(agent_main(sys.argv[2:] if sys.argv[1] == "agent" else sys.argv[1:]))
    ap = argparse.ArgumentParser(prog="merge-train", description=f"merge-train: Merge-Requests {BIS} → {VON} aller Projekte, GitLab-MRs reviewen "
                                             "(„merge-train agent -h“ für Agent-Hinweise)")
    ap.add_argument("ordner", nargs="?", help="nur dieses Projekt (Ordner oder Name unter ~/Projects), ein GitLab-MR (URL, '!42', "
                                              "gruppe/projekt!42) oder die Kennung eines Waggons (repo@branch, "
                                              "<art>:<name> eines Plugins); ohne: der erste offene Waggon (erst die der "
                                              "Plugins, dann der größte Branch)")
    ap.add_argument("--mrs", action="store_true", help="GitLab-MRs zum Review (Reviewer = ich) zeigen")
    ap.add_argument("--nur-datei", action="store_true", help="nur die URL ausgeben, nicht öffnen")
    ap.add_argument("--stopp", action="store_true", help="den Server (Port aus der Einstellung) beenden; "
                                                         "mit --beobachten den dieses Repos")
    ap.add_argument("--beobachten", action="store_true",
                    help="Arbeitsverzeichnis (auch nicht Committetes) gegen HEAD bzw. --von live beobachten: eigene Instanz "
                         "mit freiem Port, Seite lädt bei Änderungen neu, endet mit dem Tab")
    ap.add_argument("--von", help="nur mit --beobachten: Vergleichsstand (Standard HEAD)")
    ap.add_argument("--commit", nargs="?", const="HEAD", metavar="REV",
                    help="die Änderungen eines Commits öffnen (nur lesen): REV ist alles, was git rev-parse als "
                         "Commit kennt (Standard HEAD), der Ordner wie sonst angegeben (Standard: aktueller "
                         "Ordner); allein stehend, nicht mit --beobachten, --mrs oder --stopp")
    ap.add_argument("--server", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--projekte", action="store_true", help=argparse.SUPPRESS)  # für die Shell-Vervollständigung
    o = ap.parse_args()
    if o.server:
        return server()
    if o.von and not o.beobachten:
        ap.error("--von gibt es nur mit --beobachten (sonst: von in der Einstellung)")
    if o.commit is not None:
        for was in ("beobachten", "mrs", "stopp"):
            if getattr(o, was):
                ap.error(f"--commit gibt es nicht mit --{was}")
        return commit_oeffnen(o.commit, o.ordner, o.nur_datei)
    if o.stopp:
        if o.beobachten:
            zur_instanz(["--stopp"], o.ordner, immer=True)
            print("merge-train: keine --beobachten-Instanz für dieses Repo"); return
        sys.exit(server_stoppen())
    if o.beobachten:
        return beobachten_starten(o.ordner, o.von, o.nur_datei)
    if o.projekte:
        if not KONF["lokal"]:
            return
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            akte = list(ex.map(statistik, finde_repos()))
        akte.sort(key=lambda w: (not w["dateien"], -(w["plus"] + w["minus"])))
        for w in akte:
            print(f'{w["p"]}\t+{w["plus"]} −{w["minus"]} · {w["dateien"]} Datei(en)' if w["dateien"] else f'{w["p"]}\taktuell')
        return
    if o.ordner and ist_mr_ref(o.ordner) and not os.path.exists(o.ordner):
        if not KONF["gitlab"]:
            sys.exit("merge-train: GitLab ist abgeschaltet (gitlab = false in der Einstellung)")
        try:  # Aufruf von Hand: MR-Daten einmal holen, die Seite selbst fragt GitLab nicht
            w, _ = mr_meta_holen(mr_vollstaendig(mr_ref(o.ordner, os.getcwd())))
        except Fehler as e:
            sys.exit(f"merge-train: {e}")
        return im_browser(w.url, o.nur_datei)
    if o.ordner and ("@" in o.ordner or ":" in o.ordner) and not os.path.exists(o.ordner):
        from . import plugins  # noqa: F401 – lädt die eingeschalteten Plugins (ihre Waggon-Arten; Fehler auf stderr)
        try:
            w = schluessel_von(o.ordner)
        except Fehler as e:
            sys.exit(f"merge-train: {e}")
        return im_browser(w.url, o.nur_datei)
    if o.mrs or (not o.ordner and not KONF["lokal"] and KONF["gitlab"]):  # „/“ zeigt erst die offenen Plugin-Waggons
        if not KONF["gitlab"]:
            sys.exit("merge-train: lokal und gitlab sind beide abgeschaltet – siehe " + KONFIG_DATEI)
        return im_browser("/mrs" if KONF["lokal"] else "/", o.nur_datei)
    if o.ordner and not KONF["lokal"]:
        sys.exit(f"merge-train: lokaler Projekt-Diff ist abgeschaltet (lokal = false in {KONFIG_DATEI}) – "
                 "MR-URL, '!42' oder --mrs angeben")
    wurzel = None
    if o.ordner:  # ohne Projekt: immer der ganze Zug
        ordner = o.ordner
        if not os.path.isdir(ordner):  # im Projektordner ist „merge-train“ auch die gebaute Datei
            ordner = projekt_ordner(o.ordner)
        wurzel = (git(ordner, "rev-parse", "--show-toplevel", check=False) or "").strip() or None
        if o.ordner and not wurzel:
            sys.exit(f"merge-train: kein Git-Repo: {o.ordner}")
    if wurzel and fehlende_zweige(wurzel):
        von, bis = von_bis(projektname(wurzel))
        sys.exit(f"merge-train: Branch {' und '.join(fehlende_zweige(wurzel))} fehlt in {wurzel} (von = {von}, bis = {bis}; "
                 "im Zug den Waggon aufklappen oder [zweige] in der Einstellung)")
    if wurzel:  # der Server baut die Seite beim Abruf (und danach die übrigen offenen im Hintergrund)
        return im_browser("/" + dateiname(projektname(wurzel)), o.nur_datei)
    from . import plugins  # noqa: F401 – lädt die eingeschalteten Plugins, ihre Waggons zählen mit
    offen = offene_wagen()
    if not offen:
        print("merge-train: nichts zu prüfen – überall ist bis auf dem Stand von von", file=sys.stderr)
        if o.nur_datei:  # wer nur die URL will, bekommt trotzdem Server und Zug (etwa nach dem Anmelden eines Waggons)
            return im_browser("/", True)
        return
    return im_browser(offen[0]["datei"], o.nur_datei)
