"""Die Quellen der Waggons – Branches (in den Klonen, mit GitLab als Schicht: docs/branch-waggon.md) und die der Plugins
(plugins/) – und was sie können."""
import hashlib, json, os, re, shutil, shlex, subprocess
from datetime import datetime
from .einstellungen import ARBEITSSTAND, KONF, RUNDE, SPERRE, dateiname, jetzt, melden, projektname
from .waggon import BRANCH_ART, Fehler, Ungueltig, Waggon, branch_zerlegen, remote_zerlegen, ticket_felder, fertig_moeglich, von_bis, zweige_gewaehlt, zweige_standard
from .git import (STAND_TEXT, branch_pushen, branch_von, diff_statistik, fehlende_zweige, finde_repos, finde_repos_vergessen,
                  git, git_oder_fehler, haupt_klon, kurzpfad, ohne_basis, projekt_wurzel, repo_kennung, stand_zu_gitlab,
                  statistik, wip_name, wip_sha, worktrees)
from .akte import (akte_bearbeiten, akte_lesen, akten_sperre, ausstehend, diskussionen_stand, faeden_archivieren,
                   faeden_zaehlen, in_gitlab, notizen_von_anderen, projekt_akte_bearbeiten, review_kommentare, struktur_laden, zeitpunkt,
                   zweig_ordner)
from .gitlab import (MR_DETAILS, MR_LISTE, ausgecheckt, eigener_mr, gitlab_klon, liste_waggon, mr_anlegen, mr_index, mr_liste, mr_ref,
                     mr_uebernehmen, mr_von, mr_waggon, mrs_zum_branch)
from .zweig import branch_refs, gemerkte_klone, projekt_von, projekt_waggon, wagen_ort
from .abhaken import abhaken, haken_weg, teil_abgeben
from .seite import branch_seite
from .beobachter import repo_bewegt
from .frachtbrief import FRACHTBRIEFE, frachtbrief_wagen, frachtbriefe

def runde_laden():
    try:
        with open(RUNDE) as f:
            r = json.load(f)
    except (FileNotFoundError, ValueError):
        r = {}
    heute = datetime.now().strftime("%Y-%m-%d")
    return {p: w for p, w in r.items() if w.get("tag") == heute}


def abgabe_pruefen(projekt, sha):
    """Für „fertig“ und „abgeben“: (Klon, von, bis), sonst Fehler mit dem Grund."""
    repos = {projektname(r): r for r in finde_repos()}
    if projekt not in repos:
        raise Fehler(f"Unbekanntes Projekt: {projekt}")
    wurzel = repos[projekt]
    if not re.fullmatch(r"[0-9a-f]{40}", sha or "") or git(wurzel, "cat-file", "-t", sha, check=False) != "commit\n":
        raise Fehler("Abgelehnt: unbekannter Stand.")
    von, bis = von_bis(projekt)
    if not fertig_moeglich(projekt):
        raise Fehler(f"„fertig“ geht nur mit lokalen Branches (von = {von}, bis = {bis}).")
    if git(wurzel, "merge-base", "--is-ancestor", von, sha, check=False) is None:
        raise Fehler(f"{projekt}: {von} ist nicht Vorgänger des gesehenen Stands – nichts geändert.")
    return wurzel, von, bis


def runde_eintragen(projekt, eintrag, status):
    """Waggon für heute in RUNDE vermerken (fertig bzw. abgegeben: zählt für die Abfahrt)."""
    with SPERRE:
        r = runde_laden()
        r[projekt] = dict(eintrag, p=projekt, datei=dateiname(projekt), status=status, tag=datetime.now().strftime("%Y-%m-%d"))
        with open(RUNDE, "w") as f:
            json.dump(r, f, ensure_ascii=False, indent=1)


def abgeben(projekt, sha, struktur):
    """Teilabgabe: die abgehakten Dateien auf <von>-wip (abhaken.teil_abgeben). Sind damit alle gesehen (gleicher Baum
    wie der gesehene Stand), wie „fertig“. Rückgabe (ok, text)."""
    try:
        wurzel, von, bis = abgabe_pruefen(projekt, sha)
    except Fehler as e:
        return False, str(e)
    if struktur["refs"]["head_sha"] != sha:
        return False, f"{projekt}: Die Seite zeigt einen älteren Stand – neu laden."
    waggon = projekt_waggon(wurzel)
    pfade = abhaken(waggon, struktur)["abgehakt"]
    if not pfade:
        return False, "Noch keine Datei abgehakt – nichts abzugeben."
    _, gleich = teil_abgeben(struktur, von, set(pfade))
    if gleich:
        return fertig(projekt, sha)
    with akte_bearbeiten(waggon) as a:
        haken_weg(a)
    runde_eintragen(projekt, statistik(wurzel, von, sha), "abgegeben")
    text = f"{projekt}: {len(pfade)} von {len(struktur['dateien'])} Datei(en) abgegeben → {wip_name(von)}"
    melden(text)
    return True, text


def fertig(projekt, sha):
    """von des Projekts auf den gesehenen Stand setzen (den Schlüssel prüft der Server), den Teilstand <von>-wip
    löschen. Rückgabe (ok, text)."""
    try:
        wurzel, von, bis = abgabe_pruefen(projekt, sha)
    except Fehler as e:
        return False, str(e)
    alt = git(wurzel, "rev-parse", von).strip()
    log = git(wurzel, "log", "--format=%B", f"{von}..{sha}")
    schliesst = sorted(set(re.findall(r"closes\s+todo:([\w.-]+)", log, flags=re.I)))
    # git push . statt branch -f: nur Fast-Forward, und der pre-push-Hook des Repos läuft (merge-train: ./testen,
    # bis ~20 s). Zuerst, damit ein Fehlschlag nichts verändert hat.
    try:
        git_oder_fehler(wurzel, "push", "-q", ".", f"{sha}:refs/heads/{von}", rest=1500)  # Hook-Ausgabe mitnehmen
    except Fehler as e:
        return False, f"{projekt}: {von} nicht gesetzt – {e}"
    if wip_sha(wurzel, von):  # vor statistik: die zählt sonst nur den Rest nach dem Teilstand
        git(wurzel, "branch", "-D", wip_name(von))
    akte = statistik(wurzel, alt, sha)
    waggon = projekt_waggon(wurzel)
    with akte_bearbeiten(waggon) as a:
        haken_weg(a)
    faeden_archivieren(waggon, waggon.branch)
    runde_eintragen(projekt, akte, "fertig")
    erledigt = []
    for t in schliesst:
        ok = subprocess.run(["todo", "erledigt", t, "-n", f"Merge-Request {projekt} angenommen ({sha[:8]})"],
                            cwd=wurzel, capture_output=True).returncode == 0
        erledigt.append(t + ("" if ok else " (Fehler)"))
    rest = git(wurzel, "rev-list", "--count", f"{sha}..{bis}").strip()
    text = (f"{projekt}: {von} → {sha[:8]}" + (f"\ntodos erledigt: {', '.join(erledigt)}" if erledigt else "")
            + (f"\nAchtung: {bis} hat {rest} neuere Commit(s)" if rest != "0" else ""))
    melden(text)
    return True, text


def projekt_einstellung(projekt):
    """Für den aufgeklappten Waggon: Projektinfos, von/bis (gewählt bzw. Standard) und die Branches zur Auswahl."""
    wurzel = projekt_wurzel(projekt)
    von, bis = von_bis(projekt)
    std_von, std_bis = zweige_standard(projekt)
    refs = (git(wurzel, "for-each-ref", "--sort=-committerdate", "--format=%(refname)", "refs/heads", "refs/remotes",
                check=False) or "").split()
    lokal = [r[len("refs/heads/"):] for r in refs if r.startswith("refs/heads/")]
    remote = [r[len("refs/remotes/"):] for r in refs if r.startswith("refs/remotes/") and not r.endswith("/HEAD")]
    fehlt = fehlende_zweige(wurzel)
    basislos = not fehlt and ohne_basis(wurzel)
    info = {"p": projekt, "ordner": kurzpfad(wurzel), "von": von, "bis": bis, "standard": {"von": std_von, "bis": std_bis},
            "gewaehlt": bool(zweige_gewaehlt(projekt)), "lokal": lokal, "remote": remote, "fehlt": fehlt,
            "ohne_basis": basislos, "ausgecheckt": (git(wurzel, "symbolic-ref", "--short", "-q", "HEAD", check=False) or "").strip() or "(losgelöst)",
            "origin": (git(wurzel, "remote", "get-url", "origin", check=False) or "").strip(),
            "fertig": fertig_moeglich(projekt), "arbeitsstand": ARBEITSSTAND}
    if not fehlt and not basislos:
        st = statistik(wurzel)
        info.update({k: st[k] for k in ("plus", "minus", "dateien", "commits")})
        letzter = (git(wurzel, "log", "-1", "--format=%h%x1f%cd%x1f%s", "--date=format:%d.%m. %H:%M",
                       "HEAD" if bis == ARBEITSSTAND else bis, check=False) or "").strip()
        if letzter:
            info["letzter"] = dict(zip(("sha", "zeit", "betreff"), letzter.split("\x1f", 2)))
    return info


def projekt_einstellen(projekt, von, bis):
    """von/bis eines lokalen Projekts auf der Seite wählen (in der Akte); gleich dem Standard bzw. leer = Standard."""
    wurzel = projekt_wurzel(projekt)
    std = zweige_standard(projekt)
    von, bis = (von or std[0]).strip(), (bis or std[1]).strip()
    fehlt = fehlende_zweige(wurzel, von, bis)
    if fehlt:
        return False, f"{projekt}: {', '.join(fehlt)} gibt es im Klon nicht"
    with projekt_akte_bearbeiten(projekt) as akte:
        if (von, bis) == std:
            akte.pop("zweige", None)
        else:
            akte["zweige"] = {"von": von, "bis": bis}
    finde_repos_vergessen()
    return True, f"{projekt}: {bis} → {von}" + (" (Standard)" if (von, bis) == std else "")


def wagen_eintrag(p, name, titel, datei, marke, *, zeile2=None, plus=0, minus=0, dateien=0, status="offen", fassung=None,
                  **mehr):
    """Ein Wagen im Zug, mit optionaler Anzeige der Quelle. fassung: Kennzeichen des Stands, den eine Quelle von außen
    angemeldet bekommt (etwa ein Hash); kommt ein offener Wagen mit fassung neu dazu oder ändert sie sich, holt eine
    offene Seite ihn nach vorn (nachVorn in web/zug.js). Branches setzen keine: ihre Commits holt niemand nach vorn."""
    return {"p": p, "name": name, "titel": titel, "zeile2": zeile2, "datei": datei, "plus": plus, "minus": minus,
            "dateien": dateien, "commits": 0, "todos": [], "status": status, "marke": marke, "fassung": fassung, **mehr}


def faeden_marke(gs_neu, sonst):
    """Marke am Wagen: neue Antworten des Agenten gehen vor."""
    return f"💬 {gs_neu} neu" if gs_neu else sonst


def faeden_text(gs, gs_neu):
    """Zeile im Titel des Wagens: Fäden, davon neu."""
    return f"{gs} Faden/Fäden" + (f" ({gs_neu} neu)" if gs_neu else "") if gs else ""


# Abstellgleis (docs/glossar.md): ein abgestellter Wagen fehlt im Zug, bis sich von außen etwas an ihm ändert. Die Akte
# merkt sich beim Abstellen den Fingerabdruck seines Stands von außen (Feld „fingerabdruck“ am Wagen: Branch-Stand,
# MR-Stand und Beiträge anderer, bei Plugins die fassung; dazu die Nachrichten des Agenten in den Fäden). Was der Nutzer
# auf der Seite tut (abhaken, eigene Kommentare, gelesene Antworten), zählt nicht hinein.

def fingerabdruck(*teile):
    """Kurzer Fingerabdruck aus den Teilen eines Stands von außen (None = keiner)."""
    if all(t is None for t in teile):
        return None
    return hashlib.sha1("|".join(map(str, teile)).encode()).hexdigest()[:12]


def branch_fingerabdruck(akte, zahlen, mr):
    """Stand von außen eines Branch-Wagens: lokal der Stand von bis und seine Zahlen (auch der Arbeitsstand ändert sie),
    mit MR-Schicht der Stand in GitLab (Push, state) und die Zahl der Beiträge anderer in den Diskussionen."""
    if mr:
        meta = akte.get("meta") or {}
        return fingerabdruck(zahlen.get("sha"), meta.get("sha"), meta.get("state"),
                             len(notizen_von_anderen(akte, akte.get("ich_id"))))
    return fingerabdruck(zahlen.get("sha"), zahlen.get("plus"), zahlen.get("minus"), zahlen.get("dateien"))


def agent_nachrichten(akte):
    """Nachrichten des Agenten in allen Fäden der Akte (auch archivierten): wächst nur, wenn der Agent schreibt."""
    return sum(1 for k in akte.get("kommentare") or [] for n in k.get("nachrichten") or [] if n.get("von") != "ich")


ANKUNFT_S = 600  # so lange zeigt der Zug, dass ein Wagen von selbst angekuppelt hat (die Seite meldet es je Ankunft einmal)


def gleis_namen(w, waggon):
    """repo (Ordnername) und branch eines Wagens auf dem Abstellgleis, für Suche und Filter der Leiste."""
    w["repo"], w["branch"] = (waggon.repo or "").rsplit("/", 1)[-1], waggon.branch


def abgestellt_setzen(w, zeit, waggon):
    """Wagen als abgestellt kennzeichnen: Zeit des Abstellens, dazu gleis_namen."""
    w["abgestellt"] = zeit
    gleis_namen(w, waggon)


def abstell_stand(w, akte, waggon):
    """Wagen gegen das Abstellgleis prüfen: abgestellt und von außen unverändert → w["abgestellt"] (Zeit des Abstellens,
    dazu w["repo"] und w["branch"] für Suche und Filter der Leiste am Auge); hat sich etwas
    geändert, kuppelt er an (in der Akte „angekuppelt“ mit Zeit statt „abgestellt“). Eine Ankunft der letzten
    ANKUNFT_S Sekunden steht als w["angekuppelt"] (Zeit) am Wagen. Setzt w["fingerabdruck"] (der Quelle, sonst die
    fassung) samt Nachrichten des Agenten. Abgestellt, als nur die MR-Liste den MR kannte (liste_fingerabdruck), und mit
    den MR-Daten noch derselbe Push: bleibt abgestellt, ab jetzt mit dem vollen Fingerabdruck. Nach der Abfahrt
    abgestellt (Grund „abgegeben“, abfahrt_abstellen): auch w["abgegeben"]. Ein leerer Wagen (Projekt ohne Änderungen)
    steht ohnehin auf dem Abstellgleis: nur gleis_namen; ein Abstellen in seiner Akte bleibt stehen, bis er wieder
    Änderungen hat. waggon: der der Akte."""
    eigen = w.get("fingerabdruck") if w.get("fingerabdruck") is not None else w.get("fassung")
    nachrichten = agent_nachrichten(akte)
    w["fingerabdruck"] = fingerabdruck(eigen, nachrichten)
    if w.get("status") == "leer":
        gleis_namen(w, waggon)
        return
    ab, ankunft = akte.get("abgestellt"), akte.get("angekuppelt")
    sha = not w.get("ohne_daten") and akte.get("gitlab") and (akte.get("meta") or {}).get("sha")
    if ab and sha and ab.get("fingerabdruck") == fingerabdruck(liste_fingerabdruck(sha), nachrichten):
        with akte_bearbeiten(waggon) as a:
            if a.get("abgestellt") == ab:
                a["abgestellt"] = ab = dict(ab, fingerabdruck=w["fingerabdruck"])
    if ab and ab.get("fingerabdruck") == w["fingerabdruck"]:
        abgestellt_setzen(w, ab.get("zeit") or True, waggon)
        if ab.get("grund") == "abgegeben":
            w["abgegeben"] = True
        return
    if ab:
        ankunft = jetzt()
        with akte_bearbeiten(waggon) as a:
            if a.get("abgestellt") == ab:
                del a["abgestellt"]
                a["angekuppelt"] = ankunft
    t = ankunft and zeitpunkt(ankunft)
    if t and (datetime.now().astimezone() - t).total_seconds() < ANKUNFT_S:
        w["angekuppelt"] = ankunft


def abstellen(waggon, fingerabdruck_jetzt, grund=None):
    """Wagen aufs Abstellgleis: mit dem Fingerabdruck, den die Seite zuletzt bekam (was der Nutzer gesehen hat). Gibt die
    Zeit des Abstellens zurück. grund „abgegeben“ oder „fertig“: nach der Abfahrt (abfahrt_abstellen), merkt den Tag
    als „abgefahren“."""
    if not isinstance(fingerabdruck_jetzt, str) or not re.fullmatch(r"[0-9a-f]{12}", fingerabdruck_jetzt):
        raise Ungueltig("Fingerabdruck fehlt – Seite neu laden")
    with akte_bearbeiten(waggon) as akte:
        zeit = jetzt()
        akte["abgestellt"] = dict({"fingerabdruck": fingerabdruck_jetzt, "zeit": zeit}, **({"grund": grund} if grund else {}))
        akte.pop("angekuppelt", None)
        if grund in ("abgegeben", "fertig"):
            akte["abgefahren"] = zeit[:10]
    return zeit


def abfahrt_abstellen(wagen):
    """Nach der Abfahrt fahren die abgegebenen und die fertigen Wagen aufs Abstellgleis (Grund „abgegeben“ bzw.
    „fertig“), der Zug ist danach leer. Abgefahren ist der Zug, wenn kein offener Wagen mehr da ist, der weder abgegeben
    noch abgestellt ist (wie naechsterWagen in zug.js). Je Waggon einmal am Tag (Akte „abgefahren“): wer einen wieder
    ankuppelt, behält ihn heute im Zug."""
    if any(w.get("status") == "offen" and not w.get("abgegeben") and not w.get("abgestellt") for w in wagen):
        return
    heute = jetzt()[:10]
    for w in wagen:
        grund = "abgegeben" if w.get("abgegeben") else "fertig" if w.get("status") == "fertig" else None
        waggon = grund and not w.get("abgestellt") and w.get("fingerabdruck") and akten_waggon(w)
        if waggon and akte_lesen(waggon).get("abgefahren") != heute:
            abgestellt_setzen(w, abstellen(waggon, w["fingerabdruck"], grund), waggon)


def ankuppeln(waggon):
    """Wagen vom Abstellgleis wieder in den Zug."""
    with akte_bearbeiten(waggon) as akte:
        akte.pop("abgestellt", None)


# Stand eines MR in GitLab (meta.state), der den Wagen beendet: er bleibt stehen (der Klon steht ja auf dem Branch), aber
# fertig und gekennzeichnet. Ohne state (MR-Daten von früher) ist er unbekannt, nicht offen: „↻ MRs“ holt ihn (mrs_nachholen).
MR_ENDE = {"merged": ("✓ gemergt", "MR gemergt – auf {ziel} wechseln?"), "closed": ("✗ geschlossen", "MR geschlossen")}


def mr_offen(akte):
    """Ist der MR der Akte in GitLab offen? Nur ein geholtes state „opened“ zählt."""
    return (akte.get("meta") or {}).get("state") == "opened"


def mit_bericht(akte):
    """Hat der MR eine angemeldete Review-JSON (agent zeigen), die es noch gibt, und ist nicht als beendet bekannt? Dann
    fährt er im Zug, auch wenn ich dort nicht Reviewer bin (er also nicht in der MR-Liste steht)."""
    return ((akte.get("meta") or {}).get("state") not in MR_ENDE
            and any(os.path.exists(p) for p in akte.get("hinweis_dateien") or []))


def mrs_nachholen():
    """MRs der Projekt-Waggons und MRs mit Review-Bericht (mit_bericht), deren Stand nicht als beendet bekannt ist:
    „↻ MRs“ holt ihre MR-Daten mit, auch wenn sie nicht (mehr) in der MR-Liste stehen – so erfährt der Zug, dass ein MR
    gemergt oder geschlossen ist."""
    if not KONF["gitlab"]:
        return []
    akten = [akte_lesen(projekt_waggon(wurzel)) for wurzel in (finde_repos(alle=True) if KONF["lokal"] else ())]
    akten = [a for a in akten if (a.get("meta") or {}).get("state") not in MR_ENDE]
    akten += [a for a in map(akte_lesen, (w for _, w in mr_index().values())) if mit_bericht(a)]
    return list(dict.fromkeys(mr for mr in map(mr_von, akten) if mr))


def mr_wagen_fuer(w, akte, titel, rollen=()):
    """Anzeige der MR-Schicht: Marke und Titel aus Diskussionen, Kommentaren und Fäden; ein
    gemergter oder geschlossener MR (MR_ENDE) ist fertig und sagt es."""
    mr = mr_von(akte)
    meta = akte.get("meta") or {}
    ende = MR_ENDE.get(meta.get("state"))
    n = sum(1 for k in review_kommentare(akte) if not k.get("geloescht"))
    gs, gs_neu = faeden_zaehlen(w, w.branch)
    ds = diskussionen_stand(akte)
    gesendet = in_gitlab(akte)
    # fertig: abgeschlossen oder Diskussionen da und nichts mehr bei mir – kein Entwurf (lokal oder in GitLab),
    # keine Diskussion, in der ich dran bin (Stände: docs/funktionen.md)
    fertig = (bool(akte.get("abgeschlossen") or akte.get("diskussionen")) and not ausstehend(akte) and not gesendet
              and not (ds["dran"] or ds["entwurf"] or ds["gitlab_entwurf"]))
    haupt = haupt_klon(w.repo, gemerkte_klone(akte))
    aus = bool(haupt and ausgecheckt(haupt) == w.branch)
    eigen = eigener_mr(w, akte)
    kurz = mr.projekt.rsplit("/", 1)[-1]
    marke = faeden_marke(gs_neu, f"● {ds['dran']} dran" if ds["dran"] else (
        "✓ in GitLab" if akte.get("abgeschlossen") else "✓ erledigt") if fertig else f"● {n} Komm." if n else "● offen")
    if ende:
        marke = faeden_marke(gs_neu, ende[0])
    stand = " · ".join(t for t in (
        ende[1].format(ziel=meta.get("target_branch") or "main") if ende else
        "" if meta.get("state") else "MR-Stand unbekannt – „↻ MRs“ holt ihn",
        ", ".join({"reviewer": "Reviewer", "author": "Autor", "assignee": "zugewiesen", "bericht": "Review-Bericht (agent zeigen)"}
                  .get(r, r) for r in rollen),
        ("eigener MR" if eigen else "") + (", " if eigen and aus else "")
        + (f"{w.branch} im Haupt-Klon ausgecheckt" if aus else ""),
        f"{ds['dran']} Diskussion(en): du bist dran" if ds["dran"] else "",
        f"{ds['wartet']} wartet auf andere" if ds["wartet"] else "",
        f"{ds['erledigt']} erledigt" if ds["erledigt"] else "",
        f"{gesendet} Entwurf/Entwürfe in GitLab" if gesendet else "",
        f"{n} eigene Kommentare" if n else "", faeden_text(gs, gs_neu)) if t)
    return wagen_eintrag(w.id, f'!{mr.iid} {kurz}',
                        f'{mr.name}: {titel}' + (f"\n{stand}" if stand else ""), w.url, marke, zeile2=titel,
                        status="fertig" if (fertig or ende) and not gs_neu else "offen", quelle="gitlab")


def branch_wagen_fuer(w, akte, wurzel, runde, liste):
    """Ein Branch-Wagen aus denselben Refs wie seine Seite. Ohne lokale MR-Refs zählt ersatzweise die MR-Liste."""
    mr = KONF["gitlab"] and mr_von(akte)
    if not (mr or wurzel):
        return None
    titel, aenderungen, rollen = liste
    projekt = projektname(wurzel) if wurzel else None
    try:
        klon, refs = branch_refs(w, akte, holen=False)
        basis, head = refs["base_sha"], refs["head_sha"]
        zahlen = diff_statistik(klon, basis, head, basis, refs.get("commit_sha", head) if mr else head)
    except Fehler as e:
        if mr:
            zahlen = {"dateien": aenderungen or 0}
        else:
            von, bis = von_bis(projekt)
            ohne = not fehlende_zweige(wurzel) and ohne_basis(wurzel)
            grund = f"{bis} und {von} haben keinen gemeinsamen Vorgänger (Rebase?)" if ohne else str(e)
            return wagen_eintrag(w.id, None, f"{grund} – ▾ zum Einstellen", w.url,
                                 "⚠ keine Basis" if ohne else "⚠ fehlt", zeile2=f"{bis} → {von}",
                                 status="fehlt", projekt=projekt, quelle="lokal", sha="",
                                 fingerabdruck=fingerabdruck(grund, bis, von))
    if mr:
        wagen = mr_wagen_fuer(w, akte, titel or (akte.get("meta") or {}).get("title", ""), rollen)
    else:
        gs, gs_neu = faeden_zaehlen(w, w.branch)
        wagen = wagen_eintrag(w.id, None, None, w.url, None, quelle="lokal", gs=gs, gs_neu=gs_neu)
        if not zahlen["dateien"] and runde:
            zahlen = {k: runde[k] for k in ("plus", "minus", "dateien", "commits", "todos", "sha")}
            wagen["status"] = "fertig"
        elif not zahlen["dateien"]:  # Projekt ohne Änderungen: steht nur auf dem Abstellgleis (abstell_stand)
            wagen.update(status="leer", zeile2="ohne Änderungen")
    if projekt:
        wagen["projekt"] = projekt
        if wagen["status"] == "offen" and runde.get("status") == "abgegeben":
            wagen["abgegeben"] = True
    return dict(wagen, **zahlen, fingerabdruck=branch_fingerabdruck(akte, zahlen, mr))


def liste_fingerabdruck(sha):
    """Stand von außen eines MR, den nur die MR-Liste kennt (ohne MR-Daten): sein Push (sha). abstell_stand erkennt ihn
    wieder, wenn die MR-Daten da sind."""
    return fingerabdruck("liste", sha) if sha else None


def branch_wagen(akt=None):
    """Der Zug der Branches: je Projekt-Ordner der Branch, den es zeigt; je MR aus der MR-Liste sein Branch – ein Wagen je
    Kennung, mit MR-Schicht als MR-Wagen. Branches mit MR-Schicht, die ein Projekt zeigt oder die im Haupt-Klon
    ausgecheckt sind oder einen Review-Bericht haben (mit_bericht), stehen auch ohne Eintrag in der MR-Liste da. MRs der Liste ohne MR-Daten: ein Wagen, der die Seite
    zum Holen öffnet (ohne_daten); kennt die Liste seinen Branch (liste_waggon) und steht der nicht schon im Zug, trägt er
    ihn als quell_branch: dessen Akte hält sein Abstellgleis."""
    from concurrent.futures import ThreadPoolExecutor
    try:  # akt auch als Abkürzung (MR-Kennung, projekt:<name>)
        akt = Waggon.aus_id(akt).id if akt else None
    except Fehler:
        akt = None
    projekte = {}
    f = ZUG_FORTSCHRITT  # Fortschritt für das Lade-Icon der Seite (unten bei vorher_holen), zählt nur, wenn ein Build läuft
    if KONF["lokal"]:
        wurzeln = list(finde_repos(alle=True))
        if f["laeuft"]:
            f.update(phase="liest Repos", done=0, total=max(1, len(wurzeln)))
        for i, wurzel in enumerate(wurzeln):
            zweige_aufraeumen(wurzel)
            w = projekt_waggon(wurzel)
            if w not in projekte or haupt_klon(w.repo) == os.path.realpath(wurzel):
                projekte[w] = wurzel
            if f["laeuft"]:
                f["done"] = i + 1
    runde = runde_laden() if projekte else {}
    mrs, ohne = {}, []
    if KONF["gitlab"]:
        index = mr_index()
        for it in mr_liste()[0]:
            try:
                ref = mr_ref(it.get("web_url", ""))
            except Fehler:
                continue
            w = mr_waggon(ref, index)
            if w:
                mrs[w] = (it.get("title", ""), it.get("changes_count"), it.get("rollen") or ())
            else:
                ohne.append((liste_waggon(it), it.get("sha"), wagen_eintrag(
                    ref.id, f"!{ref.iid} {ref.projekt.rsplit('/', 1)[-1]}",
                    f"{ref.name}: {it.get('title', '')}\nnoch keine MR-Daten – öffnen holt sie", ref.url, "● neu",
                    zeile2=it.get("title", ""), dateien=it.get("changes_count") or 0, ohne_daten=True, quelle="gitlab")))
        haupt_branch = {}
        for _, w in index.values():
            if w in projekte or w in mrs:
                continue
            if w.id == akt:
                mrs[w] = ("", 0, ())
                continue
            akte = akte_lesen(w)
            if mit_bericht(akte):
                mrs[w] = ("", 0, ("bericht",))
                continue
            if w.repo not in haupt_branch:
                h = haupt_klon(w.repo)
                haupt_branch[w.repo] = h and ausgecheckt(h)
            if haupt_branch[w.repo] == w.branch and mr_offen(akte):
                mrs[w] = ("", 0, ())

    def bauen(w):
        wurzel = projekte.get(w)
        abgabe = runde.get(projektname(wurzel), {}) if wurzel else {}
        return branch_wagen_fuer(w, akte_lesen(w), wurzel, abgabe, mrs.get(w, ("", 0, ())))

    autos = list(dict.fromkeys((*projekte, *mrs)))
    if f["laeuft"]:
        f.update(phase="baut Waggons", done=0, total=max(1, len(autos)))

    def bauen_mit_fortschritt(w):
        r = bauen(w)
        if f["laeuft"]:
            f["done"] += 1  # mehrere Fasern zählen mit: die Torte darf eine Stufe überspringen
        return r

    with ThreadPoolExecutor(8) as ex:
        wagen = [x for x in ex.map(bauen_mit_fortschritt, autos) if x]
    for q, sha, w in ohne:
        if q and q not in projekte and q not in mrs:
            w.update(quell_branch=q.id, fingerabdruck=liste_fingerabdruck(sha))
    ohne = [w for _, _, w in ohne]
    return sorted(wagen, key=lambda x: ("projekt" not in x, -(x["plus"] + x["minus"]) if "projekt" in x else 0)) + ohne


# Quellen der Waggons: Branches (in den Klonen, mit GitLab als Schicht) und die der Plugins. Der Zug mischt die Waggons
# aller eingeschalteten Quellen. Eine Quelle weiß, wo der Klon und Stand eines Waggons liegt (ort), baut seine Seite
# (seite), zählt ihre Waggons auf (wagen), sagt, was ein Waggon kann (kann), und dem Agenten, was zu tun ist (prompt).

class Quelle:
    name = titel = art = None
    logo = None  # Logo (Datei in web/) für Einträge von außen („wer“ = extern); ohne: kein außen
    schaut_nach = None  # „↻ Änderungen“ im Leitstand schaut nach neuen … (Tooltip, Dativ, etwa „Läufen“); None: kein Knopf

    def an(self):
        """Eingeschaltet? Eine Quelle aus einem Plugin ist an, solange es geladen ist; sie kann mehr verlangen (Befehl da)."""
        return True

    def ort(self, waggon):
        """(Klon, Stand), wie ihn die Seite zuletzt gebaut hat (sonst neu)."""
        struktur = struktur_laden(akte_lesen(waggon))
        if struktur is None:
            _, struktur = self.seite(waggon)
        return struktur["ordner"], struktur["refs"]["head_sha"]

    def kann(self, waggon):
        """Was der Waggon kann (Waggon.kann)."""
        return {"review": False, "fertig": False, "committen": True, "schicht": False}

    def veraltet(self, waggon, struktur, akte):
        """Für seite_veraltet, wenn die Seite die zuletzt gebaute ist: hat sich der Waggon seit ihrem Bau (struktur)
        bewegt? Standard: im Repo (repo_bewegt). Eine Quelle mit Stand von außen fragt dort (gepuffert, ohne zu warten)."""
        return repo_bewegt(waggon, struktur["refs"], struktur.get("ordner"))

    def vorher_holen(self):
        """Läuft im Hintergrund vor dem Zugbau (zug_im_hintergrund in server.py): Daten von außen holen, die wagen() dann
        gepuffert nimmt. Fehler fängt die Quelle selbst ab (wagen zeigt sie)."""

    def zug_nr(self):
        """Zahl, die bei jeder Änderung ihrer Wagen von außen wächst (neuer Lauf, neues Ticket …); darf nicht warten.
        Die 4-s-Abfrage jeder offenen Seite fragt sie (zug_nr), ändert sich die Summe, holt die Seite den Zug neu."""
        return 0


class Branch(Quelle):
    """Branches in den Klonen; GitLab ist eine Schicht darauf (Feld „gitlab“ der Akte, sobald MR-Daten geholt sind)."""
    name, titel, art = "branch", "Branch", BRANCH_ART

    def an(self):
        return bool(KONF["lokal"] or KONF["gitlab"])

    def kann(self, w):
        akte = akte_lesen(w)
        if KONF["gitlab"] and mr_von(akte):
            return {"review": True, "fertig": False, "committen": eigener_mr(w, akte), "schicht": True}
        p = projekt_von(w, akte)
        return {"review": False, "fertig": bool(p) and fertig_moeglich(p) and von_bis(p)[1] == w.branch, "committen": True,
                "schicht": True}

    def ziel(self, w):
        """Ref des Zielbranchs (see_also "ref": "ziel"): mit MR origin/<target_branch>, sonst von des Projekts."""
        akte = akte_lesen(w)
        return ((struktur_laden(akte) or {}).get("refs") or {}).get("ziel") or (akte.get("meta") or {}).get("target_branch") \
            or (von_bis(projekt_von(w, akte) or "")[0])

    def seite(self, w, ansicht=None):
        return branch_seite(w, ansicht=ansicht)

    def branch(self, w):
        return w.branch

    def wagen(self, akt=None):
        return branch_wagen(akt)

    def zug_nr(self):
        """Wächst mit der MR-Liste (Änderungszeit von mrliste.json, auch wenn eine andere Seite oder Instanz sie geholt
        hat) und mit jedem MR, dessen Details „↻ MRs“ im Hintergrund nachgezogen hat (MR_DETAILS)."""
        try:
            liste = int(os.path.getmtime(MR_LISTE))
        except OSError:
            liste = 0
        return liste + MR_DETAILS["nr"]

    def arbeitsstand(self, w):
        """Zeigt die zuletzt gebaute Seite den Arbeitsstand (im Haupt-Klon ausgecheckt)?"""
        return bool(((struktur_laden(akte_lesen(w)) or {}).get("refs") or {}).get("arbeitsstand"))

    def stand_kurz(self, w, branch, head, wurzel):
        """Für den Kopf von feedback: worauf sich die Fäden beziehen (mit MR: dessen Name)."""
        mr = mr_von(akte_lesen(w)) if KONF["gitlab"] else None
        return (f"{f'MR {mr.name} · ' if mr else ''}Branch {branch}{' · Arbeitsstand' if self.arbeitsstand(w) else ''} · "
                f"Stand {head[:8]} · Klon {wurzel}")

    def zeilen_stand(self, w, head):
        """Für feedback: „Code-Zeilen beziehen sich auf …“ und was der Agent dort tun darf."""
        arbeit, kann = self.arbeitsstand(w), w.kann
        if kann["review"] and not kann["committen"]:
            return f"den Stand {head[:8]} im Klon (nichts ändern, nur antworten)."
        if kann["review"]:
            return (f"den Arbeitsstand von {w.branch} (auch nicht Committetes) – dein eigener MR: Wünsche dort umsetzen und "
                    "committen (pushen nur auf Bitte)." if arbeit else
                    f"den Stand {head[:8]} im Klon – dein eigener MR: Wünsche auf {w.branch} umsetzen und committen "
                    "(pushen nur auf Bitte).")
        return ("den Arbeitsstand (auch nicht Committetes); Wünsche dort umsetzen, nicht committen." if arbeit
                else f"den aktuellen Stand von {w.branch}.")

    def prompt(self, w, wurzel):
        z, kann = w.id, w.kann
        if kann["review"]:
            tun = (f"Fragen beantworten, Änderungswünsche auf {w.branch} umsetzen und committen (es ist der eigene MR des "
                   "Nutzers; pushen nur auf Bitte)" if kann["committen"] else
                   "Beantworte sie anhand des Codes im Klon; den MR nicht ändern, nichts committen oder pushen")
            was = f"zum Merge-Request {mr_von(akte_lesen(w)).name} (Branch {w.branch}, lokaler Klon: {wurzel})"
        else:
            tun = "Fragen beantworten, Änderungswünsche " + (
                "im Arbeitsverzeichnis umsetzen (nicht committen)" if self.arbeitsstand(w) else f"auf {w.branch} umsetzen und committen")
            was = f"zum Code von {w.name} (Diff {w.branch} gegen {self.ziel(w)}, Klon: {wurzel})"
        return (f"In merge-train liegen Fragen bzw. Feedback des Nutzers {was}. Hol sie mit "
                f"`merge-train agent feedback {z}` ab. {tun}; zu jedem Faden mit `merge-train agent antworten <id> \"…\"` "
                f"antworten (umgesetzt: --erledigt). Danach mit `merge-train agent horchen {z}` (im Hintergrund, nach "
                "jeder Ausgabe neu) auf weitere Nachrichten warten.")


# Aufräumen der Branch-Akten (docs/branch-waggon.md): Fäden gelöschter oder in von gemergter Branches verschwinden aus
# „fremde Fäden“. Höchstens alle AUFRAEUMEN_S je Repo (beim Zug).
AUFRAEUMEN_S = 600
_AUFGERAEUMT = {}


def zweige_aufraeumen(wurzel, jetzt_s=None):
    """Akten von Branches des Repos, die weder der aktuelle des Projekts, von, bis noch in einem Worktree ausgecheckt
    sind, keinen offenen MR haben (auch keinen in der MR-Liste, dessen MR-Daten noch fehlen) und weg sind (weder lokal noch auf origin) oder in von gemergt: nach archiv/<name>-<zeit>.json.
    Rückgabe: aufgeräumte Branches."""
    import time
    from .akte import zweig_akten
    repo, p = repo_kennung(wurzel), projektname(wurzel)
    jetzt_s = time.time() if jetzt_s is None else jetzt_s
    if jetzt_s - _AUFGERAEUMT.get(repo, 0) < AUFRAEUMEN_S or not os.path.isdir(zweig_ordner(repo)):
        return []
    _AUFGERAEUMT[repo] = jetzt_s
    von, bis = von_bis(p)
    behalten = ({branch_von(wurzel), von, bis} | {ausgecheckt(b) for b in worktrees(wurzel)}
                | {w.branch for w in map(liste_waggon, mr_liste()[0]) if w and w.repo == repo})
    ref = lambda r: (git(wurzel, "rev-parse", "--verify", "-q", r, check=False) or "").strip()
    weg = []
    for b, pfad in zweig_akten(repo):
        if b in behalten:
            continue
        try:
            akte = json.load(open(pfad, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if akte.get("gitlab") and mr_offen(akte):
            continue
        da = ref(f"refs/heads/{b}") or ref(f"refs/remotes/origin/{b}")
        if da and not (ref(von) and git(wurzel, "merge-base", "--is-ancestor", da, von, check=False) is not None):
            continue
        with akten_sperre():
            if os.path.exists(pfad):
                os.makedirs(os.path.join(zweig_ordner(repo), "archiv"), exist_ok=True)
                os.replace(pfad, os.path.join(zweig_ordner(repo), "archiv",
                                              f"{os.path.basename(pfad)[:-5]}-{datetime.now():%Y%m%d-%H%M%S}.json"))
        weg.append(b)
    return weg


# ---- Branch ohne MR (docs/ein-waggon.md, Schritt 2): Knopf „MR erstellen“. Erst fragen (mr_planen: gibt es schon einen
# MR, sonst mr_vorschlag in einen Dialog), dann pushen und anlegen (mr_erstellen). Danach hat der Branch seine
# MR-Schicht.

def mr_quellbranch(projekt):
    """(Klon, Quell-Branch) für „MR erstellen“: bis des Projekts, beim Arbeitsstand der ausgecheckte Branch."""
    wurzel = projekt_wurzel(projekt)
    bis = von_bis(projekt)[1]
    branch = ausgecheckt(wurzel) if bis == ARBEITSSTAND else bis
    if not branch or git(wurzel, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False) is None:
        raise Fehler(f"{projekt}: {branch or 'losgelöster HEAD'} ist kein lokaler Branch – ein MR braucht einen")
    return wurzel, branch


def mr_vorschlag(projekt):
    """Was „MR erstellen“ fragt, ohne GitLab: Quell-Branch, Ziel-Branches auf origin (vorgeschlagen: von des Projekts,
    sonst der Standard-Branch von origin), Titel und Beschreibung aus den Commits, ob und wie gepusht wird, Warnungen
    und Hindernisse (dann kein Erstellen)."""
    wurzel, branch = mr_quellbranch(projekt)
    gl = gitlab_klon(wurzel)
    if not gl:
        raise Fehler(f"{projekt}: origin ist kein GitLab-Projekt")
    ziele = [z for z in (git(wurzel, "for-each-ref", "--format=%(refname:strip=3)", "refs/remotes/origin",
                             check=False) or "").split() if z not in ("HEAD", branch)]
    von = re.sub(r"^(refs/remotes/)?origin/", "", von_bis(projekt)[0])
    std = (git(wurzel, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD", check=False) or "").strip()
    ziel = next((z for z in (von, std.split("/", 1)[-1], "main", "master") if z in ziele), ziele[0] if ziele else "")
    hindernisse, warnungen = [], []
    if not ziel:
        hindernisse.append("Im Klon ist kein Branch von origin bekannt (git fetch).")
    commits = [c.strip("\n").split("\x1f", 1) for c in (git(wurzel, "log", "--reverse", "--format=%s%x1f%b%x1e",
               f"refs/remotes/origin/{ziel}..refs/heads/{branch}", check=False) or "").split("\x1e") if c.strip()] if ziel else []
    if ziel and not commits:
        warnungen.append(f"{branch} hat keine Commits gegenüber {ziel}.")
    if len(commits) == 1:
        titel, beschreibung = commits[0][0], commits[0][1].strip()
    else:
        titel = re.sub(r"[-_/]+", " ", branch).strip().capitalize()
        beschreibung = "\n".join(f"- {c[0]}" for c in commits)
    lokal = git(wurzel, "rev-parse", f"refs/heads/{branch}").strip()
    origin = (git(wurzel, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}", check=False) or "").strip()
    push = "neu" if not origin else stand_zu_gitlab(wurzel, branch, lokal, origin)
    push_text = {"neu": f"{branch} wird neu nach origin gepusht (als Upstream).", None: f"{branch} ist schon auf origin.",
                 "lokal_voraus": f"Die neuen Commits von {branch} werden nach origin gepusht.",
                 "umgeschrieben": f"{branch} ist umgeschrieben: Force-Push mit Lease nach origin."}.get(push)
    if push_text is None:
        hindernisse.append(f"{branch}: {STAND_TEXT.get(push, push)}.")
    offen = len((git(wurzel, "status", "--porcelain", "--untracked-files=no", check=False) or "").splitlines())
    if offen:
        warnungen.append(f"{offen} Datei(en) nicht committet: Sie kommen nicht in den MR.")
    return {"projekt": projekt, "quelle": branch, "ziel": ziel, "ziele": ziele, "titel": titel,
            "beschreibung": beschreibung, "commits": len(commits), "push": push, "push_text": push_text or "",
            "origin": origin, "warnungen": warnungen, "hindernisse": hindernisse, "host": gl[0], "gl_projekt": gl[1]}


def mr_planen(projekt):
    """Erster Klick auf „MR erstellen“: Gibt es in GitLab schon einen offenen MR zu diesem Branch, wird er übernommen
    (url: dorthin). Sonst der Vorschlag für den Dialog."""
    v = mr_vorschlag(projekt)
    da = mrs_zum_branch(v["host"], v["gl_projekt"], v["quelle"])
    if da:
        w = mr_uebernehmen(da[0], projekt_wurzel(projekt))
        return {"ok": True, "text": f"{da[0].name} gibt es schon für {v['quelle']} – übernommen", "url": w.url}
    return {"ok": True, "vorschlag": v}


def mr_erstellen(projekt, ziel, titel, beschreibung, entwurf=False):
    """Nach der Rückfrage: Quell-Branch pushen (wie im Vorschlag), MR anlegen. Rückgabe für die Seite: ok, text, url des
    Branches (mit MR-Schicht)."""
    v = mr_vorschlag(projekt)
    branch, wurzel = v["quelle"], projekt_wurzel(projekt)
    titel = " ".join(str(titel).split())
    if v["hindernisse"]:
        raise Fehler(" ".join(v["hindernisse"]))
    if ziel not in v["ziele"]:
        raise Fehler(f"Ziel-Branch {ziel} gibt es auf origin nicht")
    if not titel:
        raise Fehler("Der MR braucht einen Titel")
    if git(wurzel, "rev-list", "--count", f"refs/remotes/origin/{ziel}..refs/heads/{branch}").strip() == "0":
        raise Fehler(f"{branch} hat keine Commits gegenüber {ziel} – nichts für einen MR")
    if entwurf and not re.match(r"(?i)(draft|wip)\b", titel):
        titel = "Draft: " + titel
    texte = [branch_pushen(wurzel, branch, v["origin"], neu=v["push"] == "neu")] if v["push"] else []
    w = mr_anlegen(v["host"], v["gl_projekt"], branch, ziel, titel, str(beschreibung or ""), wurzel)
    texte.append(f"{mr_von(akte_lesen(w)).name} erstellt ({branch} → {ziel})")
    melden(" · ".join(texte))
    return {"ok": True, "text": " · ".join(texte), "url": w.url}


class Schalter:
    """Eine Quelle, die nur an- und abschaltet (Einstellung lokal bzw. gitlab): Routen der Projekt-Ordner und des
    Güterbahnhofs. GitLab bringt dazu Titel und Logo der Schicht mit („wer“ = extern in den Listen)."""
    def __init__(self, name, titel, logo=None, befehl=None):
        """befehl: Schlüssel einer Einstellung, deren Befehl vorhanden sein muss – ohne ihn ist jeder Abruf ein
        Fehlschlag, und ein Takt, der ihn wiederholt, würde das Log zufüllen (derselbe Fehler, jeder Takt)."""
        self.name, self.titel, self.logo = name, titel, logo
        self.befehl = befehl

    def an(self):
        if not KONF[self.name]:
            return False
        if not self.befehl:
            return True
        argv = shlex.split(str(KONF.get(self.befehl, "")))
        return bool(argv) and shutil.which(argv[0]) is not None


BRANCH = Branch()
LOKAL, GITLAB = Schalter("lokal", "lokal"), Schalter("gitlab", "GitLab", "gitlab.svg", befehl="glab")


QUELLEN = [BRANCH]  # dazu die Quellen der geladenen Plugins (plugins.laden)
SCHICHTEN = (GITLAB,)


QUELLE_JE_ART = {q.art: q for q in QUELLEN}


def quelle(waggon):
    return QUELLE_JE_ART[waggon.art]


def extern_von(waggon):
    """Für die Seite: Titel und Logo-URL der Schicht (wer = extern), None ohne (kein MR, kein Branch)."""
    if not (waggon.branch and KONF["gitlab"] and mr_von(akte_lesen(waggon))):
        return None
    return {"titel": GITLAB.titel, "logo": f"/logo/{GITLAB.name}.svg"}


def schluessel_von(sid):
    """Seiten-Kennung → Schlüssel des Waggons (prüft, ob die Quelle eingeschaltet ist)."""
    waggon = Waggon.aus_id(sid)
    if not quelle(waggon).an():
        raise Fehler(f"Quelle {quelle(waggon).name} ist abgeschaltet")
    return waggon


# Fortschritt des Zugbaus für das Lade-Icon der Seite (web/zug.js, Tortenstück am Zug-Eingang): "laeuft" setzt
# zug_im_hintergrund (server.py), vorher_holen und branch_wagen zählen mit (nur solange "laeuft"), liest
# api/zug?fortschritt=1. Läuft gleich ein zweiter Build mit, schreibt derselbe Dict – die Torte darf dabei eine
# Stufe überspringen, sie ist nur eine Anzeige.
ZUG_FORTSCHRITT = {"laeuft": False, "phase": "", "done": 0, "total": 1}


def vorher_holen():
    """Hook vorher_holen aller eingeschalteten Quellen (im Hintergrund vor dem Zugbau)."""
    f = ZUG_FORTSCHRITT
    aktiv = [q for q in QUELLEN if q.an()]
    if f["laeuft"]:
        f.update(phase="holt Quellen", done=0, total=max(1, len(aktiv)))
    for q in aktiv:
        q.vorher_holen()
        if f["laeuft"]:
            f["done"] += 1


def zug_nr():
    """Summe der zug_nr aller eingeschalteten Quellen (api/stand, api/hud): ändert sie sich, holt die Seite den Zug."""
    return sum(q.zug_nr() for q in QUELLEN if q.an())


def offene_wagen():
    """Wohin ohne Ziel (merge-train ohne Projekt, Startseite): erst die offenen Waggons der Plugins (etwa ein Lauf, der
    auf die Sichtung wartet), dann die offenen Projekt-Branches, größter zuerst. Jeder mit „datei“ (URL der Seite), ohne
    abgestellte."""
    wagen = [w for q in QUELLEN if q is not BRANCH and q.an() for w in q.wagen()]
    if LOKAL.an():
        wagen += [w for w in BRANCH.wagen() if w.get("projekt")]
    return [w for w in wagen if w.get("status") == "offen" and w.get("datei") and not wagen_akte(w)[0].get("abgestellt")]


def akten_waggon(w):
    """Waggon, dessen Akte zum Wagen gehört: ohne MR-Daten der Quell-Branch aus der MR-Liste (quell_branch), sonst seine
    Kennung p; None ohne gültige (etwa der Fehler-Wagen einer Quelle, ein MR ohne MR-Daten mit unbekanntem Branch)."""
    try:
        return Waggon.aus_id(w.get("quell_branch") or w["p"]) if w.get("quell_branch") or w.get("p") else None
    except Fehler:
        return None


def wagen_akte(w):
    """(Akte, Waggon) eines Wagens (akten_waggon) samt Abstellgleis (abstell_stand); ({}, None) ohne Akte."""
    waggon = akten_waggon(w)
    if not waggon:
        return {}, None
    akte = akte_lesen(waggon)
    abstell_stand(w, akte, waggon)
    return akte, waggon


def remote_wagen(waggon, mr, origins):
    """Felder remote_art, remote_url, remote_name eines Wagens mit Branch (remote_zerlegen) aus origin des Haupt-Klons;
    origins merkt die URL je Repo. Ohne Klon hat ein MR-Wagen nur gitlab_host, sonst gibt es kein Remote."""
    if waggon.repo not in origins:
        k = haupt_klon(waggon.repo)
        origins[waggon.repo] = (git(k, "remote", "get-url", "origin", check=False) or "").strip() if k else ""
    url = origins[waggon.repo]
    if not url and mr and KONF["gitlab_host"]:
        url = f"https://{KONF['gitlab_host']}/{waggon.repo}"
    return remote_zerlegen(url, waggon.branch, mr)


def alle_wagen(akt=None):
    """Der gemischte Zug: Waggons aller eingeschalteten Quellen, lokale zuerst; mit Frachtbriefen (frachtbrief_wagen) und
    Abstellgleis (abstell_stand: abgestellte stehen mit „abgestellt“ drin, leere mit status „leer“, die Seite zeigt beide
    nur in der Leiste am Auge; abfahrt_abstellen)."""
    wagen, origins, orte = [], {}, {}  # origins: Repo → URL von origin; orte: Worktrees und git status (wagen_ort), je Bau des Zuges einmal gelesen
    for q in QUELLEN:
        if q.an():
            for w in q.wagen(akt):
                w = dict({"quelle": q.name}, **w)
                akte, waggon = wagen_akte(w)
                if waggon and waggon.branch:  # Art, Ticket, Kern des Branch-Namens (bei einem MR der Quell-Branch)
                    w.update(branch_zerlegen(waggon.branch))
                    w.update(remote_wagen(waggon, w.get("quelle") == "gitlab", origins))
                    ticket_felder(w)
                    w.update(wagen_ort(waggon, akte, orte))
                if w.get("status") == "offen" and akte:  # Füllung aus den abgehakten Dateien (abhaken.py)
                    w["fuellung"] = akte.get("fuellung")
                if FRACHTBRIEFE and waggon:
                    frachtbrief_wagen(w, frachtbriefe(waggon))
                wagen.append(w)
    abfahrt_abstellen(wagen)
    return wagen
