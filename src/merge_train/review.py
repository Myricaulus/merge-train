"""Review im Kern (GL3a): Seitenstruktur, Ansicht/Zeile zuordnen, Fäden, Stand, Abhaken, Agent-Hinweise –
Kommentare anlegen und ändern (staged), Hinweise übernehmen. Kein GitLab-API-Aufruf: der GitLab-Teil sitzt in
review_gitlab.py, der Kern erreicht ihn über die Kern-Schicht (schicht_gitlab.py, GITLAB)."""
import hashlib, os, tempfile
from .einstellungen import jetzt
from .syntax import darstellen, zeilen_tokens
from .zeilen import alt_zeile, diff_enden, im_diff, kontext_zeile, zeile_ungefaehr, zeile_vorwaerts, zurueck_diffs
from .diff_html import datei_html, datei_schluessel, datei_tabelle, md_vorschau, spaeter_grund
from .git import git, inhalt, zerlegen
from .akte import (akte_datei, akte_lesen, aktion_ausfuehren, ausstehend, datei_index, diskussion_abgehakt,
    diskussion_stand, hinweis_stand, in_gitlab, kommentar_stand, diskussionen_stand, eintrag_entfernen,
    kommentar_anhaengen, kommentar_status, review_kommentare, struktur_laden)
from .hinweise import hinweis_dateien, hinweise_aufloesen, pfad_norm
from .ansichten import ansicht_lesen
from .seite import ansicht_struktur, branch_seite, struktur_der_seite
from .zuhoerer import horcht, kontext
from .beobachter import seite_veraltet

def stand(waggon, akte):
    teile = [akte.get("struktur") or ""]
    teile.append(horcht(waggon) or "")  # „🎧 … hört zu“ soll sich auch ohne neue Nachricht aktualisieren
    k = kontext(waggon)
    teile.append(str(k and k["prozent"]))  # Kontext-Füllstand im HUD
    for p in [akte_datei(waggon)] + (hinweis_dateien(waggon, akte) if akte.get("gitlab") else []):
        try:
            s = os.stat(p); teile.append(f"{p}:{s.st_mtime_ns}:{s.st_size}")
        except OSError:
            teile.append(p + ":-")
    return hashlib.sha1("|".join(teile).encode()).hexdigest()[:16]


def gitlab_reihenfolge(akte, kommentare, hinweise):
    """Reihenfolge der Box „GitLab-Kommentare“ = Sende-Reihenfolge bei „Review abschließen“: ids der Kommentare und keys
    der offenen Hinweise. Vom Nutzer sortiert (st["reihenfolge"]), Neues an seiner Stelle nach Datei und Zeile."""
    nat = lambda x: (x["datei"] if x.get("datei") is not None else -1, x.get("b") or x.get("a") or 0)
    eintraege = sorted([(x["id"], x) for x in kommentare if x["status"] != "loeschen"] +
                       [(h["key"], h) for h in hinweise if h["status"] == "offen"], key=lambda e: nat(e[1]))
    da = dict(eintraege)
    out = [i for i in akte.get("reihenfolge") or [] if i in da]
    gesetzt = set(out)
    for i, x in eintraege:
        if i not in gesetzt:
            out.insert(next((j for j, o in enumerate(out) if nat(da[o]) > nat(x)), len(out)), i)
    return out


def kommentare_fuer_seite(akte, struktur):
    """Review-Kommentare, wie die Seite sie braucht: Datei-Index, im Diff, Stufe; allgemein = geht trotz Ort als
    allgemeiner Kommentar mit Link (position_moeglich)."""
    out = []
    for k in review_kommentare(akte):
        if k.get("gitlab_weg") and (k.get("gitlab_diskussion") or k.get("antwort_auf")):
            continue  # veröffentlicht: steht als Thread bzw. als Antwort in diskussionen_fuer_seite
        i = datei_index(struktur, k.get("path"))
        f = struktur["dateien"][i] if i is not None else None
        a, b = k.get("a"), k.get("b")
        von = (k.get("refs") or {}).get("head_sha")
        if k.get("path") and b and von and von != struktur["refs"]["head_sha"]:  # z. B. GitLab-Stand im Arbeitsstand
            b = zeile_ungefaehr(struktur["ordner"], von, struktur["refs"]["head_sha"], k["path"], b)[0]
            a = alt_zeile(f, b) if f and b else None
        out.append({"id": k["id"], "text": k["text"], "path": k.get("path"), "a": a, "b": b,
                    "datei": i, "im_diff": bool(f and (a or b) and im_diff(f, a, b)),
                    "allgemein": bool(k.get("path") and not k.get("antwort_auf") and not position_moeglich(struktur, k)),
                    "finding": k.get("finding"), "agent": k.get("agent"), "hinweis": k.get("hinweis"), "status": kommentar_status(k),
                    "antwort_auf": k.get("antwort_auf"), **dict(zip(("stand", "wer"), kommentar_stand(k)))})
    return out


def ort_im_diff(struktur, pfad, eintrag, b, unter=None):
    """Ort eines Eintrags (Faden, Diskussion) im Diff des aktuellen Stands: (Datei-Index, a, im Diff, unter-Meldung).
    a = das gemerkte a, wenn kein b, sonst die aktuelle Zeile b. Liegt b außerhalb des Diff, gibt es die unter-Meldung
    – außer der Aufrufer hat schon eine. Kontextzeilen hängen unter dem Dateinamen („aufklappen")."""
    i = datei_index(struktur, pfad)
    f = struktur["dateien"][i] if i is not None else None
    a = alt_zeile(f, b) if f and b else (eintrag.get("a") if not eintrag.get("b") else None)
    drin = bool(f and (a or b) and im_diff(f, a, b))
    if f and b and not drin and not unter:
        unter = f"Zeile {b} liegt außerhalb der Änderungen"
    return i, a, drin, unter


def diskussionen_fuer_seite(akte, struktur):
    """Alle GitLab-Diskussionen als Threads für die Seite, in der Form der Gesprächsfäden (gespraech_daten) mit
    ziel "gitlab": eigene veröffentlichte Kommentare wie die anderer, Nachrichten (von ich | andere; eigene
    Antwort-Entwürfe ungesendet mit ihrer Stufe), Stand (entwurf | wartet | antwort | erledigt), Ort auf den Stand der
    Seite umgerechnet. Bei eigenen gilt der Ort des Kommentars (allgemein gesendete stehen so an ihrer Zeile)."""
    eigene = {(k.get("gitlab_diskussion") or {}).get("id"): k for k in review_kommentare(akte) if k.get("gitlab_weg")}
    head, ordner, web = struktur["refs"]["head_sha"], struktur["ordner"], (akte.get("meta") or {}).get("web_url") or ""
    ich_id = akte.get("ich_id")
    out = []
    lokal = bool(struktur["refs"].get("arbeitsstand"))
    gl_head = ((akte.get("meta") or {}).get("diff_refs") or {}).get("head_sha")  # ohne Stand in der Position: GitLabs
    for d in akte.get("diskussionen") or []:
        k = eigene.get(d["id"])
        ort = k if k else d
        von = ((k.get("refs") or {}).get("head_sha") if k else d.get("head_sha")) or gl_head or head
        b, unter, geaendert = ort.get("b"), None, None
        anker = (akte.get("anker") or {}).get(str(d["id"]))  # „passt hier“: vom Nutzer bestätigter Ort
        if anker and ort.get("path"):
            von, b = anker["head_sha"], anker["b"]
        if ort.get("path") and b:
            neu, anders = zeile_ungefaehr(ordner, von, head, ort["path"], b)
            if neu is None:
                unter = f'Zeile {b} gibt es nicht mehr' + (" im Arbeitsstand" if lokal else "")
            elif anders:  # Zeile selbst geändert: bleibt etwa an ihrer Stelle, markiert (docs/ein-waggon.md)
                geaendert = {"text": "lokal geändert" if lokal else "seit dem Kommentar geändert", "zeile": b,
                             "damals": zeile_text(ordner, von, ort["path"], b)}
            b = neu
        i, a, drin, unter = ort_im_diff(struktur, ort.get("path"), ort, b, unter)
        von = lambda wer_id: "ich" if wer_id == ich_id else "andere"
        nachrichten = [{"id": d.get("note_id"), "von": "ich" if k else von(d.get("wer_id")), "wer": d["wer"],
                        "text": k["text"] if k else d["text"], "zeit": d["zeit"], "gesendet": d["zeit"]}]
        nachrichten += [{"id": x.get("id"), "von": von(x.get("wer_id")), "wer": x.get("wer"), "text": x.get("text"),
                         "zeit": x.get("zeit"), "gesendet": x.get("zeit")} for x in d.get("antworten") or []]
        entwuerfe = [{"id": e["id"], "von": "ich", "text": e["text"], "zeit": e.get("erstellt"), "gesendet": None,
                      "stufe": kommentar_status(e)} for e in review_kommentare(akte)
                     if e.get("antwort_auf") == d["id"] and kommentar_status(e) not in ("weg", "loeschen")]
        # veröffentlichte Antworten, die „MR-Daten“ noch nicht geholt hat: als gesendete Nachricht, bis GitLabs da ist.
        # Erkannt am gleichen Text einer eigenen Antwort (die gitlab_id ist die der Draft-Note, nicht die der Notiz).
        eigene_texte = {(x.get("text") or "").strip() for x in d.get("antworten") or [] if x.get("wer_id") == ich_id}
        nachrichten += [{"id": e["id"], "von": "ich", "text": e["text"], "zeit": e.get("erstellt"), "gesendet": e.get("erstellt")}
                        for e in review_kommentare(akte) if e.get("antwort_auf") == d["id"] and e.get("gitlab_weg")
                        and (e.get("gitlab_text") or e["text"]).strip() not in eigene_texte]
        erledigt, abgehakt = d.get("erledigt"), diskussion_abgehakt(akte, d)
        stand_, wer = diskussion_stand(akte, d)
        out.append({"id": "gl:" + str(d["id"]), "ziel": "gitlab", "diskussion": d["id"], "kommentar": k["id"] if k else None,
                    "hinweis": k.get("hinweis") if k else None,
                    "finding": k.get("finding") if k else None, "agent": k.get("agent") if k else None, "text": nachrichten[0]["text"], "path": ort.get("path"),
                    "a": a, "b": b, "datei": i, "im_diff": drin, "unter": unter if i is not None else None, "problem": unter,
                    "geaendert": geaendert, "anker": bool(anker),
                    "stand": stand_, "wer": wer, "loesbar": d.get("loesbar"), "nachrichten": nachrichten + entwuerfe, "links": [],
                    "erledigt": dict(erledigt, von=von(erledigt.get("wer_id"))) if erledigt else None, "abgehakt": abgehakt,
                    "url": f'{web}#note_{d["note_id"]}' if web and d.get("note_id") else web})
    return out


def diskussion_abhaken(akte, eingabe):
    """☑ abwarten / doch dran: nur in der Akte, GitLab bleibt offen. Abwarten gibt den Ball ohne Antwort ab (Stand
    wartet), bis ein anderer danach schreibt."""
    did = eingabe.get("diskussion")
    if not diskussion_finden(akte, did):
        return False, "Diskussion nicht gefunden – „↻ MR-Daten“"
    ab = akte.setdefault("diskussionen_abgehakt", {})
    if eingabe.get("aktion") == "abhaken":
        ab[str(did)] = jetzt()
    else:
        ab.pop(str(did), None)
    return True, ""


def diskussion_anker(waggon, akte, eingabe):
    """„passt hier“: der Ort, an dem die Seite (eingabe.seite) die Diskussion gerade zeigt, wird ihr Anker (Stand der
    Seite + Zeile); die Marke „lokal geändert“ verschwindet, von dort wandert sie weiter mit. Den Ort rechnet der Server
    selbst (diskussionen_fuer_seite), nicht die Seite."""
    did = eingabe.get("diskussion")
    struktur = seiten_struktur(waggon, eingabe.get("seite"), akte=akte)
    if not diskussion_finden(akte, did) or not struktur:
        return False, "Diskussion oder Stand der Seite nicht gefunden – Seite neu laden"
    x = next((x for x in diskussionen_fuer_seite(akte, struktur) if x["diskussion"] == did), None)
    if not x or not x.get("path") or not x.get("b"):
        return False, "Die Diskussion steht an keiner Zeile"
    akte.setdefault("anker", {})[str(did)] = {"head_sha": struktur["refs"]["head_sha"], "b": x["b"], "zeit": jetzt()}
    return True, ""


def zeile_text(ordner, sha, pfad, n):
    """Code der Zeile n von pfad im Stand sha ("" wenn nicht lesbar)."""
    zeilen = (inhalt(ordner, sha, pfad) or "").split("\n")
    return zeilen[n - 1].strip() if 0 < n <= len(zeilen) else ""


def seite_grundlage(waggon, seite=None):
    """Akte und Struktur der Seite für die Datenfunktionen (gespraech_daten, review_daten): (Akte, Struktur, Fehler).
    Struktur None ohne Fehler: ohne Schlüssel seite – dann holt der Aufrufer den Stand der aktuellen Seite selbst
    herein. Ist seite angegeben und unbekannt: (Akte, None, Fehlerdict zum Zurückgeben)."""
    akte = akte_lesen(waggon)
    struktur = seiten_struktur(waggon, seite, akte=akte)
    if struktur is None and seite:
        return akte, None, {"ok": False, "text": "Seite unbekannt – neu laden"}
    return akte, struktur, None


def review_daten(mr, ansicht=None, seite=None):
    """Review der Seite mit Schlüssel seite (ohne: der zuletzt gebauten, sonst neu gebaut): Kommentare, Hinweise,
    Diskussionen auf ihren Stand umgerechnet."""
    akte, struktur, fehler = seite_grundlage(mr, seite)
    if fehler:
        return fehler
    if struktur is None:
        _, struktur = branch_seite(mr)
        akte = akte_lesen(mr)
    hinweise, quellen = hinweise_aufloesen(mr, akte, struktur)
    for h in hinweise:
        h["stand"], h["wer"] = hinweis_stand(h)
    kommentare = kommentare_fuer_seite(akte, struktur)
    diskussionen = diskussionen_fuer_seite(akte, struktur)
    reihenfolge = gitlab_reihenfolge(akte, kommentare, hinweise)  # im ganzen MR, vor dem Übertragen in eine Ansicht
    ausserhalb = 0
    if ansicht:  # Zeilen in die Ansicht übertragen; Einträge in anderen Dateien zählen nur
        ansicht_seite = ansicht_struktur(struktur, ansicht)
        vorher = len(kommentare) + sum(1 for h in hinweise if h["status"] == "offen")
        kommentare = ansicht_zuordnen(struktur, ansicht_seite, kommentare)
        hinweise = ansicht_zuordnen(struktur, ansicht_seite, hinweise)
        diskussionen = ansicht_zuordnen(struktur, ansicht_seite, diskussionen)
        ausserhalb = vorher - len(kommentare) - sum(1 for h in hinweise if h["status"] == "offen")
    return {"ok": True, "kommentare": kommentare, "hinweise": hinweise, "diskussionen": diskussionen,
            "diskussionen_stand": diskussionen_stand(akte), "quellen": quellen, "stand": stand(mr, akte),
            "web_url": (akte.get("meta") or {}).get("web_url") or "", "ausstehend": ausstehend(akte), "ausserhalb": ausserhalb,
            "in_gitlab": in_gitlab(akte),
            "reihenfolge": reihenfolge}


def seiten_struktur(waggon, seite=None, ansicht=None, akte=None):
    """Struktur, die eine Seite zeigt, ganz oder ihre Ansicht: seite = Schlüssel der Seite (MR.seite) – so rechnet der
    Server gegen genau ihren Stand, auch wenn inzwischen ein neuerer gebaut ist. Ohne seite (CLI): die zuletzt gebaute
    (akte.struktur). None: unbekannt."""
    struktur = struktur_der_seite(waggon, seite) if seite else struktur_laden(akte or akte_lesen(waggon))
    if ansicht and struktur:
        struktur = ansicht_struktur(struktur, ansicht)
    return struktur


def datei_fassung(struktur, i):
    """Der Diff-Eintrag und die (alten, neuen) Texte von Datei i der Struktur. (None, None, None): sie steht nicht
    mehr im Diff. IndexError/TypeError: unbekanntes i."""
    if i < 0:
        raise IndexError
    f = struktur["dateien"][i]
    von, bis = diff_enden(struktur)
    out = git(struktur["ordner"], "-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff", "-M", "-U3",
              von, bis, "--", *dict.fromkeys([f["alt"], f["neu"]]), check=False)
    d = next((x for x in zerlegen(out or "") if x["neu"] == f["neu"]), None)
    if d is None:
        return None, None, None
    alt = inhalt(struktur["ordner"], von, d["alt"]) or "" if d["status"] != "neu" else ""
    neu = inhalt(struktur["ordner"], bis, d["neu"]) or "" if d["status"] != "gelöscht" else ""
    return d, alt, neu


def datei_nachladen(struktur, i):
    """Diff einer zunächst ausgelassenen (großen/generierten) Datei."""
    try:
        d, alt, neu = datei_fassung(struktur, i)
    except (TypeError, IndexError):
        return {"ok": False, "text": "unbekannte Datei – Seite neu laden"}
    if d is None:
        return {"ok": False, "text": "Diff nicht gefunden"}
    return {"ok": True, "html": datei_tabelle(d, alt, neu, luecken=True) + md_vorschau(d, alt, neu)}


def datei_teil(struktur, i):
    """Datei i als Einzelteil ([Schlüssel, komplettes html mit id und Schlüssel]) – für den Tausch (api/diff): eine
    geänderte oder neue Datei, die die Seite nicht sofort gerendert hat (ab ERSTE_DATEIEN). None: nicht im Diff."""
    try:
        d, alt, neu = datei_fassung(struktur, i)
    except (TypeError, IndexError):
        return None
    if d is None:
        return None
    return [datei_schluessel(d), datei_html(i, d, alt, neu, luecken=True, spaeter=spaeter_grund(d))]


_TOKENS = {}


def zeilen_daten(struktur, pfad, von, bis, stand=None):
    """Zeilen von..bis (neue Seite: MR-Stand bzw. Stand der Ansicht; stand: ein anderer Commit, see_also "ref") als
    HTML – zum Nachladen von Kontext und fürs Popup."""
    head = stand or (diff_enden(struktur)[1] if struktur and struktur.get("refs") else None)
    if not head:
        return {"ok": False, "text": "MR-Stand unbekannt – Seite neu laden"}
    pfad = pfad_norm(pfad)
    text = inhalt(struktur["ordner"], head, pfad)
    if text is None:
        return {"ok": False, "text": f"{pfad} gibt es im Stand {head[:8]} nicht"}
    zeilen = text.replace("\r\n", "\n").split("\n")
    if zeilen and zeilen[-1] == "":
        zeilen.pop()
    k = (struktur["ordner"], head, pfad)
    if k not in _TOKENS:
        if len(_TOKENS) > 40:
            _TOKENS.clear()
        _TOKENS[k] = zeilen_tokens(text, pfad)
    toks = _TOKENS[k]
    von = max(1, von); bis = min(len(zeilen), bis, von + 4999)
    return {"ok": True, "n": len(zeilen), "von": von, "bis": bis, "sha": head,
            "zeilen": [darstellen(toks[i - 1] if toks and i <= len(toks) else None, zeilen[i - 1], [], "")
                       for i in range(von, bis + 1)]}


def vergleich_daten(struktur, a, b, bereich_a=None, bereich_b=None, stand_b=None):
    """Zwei Dateien des MR-Stands gegeneinander (see_also mit "diff") nebeneinander als Tabelle: ganz oder nur je ein
    Bereich (von, bis); die Zeilennummern bleiben die der Dateien. stand_b: b aus diesem Commit (see_also "ref")."""
    head = diff_enden(struktur)[1] if struktur and struktur.get("refs") else None
    if not head:
        return {"ok": False, "text": "MR-Stand unbekannt – Seite neu laden"}
    a, b = pfad_norm(a), pfad_norm(b)
    ta, tb = inhalt(struktur["ordner"], head, a), inhalt(struktur["ordner"], stand_b or head, b)
    for p, t, s in ((a, ta, head), (b, tb, stand_b or head)):
        if t is None:
            return {"ok": False, "text": f"{p} gibt es im Stand {s[:8]} nicht"}
    teile = []
    for t, bereich in ((ta, bereich_a), (tb, bereich_b)):
        zeilen = t.splitlines(keepends=True)
        von, bis = bereich if bereich and bereich[0] else (1, len(zeilen))
        von = max(1, min(von, len(zeilen) or 1)); bis = max(von, min(bis or von, len(zeilen)))
        teile.append((von, bis, "".join(zeilen[von - 1:bis])))
    with tempfile.TemporaryDirectory() as tmp:
        pa, pb = os.path.join(tmp, "a"), os.path.join(tmp, "b")
        for pfad, (_, _, text) in ((pa, teile[0]), (pb, teile[1])):
            with open(pfad, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        roh = git(struktur["ordner"], "diff", "--no-index", "--no-color", "--no-ext-diff", "-U1000000", pa, pb,
                  check=False, ok=(0, 1))
    dateien = zerlegen(roh or "")
    teil = bereich_a or bereich_b
    d = dateien[0] if dateien else {"hunks": [], "binaer": False, "plus": 0, "minus": 0,
                                    "leer": f"beide {'Bereiche' if teil else 'Dateien'} sind gleich"}
    for h in d["hunks"]:  # Nummern der Ausschnitte → Nummern in den Dateien
        h["a"] += teile[0][0] - 1; h["b"] += teile[1][0] - 1
    d.update(alt=a, neu=b)
    return {"ok": True, "sha": head, "plus": d["plus"], "minus": d["minus"], "html": datei_tabelle(d, ta, tb),
            "a": [teile[0][0], teile[0][1]] if bereich_a else None, "b": [teile[1][0], teile[1][1]] if bereich_b else None}


def zeile_aus_klick(struktur, d, ansicht):
    """Klick auf eine Zeilennummer (datei, a, b, sha der Seite) → (fehler, {path, old_path, a, b}) im MR-Stand."""
    if not struktur or d.get("sha") != struktur["refs"].get("head_sha"):
        return "Der MR hat inzwischen einen neuen Stand – bitte Seite neu laden.", None
    seite = ansicht_struktur(struktur, ansicht) if ansicht else struktur
    try:
        f = seite["dateien"][int(d["datei"])]
    except (ValueError, IndexError, TypeError):
        return "unbekannte Datei", None
    a = int(d["a"]) if d.get("a") is not None else None
    b = int(d["b"]) if d.get("b") is not None else None
    if (a is None and b is None) or not (im_diff(f, a, b) or kontext_zeile(f, a, b)):
        return "Zeile nicht im Diff", None
    if ansicht:  # „seit“: rechts ist der MR-Stand → Zeile im MR-Diff bestimmen
        i = datei_index(struktur, f["neu"])
        if b is None or i is None:
            return "Hier nur auf der rechten Seite (MR-Stand) kommentierbar", None
        f = struktur["dateien"][i]
        a = alt_zeile(f, b)
        if not (im_diff(f, a, b) or kontext_zeile(f, a, b)):
            return "Zeile lässt sich im MR nicht zuordnen", None
    return None, {"path": f["neu"], "old_path": f["alt"], "a": a, "b": b}


NUR_LESEN = "Diese Ansicht ist nur zum Lesen – Kommentare im ganzen MR oder in „seit diesem“ bearbeiten."


def kommentar_neu(waggon, akte, eingabe, ansicht):
    """Neuer Review-Kommentar (staged): aus einem übernommenen Hinweis (draft), an der geklickten Zeile oder allgemein."""
    struktur = seiten_struktur(waggon, eingabe.get("seite"), akte=akte)
    if eingabe.get("seite") and (not struktur or seite_veraltet(waggon, eingabe["seite"], akte)):
        return False, "Der MR hat inzwischen einen neuen Stand – bitte Seite neu laden."  # GitLab-Position braucht ihn
    text = str(eingabe.get("text") or "").strip()
    k = {"id": hashlib.sha1(os.urandom(16)).hexdigest()[:10], "refs": (struktur or {}).get("refs"),
         "erstellt": jetzt()}
    h = None
    if eingabe.get("hinweis"):
        h = next((h for h in hinweise_aufloesen(waggon, akte, struktur)[0] if h["key"] == eingabe["hinweis"]), None)
        if not h:
            return False, "Hinweis nicht mehr vorhanden – Seite neu laden."
        if ansicht and h["path"] and not h["b"]:
            return False, "Der Hinweis lässt sich hier keiner Zeile zuordnen – im ganzen MR übernehmen."
        i = h["datei"]
        k.update(text=text or h["text"], path=h["path"] or None, a=h["a"], b=h["b"], finding=h["finding"],
                 agent=h.get("agent"), hinweis=h["key"], old_path=struktur["dateien"][i]["alt"] if i is not None else h["path"])
        antwort = (h.get("extra") or {}).get("reply_to")
        if antwort:  # Antwortentwurf: wird Antwort in der Diskussion (wie antwort_entwurf), Ort wie die Diskussion
            d = diskussion_finden(akte, str(antwort))
            if not d:
                return False, "Die Diskussion zu dieser Antwort ist nicht mehr da – „↻ MR-Daten“."
            k.update(antwort_auf=d["id"], path=d.get("path"), a=d.get("a"), b=d.get("b"))
    elif eingabe.get("datei") is not None:
        fehler, ort = zeile_aus_klick(struktur, eingabe, ansicht)
        if fehler:
            return False, fehler
        k.update(text=text, **ort)
    else:
        k.update(text=text, path=None, a=None, b=None)
    if not k["text"]:
        return False, "leerer Kommentar"
    if struktur and struktur["refs"].get("arbeitsstand") and k.get("path") and k.get("b") and not k.get("antwort_auf"):
        fehler = auf_gitlab_stand(akte, struktur, k)
        if fehler:
            return False, fehler
    if k.get("hinweis"):
        if h and h.get("entwurf"):  # Agent-Entwurf der Akte: ist mit dem Übernehmen erledigt, kein Status, der liegen bleibt
            k["entwurf"] = True
            akte["agent_entwuerfe"] = [e for e in akte["agent_entwuerfe"] if e["id"] != h["entwurf"]]
        else:
            akte["hinweise"][k["hinweis"]] = "uebernommen"
        akte["reihenfolge"] = [k["id"] if x == k["hinweis"] else x for x in akte.get("reihenfolge") or []]  # Platz behalten
    kommentar_anhaengen(akte, k)
    return True, ""


def auf_gitlab_stand(akte, struktur, k):
    """Kommentar an einer Zeile im Arbeitsstand eines eigenen MR: GitLab kennt nur seinen Stand. Entspricht die Zeile
    dort dem Code hier, bekommt k Zeile und refs im GitLab-Stand; sonst Fehlertext (erst pushen). docs/ein-waggon.md"""
    gl = (akte.get("meta") or {}).get("diff_refs") or {}
    if not gl.get("head_sha"):
        return "GitLab-Stand unbekannt – „↻ MR-Daten“"
    head, ordner = struktur["refs"]["head_sha"], struktur["ordner"]
    b = zeile_vorwaerts(ordner, head, gl["head_sha"], k["path"], k["b"])
    if b is None or zeile_text(ordner, head, k["path"], k["b"]) != zeile_text(ordner, gl["head_sha"], k["path"], b):
        return (f'Zeile {k["b"]} ist lokal geändert – ein GitLab-Kommentar geht hier erst nach dem Push. Fragen an den '
                "Agenten gehen als KI-Thread.")
    k.update(b=b, refs={"base_sha": gl.get("base_sha"), "start_sha": gl.get("start_sha"), "head_sha": gl["head_sha"]})
    return None


def kommentare_sortieren(mr, akte, eingabe, ansicht):
    """Box „GitLab-Kommentare“ umsortiert (bestimmt die Sende-Reihenfolge)."""
    ids = eingabe.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return False, "Reihenfolge ungültig"
    akte["reihenfolge"] = ids
    return True, ""


# Aktionen an einem bestehenden Kommentar: (st, kommentar, d) → (ok, text)

def kommentar_aendern(akte, k, eingabe):
    text = str(eingabe.get("text") or "").strip()
    if not text:
        return False, "leerer Kommentar"
    k["text"] = text
    return True, ""


def kommentar_loeschen(akte, k, eingabe):
    """Schon in GitLab: dort beim Abschließen löschen (staged „loeschen“), sonst gleich weg."""
    if k.get("hinweis") and not k.get("entwurf"):  # aus der Review-JSON: wieder als verworfener Hinweis sichtbar
        akte["hinweise"][k["hinweis"]] = "verworfen"
    if k.get("gitlab_id") and not k.get("gitlab_weg"):
        k["geloescht"] = True
    else:
        eintrag_entfernen(akte, k)
    return True, ""


def kommentar_wiederherstellen(akte, k, eingabe):
    k.pop("geloescht", None)
    return True, ""


def diskussion_finden(akte, did):
    return next((d for d in akte.get("diskussionen") or [] if d.get("id") == did), None) if did else None


def hinweis_verwerfen(akte, key):
    akte["hinweise"][key] = "verworfen"
    return True, ""


def hinweis_zurueck(akte, key):
    akte["hinweise"].pop(key, None)
    return True, ""


AM_HINWEIS = {"verwerfen": hinweis_verwerfen, "zurueck": hinweis_zurueck}


def hinweis_aktion(mr, eingabe):
    """Agent-Hinweis (draft) verwerfen oder zurückholen. Übernehmen ist „neu“ in KOMMENTAR_AKTIONEN."""
    ansicht = ansicht_lesen(eingabe.get("ansicht"))
    if ansicht and ansicht[0] == "commit":
        return False, NUR_LESEN
    aktion = AM_HINWEIS.get(eingabe.get("aktion"))
    if not aktion:
        return False, "unbekannte Aktion"
    return aktion_ausfuehren(mr, lambda akte: aktion(akte, str(eingabe.get("key") or "")))


def position_moeglich(struktur, k):
    """Darf k als Draft-Note an seiner Zeile hängen? Nur an einer Datei im MR-Diff: an jeder anderen nimmt GitLab die
    Draft-Note zwar an, beim Veröffentlichen scheitert aber die DiffNote und GitLab löscht sie still (mit allen
    anderen Entwürfen). Gleiches gilt für einen Kommentar, den GitLab schon einmal so verworfen hat (ohne_position).
    struktur None (unbekannt): versuchen, abschluss_lauf merkt einen Verlust."""
    if k.get("ohne_position"):
        return False
    return struktur is None or datei_index(struktur, k["path"]) is not None or datei_index(struktur, k.get("old_path")) is not None


def ansicht_zuordnen(haupt, ansicht_seite, eintraege):
    """Kommentare/Hinweise (Zeilen im MR-Stand) in die Ansicht übertragen. Ändert die Einträge:
    datei/a/b/im_diff in Ansichts-Zeilen, „unter“ = Hinweistext, wenn sie unter dem Dateinamen stehen,
    „lesen“ = nicht änderbar, „mr_b“/„mr_a“ = Zeile im MR-Stand. Rückgabe: Einträge in Dateien der Ansicht.
    Ein commit außerhalb des Review-Bereichs ordnet keine zu (Fäden gehören zum Bereich des Waggons): nur allgemeine."""
    ans = ansicht_seite["ansicht"]
    commit = ans["art"] == "commit"
    ausserhalb = commit and ans.get("ausserhalb")
    zurueck = zurueck_diffs(ansicht_seite["ordner"], ans["bis"], haupt["refs"]["head_sha"],
                            {x["path"] for x in eintraege if x.get("path")}) if commit and not ausserhalb else {}
    out = []
    for x in eintraege:
        x["mr_a"], x["mr_b"] = x.get("a"), x.get("b")
        x["lesen"] = commit
        if not x.get("path"):  # allgemein
            out.append(x); continue
        if ausserhalb:
            continue
        rueckweg = zurueck.get(x["path"])
        if rueckweg and rueckweg["status"] == "neu":
            continue  # Datei gab es nach dem Commit an diesem Pfad noch nicht
        i = datei_index(ansicht_seite, rueckweg["alt"] if rueckweg else x["path"])
        if i is None:
            continue  # Datei ist in dieser Ansicht nicht geändert
        f = ansicht_seite["dateien"][i]
        b, unter = x.get("b"), None
        if b and rueckweg:
            b = alt_zeile(rueckweg, b)  # Zeile im MR-Stand → Zeile nach dem Commit (None = später geändert)
            if b is None:
                unter = f'Zeile {x["mr_b"]} wurde nach diesem Commit noch geändert'
        elif not b:
            unter = ("Kommentar zur alten Seite des MR – hier nicht zuzuordnen" if x.get("a")
                     else x.get("problem") or "ohne Zeile")
            if not commit:
                x["lesen"] = True
        a = alt_zeile(f, b) if b else None
        zeile_im_diff = bool(b and im_diff(f, a, b))
        if b and not zeile_im_diff:
            unter = f"Zeile {b} liegt außerhalb der Änderungen" + (" dieses Commits" if commit else "")
        x.update(datei=i, a=a, b=b, im_diff=zeile_im_diff, unter=unter)
        if b and "problem" in x:
            x["problem"] = None
        out.append(x)
    return out
