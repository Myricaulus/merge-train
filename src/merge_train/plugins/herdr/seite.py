"""Seite eines herdr-Terminals: das Arbeitsverzeichnis (auch nicht Committetes) gegen HEAD – derselbe Diff-Bau wie
bei den Branches (seite_bauen, diff_seite), nur dass der Bis-Stand das Arbeitsverzeichnis ist (git.arbeitsstand)
und es keine Commits gibt. Die Akte merkt den Fingerabdruck (veraltet) und das Repo."""
import html, os
from ...akte import akte_bearbeiten
from ...git import arbeitsstand, git, kurzpfad
from ...seite import diff_seite, praefix_json, seiten_daten, seiten_ordner, seite_bauen
from ...waggon import Fehler
from . import herdr


def herdr_seite(waggon, art, ansicht=None):
    """(html-pfad, struktur) des Terminals waggon.name; Fehler, wenn es nicht offen ist oder kein Repo hat."""
    t = herdr.terminal_von(waggon.name)
    if t is None:
        raise Fehler(f"Terminal {waggon.name} ist nicht offen")
    wurzel = herdr.repo_wurzel(t.get("cwd") or "")
    if not wurzel:
        raise Fehler(f"Kein Git-Repo: {t.get('cwd') or '(kein Ordner)'}")
    head = git(wurzel, "rev-parse", "HEAD").strip()
    arbeit = arbeitsstand(wurzel)
    refs = {"base_sha": head, "start_sha": head, "head_sha": arbeit}
    praefix = os.path.join(seiten_ordner(art), f"{waggon.dateiname}-{head[:12]}-{arbeit[:12]}")
    pfad, struktur = seite_bauen(waggon.id, wurzel, refs, praefix, lambda *a: herdr_html(waggon, t, *a), ansicht, commits=[])
    if not ansicht:
        with akte_bearbeiten(waggon) as akte:
            akte["struktur"] = praefix_json(praefix)
            akte["herdr"] = {"merkmal": herdr.fingerabdruck(wurzel, t, head), "adresse": waggon.name, "repo": wurzel}
    return pfad, struktur


def herdr_html(waggon, t, dateien, commits, texte, struktur):
    head = struktur["refs"]["head_sha"]
    ordner = struktur["ordner"]
    repo = os.path.basename(ordner)
    daten = seiten_daten(struktur, len(dateien), projekt=waggon.id)
    leer = '<div class="leer">Keine Änderungen im Arbeitsverzeichnis – dieser Waggon ist leer.</div>' if not dateien else ""
    hilfe = ('<div class="hilfe">Arbeitsverzeichnis gegen HEAD · <kbd>t</kbd> Terminals ein/aus'
             '<br><kbd>j</kbd>/<kbd>k</kbd> Datei · <kbd>i</kbd> inline · <kbd>m</kbd> Vorschau · <kbd>z</kbd> zu/auf</div>')
    return diff_seite(titel=f"{repo} · {waggon.name}", sid=waggon.id, lesen=True, daten=daten, head=head,
                      dateien=dateien, texte=texte, commits=[],
                      h1=f"{html.escape(repo)} · {html.escape(herdr.zweig_von(ordner, head))}",
                      commits_titel="Commits", commits_liste="", hilfe=hilfe, leer=leer,
                      sub_vor="Arbeitsverzeichnis gegen HEAD · ",
                      nach_sub=(f'\n<span class="sub quelle-ok" title="Aus dem Arbeitsverzeichnis dieses Terminals">'
                                f'· {html.escape(kurzpfad(ordner))}</span>'),
                      knoepfe_mehr='<button id="herdr-spalte-knopf" title="Die linke Spalte mit den Terminals '
                                   'einklappen – der Diff bekommt den Platz (Taste t)">⇤ Spalte</button>')