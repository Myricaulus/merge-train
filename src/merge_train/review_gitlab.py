"""Der GitLab-Teil des Reviews (GL3a): alles, was die GitLab-API ruft – Draft-Notes, Abgleich, „Review
abschließen“, MR-Daten, das Auschecken des Quell-Branches. review.py (das Review im Kern) importiert dieses
Modul nicht; der Kern erreicht diese Funktionen über die Kern-Schicht (schicht_gitlab.py, GITLAB). Mit GL3
zieht diese Datei nach plugins/gitlab/."""
import hashlib, os, re, threading
from collections import Counter
from dataclasses import dataclass
from .einstellungen import KONF, jetzt
from .waggon import Fehler, Ungueltig
from .git import ANLASS, anlass, branch_auschecken, haupt_klon, worktree_mit
from .zweig import gemerkte_klone
from .akte import (akte_bearbeiten, akte_lesen, aktion_ausfuehren, eintrag_entfernen, kommentar_anhaengen,
    kommentar_finden, notizen_von_anderen, review_kommentare, struktur_laden)
from .gitlab import GitLabFehler, alle, ausgecheckt, glab, ich, mr_meta_holen, mr_pfad
from .mr_ref import mr_von
from .hinweise import hinweise_aufloesen
from .ansichten import ansicht_lesen
from .seite import branch_seite
from .review import (NUR_LESEN, diskussion_abhaken, diskussion_anker, diskussion_finden, gitlab_reihenfolge,
    kommentar_aendern, kommentare_fuer_seite, kommentare_sortieren, kommentar_loeschen, kommentar_neu,
    kommentar_wiederherstellen, position_moeglich)


def mr_zu(w, akte=None):
    """Der MR der Schicht des Branches – für die GitLab-Aufrufe (ohne MR-Daten: Fehler)."""
    mr = mr_von(akte or akte_lesen(w))
    if not mr:
        raise Fehler(f"{w.name}: noch keine MR-Daten – „↻ MR-Daten“")
    return mr


def diskussion_aufloesen(mr, eingabe):
    """✓ erledigt / wieder öffnen einer GitLab-Diskussion – gleich in GitLab (wie ein Faden gleich erledigt ist)."""
    did, zu = eingabe.get("diskussion"), eingabe.get("aktion") == "erledigen"
    if not diskussion_finden(akte_lesen(mr), did):
        return False, "Diskussion nicht gefunden – „↻ MR-Daten“"
    gl = mr_zu(mr)
    roh = glab(gl.host, f"{mr_pfad(gl)}/discussions/{did}?resolved={'true' if zu else 'false'}", "PUT")  # ohne Sperre
    neu = diskussion_kompakt(roh) if isinstance(roh, dict) else None
    with akte_bearbeiten(mr) as akte:
        d = diskussion_finden(akte, did)
        if d is not None:
            if neu:
                d.update(neu)
            else:
                d["erledigt"] = {"wer": "", "wer_id": akte.get("ich_id"), "zeit": jetzt(zone=True)} if zu else None
            for kopie in diskussion_kopien(akte, did):
                kopie["erledigt"] = d["erledigt"]
    return True, "in GitLab erledigt" if zu else "in GitLab wieder geöffnet"


def sende_reihenfolge(mr, akte):
    """id → Platz in der Box „GitLab-Kommentare“ (= Reihenfolge beim Senden). Ohne Struktur: leer."""
    struktur = struktur_laden(akte)
    if struktur is None:
        return {}
    hinweise, _ = hinweise_aufloesen(mr, akte, struktur)
    return {i: n for n, i in enumerate(gitlab_reihenfolge(akte, kommentare_fuer_seite(akte, struktur), hinweise))}


def antwort_entwurf(mr, akte, eingabe, ansicht):
    """Antwort auf eine GitLab-Diskussion als lokaler Entwurf (staged): „Review abschließen“ legt sie als Draft-Note mit
    in_reply_to_discussion_id an. Ort wie die Diskussion (nur für die Liste und die Reihenfolge)."""
    text = str(eingabe.get("text") or "").strip()
    d = diskussion_finden(akte, eingabe.get("diskussion"))
    if not d:
        return False, "Diskussion nicht gefunden – „↻ MR-Daten“"
    if not text:
        return False, "leere Antwort"
    kommentar_anhaengen(akte, {"id": hashlib.sha1(os.urandom(16)).hexdigest()[:10], "erstellt": jetzt(),
                               "text": text, "antwort_auf": d["id"], "path": d.get("path"), "a": d.get("a"), "b": d.get("b")})
    return True, ""


def diskussion_kopien(akte, did):
    """Die Kopien der Diskussion did an den eigenen Kommentaren (gitlab_diskussion): ändert sich die Diskussion,
    ändern sie sich mit."""
    return [k["gitlab_diskussion"] for k in review_kommentare(akte) if (k.get("gitlab_diskussion") or {}).get("id") == did]


def antwort_senden(mr, eingabe):
    """„sofort senden“: Antwort gleich als Kommentar in die GitLab-Diskussion (ohne lokalen und GitLab-Entwurf), dann in
    die Akte. Rückgabe (ok, text)."""
    text = str(eingabe.get("text") or "").strip()
    did = eingabe.get("diskussion")
    if not diskussion_finden(akte_lesen(mr), did):
        return False, "Diskussion nicht gefunden – „↻ MR-Daten“"
    if not text:
        return False, "leere Antwort"
    gl = mr_zu(mr)
    note = glab(gl.host, f"{mr_pfad(gl)}/discussions/{did}/notes", "POST", {"body": text}) or {}  # GitLab, ohne Sperre
    antwort = {"id": note.get("id"), "wer": (note.get("author") or {}).get("name") or "",
               "wer_id": (note.get("author") or {}).get("id"), "text": note.get("body") or text,
               "zeit": note.get("created_at") or jetzt(zone=True)}
    with akte_bearbeiten(mr) as akte:
        d = diskussion_finden(akte, did)
        for x in ([d] if d is not None else []) + diskussion_kopien(akte, did):
            x.setdefault("antworten", []).append(antwort)
    return True, "Antwort in GitLab veröffentlicht"


KOMMENTAR_AKTIONEN = {"neu": kommentar_neu, "reihenfolge": kommentare_sortieren, "antworten": antwort_entwurf}
AM_KOMMENTAR = {"aendern": kommentar_aendern, "loeschen": kommentar_loeschen, "wiederherstellen": kommentar_wiederherstellen}


def kommentar_aktion(mr, eingabe):
    """Aktion des Nutzers von der Seite: aus KOMMENTAR_AKTIONEN oder AM_KOMMENTAR (mit „id“). Rückgabe (ok, text)."""
    aktion = eingabe.get("aktion")
    ansicht = ansicht_lesen(eingabe.get("ansicht"))
    if ansicht and ansicht[0] == "commit":
        return False, NUR_LESEN
    if aktion == "antworten" and eingabe.get("sofort"):
        return antwort_senden(mr, eingabe)
    if aktion in ("erledigen", "wiedereroeffnen"):
        return diskussion_aufloesen(mr, eingabe)
    if aktion in ("abhaken", "aufhaken"):
        return aktion_ausfuehren(mr, lambda akte: diskussion_abhaken(akte, eingabe))
    if aktion == "anker":
        return aktion_ausfuehren(mr, lambda akte: diskussion_anker(mr, akte, eingabe))
    if aktion in KOMMENTAR_AKTIONEN:
        return aktion_ausfuehren(mr, lambda akte: KOMMENTAR_AKTIONEN[aktion](mr, akte, eingabe, ansicht))
    if aktion not in AM_KOMMENTAR:
        return False, "unbekannte Aktion"
    def am_kommentar(akte):
        k = kommentar_finden(akte, eingabe.get("id"))
        return AM_KOMMENTAR[aktion](akte, k, eingabe) if k else (False, "Kommentar nicht gefunden")
    return aktion_ausfuehren(mr, am_kommentar)


def entwurf_anlegen(mr, k, head, proj_url, struktur=None):
    """Draft-Note anlegen: an der Zeile, sonst (Datei nicht im Diff: position_moeglich; oder wenn GitLab ablehnt) als
    allgemeiner Kommentar mit Link."""
    gl = mr_zu(mr)
    host, mr_api = gl.host, mr_pfad(gl)
    refs = k.get("refs") or {}
    if k.get("antwort_auf"):  # Antwort auf eine Diskussion: Ort hat die Diskussion
        return glab(host, f"{mr_api}/draft_notes", "POST", {"note": k["text"], "in_reply_to_discussion_id": k["antwort_auf"]}), "antwort"
    if k.get("path") and (k.get("a") or k.get("b")) and refs.get("head_sha") and position_moeglich(struktur, k):
        pos = {"position_type": "text", "base_sha": refs.get("base_sha"), "start_sha": refs.get("start_sha"),
               "head_sha": refs["head_sha"], "old_path": k.get("old_path") or k["path"], "new_path": k["path"]}
        if k.get("a"): pos["old_line"] = k["a"]
        if k.get("b"): pos["new_line"] = k["b"]
        try:
            return glab(host, f"{mr_api}/draft_notes", "POST", {"note": k["text"], "position": pos}), "position"
        except Fehler as e:
            fehler = str(e)
            if re.search(r"\b(401|403|404)\b", fehler):
                raise
    text = k["text"]
    if k.get("path"):
        zeile = k.get("b") or k.get("a")
        ref = refs.get("head_sha") or head
        ort = f'{k["path"]}:{zeile}' if zeile else k["path"]
        link = f'{proj_url}/-/blob/{ref}/{k["path"]}' + (f"#L{zeile}" if zeile else "")
        text = f"**[`{ort}`]({link})**\n\n{text}"
    return glab(host, f"{mr_api}/draft_notes", "POST", {"note": text}), "allgemein" if k.get("path") else "mr"


def fehlende_entwuerfe(akte, vorhanden):
    """Gesendete Kommentare, deren Draft-Note in GitLab fehlt (auch schon als „weg“ markierte: früher galt jeder
    fehlende Entwurf als veröffentlicht)."""
    return [k for k in review_kommentare(akte) if k.get("gitlab_id") and not k.get("geloescht") and k["gitlab_id"] not in vorhanden]


def eigene_kommentartexte(mr):
    """Texte meiner (nicht System-)Kommentare im MR – um veröffentlichte Entwürfe zu erkennen. GitLab-Anfragen."""
    gl = mr_zu(mr)
    host, mr_api = gl.host, mr_pfad(gl)
    ich_id = ich(host)
    return [n.get("body") or "" for n in alle(host, f"{mr_api}/notes") if (n.get("author") or {}).get("id") == ich_id and not n.get("system")]


def abgleich_vorbereiten(mr, vorhanden):
    """Was entwuerfe_abgleichen braucht, ohne Sperre geholt: eigene Kommentartexte, nur wenn Entwürfe fehlen (sonst None)."""
    return eigene_kommentartexte(mr) if fehlende_entwuerfe(akte_lesen(mr), vorhanden) else None


def entwuerfe_abgleichen(akte, vorhanden, eigene_texte, gerade_veroeffentlicht=False):
    """Reine Funktion. Gesendete Kommentare, deren Draft-Note in GitLab fehlt: als Kommentar veröffentlicht → bleibt sent
    („weg“); sonst in GitLab verworfen (z. B. ganzes Review verworfen) → wieder staged, „Review abschließen“ sendet ihn neu.
    gerade_veroeffentlicht: der Abgleich folgt auf bulk_publish – fehlt da einer, hat GitLab ihn beim Veröffentlichen
    gelöscht (DiffNote ungültig); er geht beim nächsten Mal ohne Position (ohne_position).
    eigene_texte None = nicht geholt (es fehlte nichts): dann nichts tun. Rückgabe (veröffentlicht, Orte der verworfenen)."""
    if eigene_texte is None:
        return 0, []
    veroeffentlicht, verworfen = 0, []
    for k in fehlende_entwuerfe(akte, vorhanden):
        if any((k.get("gitlab_text") or k["text"]) in t for t in eigene_texte):  # „allgemein“: Text steht hinter dem Link
            veroeffentlicht += not k.get("gitlab_weg")
            k["gitlab_weg"] = True
        else:
            if gerade_veroeffentlicht and k.get("gitlab_art") == "position":
                k["ohne_position"] = True
            for f in GITLAB_FELDER:
                k.pop(f, None)
            verworfen.append(kommentar_ort(k))
    return veroeffentlicht, verworfen


def diskussion_auswerten(d):
    """GitLab-Diskussion → (note_id des ersten Kommentars, erledigt {wer, zeit} | None, Antworten ohne Systemnotizen)."""
    notes = d.get("notes") or []
    erste = notes[0] if notes else {}
    loesbar = [n for n in notes if n.get("resolvable")]
    erledigt = None
    if loesbar and all(n.get("resolved") for n in loesbar):
        von = next((n for n in loesbar if n.get("resolved_by")), loesbar[-1])
        erledigt = {"wer": (von.get("resolved_by") or {}).get("name") or "", "wer_id": (von.get("resolved_by") or {}).get("id"),
                    "zeit": von.get("resolved_at")}
    antworten = [{"id": n.get("id"), "wer": (n.get("author") or {}).get("name") or "",
                  "wer_id": (n.get("author") or {}).get("id"), "text": n.get("body") or "", "zeit": n.get("created_at")}
                 for n in notes[1:] if not n.get("system")]
    return erste.get("id"), erledigt, antworten


def diskussion_kompakt(d):
    """GitLab-Diskussion → Eintrag für akte["diskussionen"] (None bei Systemnotizen wie „added 1 commit“)."""
    notes = d.get("notes") or []
    if not notes or notes[0].get("system"):
        return None
    erste, pos = notes[0], notes[0].get("position") or {}
    note_id, erledigt, antworten = diskussion_auswerten(d)
    return {"id": d.get("id"), "note_id": note_id, "wer": (erste.get("author") or {}).get("name") or "",
            "wer_id": (erste.get("author") or {}).get("id"), "text": erste.get("body") or "", "zeit": erste.get("created_at"),
            "path": pos.get("new_path") or pos.get("old_path"), "old_path": pos.get("old_path"),
            "a": pos.get("old_line"), "b": pos.get("new_line"), "head_sha": pos.get("head_sha"),
            "loesbar": any(n.get("resolvable") for n in notes), "erledigt": erledigt, "antworten": antworten}


def diskussionen_abgleichen(akte, diskussionen, ich_id):
    """Reine Funktion. Alle Diskussionen des MR merken (akte["diskussionen"], auch die anderer) und veröffentlichte
    Kommentare mit ihrer verbinden (gemerkte id, sonst: erster Kommentar von mir mit dem gesendeten Text), dort Antworten
    und Erledigt-Status eintragen. Rückgabe (neue Beiträge anderer, neu erledigte Diskussionen) seit dem letzten Abruf."""
    vorher = akte.get("diskussionen")
    bekannt_ids = {i for i, _ in notizen_von_anderen(akte, ich_id)} if vorher is not None else None
    vorher_erledigt = {d["id"] for d in vorher or [] if d.get("erledigt")}
    akte["diskussionen"] = [x for x in map(diskussion_kompakt, diskussionen) if x]
    akte["ich_id"] = ich_id
    nach_id = {d.get("id"): d for d in diskussionen}
    vergeben = {k["gitlab_diskussion"]["id"] for k in review_kommentare(akte) if k.get("gitlab_diskussion")}
    neu_antworten = neu_erledigt = 0
    for k in review_kommentare(akte):
        if not k.get("gitlab_weg") or k.get("antwort_auf"):  # Antworten stehen in ihrer Diskussion
            continue
        alt = k.get("gitlab_diskussion") or {}
        d = nach_id.get(alt.get("id"))
        if d is None:
            text = k.get("gitlab_text") or k["text"]
            d = next((d for d in diskussionen if d.get("id") not in vergeben and d.get("notes")
                      and not d["notes"][0].get("system") and (d["notes"][0].get("author") or {}).get("id") == ich_id
                      and text in (d["notes"][0].get("body") or "")), None)
        if d is None:
            continue
        vergeben.add(d["id"])
        note_id, erledigt, antworten = diskussion_auswerten(d)
        if bekannt_ids is None:  # erster Abruf aller Diskussionen: neu ist, was am Kommentar noch nicht stand
            bekannt = {a["id"] for a in alt.get("antworten") or []}
            neu_antworten += sum(1 for a in antworten if a["id"] not in bekannt)
            neu_erledigt += bool(erledigt and not alt.get("erledigt"))
        k["gitlab_diskussion"] = {"id": d["id"], "note_id": note_id, "erledigt": erledigt, "antworten": antworten}
    if bekannt_ids is not None:
        neu_antworten = sum(1 for i, _ in notizen_von_anderen(akte, ich_id) if i not in bekannt_ids)
        neu_erledigt = sum(1 for d in akte["diskussionen"] if d.get("erledigt") and d["id"] not in vorher_erledigt)
    return neu_antworten, neu_erledigt


def meta_und_entwuerfe(mr):
    """MR-Daten und Draft-Notes gleichzeitig holen (zwei unabhängige GitLab-Anfragen).
    Rückgabe (meta, {id: draft} | Fehler)."""
    from concurrent.futures import ThreadPoolExecutor
    name = anlass()
    def mit(f, *a):  # Anlass fürs Log in den Thread mitnehmen
        ANLASS.name = name
        return f(*a)
    with ThreadPoolExecutor(2) as ex:
        gl = mr_zu(mr)
        f_meta = ex.submit(mit, mr_meta_holen, gl)
        f_ent = ex.submit(mit, alle, gl.host, f"{mr_pfad(gl)}/draft_notes")
        try:
            ent = {d.get("id"): d for d in f_ent.result()}
        except Fehler as e:
            ent = e
        return f_meta.result()[1], ent


def mit_gitlab_abgleichen(mr, vorhanden, danach=None, gerade_veroeffentlicht=False):
    """Gesendete Kommentare mit den Entwürfen in GitLab abgleichen: eigene Kommentartexte ohne Sperre holen, dann
    gesperrt eintragen. danach(akte) läuft in derselben Sperre (abschliessen plant dort).
    Rückgabe (veröffentlicht, Orte der verworfenen, Ergebnis von danach)."""
    eigene_texte = abgleich_vorbereiten(mr, vorhanden)  # GitLab, ohne Sperre
    with akte_bearbeiten(mr) as akte:
        veroeffentlicht, verworfen = entwuerfe_abgleichen(akte, vorhanden, eigene_texte, gerade_veroeffentlicht)
        return veroeffentlicht, verworfen, danach(akte) if danach else None


def mr_gitlab_holen(mr, verloren=None):
    """Alles aus GitLab für einen MR, ohne die Seite zu bauen: MR-Daten, Entwürfe (gesendete Kommentare abgleichen) und
    Diskussionen. Rückgabe: Meldungsteile (Liste), leer, wenn nichts Neues.
    verloren (Liste, nach bulk_publish): bekommt die Orte der Kommentare, die GitLab beim Veröffentlichen verworfen hat;
    der Aufrufer meldet sie als Fehler, sie stehen dann nicht in den Meldungsteilen."""
    meta, vorhanden = meta_und_entwuerfe(mr)
    if isinstance(vorhanden, Fehler):
        raise vorhanden
    veroeffentlicht, verworfen, _ = mit_gitlab_abgleichen(mr, vorhanden, gerade_veroeffentlicht=verloren is not None)
    teile = []
    if verloren is not None:
        verloren += verworfen
    elif verworfen:
        teile.append(f"{len(verworfen)} Entwurf/Entwürfe in GitLab verworfen – wieder lokal, „Review abschließen“ sendet sie neu")
    if veroeffentlicht:
        teile.append(f"{veroeffentlicht} in GitLab veröffentlicht")
    try:  # GitLab, ohne Sperre
        gl = mr_zu(mr)
        diskussionen, ich_id = alle(gl.host, f"{mr_pfad(gl)}/discussions"), ich(gl.host)
    except Fehler as e:
        return teile + [f"Diskussionen nicht abrufbar: {e}"]
    with akte_bearbeiten(mr) as akte:
        neu_antworten, neu_erledigt = diskussionen_abgleichen(akte, diskussionen if isinstance(diskussionen, list) else [], ich_id)
        if isinstance(diskussionen, list):  # Stand vor den Diskussionen: was danach kam, holt das nächste „↻ MRs“
            akte["details_stand"] = (meta or {}).get("updated_at")
    if neu_antworten:
        teile.append(f"{neu_antworten} neue Antwort(en)")
    if neu_erledigt:
        teile.append(f"{neu_erledigt} in GitLab erledigt")
    return teile


_AUSCHECKEN = threading.Lock()


def mr_auschecken(mr):
    """Erster Besuch der MR-Seite (mr_auschecken = true): den Quell-Branch im lokalen Klon auschecken, wenn der Stand
    sauber ist (auschecken_versuchen). Einmal je MR (akte „ausgecheckt“) – wechselst du danach selbst zurück, bleibt es
    so, und die Seite bietet „auschecken“ an (auscheck_hinweis). Ging es nicht (offene Änderungen …), beim nächsten
    Besuch wieder. Die Seite hängt nicht davon ab (sie liest die Branch-Refs, nicht HEAD), muss also nicht neu laden.
    Rückgabe: Text für die Glocke oder ""."""
    if not KONF["mr_auschecken"] or akte_lesen(mr).get("ausgecheckt") or not akte_lesen(mr).get("gitlab"):
        return ""
    with _AUSCHECKEN:
        akte = akte_lesen(mr)
        if akte.get("ausgecheckt") or not akte.get("meta"):
            return ""
        try:
            return auschecken_versuchen(mr, akte)[1]
        except Fehler:
            return ""


def auschecken_versuchen(mr, akte):
    """Quell-Branch im Haupt-Klon auschecken (branch_auschecken: nur dort gibt es den Arbeitsstand) und das Ergebnis in
    der Akte merken: „ausgecheckt“ bzw. der Grund, warum nicht (für auscheck_hinweis). Fehler, wenn es keinen Klon
    gibt. Rückgabe (erledigt, text)."""
    ordner = haupt_klon(mr.repo, gemerkte_klone(akte))
    if not ordner:
        raise Fehler(f"{mr.name}: kein Klon bekannt")
    erledigt, text = branch_auschecken(ordner, mr.branch)
    with akte_bearbeiten(mr) as a:
        if erledigt:
            a["ausgecheckt"] = jetzt()
            a.pop("auscheck_grund", None)
        else:
            a["auscheck_grund"] = text
    return erledigt, text


def auscheck_hinweis(mr, akte):
    """Für api/stand: Hat der Branch eine MR-Schicht und steht er im Haupt-Klon nicht ausgecheckt (auch nicht in einem
    anderen Worktree), liest die Seite nur aus den Refs: {branch, text} für den Hinweis mit Knopf „auschecken“. Sonst
    None."""
    branch = mr.branch
    ordner = haupt_klon(mr.repo, gemerkte_klone(akte)) if akte.get("gitlab") and branch else None
    if not ordner or ausgecheckt(ordner) == branch or worktree_mit(ordner, branch):
        return None
    grund = akte.get("auscheck_grund") or f"{branch} ist im Klon nicht ausgecheckt"
    return {"branch": branch, "text": f"{grund}. Die Seite zeigt den Stand aus den Refs (nur lesen); was du im Klon "
                                      "änderst, erscheint hier erst nach dem Auschecken."}


def mr_daten_holen(mr):
    """Güterbahnhof „MR-Daten“ (auf der Seite des MR): mr_gitlab_holen, Seite gleich bauen."""
    vorher = akte_lesen(mr).get("struktur")
    teile = mr_gitlab_holen(mr)
    try:  # neu laden muss der Browser nur, wenn sich die Seite geändert hat
        branch_seite(mr)
        neu_laden = akte_lesen(mr).get("struktur") != vorher
    except Fehler:
        neu_laden = True
    text = " · ".join(["MR-Daten geholt"] + teile)
    return {"ok": True, "text": text, "neu_laden": neu_laden}


# ---- Review abschließen: planen (rein) → ausführen (GitLab, ohne Sperre) → je Schritt eintragen (kurz gesperrt)

def kommentar_ort(k):
    zeile = k.get("b") or k.get("a")
    return (k.get("path") or "allgemein") + (f":{zeile}" if zeile else "")


@dataclass
class Schritt:
    """Ein Schritt von „Review abschließen“. art:
      loeschen     Entwurf in GitLab löschen, dann lokal entfernen
      entfernen    zu löschen, aber in GitLab schon weg: nur lokal entfernen
      aendern      Text des Entwurfs in GitLab ersetzen
      uebernehmen  gleicher Entwurf ist schon in GitLab (z. B. Abbruch zwischen Anlegen und Speichern): nur merken
      anlegen      neuen Entwurf anlegen (kommentar: Kopie des Kommentars)"""
    art: str
    id: str             # Kommentar
    ort: str            # für Meldungen: pfad:zeile bzw. „allgemein“
    text: str           # Text, der gesendet wird
    gitlab_id: object = None
    gitlab_art: str = None  # bei uebernehmen: position | allgemein | mr
    kommentar: dict = None  # bei anlegen


def schritt_fuer(k, art, **mehr):
    return Schritt(art, k["id"], kommentar_ort(k), k["text"], **{"gitlab_id": k.get("gitlab_id"), **mehr})


def abschluss_planen(akte, vorhanden, platz):
    """Reine Funktion: was „Review abschließen“ in GitLab tun muss, als Liste von Schritten in der Reihenfolge der Box
    „GitLab-Kommentare“ (platz: id → Platz). Gesprächsfäden bleiben privat."""
    schritte = []
    vergeben = {k.get("gitlab_id") for k in review_kommentare(akte) if k.get("gitlab_id")}
    for k in sorted(review_kommentare(akte), key=lambda k: platz.get(k["id"], len(platz))):
        if k.get("geloescht"):
            schritte.append(schritt_fuer(k, "loeschen" if k.get("gitlab_id") in vorhanden else "entfernen"))
        elif k.get("gitlab_weg") or k.get("gitlab_id") and k["text"] == k.get("gitlab_text"):
            continue  # veröffentlicht bzw. unverändert in GitLab
        elif k.get("gitlab_id"):
            schritte.append(schritt_fuer(k, "aendern"))
        else:
            da = next((d for i, d in vorhanden.items() if i not in vergeben and
                       ((d.get("note") or "") == k["text"] or (d.get("note") or "").endswith("\n\n" + k["text"]))), None)
            if da:
                vergeben.add(da["id"])
                schritte.append(schritt_fuer(k, "uebernehmen", gitlab_id=da["id"], gitlab_art="position" if da.get("position")
                                    else ("allgemein" if k.get("path") else "mr")))
            else:
                schritte.append(schritt_fuer(k, "anlegen", kommentar=dict(k)))
    return schritte


def schritt_ausfuehren(mr, s, head, proj_url, struktur=None):
    """Einen Schritt in GitLab ausführen (ohne Sperre). Rückgabe: (gitlab_id, gitlab_art) des Entwurfs bzw. (None, None)."""
    gl = mr_zu(mr)
    entwurf = f"{mr_pfad(gl)}/draft_notes/{s.gitlab_id}"
    if s.art == "loeschen":
        glab(gl.host, entwurf, "DELETE")
    elif s.art == "aendern":
        glab(gl.host, entwurf, "PUT", {"note": s.text})
    elif s.art == "anlegen":
        antwort, gitlab_art = entwurf_anlegen(mr, s.kommentar, head, proj_url, struktur)
        return (antwort or {}).get("id"), gitlab_art
    elif s.art == "uebernehmen":
        return s.gitlab_id, s.gitlab_art
    return None, None


GITLAB_FELDER = ("gitlab_id", "gitlab_text", "gitlab_art", "gitlab_weg")


def schritt_eintragen(akte, s, gitlab_id, gitlab_art):
    """Ergebnis eines Schritts in die Akte. gitlab_text = der gesendete Text: hat der Nutzer währenddessen getippt,
    ist der Kommentar danach „geaendert“ (staged) statt still überschrieben. Rückgabe False: Kommentar inzwischen weg."""
    k = kommentar_finden(akte, s.id)
    if k is None:
        return False
    if s.art in ("loeschen", "entfernen"):
        if k.get("geloescht"):
            eintrag_entfernen(akte, k)
        else:  # währenddessen wiederhergestellt: in GitLab ist er weg, also wieder neu
            for f in GITLAB_FELDER:
                k.pop(f, None)
    elif s.art == "aendern":
        k["gitlab_text"] = s.text
    elif s.art in ("anlegen", "uebernehmen"):
        k.update(gitlab_id=gitlab_id, gitlab_text=s.text, gitlab_art=gitlab_art)
    else:
        raise ValueError(f"unbekannte Art {s.art}")
    return True


def abschluss_meldung(gezaehlt, veroeffentlicht, verworfen, fehler, direkt=False, urteil="kommentieren", urteil_fehlt=False):
    """Text nach „Review abschließen“. verworfen: Orte (entwuerfe_abgleichen). gezaehlt: Counter über die ausgeführten
    Arten, dazu „allgemein“, bei direkt
    „publiziert“ (1 = alle Entwürfe in GitLab veröffentlicht) und „urteil“ (1 = Urteil in GitLab gesetzt).
    urteil_fehlt: der einzige Fehler ist das Urteil (alles andere ist in GitLab)."""
    teile = []
    if gezaehlt["anlegen"]:
        teile.append(f'{gezaehlt["anlegen"]} neu' +
                     (f' ({gezaehlt["allgemein"]} als allgemeiner Kommentar mit Link)' if gezaehlt["allgemein"] else ""))
    if gezaehlt["aendern"]: teile.append(f'{gezaehlt["aendern"]} aktualisiert')
    if gezaehlt["uebernehmen"]: teile.append(f'{gezaehlt["uebernehmen"]} waren schon da (nicht doppelt angelegt)')
    if gezaehlt["loeschen"]: teile.append(f'{gezaehlt["loeschen"]} gelöscht')
    if direkt and gezaehlt["publiziert"]:
        text = "In GitLab veröffentlicht" + (": " + ", ".join(teile) if teile else "") + "."
    else:
        text = ("Entwürfe in GitLab: " + ", ".join(teile) + ". Jetzt in GitLab prüfen und dort das Review abschicken."
                if teile else "" if urteil != "kommentieren" else "Nichts zu übertragen – alles ist schon als Entwurf in GitLab.")
    if gezaehlt["urteil"]:
        text = URTEILE[urteil] + (" · " + text if text else ".")
    if verworfen:
        text += f" {len(verworfen)} davon waren in GitLab verworfen und wurden neu angelegt."
    if veroeffentlicht:
        text += f" {veroeffentlicht} Entwurf/Entwürfe sind in GitLab schon veröffentlicht."
    if fehler and urteil_fehlt:  # nur das Urteil fehlt: das Übrige hat geklappt, nicht alles „Fehler“ nennen
        return ((text + " ✓ · " if text else "") + " | ".join(fehler) +
                f" – noch einmal „{urteil_knopf(urteil)} → GitLab“ (es ist nichts mehr zu übertragen)")
    if fehler:
        text = "Fehler: " + " | ".join(fehler) + (" – Rest: " + text if teile else "")
    return text


URTEILE = {"kommentieren": "", "genehmigen": "In GitLab genehmigt", "aendern": "In GitLab Änderungen angefordert"}


def urteil_knopf(urteil):
    """Name des Urteils wie auf der Seite (URTEILE in review_gitlab.js)."""
    return {"genehmigen": "Genehmigen", "aendern": "Ändern lassen"}.get(urteil, urteil)


def urteil_senden(mr, urteil):
    """Urteil des Reviews in GitLab setzen: genehmigen (REST approve) oder Änderungen anfordern (GraphQL
    mergeRequestRequestChanges – REST kennt das nicht). kommentieren setzt nichts."""
    gl = mr_zu(mr)
    if urteil == "genehmigen":
        try:
            glab(gl.host, f"{mr_pfad(gl)}/approve", "POST")
        except GitLabFehler:  # z. B. EOF (Verbindung ohne Antwort zu): hat es doch geklappt? Sonst einmal neu
            if not (glab(gl.host, f"{mr_pfad(gl)}/approvals") or {}).get("user_has_approved"):
                glab(gl.host, f"{mr_pfad(gl)}/approve", "POST")
    elif urteil == "aendern":
        r = glab(gl.host, "graphql", "POST", {
            "query": "mutation($p: ID!, $i: String!) { mergeRequestRequestChanges(input: {projectPath: $p, iid: $i}) "
                     "{ errors } }", "variables": {"p": gl.projekt, "i": str(gl.iid)}}) or {}
        fehler = [e.get("message", str(e)) for e in r.get("errors") or []] + \
            list(((r.get("data") or {}).get("mergeRequestRequestChanges") or {}).get("errors") or [])
        if fehler:
            raise GitLabFehler("; ".join(fehler))


_ABSCHLUSS_LAEUFT, _ABSCHLUSS_SPERRE = set(), threading.Lock()  # Waggons, deren „Review abschließen“ gerade läuft
LAEUFT_SCHON = "„Review abschließen“ läuft für diesen MR schon (anderer Tab?) – danach die Seite neu laden."


def abschliessen(mr, direkt=False, urteil="kommentieren"):
    """Kommentare als Entwürfe (Draft-Notes) in den MR übertragen; direkt: danach alle meine Entwürfe des MR
    veröffentlichen (wie „Submit review“ in GitLab: eine Benachrichtigung); urteil (URTEILE): zuletzt genehmigen bzw.
    Änderungen anfordern – das geht auch ohne Kommentare. Rückgabe (ok, text, web_url).
    Je MR nur ein Lauf gleichzeitig: zwei Läufe planten denselben Stand und legten jeden Entwurf doppelt an."""
    with _ABSCHLUSS_SPERRE:
        if mr.id in _ABSCHLUSS_LAEUFT:
            return False, LAEUFT_SCHON, (akte_lesen(mr).get("meta") or {}).get("web_url") or ""
        _ABSCHLUSS_LAEUFT.add(mr.id)
    try:
        return abschluss_lauf(mr, direkt, urteil)
    finally:
        with _ABSCHLUSS_SPERRE:
            _ABSCHLUSS_LAEUFT.discard(mr.id)


def abschluss_lauf(mr, direkt=False, urteil="kommentieren"):
    if urteil not in URTEILE:
        raise Ungueltig(f"unbekanntes Urteil {urteil!r}")
    akte = akte_lesen(mr)
    struktur = struktur_laden(akte)
    head = ((struktur or {}).get("refs") or {}).get("head_sha")
    web = (akte.get("meta") or {}).get("web_url") or ""
    proj_url = web.split("/-/merge_requests/")[0]
    meta, vorhanden = meta_und_entwuerfe(mr)  # aktueller GitLab-Stand (Abschließen ist ohnehin eine GitLab-Aktion)
    gl_head = (meta.get("diff_refs") or {}).get("head_sha")
    if (struktur or {}).get("refs", {}).get("arbeitsstand"):  # eigener MR im Arbeitsstand: Kommentare an
        head = gl_head or head  # Zeilen tragen schon den GitLab-Stand (auf_gitlab_stand), Links zeigen auf ihn
    elif head and gl_head and gl_head != head:
        return (False, f"GitLab steht auf {gl_head[:8]}, die Seite auf {head[:8]} – erst den lokalen Stand aktualisieren "
                       "(jira-review: Branch und Kommentare), dann die Seite neu laden.", meta.get("web_url") or web)
    if isinstance(vorhanden, Fehler):
        return False, f"Entwürfe nicht abrufbar: {vorhanden}", web
    try:
        veroeffentlicht, verworfen, schritte = mit_gitlab_abgleichen(
            mr, vorhanden, lambda akte: abschluss_planen(akte, vorhanden, sende_reihenfolge(mr, akte)))
    except Fehler as e:
        return False, f"Kommentare des MR nicht abrufbar: {e}", web
    gezaehlt, fehler, urteil_fehlt = Counter(), [], False
    for s in schritte:
        try:
            gitlab_id, gitlab_art = schritt_ausfuehren(mr, s, head, proj_url, struktur)
        except Fehler as e:
            fehler.append(f"{s.ort}: {e}")
            continue
        with akte_bearbeiten(mr) as akte:  # sofort eintragen: vergebene gitlab_ids überstehen einen Abbruch
            noch_da = schritt_eintragen(akte, s, gitlab_id, gitlab_art)
        if not noch_da and s.art == "anlegen" and gitlab_id:  # währenddessen gelöscht: nicht verwaisen lassen
            try:
                glab(mr_zu(mr).host, f"{mr_pfad(mr_zu(mr))}/draft_notes/{gitlab_id}", "DELETE")
            except Fehler:
                pass
            continue
        gezaehlt[s.art] += 1
        gezaehlt["allgemein"] += s.art == "anlegen" and gitlab_art == "allgemein"
    teile = []
    if not fehler and direkt and (schritte or vorhanden):
        try:
            glab(mr_zu(mr).host, f"{mr_pfad(mr_zu(mr))}/draft_notes/bulk_publish", "POST")
            gezaehlt["publiziert"] = 1
            verloren = []
            teile = mr_gitlab_holen(mr, verloren)  # Entwürfe sind weg: als veröffentlicht erkennen, Diskussionen dazu holen
            if verloren:
                fehler.append(f"{len(verloren)} Kommentar(e) hat GitLab beim Veröffentlichen verworfen, wieder lokal: "
                              + ", ".join(verloren) + " – noch einmal „Review abschließen“ sendet sie als allgemeinen "
                              "Kommentar mit Link")
        except Fehler as e:
            fehler.append(f"Veröffentlichen: {e} – die Entwürfe liegen in GitLab")
    if not fehler and URTEILE[urteil]:
        try:
            urteil_senden(mr, urteil)
            gezaehlt["urteil"] = 1
        except Fehler as e:
            fehler.append(f"{urteil_knopf(urteil)} fehlgeschlagen ({e})")
            urteil_fehlt = True
    if not fehler:
        with akte_bearbeiten(mr) as akte:
            akte["abgeschlossen"] = jetzt()
    text = abschluss_meldung(gezaehlt, veroeffentlicht, verworfen, fehler, direkt, urteil, urteil_fehlt)
    return not fehler, " · ".join([text] + [t for t in teile if "veröffentlicht" not in t]), web
