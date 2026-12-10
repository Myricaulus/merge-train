"""merge-train agent …: die Befehle für den Agenten (status, feedback, antworten, horchen, kommentar, thread, zeigen, pruefen)."""
import argparse, glob, hashlib, json, os, re, shlex, shutil, subprocess, sys, time
from datetime import datetime
from .einstellungen import ARBEITSSTAND, DATEN, INSTANZ, KONF, KONFIG_DATEI, SKRIPT, ersetzen, jetzt, konfig_maengel, melden
from .waggon import Fehler, Waggon
from .git import STAND_TEXT, fehlende_zweige, git, inhalt, kurzpfad, projekt_ordner, stand_zu_gitlab, statistik
from .zeilen import bereich_anfang_vorwaerts, zeile_vorwaerts
from .diff_html import zeilenzahl
from .akte import (akte_bearbeiten, akte_datei, akte_lesen, andere_zweig_akten, entwuerfe_senden, faden_anhaengen, faden_damals, faden_finden,
                   faden_geaendert, faden_status, faeden_von, kommentar_finden,
    kommentar_status, review_kommentare, struktur_laden)
from .gitlab import enc, geaenderte_dateien, glab, mr_meta_holen, mr_vollstaendig, mr_waggon
from .mr_ref import ist_mr_ref, mr_ref, mr_von, remote_info
from .hinweise import (hinweis_dateien, hinweise_aufloesen, hinweise_lesen, ort_lesen, pfad_norm, see_also_aufloesen,
                       unbelegte_namen)
from .seite import branch_seite
from .quellen import quelle
from .git import repo_klone
from .zweig import klon_waggon
from .zuhoerer import SEITE_WEG_S, _prozess, agent_datei, agent_session, horcht_datei, prompt_merken, seite_datei, todo_offen
from .review import review_daten
from .review_gitlab import kommentar_aktion
from .gespraech import alle_gespraeche, neue_nachricht
from .prozess import im_browser
from .plugins import FEHLER as PLUGIN_FEHLER  # der Import lädt die eingeschalteten Plugins

# Wer ruft an? Harnesses setzen Umgebungsvariablen: AI_AGENT (z. B. „claude-code_2-1-322_agent“, Konvention mehrerer
# Werkzeuge) oder eigene; das Modell steht im Session-Log des Harness (Claude Code, Copilot: harness_erkennen). Was
# davon nicht erkannt wird, stellt sich mit --als vor (oder MERGE_TRAIN_AGENT).
AI_AGENT_NAMEN = {"claude-code": "Claude", "claude": "Claude", "cursor": "Cursor", "gemini-cli": "Gemini",
                  "codex": "Codex", "github-copilot": "Copilot", "copilot": "Copilot"}
AGENT_UMGEBUNG = (("CLAUDECODE", "Claude"), ("CURSOR_AGENT", "Cursor"), ("GEMINI_CLI", "Gemini"),
                  ("CODEX_SANDBOX", "Codex"), ("OPENCODE", "opencode"))
VORSTELLEN = ('merge-train erkennt nicht, welcher Agent du bist – stell dich mit --als vor (nur das Modell, '
              'z. B. --als "Sonnet 4.5") oder setze MERGE_TRAIN_AGENT')


def modell_name(m):
    """Modell-id des Harness → Anzeigename: claude-opus-5-5 → Opus 5.5, mai-code-2 → MAI Code 2, gpt-6.2-sol → GPT 6.2 Sol."""
    teile = [t for t in re.split(r"[-_\s]+", re.sub(r"^claude-", "", str(m or "").strip().lower())) if t and not re.fullmatch(r"\d{8}", t)]
    out = []
    for t in teile:
        if re.fullmatch(r"[\d.]+", t) and out and re.fullmatch(r"[\d.]+", out[-1]):
            out[-1] += "." + t  # 5-5 → 5.5
        else:
            out.append(t)
    return " ".join(t.upper() if t in ("gpt", "mai", "o1", "o3", "o4") else t.capitalize() if not t[0].isdigit() else t for t in out)


def log_modell(pfad):
    """Letztes „model“ im Ende eines Session-Logs (JSONL des Harness), ohne die ganze Datei zu lesen."""
    try:
        with open(pfad, "rb") as f:
            f.seek(max(0, os.path.getsize(pfad) - 256 * 1024))
            ende = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    treffer = re.findall(r'"(?:model|newModel|selectedModel)":\s*"([\w.:-]+)"', ende)
    return treffer[-1] if treffer else None


def claude_modell():
    """Claude Code: Modell der laufenden Session aus ihrem Transkript (CLAUDE_CODE_SESSION_ID), folgt auch /model."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    if not re.fullmatch(r"[\w-]+", sid):
        return None
    basis = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return next((m for p in glob.glob(os.path.join(basis, "projects", "*", sid + ".jsonl")) for m in [log_modell(p)] if m), None)


def copilot_modell():
    """Copilot CLI setzt keine Variable, legt aber session-state/<id>/inuse.<PID>.lock an: die Elternprozesse hinauf
    nach seiner PID suchen, das Modell steht in events.jsonl derselben Session. Mehrdeutig oder nichts: None."""
    basis = os.path.join(os.environ.get("COPILOT_HOME") or os.path.expanduser("~/.copilot"), "session-state")
    if not os.path.isdir(basis):
        return None
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            return None
        sitzungen = glob.glob(os.path.join(basis, "*", f"inuse.{pid}.lock"))
        if len(sitzungen) == 1:
            return log_modell(os.path.join(os.path.dirname(sitzungen[0]), "events.jsonl")) or ""
        if sitzungen:
            return None
        try:
            pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return None
    return None


def harness_erkennen():
    """(Harness, Modell-Anzeigename oder None) aus der Umgebung, sonst (None, None)."""
    ai = (os.environ.get("AI_AGENT") or "").strip().lower()
    harness = AI_AGENT_NAMEN.get(ai.split("_")[0], ai.split("_")[0]) if ai else ""
    harness = harness or next((n for var, n in AGENT_UMGEBUNG if os.environ.get(var)), "")
    if harness == "Claude":
        m = claude_modell()
        return harness, modell_name(m) if m else None
    if not harness or harness == "Copilot":
        m = copilot_modell()
        if m is not None:
            return "Copilot", modell_name(m) if m else None
    return harness or None, None


def agent_zeile(als=None):
    """Kopfzeile für status: Wer schreibt hier? Mit Modell erkannt → alles gut; nur der Harness → parallele Sessions
    unterscheidet erst --als; nicht erkannt → wie man sich vorstellt."""
    try:
        name = agent_name(als)
    except Fehler:
        return ('Agent: nicht erkannt – an thread, antworten, kommentar, zeigen/pruefen und vorfall immer --als "<Modell>" '
                'anhängen, immer derselbe Text (z. B. --als "Sonnet 4.5")')
    if als or os.environ.get("MERGE_TRAIN_AGENT") or harness_erkennen()[1]:
        return f"Agent: {name}"
    return (f'Agent: {name} (am Harness erkannt, ohne Modell – laufen mehrere {name}-Sessions parallel, jede mit '
            '--als "<Modell>" unterscheiden)')


KLON_HILFE = "alle Gespräche dieses Klons: auch die anderer Branches mit MR (nur auf ausdrückliche Bitte des Nutzers)"


def agent_name(als=None, sonst=None):
    """Name des aufrufenden Agenten: --als, MERGE_TRAIN_AGENT, erkannt aus der Umgebung, sonst `sonst`. Ohne alles:
    Fehler (VORSTELLEN) – auf der Seite soll stehen, wer geschrieben hat, nicht „Agent“."""
    name = (als or os.environ.get("MERGE_TRAIN_AGENT") or "").strip()
    if not name:
        harness, modell = harness_erkennen()
        name = f"{harness} ({modell})" if harness and modell else harness or ""
    name = name or (sonst or "")
    if not name:
        raise Fehler(VORSTELLEN)
    return name[:40]


def gespraech_ziele(name=None, klon=False):
    """Welche Gespräche meint der Agent? Eine Kennung (repo@branch, <praefix><name> einer anderen Art, projekt:<name>)
    bzw. MR-Kennung/URL → dieser Waggon; ein Projekt oder Ordner bzw. ohne Angabe das aktuelle Repo: der Branch, den der
    Klon zeigt (klon_waggon), und Waggons anderer Arten (Plugins), deren Seite aus diesem Klon gebaut ist. klon (--klon):
    dazu die anderen Branches mit MR-Schicht – ohne den Schalter holt ein Agent auf Branch A nie die Fäden von Branch B ab.
    Rückgabe: Liste von Waggons."""
    if name:
        try:
            return [Waggon.aus_id(name)]
        except Fehler:
            pass
        if ist_mr_ref(name):
            mr = mr_ref(name, os.getcwd())
            w = mr_waggon(mr)
            if not w:
                raise Fehler(f"{mr.name}: noch keine MR-Daten – „↻ MR-Daten“ auf seiner Seite oder merge-train agent zeigen")
            return [w]
    ordner = name or os.getcwd()
    if name and not os.path.isdir(ordner):
        ordner = projekt_ordner(name)
    wurzel = repo_wurzel(ordner)
    if not wurzel:
        raise Fehler(f"kein Git-Repo und kein MR: {name or os.getcwd()}")
    eigen = klon_waggon(wurzel)
    ziele = [eigen] if eigen and (KONF["lokal"] or akte_lesen(eigen).get("gitlab")) else []
    echt = os.path.realpath(wurzel)
    for waggon in alle_gespraeche(leere=True):
        if waggon != eigen and (not waggon.branch or (klon and akte_lesen(waggon).get("gitlab"))):
            struktur = struktur_laden(akte_lesen(waggon))
            if struktur and os.path.realpath(struktur["ordner"]) == echt:
                ziele.append(waggon)
    if not ziele:
        raise Fehler(f"kein Gespräch zu {wurzel}" + (f" (Branch {eigen.branch})" if eigen and eigen.branch and not klon else ""))
    return ziele


def zeit_kurz(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m. %H:%M")
    except (TypeError, ValueError):
        return "?"


def faden_nachbarn(k, review, ohne=None):
    """GitLab-Kommentare und Agent-Hinweise an der Zeile des Fadens (damit der Agent weiß, welchen er ändern soll),
    ohne den, an dem der Faden hängt (ohne: Name aus kommentar_beschreiben)."""
    if not review or not k.get("path"):
        return []
    da = lambda x: x.get("path") == k["path"] and ((k.get("b") and x.get("b") and (k.get("ab") or k["b"]) <= x["b"] <= k["b"]) or (not k.get("b") and k.get("a") and x.get("a") == k["a"]))
    out = []
    for x in review["kommentare"]:
        if da(x) and x["status"] != "loeschen":
            out.append(kommentar_beschreiben("k", x))
    for h in review["hinweise"]:
        if da(h) and h["status"] == "offen":
            out.append(kommentar_beschreiben("h", h))
    return [x for x in out if x[0] != ohne]


def diskussion_verlauf(d):
    """Nachrichten einer GitLab-Diskussion (aus review_daten) als Text, eine Zeile je Nachricht: „wer: text“, eigene
    Antwortentwürfe (mit stufe) mit ihrer Stufe."""
    return "\n".join(f'{m.get("wer") or ("du" if m["von"] == "ich" else "?")}'
                     f'{" (Antwort, " + K_STATUS.get(m["stufe"], "staged") + ")" if m.get("stufe") else ""}: {m["text"]}'
                     for m in d["nachrichten"])


def kommentar_beschreiben(art, x):
    """(Name, Stufe, Text) eines GitLab-Kommentars für die Ausgabe: Review-Kommentar (art „k“, aus der Akte oder
    review_daten), Agent-Hinweis („h“) oder GitLab-Diskussion („d“, aus review_daten, Text = ganzer Verlauf)."""
    if art == "d":
        return f'GitLab-Diskussion {x["diskussion"]}', x["stand"], diskussion_verlauf(x)
    if art == "h":
        stufe = "draft" if x["status"] == "offen" else f'draft, {x["status"]}'
        return f'Agent-Hinweis h:{x["key"]}', f'{stufe}, {x["quelle"]} {x["finding"]}'.strip(), x["text"]
    st = x.get("status") or kommentar_status(x)
    return f'GitLab-Kommentar {x["id"]}', K_STATUS.get(st, st), x["text"]


def faden_ziel(waggon, zu, review=None):
    """Der GitLab-Kommentar, an dem ein Faden hängt (zu „k:<id>“ | „h:<key>“ | „d:<Diskussions-id>“) → (art, eintrag)
    wie bei umformulieren_ziel_finden, oder None, wenn er weg ist. Ein übernommener Hinweis ist sein Review-Kommentar."""
    art, _, kid = str(zu or "").partition(":")
    akte = akte_lesen(waggon)
    if art == "k":
        k = kommentar_finden(akte, kid)
        return ("k", k) if k else None
    if art not in ("h", "d"):
        return None
    if review is None:
        try:
            review = review_daten(waggon)
        except Fehler:
            return None
    if art == "d":
        d = next((d for d in review["diskussionen"] if str(d["diskussion"]) == kid), None)
        return ("d", d) if d else None
    h = next((h for h in review["hinweise"] if h["key"] == kid), None)
    if h and h["status"] == "offen":
        return "h", h
    k = next((k for k in review_kommentare(akte) if k.get("hinweis") == kid), None)
    return ("k", k) if k else ("h", h) if h else None


K_STATUS = {"neu": "staged", "geaendert": "staged, Änderung an einem gesendeten", "uebertragen": "sent",
            "weg": "sent, in GitLab veröffentlicht"}  # Stufen siehe AGENTS.md


def faden_ausgeben(k, wurzel, head, kontext=3, review=None, waggon=None):
    """Ein Faden für den Agenten: Ort im aktuellen Stand, Code drumherum, der GitLab-Kommentar, an dem er hängt (zu),
    die übrigen GitLab-Kommentare/Hinweise dort, Verlauf."""
    von = (k.get("refs") or {}).get("head_sha") or head
    b = zeile_vorwaerts(wurzel, von, head, k["path"], k["b"]) if k.get("path") and k.get("b") else None
    ab = bereich_anfang_vorwaerts(wurzel, von, head, k.get("path"), k.get("ab"), b)
    ort = "allgemein" if not k.get("path") else \
        f'{k["path"]}:{ab}-{b}' if ab else f'{k["path"]}:{b}' if b else (f'{k["path"]} (alte Seite, Zeile {k["a"]})' if k.get("a") and not k.get("b")
                                      else f'{k["path"]} ({faden_geaendert(k)})')
    an = f'  · an {k["an"]}' if k.get("an") else ""
    out = [f'── [{k["id"]}] {ort}{an}' + (f'  · {faden_status(k)}' if faden_status(k) != "wartet" else "")]
    if k.get("path") and b:
        t = inhalt(wurzel, head, k["path"]) or ""
        zeilen = t.split("\n")
        for i in range(max(1, (ab or b) - kontext), min(len(zeilen), b + kontext) + 1):
            out.append(f'  {"→" if (ab or b) <= i <= b else " "} {i:5} │ {zeilen[i - 1]}')
    elif faden_damals(k)[1]:
        out.append(f'      damals │ {faden_damals(k)[1]}')
    ziel = faden_ziel(waggon, k["zu"], review) if k.get("zu") and waggon else None
    if k.get("zu"):
        if ziel:
            name, status, text = kommentar_beschreiben(*ziel)
            gilt = "die Frage gilt dieser Diskussion" if ziel[0] == "d" else "der Wunsch gilt diesem Text"
            out.append(f'    HÄNGT AN {name} ({status}) – {gilt}:')
            out.append("      " + text.replace("\n", "\n      "))
        else:
            out.append("    hing an einem GitLab-Kommentar, den es nicht mehr gibt")
    for name, status, text in faden_nachbarn(k, review, ohne=ziel and kommentar_beschreiben(*ziel)[0]):
        out.append(f'    an dieser Zeile: {name} ({status}):')
        out.append("      " + text.replace("\n", "\n      "))
    for m in k["nachrichten"]:
        if m.get("gesendet") or m["von"] == "claude":
            wer = "Nutzer" if m["von"] == "ich" else (m.get("wer") or k.get("an") or "Claude")
            text = m["text"].replace("\n", "\n      ")
            out.append(f'    {wer} ({zeit_kurz(m["gesendet"] or m["zeit"])}): {text}')
    return "\n".join(out)


def am_mr(waggon):
    """Zusatz zu „(nichts offen)“: keine Fäden heißt nicht, dass am MR nichts kommentiert ist."""
    if not waggon.kann["review"]:
        return ""
    try:
        return f" · am MR: {kommentare_zahl(review_daten(waggon))} – merge-train agent kommentare {waggon.id}"
    except Fehler:
        return ""


def faeden_abholen(ziele, alle=False, markieren=True, weg=None, wer=None, vorschau=False):
    """Text mit allen Fäden des aktuellen Branches, die auf den Agenten warten (alle: auch beantwortete). Markiert
    Nachrichten als abgeholt und merkt sich den Text für die Seite (prompt_merken, weg: horchen | feedback). vorschau:
    Entwürfe zählen als gesendet, nichts wird gespeichert (prompt_vorschau)."""
    teile, gesamt, geholt, an_diskussion = [], 0, [], False
    for waggon in ziele:
        wurzel, head = quelle(waggon).ort(waggon)
        branch = quelle(waggon).branch(waggon)
        with akte_bearbeiten(waggon, speichern=markieren and not vorschau) as akte:
            if vorschau:
                entwuerfe_senden(akte, branch)
            faeden = [k for k in faeden_von(akte, branch) if faden_status(k) != "entwurf" or any(m.get("gesendet") for m in k["nachrichten"])]
            zeigen = [k for k in faeden if alle or faden_status(k) == "wartet" or faden_ungelesen(k)]
            if markieren:
                for k in zeigen:
                    for m in k["nachrichten"]:
                        if m["von"] == "ich" and m.get("gesendet") and not m.get("abgeholt"):
                            m["abgeholt"] = jetzt()
        wo = quelle(waggon).stand_kurz(waggon, branch, head, wurzel)
        kopf = (f'merge-train · {waggon.name} · {wo} · {sum(1 for k in faeden if faden_status(k) == "wartet")} '
                f'Gespräch(e) warten auf Antwort' + (f', {len(faeden)} insgesamt' if alle else ""))
        if not zeigen:
            if len(ziele) == 1:
                teile.append(kopf + "\n(nichts offen)" + am_mr(waggon))
            continue
        gesamt += len(zeigen)
        an_diskussion = an_diskussion or any(str(k.get("zu") or "").startswith("d:") for k in zeigen)
        geholt.append(waggon)
        review = None
        if waggon.kann["review"]:
            try:
                review = review_daten(waggon)
            except Fehler:
                pass
        teile += [kopf, ""] + [faden_ausgeben(k, wurzel, head, review=review, waggon=waggon) + "\n" for k in zeigen]
        teile.append("Code-Zeilen beziehen sich auf " + quelle(waggon).zeilen_stand(waggon, head) + "\n")
    if gesamt:
        teile.append('Antworten: merge-train agent antworten <id> "Text"   (umgesetzt: --erledigt · Text von stdin: -)')
        if any(waggon.kann["review"] for waggon in ziele):
            teile.append('GitLab-Kommentar umformulieren: merge-train agent kommentar <h:key | Kommentar-id | Faden-id> "Text"'
                         ' · Antwort auf eine GitLab-Diskussion vorschlagen: <Diskussions-id> (agent kommentare)')
            teile.append('Faden „HÄNGT AN“ einem Kommentar: merge-train agent kommentar <Faden-id> "Text" ändert genau diesen '
                         'und erledigt den Faden – keine Antwort im Faden, außer der Nutzer will etwas erklärt haben')
            if an_diskussion:
                teile.append('Faden „HÄNGT AN“ einer GitLab-Diskussion: Fragen im Faden beantworten (agent antworten); soll eine '
                             'Antwort nach GitLab, legt merge-train agent kommentar <Faden-id> "Text" sie als draft an (der Nutzer '
                             'übernimmt sie als Antwort in der Diskussion) und erledigt den Faden')
    text = "\n".join(teile) or "(nichts offen)"
    if markieren and weg and not vorschau:
        for waggon in geholt:
            prompt_merken(waggon, weg, text, wer)
    return text, gesamt


def ort_kurz(x):
    """Ort eines Kommentars, Hinweises oder einer Diskussion: pfad:zeile, pfad:-alt (gelöschte Zeile) oder allgemein."""
    if not x.get("path"):
        return "allgemein"
    return x["path"] + (f':{x["b"]}' if x.get("b") else f':-{x["a"]} (alt)' if x.get("a") else "")


def kommentare_teile(review):
    """Was am MR schon kommentiert ist: drafts (offene Agent-Hinweise), staged/sent Review-Kommentare und
    GitLab-Diskussionen (Stand des letzten „MR-Daten“) – je [(Kopf, Text)]."""
    drafts = [(f'{ort_kurz(h)} · {n} ({st})', t) for h in review["hinweise"] if h["status"] == "offen"
              for n, st, t in [kommentar_beschreiben("h", h)]]
    eigene = [(f'{ort_kurz(k)} · {n} ({st})' + (" – Antwort auf Diskussion " + str(k["antwort_auf"]) if k.get("antwort_auf") else ""), t)
              for k in review["kommentare"] if k["status"] != "loeschen" for n, st, t in [kommentar_beschreiben("k", k)]]
    disk = []
    for d in review["diskussionen"]:
        wer = f'eigener Kommentar {d["kommentar"]}' if d.get("kommentar") else "GitLab-Diskussion"
        disk.append((f'{ort_kurz(d)} · {wer} · Diskussion {d["diskussion"]} ({d["stand"]})', diskussion_verlauf(d)))
    return {"draft": drafts, "staged/sent": eigene, "GitLab-Diskussionen": disk}


def kommentare_zahl(review):
    """Kurz für Kopfzeilen: „1 draft, 2 staged/sent, 0 GitLab-Diskussionen“."""
    return ", ".join(f"{len(v)} {k}" for k, v in kommentare_teile(review).items())


def kommentare_ausgeben(ziele):
    """agent kommentare: alles, was an den MRs schon kommentiert ist, mit Ort, Stufe, id und Text (nur lesen)."""
    teile = []
    for waggon in ziele:
        if not waggon.kann["review"]:
            continue
        try:
            review = review_daten(waggon)
        except Fehler as e:
            teile.append(f"merge-train · {waggon.name} · Kommentare nicht lesbar: {e}"); continue
        gruppen = kommentare_teile(review)
        teile.append(f"merge-train · {waggon.name} · MR {waggon.id} · {kommentare_zahl(review)}")
        for name, eintraege in gruppen.items():
            if eintraege:
                teile.append(f"\n{name}:")
                teile += [f"  {kopf}\n    " + text.replace("\n", "\n    ") for kopf, text in eintraege]
        teile.append("")
    if not teile:
        return "(kein MR zu diesem Repo – merge-train agent kommentare <MR>)"
    teile.append('Umformulieren: merge-train agent kommentar <h:key | Kommentar-id> "Text" (legt bei staged/sent einen neuen '
                 'draft daneben an). Antwort vorschlagen: merge-train agent kommentar <Diskussions-id> "Text" (draft, '
                 'den der Nutzer als Antwort übernimmt). GitLab-Diskussionen: Stand des letzten „↻ MR-Daten“.')
    return "\n".join(teile)


def umformulieren_ziel_finden(ziel, ziele=None):
    """Was meint der Agent? h:<key> → Agent-Hinweis (art "h"), sonst Kommentar-id ("k"), Faden-id ("f") oder, wenn
    keins passt, GitLab-Diskussion ("d", Eintrag aus review_daten); Anfang genügt (ab 4 Zeichen). Rückgabe (waggon,
    art, eintrag); Fehler, wenn nichts oder mehreres passt."""
    ziel = ziel.strip()
    hkey = ziel[2:] if ziel.startswith("h:") else None
    passt = lambda i, z: i == z or (len(z) >= 4 and i.startswith(z))
    treffer = []
    for waggon in ziele or alle_gespraeche():
        if not waggon.kann["review"]:
            continue
        if hkey:
            try:
                review = review_daten(waggon)
            except Fehler:
                continue
            treffer += [(waggon, "h", h) for h in review["hinweise"] if passt(h["key"], hkey)]
        else:
            akte = akte_lesen(waggon)
            treffer += [(waggon, "k", k) for k in review_kommentare(akte) if passt(k["id"], ziel)]
            treffer += [(waggon, "f", k) for k in faeden_von(akte) if passt(k["id"], ziel)]
    if not treffer and not hkey:  # GitLab-Diskussion (agent kommentare): Antwortentwurf
        for waggon in ziele or alle_gespraeche():
            if waggon.kann["review"]:
                try:
                    treffer += [(waggon, "d", d) for d in review_daten(waggon)["diskussionen"] if passt(str(d["diskussion"]), ziel)]
                except Fehler:
                    pass
    if not treffer:
        raise Fehler(f"{ziel}: kein Agent-Hinweis, GitLab-Kommentar, Faden oder GitLab-Diskussion in einem MR "
                     "(merge-train agent kommentare zeigt sie)")
    if len(treffer) > 1:
        raise Fehler(f"{ziel} ist nicht eindeutig: " + ", ".join(str(x.get("key") or x.get("diskussion") or x["id"]) for _, _, x in treffer))
    return treffer[0]


def kommentar_umformulieren(ziel, text, ziele=None, als=None):
    """GitLab-Kommentar für den Nutzer umformulieren (Regel aus AGENTS.md): ein draft (noch nicht übernommener
    Agent-Hinweis) wird geändert (in seiner Review-JSON bzw. als Agent-Entwurf in der Akte); zu allem anderen (staged/sent, übernommener/verworfener Hinweis, Faden)
    kommt ein neuer draft daneben, zu einer GitLab-Diskussion ein draft als Antwort darauf (reply_to). Review-Kommentare
    (staged) legt nur der Nutzer an („übernehmen“). Ein Faden, der an
    einem Kommentar hängt (zu), meint diesen (an einer Diskussion: Antwortentwurf darauf); danach ist der Faden erledigt
    und hängt am neuen bzw. geänderten draft.
    Rückgabe: Meldung."""
    text = (text or "").strip()
    if not text:
        raise Fehler("Kommentartext fehlt")
    waggon, art, x = umformulieren_ziel_finden(ziel, ziele)
    agent = agent_name(als, sonst=x.get("an") if art == "f" else None)
    faden = x if art == "f" and x.get("zu") else None
    if faden:
        z = faden_ziel(waggon, faden["zu"])
        if not z:
            raise Fehler(f'Der Kommentar, an dem [{faden["id"]}] hing, ist weg – im Faden nachfragen (agent antworten)')
        art, x = z
    if art == "h" and x["status"] == "offen":
        meldung, key = hinweis_text_aendern(waggon, x, text)
        meldung += faeden_umhaengen(waggon, x["key"], key, ohne=faden and faden["id"])
    else:
        meldung, key = draft_daneben(waggon, art, x, text, agent)
    return meldung + (faden_nach_kommentar(waggon, faden["id"], key, agent) if faden else "")


def kommentar_loeschen_cli(ziel, ziele=None):
    """agent kommentar <id> --loeschen, nur auf ausdrückliche Bitte des Nutzers: staged Review-Kommentar löschen wie
    „🗑 löschen“ auf der Seite (kommentar_aktion). Schon in GitLab als Entwurf: dort beim nächsten „Review abschließen“.
    Rückgabe: Meldung."""
    waggon, art, x = umformulieren_ziel_finden(ziel, ziele)
    if art != "k":
        raise Fehler(f"{ziel}: kein Review-Kommentar (staged/sent) – löschen geht nur dort (ids: agent kommentare)")
    ok, text = kommentar_aktion(waggon, {"aktion": "loeschen", "id": x["id"]})
    if not ok:
        raise Fehler(f'{x["id"]}: {text}')
    if x.get("gitlab_id") and not x.get("gitlab_weg"):
        return f'[{x["id"]}] wird beim nächsten „Review abschließen“ in GitLab gelöscht (auf der Seite wiederherstellbar)'
    return f'[{x["id"]}] gelöscht' + (" – nur lokal, in GitLab bleibt er veröffentlicht" if x.get("gitlab_weg") else "")


def hinweis_key(waggon, datei, nr):
    """key des Markers nr in datei (ändert sich mit seinem Text)."""
    return next((h["key"] for h in review_daten(waggon)["hinweise"] if h["json"] == datei and h["nr"] == nr), None)


def faeden_umhaengen(waggon, alt, neu, ohne=None):
    """Der Text eines drafts aus einer Review-JSON hat sich geändert, damit sein key: Fäden, die am alten key hängen,
    hängen am neuen (sonst verlören sie den Hinweis). ohne: diesen Faden lässt faden_nach_kommentar umhängen.
    Rückgabe: Meldung."""
    if not neu or neu == alt:
        return ""
    with akte_bearbeiten(waggon) as akte:
        faeden = [k for k in faeden_von(akte) if k.get("zu") == "h:" + alt and k["id"] != ohne]
        for k in faeden:
            k["zu"] = "h:" + neu
    return f' · Faden {", ".join(k["id"] for k in faeden)} hängt weiter daran' if faeden else ""


def faden_nach_kommentar(waggon, fid, key, agent):
    """Nach „agent kommentar <Faden-id>“: der Faden hängt jetzt am draft (key) und ist erledigt – es sei denn, der
    Nutzer hat inzwischen nachgelegt."""
    with akte_bearbeiten(waggon) as akte:
        k = faden_finden(akte, fid)
        if not k:
            return ""
        if key:
            k["zu"] = "h:" + key
        neu = faden_ungelesen(k)
        if neu:
            return f' · [{fid}] bleibt offen: {len(neu)} neue Nachricht(en) – merge-train agent feedback'
        k["erledigt"] = {"von": "claude", "zeit": jetzt(), "wer": agent}
    melden(f"{waggon.name}: {agent} hat den Kommentar geändert")
    return f" · [{fid}] erledigt"


def draft_daneben(waggon, art, x, text, agent=None):
    """Neuer draft (Agent-Entwurf) an der Stelle von x, in der Akte (agent_entwuerfe), nicht in der Review-JSON: die
    gehört dem Review-Agenten, und „übernehmen“ räumt den Entwurf ohne Schreiben in fremde Dateien wieder ab.
    Rückgabe (Meldung, key des neuen drafts)."""
    akte = akte_lesen(waggon)
    struktur = struktur_laden(akte) or {}
    head = (struktur.get("refs") or {}).get("head_sha")
    path, b = x.get("path") or None, x.get("b")
    if path and b and art != "h" and head:  # Kommentar/Faden: Zeile auf den aktuellen MR-Stand umrechnen
        von = (x.get("refs") or {}).get("head_sha") or head
        b = zeile_vorwaerts(struktur.get("ordner"), von, head, path, b)
    m = {"id": hashlib.sha1(os.urandom(16)).hexdigest()[:12], "erstellt": jetzt(), "text": text}
    if agent:
        m["agent"] = agent
    fid = x.get("finding")
    if fid:
        m["finding"] = fid
    m["title"] = "neu formuliert" + (f" (zu {fid})" if fid else "")
    if art == "d":  # Antwort auf die Diskussion: „übernehmen“ macht daraus eine Antwort (staged), keinen neuen Kommentar
        m["reply_to"] = str(x["diskussion"])
        m["title"] = "Antwort an " + ((x.get("nachrichten") or [{}])[0].get("wer") or "die Diskussion")
    if path and b:
        m.update(path=path, line=b)
    elif path:  # nur alte Seite oder Zeile seitdem geändert: als allgemeiner Hinweis mit Ort im Titel
        m["title"] += f" – {path}"
    if art == "k":
        m["ersetzt"] = f'Kommentar {x["id"]}'
    elif art == "h":
        m["ersetzt"] = f'Hinweis {x.get("finding") or x["key"]} ({x["status"]})'
    with akte_bearbeiten(waggon) as akte:
        akte["agent_entwuerfe"].append(m)
    ort = f"{path}:{b}" if path and b else "allgemein"
    if art == "d":
        return (f"Antwortentwurf (draft) h:{m['id']} auf Diskussion {x['diskussion']} bei {ort} – der Nutzer übernimmt "
                f"ihn als Antwort oder verwirft ihn; ändern: merge-train agent kommentar h:{m['id']} \"…\"", m["id"])
    return (f"neuer Agent-Hinweis (draft) h:{m['id']} bei {ort} – der Nutzer übernimmt oder verwirft ihn; der bisherige "
            "Kommentar bleibt unverändert", m["id"])


def faden_anlegen(ziele, text, ort=None, siehe=(), als=None):
    """Neuer Faden vom Agenten (erste Nachricht von ihm, gesendet): an pfad:zeile, pfad:von-bis oder allgemein (ort None). siehe: see_also-
    Einträge wie in der Review-JSON ("pfad:zeile-bis", {"path", "line", "end", "label", "diff"}). Rückgabe: (id, Meldung)."""
    text = (text or "").strip()
    if not text:
        raise Fehler("Text fehlt")
    als = agent_name(als)
    if len(ziele) > 1:
        lokal = [review_ziel(ziele) or entwicklung_ziel(ziele)] if review_ziel(ziele) or entwicklung_ziel(ziele) else []
        if not lokal:
            raise Fehler("mehrere MRs bzw. Läufe zu diesem Repo – mit -p angeben: " + ", ".join(waggon.id for waggon in ziele))
        ziele = lokal[:1]
    waggon = ziele[0]
    wurzel, head = quelle(waggon).ort(waggon)
    k = {"id": hashlib.sha1(os.urandom(16)).hexdigest()[:10], "branch": quelle(waggon).branch(waggon),
         "refs": {"head_sha": head}, "erstellt": jetzt(),
         "path": None, "old_path": None, "a": None, "b": None, "nachrichten": [], "erledigt": None, "vom_agenten": True,
         "an": als}
    if ort:
        path, z, e = ort_lesen(ort)
        path = pfad_norm(path)
        t = inhalt(wurzel, head, path)
        if t is None:
            raise Fehler(f"{path} gibt es im Stand {head[:8]} nicht")
        ab, b = (z, e) if e else (None, z)
        zeilen = t.split("\n")
        for z in (ab, b):
            if z and not 1 <= z <= zeilenzahl(t):
                raise Fehler(f"{path} hat keine Zeile {z} ({zeilenzahl(t)} Zeilen)")
        if ab and ab >= b:
            raise Fehler(f"Bereich {ab}-{b}: die erste Zeile muss vor der letzten liegen")
        k.update(path=path, b=b, zeile_text=zeilen[b - 1] if b else None)
        if ab:
            k.update(ab=ab, ab_text=zeilen[ab - 1])
    sa = see_also_aufloesen(wurzel, head, list(siehe), None, k["path"], ziel=quelle(waggon).ziel(waggon))
    kaputt = [f'{s["path"] or "?"}: {s["problem"]}' for s in sa if s["problem"]]
    if kaputt:
        raise Fehler("siehe auch: " + "; ".join(kaputt))
    if siehe:
        k["see_also"] = list(siehe)
    k["nachrichten"].append(neue_nachricht("claude", text, gesendet=True, wer=als))
    with akte_bearbeiten(waggon) as akte:
        schon = [x["id"] for x in akte["kommentare"] if x.get("nachrichten") is not None and not x.get("erledigt")
                 and x.get("branch") == k["branch"] and x.get("path") == k["path"] and x.get("b") == k["b"]]
        faden_anhaengen(akte, k)
    wo = f'{k["path"]}:{k.get("ab") or k["b"]}' + (f'-{k["b"]}' if k.get("ab") else "") if k["b"] else (k["path"] or "allgemein")
    melden(f"{waggon.name}: {als} hat einen Thread angelegt ({wo})")
    hinweis = (f'\nHinweis: an dieser Stelle ({wo}) war schon ein offener Faden: {", ".join(schon)} – einen weiteren Stand '
               f'dort mit „merge-train agent antworten <id>“ fortsetzen statt neu anlegen (vorher „merge-train status“ lesen)'
               if schon else "")
    return k["id"], f'[{k["id"]}] Thread bei {wo} in {waggon.name} angelegt' + hinweis


def hinweis_text_aendern(waggon, h, text):
    """text eines drafts ersetzen: Agent-Entwurf in der Akte (key bleibt), sonst Marker in der Review-JSON (Formatierung
    der Datei möglichst erhalten; der key ändert sich mit dem Text). Rückgabe (Meldung, key danach)."""
    if h.get("entwurf"):
        with akte_bearbeiten(waggon) as akte:
            e = next((e for e in akte["agent_entwuerfe"] if e["id"] == h["entwurf"]), None)
            if not e:
                raise Fehler(f'Entwurf h:{h["key"]} ist nicht mehr da (übernommen?) – merge-train agent kommentare')
            e["text"] = text
        return f'Agent-Entwurf (draft) h:{h["key"]} geändert', h["key"]
    pfad, nr = h["json"], h["nr"]
    roh = open(pfad, encoding="utf-8-sig").read()
    daten = json.loads(roh)
    markers = daten if isinstance(daten, list) else daten["markers"]
    alt = markers[nr].get("text")
    neu_roh = None
    if isinstance(alt, str):
        for enc in {json.dumps(alt, ensure_ascii=False), json.dumps(alt)}:
            if roh.count(enc) == 1:
                neu_roh = roh.replace(enc, json.dumps(text, ensure_ascii=False)); break
    if neu_roh is None:
        markers[nr]["text"] = text
        neu_roh = json.dumps(daten, indent=2, ensure_ascii=False) + "\n"
    try:
        json.loads(neu_roh)
    except ValueError as e:
        raise Fehler(f"{pfad}: geänderte JSON wäre ungültig ({e}) – nichts geschrieben")
    ersetzen(pfad, neu_roh)
    return f'Agent-Hinweis (draft) {h["finding"] or h["key"]} geändert (text in {kurzpfad(pfad)})', hinweis_key(waggon, pfad, nr)


def faden_ungelesen(k):
    """Gesendete Nachrichten des Nutzers, die der Agent noch nicht abgeholt hat (auch nach einer Antwort nachgeschoben)."""
    return [m for m in k["nachrichten"] if m["von"] == "ich" and m.get("gesendet") and not m.get("abgeholt")]


def faden_antworten(fid, text, erledigt=False, als=None, ziele=None, siehe=()):
    """Antwort auf Faden fid (Anfang genügt) – gesucht in ziele, sonst in allen Gesprächen. siehe: weitere see_also-
    Einträge für den Faden (wie bei faden_anlegen), geprüft gegen den aktuellen Stand."""
    treffer = {}  # (waggon, Akte: None = die aktuelle, sonst die eines anderen Branches) je Faden-id
    for waggon in ziele or alle_gespraeche():
        for pfad in [None] + andere_zweig_akten(waggon):  # der Nutzer hat inzwischen den Branch gewechselt
            for k in faeden_von(akte_lesen(waggon, pfad=pfad)):
                if k["id"] == fid or (len(fid) >= 4 and k["id"].startswith(fid)):
                    treffer.setdefault(k["id"], (waggon, pfad))
    if not treffer:
        raise Fehler(f"Gespräch {fid} gibt es nicht (merge-train agent feedback --alle)")
    if len(treffer) > 1:
        raise Fehler(f"{fid} ist nicht eindeutig: " + ", ".join(treffer))
    kid, (waggon, pfad) = next(iter(treffer.items()))
    with akte_bearbeiten(waggon, pfad=pfad) as akte:  # erst die Nachrichten zeigen, die der Agent noch nicht kennt
        k = faden_finden(akte, kid)
        neu = faden_ungelesen(k) if k else []
        for m in neu:
            m["abgeholt"] = jetzt()
    if neu:  # der Nutzer hat inzwischen nachgelegt: nicht blind antworten – jetzt gelesen, der nächste Versuch geht durch
        raise Fehler(f'In [{kid}] hat der Nutzer {len(neu)} neue Nachricht(en) geschrieben – nichts gesendet. Hier sind sie '
                     '(gelten jetzt als gelesen); die Antwort darauf abstimmen und nochmal senden:\n' +
                     "\n".join(f'    Nutzer ({zeit_kurz(m["gesendet"])}): {m["text"]}' for m in neu))
    with akte_bearbeiten(waggon, pfad=pfad) as akte:
        k = faden_finden(akte, kid)
        if not k:
            raise Fehler(f"Gespräch {kid} wurde inzwischen gelöscht")
        neu = faden_ungelesen(k)
        if neu:  # der Nutzer hat inzwischen nachgelegt: nicht blind abhaken
            raise Fehler(f'In [{k["id"]}] gibt es {len(neu)} neue Nachricht(en), die du noch nicht gelesen hast – '
                               f'erst „merge-train agent feedback“, dann antworten:\n' +
                               "\n".join(f'    Nutzer ({zeit_kurz(m["gesendet"])}): {m["text"]}' for m in neu))
        wer = agent_name(als, sonst=k.get("an"))
        if siehe:
            wurzel, head = quelle(waggon).ort(waggon)
            kaputt = [f'{x["path"] or "?"}: {x["problem"]}' for x in see_also_aufloesen(wurzel, head, list(siehe), None, k.get("path"),
                                                                                     ziel=quelle(waggon).ziel(waggon)) if x["problem"]]
            if kaputt:
                raise Fehler("siehe auch: " + "; ".join(kaputt))
            k["see_also"] = (k.get("see_also") or []) + [x for x in siehe if x not in (k.get("see_also") or [])]
        if text:
            k["nachrichten"].append(neue_nachricht("claude", text, gesendet=True, wer=wer))
        if erledigt:
            k["erledigt"] = {"von": "claude", "zeit": jetzt(), "wer": wer}
        rest = sum(1 for x in faeden_von(akte, quelle(waggon).branch(waggon)) if faden_status(x) == "wartet")
        tid = akte.get("todo_id")
    melden(f"{waggon.name}: {wer} hat geantwortet" + (" (erledigt)" if erledigt else ""))
    if not rest and todo_offen(tid):
        subprocess.run(["todo", "erledigt", tid, "-n", "Alle Fragen/Feedback in merge-train beantwortet"], capture_output=True)
    return k["id"], rest


def faeden_horchen(ziele, timeout=0, als=None):
    """Warten, bis neue (noch nicht abgeholte) Nachrichten da sind, dann ausgeben. Rückgabe (text, anzahl); text None:
    gestoppt (horchen_still), nichts ausgeben."""
    import atexit, signal, time
    mein = str(os.getpid())
    for waggon in ziele:
        ersetzen(horcht_datei(waggon), f"{mein} {jetzt()} {als}\n")
    sid, sess = os.environ.get("CLAUDE_CODE_SESSION_ID"), agent_session(os.getpid())
    if sid and sess and re.fullmatch(r"[\w-]+", sid):
        for waggon in ziele:
            ersetzen(agent_datei(waggon), f"{sess} {sid} {als}\n")
    def meine(waggon):
        try:
            return open(horcht_datei(waggon)).read().split()[0] == mein
        except (OSError, IndexError):
            return False
    alle = list(ziele)
    def weg(*_):
        for waggon in alle:
            if meine(waggon):
                os.remove(horcht_datei(waggon))
    atexit.register(weg)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    ende = time.time() + timeout if timeout else None
    zuletzt = None
    session = agent_session(os.getpid())  # endet die Agenten-Session, hört auch horchen auf
    start, gesehen = time.time(), False
    while not ende or time.time() < ende:
        if session and _prozess(session) is None:
            return "merge-train: Agenten-Session beendet – horchen hört auf", 0
        ziele = [waggon for waggon in ziele if meine(waggon)]  # „abmelden“ auf der Seite, abgelöst von einem neuen Zuhörer
        if not ziele:
            return horchen_still(session, ende)
        seiten = [seite_datei(waggon) for waggon in ziele]
        zuletzt_da = max([os.path.getmtime(p) for p in seiten if os.path.exists(p)] or [0])
        gesehen = gesehen or zuletzt_da > start  # erst zählen, wenn die Seite nach dem Start offen war
        if gesehen and time.time() - zuletzt_da > SEITE_WEG_S:
            weg()
            return horchen_still(session, ende)
        m = []
        for p in [akte_datei(waggon) for waggon in ziele]:
            try:
                m.append(os.stat(p).st_mtime_ns)
            except OSError:
                m.append(None)
        if m != zuletzt:
            zuletzt = m
            neu = []
            for waggon in ziele:
                akte = akte_lesen(waggon)
                if any(n["von"] == "ich" and n.get("gesendet") and not n.get("abgeholt")
                       for k in faeden_von(akte, quelle(waggon).branch(waggon)) for n in k["nachrichten"]):
                    neu.append(waggon)
            if neu:
                return faeden_abholen(neu, weg="horchen", wer=als)
        time.sleep(1)
    return "merge-train: keine neuen Nachrichten (Zeit abgelaufen)", 0


def horchen_still(session, ende):
    """horchen ist gestoppt (Seite geschlossen, „🎧 ✕“ auf der Seite, von einem neuen Zuhörer abgelöst), der Waggon zeigt
    niemanden mehr. Nicht enden: das Ende eines Hintergrund-Befehls weckt den Agenten (Claude Code, Copilot) und kostet
    einen Request mit dem ganzen Kontext. Stumm warten, bis die Agenten-Session endet (bzw. bis --timeout), dann ohne
    Ausgabe enden."""
    import time
    while session and _prozess(session) is not None and not (ende and time.time() >= ende):
        time.sleep(2)
    return None, 0


def repo_wurzel(ordner):
    """Oberster Ordner des Git-Repos, in dem ordner liegt, sonst None."""
    return (git(ordner, "rev-parse", "--show-toplevel", check=False) or "").strip() or None if os.path.isdir(ordner) else None


def mr_fuer_hinweise(pfad, daten, ref=None, cwd=None):
    """Zu welchem MR gehört die Hinweis-Datei? --mr, sonst Feld „mr“, sonst der offene MR des Branches. Das Projekt
    (für „!42“ und die Branch-Suche) kommt aus dem Repo, in dem der Agent arbeitet (cwd), sonst aus dem Repo der Datei
    – sie liegt z. B. im tasks/ eines anderen Repos. Sind es zwei Repos, wird in beiden gesucht; hat jedes einen MR zum
    Branch, ist das ein Fehler (--mr). Rückgabe (mr, ordner): ordner = das Repo, dessen origin zum MR passt."""
    kandidaten = list(dict.fromkeys(r for r in (repo_wurzel(cwd or os.getcwd()), repo_wurzel(os.path.dirname(pfad))) if r))
    if not kandidaten:
        kandidaten = [os.path.dirname(pfad)]
    projekte = {}
    for o in kandidaten:
        try:
            projekte[o] = remote_info(o)
        except Fehler:
            pass
    ref = ref or daten.get("mr")
    if ref:
        mr = mr_vollstaendig(mr_ref(str(ref), next(iter(projekte), kandidaten[0])))
    else:
        branch = daten.get("branch")
        if not branch:
            raise Fehler("kein MR zuzuordnen: --mr angeben oder „branch“/„mr“ in die JSON schreiben")
        if not projekte:
            raise Fehler(f"kein GitLab-Remote „origin“ in {', '.join(kurzpfad(o) for o in kandidaten)} – --mr angeben")
        treffer, fehler = [], []
        for host, projekt in dict.fromkeys(projekte.values()):
            try:
                lst = glab(host, f"projects/{enc(projekt)}/merge_requests?state=opened&source_branch={enc(branch)}")
            except Fehler as e:  # z. B. ein cwd mit GitHub-Remote: das andere Repo kann trotzdem passen
                fehler.append(f"{projekt}: {e}"); continue
            treffer += [m._replace(host=m.host or host) for m in (mr_ref(x["web_url"]) for x in lst or [])]
        if not treffer:
            gesucht = ", ".join(p for _, p in dict.fromkeys(projekte.values()))
            raise Fehler(f"kein offener MR für Branch {branch} in {gesucht}"
                         + "".join(f"\n  Abfrage gescheitert – {f}" for f in fehler) + "\n--mr angeben")
        treffer = list(dict.fromkeys(treffer))
        if len(treffer) > 1:
            raise Fehler(f"mehrere offene MRs für Branch {branch}: {', '.join(f'{m.projekt}!{m.iid}' for m in treffer)} "
                         "– --mr angeben oder „mr“ in die JSON schreiben")
        mr = treffer[0]
    ordner = next((o for o, (_, p) in projekte.items() if p.lower() == (mr.projekt or "").lower()), kandidaten[0])
    return mr, ordner


def eigener_klon():
    """Der merge-train-Klon, aus dem das laufende Skript stammt (gebaut liegt es in dessen Wurzel), sonst None."""
    return repo_wurzel(os.path.dirname(SKRIPT))


def vorfall_ordner():
    """Eingang für Vorfälle: vorfaelle/ im merge-train-Klon, aus dem das laufende Skript stammt (gitignored; auch bei
    anderen Nutzern, die merge-train von GitHub auschecken), sonst – nicht aus einem Klon gestartet, eigene Instanz –
    vorfaelle/ im Datenordner. MERGE_TRAIN_VORFAELLE überschreibt beides (Tests)."""
    if os.environ.get("MERGE_TRAIN_VORFAELLE"):
        return os.environ["MERGE_TRAIN_VORFAELLE"]
    klon = eigener_klon()
    if klon and not INSTANZ and os.path.isdir(os.path.join(klon, "skill", "merge-train")):
        return os.path.join(klon, "vorfaelle")
    return os.path.join(DATEN, "vorfaelle")


VORFALL_ARTEN = {"bug": ("Bug", "bug"), "wunsch": ("Wunsch", "enhancement")}  # --art → (Text, GitHub-Label)


def vorfall_ablegen(titel, text, agent, wo, art=None):
    """Bericht als vorfaelle/JJJJ-MM-TT-<thema>.md ablegen (nie überschreiben). Rückgabe: Pfad."""
    ordner = vorfall_ordner()
    os.makedirs(ordner, exist_ok=True)
    thema = re.sub(r"[^a-z0-9äöüß]+", "-", titel.lower()).strip("-")[:60] or "vorfall"
    tag = datetime.now().strftime("%Y-%m-%d")
    pfad, n = os.path.join(ordner, f"{tag}-{thema}.md"), 2
    while os.path.exists(pfad):
        pfad, n = os.path.join(ordner, f"{tag}-{thema}-{n}.md"), n + 1
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(f"# {titel.strip()}\n\nDatum: {tag} · Agent: {agent} · Repo: {wo}"
                f"{f' · Art: {VORFALL_ARTEN[art][0]}' if art else ''}\n\n{text.strip()}\n")
    return pfad


def vorfall_todo(titel, text, agent, art=None):
    """Vorfall als todo-Eintrag im merge-train-Klon – der erste Weg, wo es todo gibt (auf dem Rechner, auf dem
    merge-train entwickelt wird; GitHub-Issues sind für den Austausch zwischen Rechnern und Accounts). Eigene Instanz:
    nie. Rückgabe: (id, None) oder (None, Grund)."""
    klon = eigener_klon()
    if INSTANZ or not klon:
        return None, "kein merge-train-Klon"
    if not shutil.which("todo"):
        return None, "kein todo"
    art_text = VORFALL_ARTEN[art][0] if art else "Vorfall"
    woher = repo_wurzel(os.getcwd())
    try:
        r = subprocess.run(["todo", "neu", f"merge-train {art_text}: {titel.strip()}", "-p", klon, "--prio", "3" if art == "bug" else "4",
                            "--von", f"{agent} ({os.path.basename(woher)})" if woher else agent, "-n", text.strip(),
                            "--prompt", f"Im merge-train-Repo: {art_text} „{titel.strip()}“ bearbeiten, der Bericht steht in der "
                                        "Notiz dieses Eintrags. Erst docs/funktionen.md lesen."],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"todo: {e}"
    tid = (r.stdout.strip().splitlines() or [""])[-1].strip()
    if r.returncode or not tid:
        return None, ((r.stderr or r.stdout).strip() or f"todo: Exit {r.returncode}").splitlines()[-1][:200]
    return tid, None


VORFALL_UPSTREAM = "Myricaulus/merge-train"  # wohin ein Bericht aus der Datei nach Durchsicht von Hand geht


def vorfall_github():
    """GitHub-Repo („owner/repo“) für Vorfälle: nur die Einstellung vorfall_github, leer bzw. „aus“ = nur Datei. Nie
    von selbst aus dem origin: wer merge-train klont und mit gh angemeldet ist, würde sonst unter dem eigenen Account
    ungefragt öffentlich berichten, womöglich mit Inhalten aus dem Projekt, an dem der Agent gerade arbeitet."""
    wert = (KONF.get("vorfall_github") or "").strip()
    return None if wert in ("", "aus") else wert


def vorfall_issue(titel, text, agent, art=None):
    """Vorfall als Issue im GitHub-Repo von merge-train anlegen (gh api statt gh issue create: das braucht zusätzlich
    Leserechte am Inhalt), mit Label bug/enhancement nach art (ohne Schreibrechte am Repo lässt GitHub es still weg).
    Rückgabe: (url, None) oder (None, Grund)."""
    repo = vorfall_github()
    if not repo:
        return None, "vorfall_github nicht gesetzt"
    tag = datetime.now().strftime("%Y-%m-%d")
    daten = {"title": titel.strip(), "body": f"Datum: {tag} · Agent: {agent}\n\n{text.strip()}\n"}
    if art:
        daten["labels"] = [VORFALL_ARTEN[art][1]]
    daten = json.dumps(daten)
    try:
        r = subprocess.run([KONF.get("gh") or "gh", "api", f"repos/{repo}/issues", "--input", "-", "--jq", ".html_url"],
                           input=daten, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"gh: {e}"
    url = r.stdout.strip()
    if r.returncode or not url.startswith("http"):
        return None, (r.stderr.strip() or r.stdout.strip() or f"gh: Exit {r.returncode}").splitlines()[-1][:200]
    return url, None


def befehl_vorfall(o):
    """Erster Weg, der klappt: todo-Eintrag, GitHub-Issue (nur mit vorfall_github), Datei im Eingang – die reicht ein
    Mensch nach Durchsicht ein, nie der Agent."""
    text, agent = text_von(o), agent_name(o.als, sonst="unbekannt")
    tid, grund_todo = vorfall_todo(o.titel, text, agent, o.art)
    if tid:
        print(f"Vorfall als todo-Eintrag im Projekt merge-train angelegt: {tid}")
        print("Dem Nutzer in einem Satz sagen, dass es ihn gibt.")
        return 0
    url, grund = vorfall_issue(o.titel, text, agent, o.art)
    if url:
        print(f"Vorfall als GitHub-Issue angelegt: {url}")
        print("Dem Nutzer in einem Satz sagen, dass es ihn gibt.")
        return 0
    wo = repo_wurzel(os.getcwd())
    pfad = vorfall_ablegen(o.titel, text, agent, kurzpfad(wo) if wo else os.getcwd(), o.art)
    print(f"Vorfall abgelegt: {pfad} (kein todo: {grund_todo}; kein Issue: {grund})")
    print("Dem Nutzer den Pfad nennen, nicht selbst einreichen. Nach Durchsicht reicht er ihn so ein:\n"
          f"  gh issue create -R {VORFALL_UPSTREAM} --title {shlex.quote(o.titel.strip())} --body-file {shlex.quote(pfad)}")
    return 0


class AgentParser(argparse.ArgumentParser):
    """Wie argparse, aber ein Aufruffehler nennt den passenden Aufruf: Agenten lesen sonst erst --help (teuer)."""

    def error(self, message):
        tipp = []
        if "unrecognized arguments" in message:
            fremd = message.split(":", 1)[1].split()
            if "--ort" in fremd and self.prog.endswith(("antworten", "kommentar")):
                tipp.append("--ort gibt es nur bei thread (neuer Faden); ein bestehender Faden behält seinen Ort, weitere "
                            "Stellen mit --siehe <pfad>:<von>-<bis>")
            elif "--als" in fremd:
                tipp.append("--als kennt dieser Befehl nicht – weglassen, er schreibt nichts")
            elif any(not w.startswith("-") for w in fremd):
                tipp.append('Text mit Leerzeichen in Anführungszeichen setzen ("…") oder von stdin lesen: '
                            f"{self.prog} … - <<'EOF' … EOF")
        if tipp:
            message += "\nTipp: " + " · ".join(tipp)
        super().error(message)


def agent_parser():
    ap = AgentParser(prog="merge-train agent",
                                 description="Agent-Hinweise (tasks/<KEY>-review-markers.json) einem GitLab-MR zuordnen und anzeigen; "
                                             "Gespräch mit dem Nutzer (feedback, antworten, horchen) – lokal und zu MRs")
    sub = ap.add_subparsers(dest="befehl")
    for name, hilfe in (("zeigen", "Datei beim MR anmelden, Zuordnung ausgeben und den MR im Browser öffnen"),
                        ("pruefen", "nur prüfen: auf welche Zeilen des MR-Stands die Hinweise fallen (Exit 1 bei Problemen)")):
        p = sub.add_parser(name, help=hilfe, description=hilfe)
        p.add_argument("datei", help="Hinweis-Datei (JSON)")
        p.set_defaults(aufruf=befehl_hinweise)
        p.add_argument("--mr", help="MR-URL, '!42' oder gruppe/projekt!42 (sonst Feld „mr“ oder der offene MR zu „branch“)")
        p.add_argument("--seit", nargs="?", const="", metavar="COMMIT",
                       help="Review-Update: Stand der Einträge seit COMMIT (ohne Wert: reviewed_commit der JSON)")
        p.add_argument("--als", help="wer die Hinweise geschrieben hat, wenn die JSON kein „agent“ nennt "
                                     "(Standard: aus der Umgebung erkannt)")
        if name == "zeigen":
            p.add_argument("--nicht-oeffnen", action="store_true", help="Browser nicht öffnen, nur URL ausgeben")
    gespraech = "Gespräch (Fragen/Feedback des Nutzers aus merge-train, lokal oder zu einem MR): "
    p = sub.add_parser("status", help="Wo bin ich, welche Fäden hat der Branch, was jetzt tun (auch: merge-train status)",
                       description="Zuerst aufrufen, im Repo: Branch, Änderungen gegen von (+/−, nicht committet), MRs im "
                                   "Klon, die Fäden des Branches (eine Zeile je Faden) und was zu tun ist – nach einer "
                                   "Entwicklung offene Punkte als Threads anlegen bzw. an bestehende anhängen. Liest nur, "
                                   "markiert nichts als abgeholt.")
    p.add_argument("projekt", nargs="?", help="Projektordner, Name oder MR (Standard: aktuelles Repo)")
    p.add_argument("--als", help="wer du bist (Modell), falls nicht erkannt – die Kopfzeile sagt es")
    p.set_defaults(aufruf=befehl_status)
    p = sub.add_parser("feedback", help="Gespräch: Fragen/Feedback des Nutzers abholen",
                       description=gespraech + "Fäden ausgeben, die auf eine Antwort warten (markiert sie als abgeholt)")
    p.add_argument("projekt", nargs="?", help="Projektordner, Name unter ~/Projects oder MR (Kennung/URL/gruppe/projekt!42); "
                                              "Standard: der ausgecheckte Branch des aktuellen Repos")
    p.add_argument("--klon", action="store_true", help=KLON_HILFE)
    p.add_argument("--alle", action="store_true", help="auch beantwortete Fäden zeigen")
    p.add_argument("--horchen", action="store_true", help="wartet nichts, gleich wie „horchen“ auf neue Nachrichten warten "
                                                            "(im Hintergrund laufen lassen)")
    p.add_argument("--als", help="Name als Zuhörer (nur mit --horchen nötig, sonst ignoriert, damit ein Agent es überall "
                                 "anhängen kann)")
    p.add_argument("--timeout", type=int, default=0, metavar="S", help="mit --horchen: nach S Sekunden aufgeben (Exit 1)")
    p.set_defaults(aufruf=befehl_feedback)
    p = sub.add_parser("antworten", help="Gespräch: auf einen Faden antworten",
                       description=gespraech + "auf einen Faden antworten; der Nutzer sieht die Antwort sofort in merge-train")
    p.add_argument("id", help="id des Fadens (aus „agent feedback“, Anfang genügt)")
    p.add_argument("text", nargs="?", default="", help="Antwort (Markdown-artig, mehrzeilig erlaubt); - = von stdin")
    p.add_argument("--erledigt", action="store_true", help="Faden als erledigt markieren (z. B. Wunsch umgesetzt)")
    p.add_argument("--siehe", action="append", default=[], metavar="PFAD[:ZEILE[-BIS]][@REF][|LABEL]",
                   help="Siehe-auch-Link zum Faden hinzufügen (mehrfach möglich). @REF: Datei aus diesem Stand – ziel (Zielbranch), basis (Merge-Basis) oder ein Ref/Commit; Submodul-Pfade gehen auch")
    p.add_argument("--vergleich", action="append", nargs=2, default=[], metavar=("A[:VON-BIS]", "B[:VON-BIS][@REF][|LABEL]"),
                   help="Vergleich (Popup nebeneinander) zum Faden hinzufügen; mehrfach möglich. B@ziel: A im MR-Stand gegen B auf dem Zielbranch")
    p.add_argument("-p", "--projekt", help="Projekt oder MR (Standard: Faden in allen Gesprächen suchen)")
    p.add_argument("--als", help="Name, unter dem die Antwort erscheint (Standard: aus der Umgebung erkannt, sonst der gefragte Agent)")
    p.set_defaults(aufruf=befehl_antworten)
    p = sub.add_parser("kommentare", help="GitLab-Kommentare eines MR lesen (draft, staged/sent, Diskussionen)",
                       description="Alles, was am MR schon kommentiert ist: drafts (Agent-Hinweise), staged/sent "
                                   "Review-Kommentare und GitLab-Diskussionen, je mit Ort, Stufe, id und Text. Nur lesen, "
                                   "fragt GitLab nicht. Vor eigenen Anmerkungen aufrufen, damit nichts doppelt entsteht.")
    p.add_argument("projekt", nargs="?", help="MR (Kennung/URL/gruppe/projekt!42) oder Projektordner; Standard: die MRs des aktuellen Repos")
    p.set_defaults(aufruf=lambda o: print(kommentare_ausgeben(gespraech_ziele(o.projekt, klon=True))) or 0)
    p = sub.add_parser("kommentar", help="GitLab-Kommentar umformulieren oder Antwort vorschlagen (draft)",
                       description="GitLab-Kommentar für den Nutzer umformulieren: h:<key> eines drafts (noch nicht übernommener "
                                   "Agent-Hinweis) ändert dessen text in der JSON, Fäden daran hängen weiter daran; eine "
                                   "Kommentar-id (staged/sent) oder Faden-id legt einen neuen draft an derselben Stelle an (der "
                                   "alte bleibt); eine Diskussions-id (fremde GitLab-Diskussion) legt einen Antwortentwurf an, "
                                   "den der Nutzer als Antwort übernimmt. staged wird ein Kommentar nur, wenn der Nutzer ihn "
                                   "übernimmt. IDs zeigen „agent feedback“ und „agent kommentare“; Stufen siehe AGENTS.md. "
                                   "--loeschen (nur auf ausdrückliche Bitte des Nutzers) löscht einen Review-Kommentar wie "
                                   "„🗑 löschen“ auf der Seite.")
    p.add_argument("ziel", help="h:<key> (draft), Kommentar-id, Faden-id oder Diskussions-id (Anfang genügt)")
    p.add_argument("text", nargs="?", help="neuer Kommentartext; - = von stdin")
    p.add_argument("--loeschen", action="store_true", help="Review-Kommentar (Kommentar-id) löschen statt umformulieren; "
                   "nur auf ausdrückliche Bitte des Nutzers. Schon in GitLab als Entwurf: dort beim nächsten „Review abschließen“")
    p.add_argument("-p", "--projekt", help="MR (Standard: in allen MRs suchen)")
    p.add_argument("--als", help="wer den draft schreibt (Standard: aus der Umgebung erkannt, sonst Pflicht)")
    p.set_defaults(aufruf=befehl_kommentar)
    p = sub.add_parser("thread", help="Gespräch: neuen Thread anlegen (Hinweis, offene Frage, Zusammenfassung)",
                       description=gespraech + "Neuer Thread vom Agenten, an einer Code-Zeile oder allgemein (ohne --ort, z. B. die "
                                   "Zusammenfassung am Ende). Hast du hier Code geändert, gehören deine offenen Punkte, "
                                   "Entscheidungen und die Zusammenfassung hierher, je Punkt ein Thread an seiner Zeile, statt "
                                   "in die Konsole: ohne -p landet der Thread im lokalen Gespräch des Repos (jedes Repo unter "
                                   "projekte, auch wenn der Klon zugleich zu einem MR gehört), zugeordnet zum ausgecheckten "
                                   "bzw. eingestellten bis-Branch. Nach einem reinen Review stattdessen -p <MR>. Vorher mit "
                                   "„merge-train status“ die Fäden lesen, die es zum Branch schon gibt (auch von anderen Agenten): "
                                   "gibt es einen zum Punkt oder den allgemeinen mit der letzten Zusammenfassung, dort mit "
                                   "antworten <id> fortsetzen statt neu anlegen. Datei- und "
                                   "pfad:zeile-Angaben im Text werden auf der Seite zu Links. Antworten des Nutzers kommen wie "
                                   "sonst über feedback/horchen.")
    p.add_argument("text", help="Text (mehrzeilig erlaubt); - = von stdin")
    p.add_argument("--ort", metavar="PFAD[:ZEILE[-BIS]]",
                   help="Zeile oder Bereich im aktuellen Stand (lokal: Arbeitsstand bzw. Branch, MR: Klon); einmal je Thread")
    p.add_argument("--siehe", action="append", default=[], metavar="PFAD[:ZEILE[-BIS]][@REF][|LABEL]",
                   help="Siehe-auch-Link (mehrfach möglich). @REF: Datei aus diesem Stand – ziel (Zielbranch), basis (Merge-Basis) oder ein Ref/Commit; Submodul-Pfade gehen auch")
    p.add_argument("--vergleich", action="append", nargs=2, default=[], metavar=("A[:VON-BIS]", "B[:VON-BIS][@REF][|LABEL]"),
                   help="zwei Dateien (bzw. mit VON-BIS nur diese Bereiche) nebeneinander vergleichen (Popup); mehrfach möglich. B@ziel: A im MR-Stand gegen B auf dem Zielbranch")
    p.add_argument("-p", "--projekt", help="Projekt oder MR (Standard: aktuelles Repo, lokal vor MR; nach einem Review: der MR)")
    p.add_argument("--als", help="Name, unter dem der Thread erscheint (Standard: aus der Umgebung erkannt, sonst Pflicht)")
    p.set_defaults(aufruf=befehl_thread)
    p = sub.add_parser("vorfall", help="Bericht als todo-Eintrag, sonst Datei (Issue nur mit vorfall_github): wo merge-train in die Irre geführt hat "
                                       "oder etwas fehlt (Meldung, Skill, CLI)",
                       description="Vorfall für die Entwicklung von merge-train ablegen: Situation, was passiert ist, "
                                   "Einordnung, Workaround, Wunsch. Der erste Weg, der klappt: todo-Eintrag im Projekt "
                                   "merge-train (gibt es todo, wird merge-train hier entwickelt), Issue im GitHub-Repo aus der "
                                   "Einstellung vorfall_github (nur wenn gesetzt), sonst Datei im Eingang vorfaelle/ des "
                                   "Klons (gitignored, siehe docs/vorfaelle/README.md), die der Nutzer nach Durchsicht "
                                   "einreicht. Allgemein "
                                   "halten, ohne Namen, Pfade, Tickets oder Begriffe aus dem Projekt, an dem du gerade arbeitest.")
    p.add_argument("titel", help="kurzer Titel, z. B. „pruefen wählt bei fremdem Repo das falsche Projekt“")
    p.add_argument("text", help="Bericht (Markdown); - = von stdin")
    p.add_argument("--art", choices=VORFALL_ARTEN, help="bug: merge-train tut etwas falsch (Label bug); wunsch: es fehlt "
                                                        "etwas oder die Doku ist unklar (Label enhancement)")
    p.add_argument("--als", help="wer berichtet (Standard: aus der Umgebung erkannt)")
    p.set_defaults(aufruf=befehl_vorfall)
    p = sub.add_parser("horchen", help="Gespräch: auf neue Nachrichten warten",
                       description=gespraech + "warten, bis der Nutzer „An Agent senden“ drückt, dann wie „feedback“ ausgeben "
                                        "und beenden (im Hintergrund laufen lassen, danach neu starten). Stoppt der Nutzer "
                                        "das Zuhören (Seite zu, „🎧 ✕“), wartet es stumm bis zum Ende der Session")
    p.add_argument("projekt", nargs="?", help="Projektordner, Name oder MR (Standard: der ausgecheckte Branch des aktuellen Repos)")
    p.add_argument("--klon", action="store_true", help=KLON_HILFE)
    p.add_argument("--als", help="Name, der auf der Seite als Zuhörer erscheint (Standard: aus der Umgebung erkannt, "
                                 "z. B. Claude in Claude Code; sonst Pflicht, z. B. \"Sonnet 4.5\")")
    p.add_argument("--timeout", type=int, default=0, metavar="S", help="nach S Sekunden aufgeben (Exit 1)")
    p.set_defaults(aufruf=befehl_horchen)
    return ap


def faden_zeile(k):
    """Eine Zeile je Faden für status: id, Ort, Stand, wer zuletzt, Anfang der letzten Nachricht."""
    n = [m for m in k["nachrichten"] if m.get("gesendet")] or k["nachrichten"]
    letzte = n[-1] if n else {}
    wer = letzte.get("wer") or ("du" if letzte.get("von") == "ich" else "Agent")
    text = re.sub(r"[*`]", "", (letzte.get("text") or "").strip().split("\n")[0])
    st = {"wartet": "WARTET AUF DICH", "antwort": "offen", "erledigt": "erledigt"}.get(faden_status(k), faden_status(k))
    return f'  [{k["id"]}] {ort_kurz(k)} · {st} · {wer}: {text[:90]}{"…" if len(text) > 90 else ""}'


def entwicklung_ziel(ziele):
    """Wo der Agent entwickelt: der Branch vorn (gespraech_ziele), wenn er dort umsetzen darf (ohne MR oder eigener MR).
    None sonst."""
    w = ziele[0] if ziele else None
    return w if w and w.branch and w.kann["committen"] else None


def review_ziel(ziele):
    """Der MR, den der Agent gerade reviewt: der Branch vorn, wenn er einen fremden MR trägt. None = Entwicklung
    (entwicklung_ziel)."""
    w = ziele[0] if ziele else None
    return w if w and w.branch and w.kann["review"] and not w.kann["committen"] else None


def offene_faeden(waggon, branch):
    with akte_bearbeiten(waggon, speichern=False) as akte:
        return [k for k in faeden_von(akte, branch) if faden_status(k) != "erledigt"
                and (faden_status(k) != "entwurf" or any(m.get("gesendet") for m in k["nachrichten"]))]


RICH = ('  reich machen: --ort über den ganzen Block (Zeilen mit grep -n messen) · --siehe <pfad>[:<z>[-<bis>]][@ziel][|Label] '
        '(Aufrufer, Test, altes Verhalten; @ziel/@basis/@<ref>: aus diesem Stand) · --vergleich <A>[:von-bis] <B>[:von-bis][@ziel] (Kopie, alt/neu, MR gegen Ziel) · pfad:zeile im Text wird ein Link')


LANGE_LISTE = 10  # ab so vielen offenen Fäden sagt status oben, wie man alle abruft


def faeden_teile(faeden, feedback):
    """(hinweise, liste) für status: hinweise – nur wenn etwas wartet – der Weg zu feedback und bei langer Liste der zu
    allen Fäden; liste: eine Zeile je offenem Faden. Die Hinweise stehen oben, die Liste am Ende: Agenten kürzen die
    Ausgabe mit head, abgeschnitten werden darf nur die Liste (Issue #8)."""
    hinweise = []
    wartet = [k for k in faeden if faden_status(k) == "wartet" or faden_ungelesen(k)]
    if wartet:
        hinweise.append(f'{len(wartet)} warten auf dich: {feedback} (zeigt sie mit Code), dann merge-train agent antworten <id> "…"')
    if len(faeden) > LANGE_LISTE:
        hinweise.append(f"{len(faeden)} offene Fäden, Liste ganz unten – alle mit Text und Code: {feedback} --alle")
    liste = (["", f"Offene Fäden ({len(faeden)}):"] + [faden_zeile(k) for k in faeden]) if faeden else []
    return hinweise, liste


# Git-Hooks des merge-train-Klons und ihre Kennzeile, wie install.idem.sh sie schreibt
HOOKS = {"pre-commit": "merge-train: testen", "pre-push": "merge-train: testen",
         "post-merge": "merge-train: bauen", "post-checkout": "merge-train: bauen", "post-rewrite": "merge-train: bauen"}


def fehlende_hooks(wurzel):
    """Welche Hooks aus HOOKS im Klon fehlen (bzw. ohne ihre Kennzeile, also nicht von install.idem.sh)."""
    ordner = os.path.join(wurzel, git(wurzel, "rev-parse", "--git-path", "hooks").strip())
    def hat(name, kennung):
        try:
            return kennung in open(os.path.join(ordner, name), encoding="utf-8", errors="replace").read()
        except OSError:
            return False
    return [name for name, kennung in HOOKS.items() if not hat(name, kennung)]


def einrichtung_teile(wurzel, zweige=True):
    """Für status, ganz oben: was an der Einrichtung nicht stimmt – Einstellung (konfig_maengel, nicht geladene
    Plugins), im Klon fehlende
    von/bis (zweige), im merge-train-Klon selbst fehlende Git-Hooks. Leer, wenn alles stimmt."""
    konfig = konfig_maengel() + PLUGIN_FEHLER
    maengel = [f"Einstellung {kurzpfad(KONFIG_DATEI)}:\n" + "\n".join(f"      · {m}" for m in konfig)] if konfig else []
    if zweige:
        maengel += [f"Branch {b} fehlt im Klon (von/bis des Projekts: auf der Seite am Waggon wählen oder [zweige.<projekt>] "
                    "in der Einstellung)" for b in fehlende_zweige(wurzel)]
    klon = eigener_klon()
    if klon and os.path.realpath(klon) == os.path.realpath(wurzel):
        hooks = fehlende_hooks(wurzel)
        folgen = [f for f in ("Commits und Pushes laufen ungetestet" if {"pre-commit", "pre-push"} & set(hooks) else "",
                              "git pull/checkout baut nicht neu" if any(h.startswith("post-") for h in hooks) else "") if f]
        if hooks:
            maengel.append(f"Git-Hooks fehlen: {', '.join(hooks)} – {', '.join(folgen)}; ./install.idem.sh richtet sie ein")
    if not maengel:
        return []
    return ["Einrichtung stimmt nicht (beheben, wenn es deine ist, sonst dem Nutzer sagen):"] + [f"  - {m}" for m in maengel]


def status_review(w, als=None):
    """status im Review eines MR: Stand des Klons, was am MR schon kommentiert ist, Review-JSON, Fäden, nächste Schritte."""
    wurzel, head = quelle(w).ort(w)
    branch = quelle(w).branch(w)
    mr = mr_von(akte_lesen(w))
    teile = [f"merge-train status · Review MR {mr.name} · Branch {branch} · Stand {head[:8]} · Klon {kurzpfad(wurzel)}",
             agent_zeile(als)]
    jetzt_head = (git(wurzel, "rev-parse", "HEAD", check=False) or "").strip()
    if jetzt_head != head:
        teile.append(f"Achtung: der Klon steht nicht auf dem MR-Stand – {branch} auschecken und vorspulen (mr-review, Schritt 2)")
    einrichtung = einrichtung_teile(wurzel, zweige=False)
    teile += [""] + einrichtung if einrichtung else []
    faeden = offene_faeden(w, branch)
    hinweise, liste = faeden_teile(faeden, f"merge-train agent feedback {w.id}")
    teile += [""] + hinweise if hinweise else []
    teile += ["", "Review: am Code nichts ändern, nichts committen. Befunde in die Review-JSON (mr-review)."]
    try:
        review = review_daten(w)
    except Fehler:
        review = None
    dateien = hinweis_dateien(w, akte_lesen(w))
    if dateien:
        teile.append(f"- Review-JSON: {', '.join(kurzpfad(d) for d in dateien)} – nach jeder Änderung merge-train agent pruefen <json>, "
                     "zum Ansehen merge-train agent zeigen <json>")
    else:
        teile.append("- Review-JSON anlegen (tasks/<KEY>-review-markers.json), dann merge-train agent pruefen <json> und zeigen <json>")
    teile.append("  reich machen: see_also mit Bereich für jede genannte Stelle, \"diff\" bei Kopien (docs/agent-hinweise.md)")
    if review and any(kommentare_teile(review).values()):
        teile.append(f"- schon am MR: {kommentare_zahl(review)} – merge-train agent kommentare {w.id} (nichts doppelt melden)")
    teile.append(f'- Frage an den Nutzer an einer Zeile: merge-train agent thread -p {w.id} --ort <pfad>:<von>-<bis> [--siehe …] [--vergleich …] "…"')
    if faeden:
        teile.append(f'- an einen Faden anhängen: merge-train agent antworten <id> [--siehe …] [--vergleich …] "…"')
    teile.append(RICH)
    return "\n".join(teile + liste)


def status_ausgeben(name=None, als=None):
    """merge-train status, der Einstieg des Agenten: Entwicklung (Branch, Änderungen gegen von, offene Fäden und nur
    die Befehle, die jetzt Sinn ergeben) oder Review eines MR (status_review). Liest nur."""
    try:
        ziele = gespraech_ziele(name)
    except Fehler as e:
        return (f"merge-train status: {e}\nDas Repo ist nicht in merge-train: seinen Ordner unter „projekte“ in "
                f"{kurzpfad(KONFIG_DATEI)} eintragen (gilt ohne Neustart), bis dahin in der Konsole berichten.")
    mr = review_ziel(ziele)
    if mr:
        return status_review(mr, als)
    lokal = entwicklung_ziel(ziele)  # Branch ohne MR oder eigener MR
    if not lokal:
        return "merge-train status: lokaler Modus aus (lokal = false in der Einstellung) – im Review: merge-train status <MR>"
    wurzel, _ = quelle(lokal).ort(lokal)
    branch = lokal.branch
    von = quelle(lokal).ziel(lokal)
    mit_mr = lokal.kann["review"]
    einrichtung = [] if mit_mr else einrichtung_teile(wurzel)
    st = statistik(wurzel, von, ARBEITSSTAND) if mit_mr else ({"dateien": 0} if fehlende_zweige(wurzel) else statistik(wurzel))
    offen = len([z for z in git(wurzel, "status", "--porcelain", "--ignore-submodules=dirty").splitlines() if z.strip()])
    aend = (f'+{st["plus"]} −{st["minus"]} in {st["dateien"]} Datei(en) gegen {von}' if st["dateien"] else f"keine Änderungen gegen {von}")
    aend += f", {offen} Datei(en) nicht committet" if offen else ""
    teile = [f"merge-train status · {lokal.name} · Branch {branch} · {aend}", agent_zeile(als), ""] + (einrichtung + [""] if einrichtung else [])
    faeden = offene_faeden(lokal, branch)
    hinweise, liste = faeden_teile(faeden, "merge-train agent feedback")
    teile += hinweise
    if not (st["dateien"] or offen):
        teile.append("Nichts entwickelt – nichts zu berichten.")
        return "\n".join(teile + liste)
    allgemein = [k for k in faeden if not k.get("path")]
    teile.append("Erwartet: offene Punkte, eigene Entscheidungen und die Zusammenfassung in merge-train, nicht in der Konsole.")
    if [k for k in faeden if k.get("path")]:
        teile.append('- Punkt hat schon einen Faden (Liste unten): merge-train agent antworten <id> [--siehe …] [--vergleich …] "neuer Stand"')
    teile.append('- neuer Punkt, je einer an seiner Zeile: merge-train agent thread --ort <pfad>:<von>-<bis> [--siehe …] [--vergleich …] "…"')
    teile.append(RICH)
    teile.append(f"- Zusammenfassung: merge-train agent antworten {allgemein[0]['id']} - <<'EOF' … EOF  (offener allgemeiner Faden)"
                 if allgemein else "- Zusammenfassung (ein allgemeiner Faden je Branch): merge-train agent thread - <<'EOF' … EOF")
    return "\n".join(teile + liste)


def befehl_status(o):
    print(status_ausgeben(o.projekt, o.als)); return 0


def befehl_feedback(o):
    """--horchen: was schon wartet, sofort ausgeben; wartet nichts, gleich horchen (ein Aufruf statt zwei)."""
    server_wecken()
    ziele = gespraech_ziele(o.projekt, o.klon)
    wer = agent_name(o.als) if o.horchen else None
    text, n = faeden_abholen(ziele, alle=o.alle, weg="feedback", wer=wer)
    if n or not o.horchen:
        print(text); return 0
    return horchen_ausgeben(ziele, o.timeout, wer)


def befehl_horchen(o):
    server_wecken()
    return horchen_ausgeben(gespraech_ziele(o.projekt, o.klon), o.timeout, agent_name(o.als))


def horchen_ausgeben(ziele, timeout, wer):
    text, n = faeden_horchen(ziele, timeout, wer)
    if text is None:  # gestoppt: kein Wort, kein Fehlercode
        return 0
    print(text); return 0 if n else 1


def text_von(o):
    """Text aus dem Argument, „-“ = von stdin."""
    return sys.stdin.read().strip() if o.text == "-" else o.text.strip()


def siehe_eintrag(angabe, diff=None):
    """--siehe/--vergleich „pfad[:zeile[-bis]][@ref][|label]“ → see_also-Eintrag wie in den Hinweis-Dateien; @ref:
    die Datei aus einem anderen Stand (ziel, basis, Ref – nicht hinter einem „/“, damit @types/… Pfad bleibt)."""
    angabe, _, label = angabe.partition("|")
    vorn, at, ref = angabe.rpartition("@")
    if at and vorn and not vorn.endswith("/") and ref:
        angabe = vorn
    else:
        ref = None
    pfad, zeile, bis = ort_lesen(angabe)
    eintrag = {"path": pfad}
    if ref:
        eintrag["ref"] = ref
    if zeile:
        eintrag["line"] = zeile
    if bis:
        eintrag["end"] = bis
    if label.strip():
        eintrag["label"] = label.strip()
    if diff:
        eintrag["diff"] = diff.strip()
    return eintrag


def server_wecken():
    """Nach thread, feedback und horchen sieht der Nutzer meist gleich auf die Seite: den Server starten, falls er sich
    nach dem Leerlauf beendet hat (ohne Browser), sonst beginnt sein Leerlauf mit dem Ping von vorn (Issue #7). Startet
    er nicht, läuft der Befehl trotzdem – er liest und schreibt die Akte direkt."""
    from .prozess import server_sicherstellen
    try:
        server_sicherstellen()
    except OSError:
        pass


def befehl_thread(o):
    server_wecken()
    siehe = [siehe_eintrag(x) for x in o.siehe] + [siehe_eintrag(b, a) for a, b in o.vergleich]
    print(faden_anlegen(gespraech_ziele(o.projekt), text_von(o), o.ort, siehe, o.als)[1]); return 0


def befehl_kommentar(o):
    ziele = gespraech_ziele(o.projekt) if o.projekt else None
    if o.loeschen:
        if o.text:
            print("merge-train: mit --loeschen keinen Text angeben", file=sys.stderr); return 2
        print(kommentar_loeschen_cli(o.ziel, ziele)); return 0
    if o.text is None:
        print("merge-train: Kommentartext fehlt", file=sys.stderr); return 2
    print(kommentar_umformulieren(o.ziel, text_von(o), ziele, o.als)); return 0


def befehl_antworten(o):
    text = text_von(o)
    if not text and not o.erledigt:
        print("merge-train: Antworttext fehlt", file=sys.stderr); return 2
    siehe = [siehe_eintrag(x) for x in o.siehe] + [siehe_eintrag(b, a) for a, b in o.vergleich]
    fid, rest = faden_antworten(o.id, text, o.erledigt, o.als, gespraech_ziele(o.projekt) if o.projekt else None, siehe)
    print(f"[{fid}] beantwortet" + (" und erledigt" if o.erledigt else "")
          + (f" · {rest} weitere(r) wartet/warten noch" if rest else " · nichts mehr offen"))
    return 0


def hinweis_befund(h, geaendert):
    """Zeile der Ausgabe von „agent zeigen/pruefen“ für einen Hinweis → (befund, fehlt: zählt als Problem)."""
    fehlt = bool(not h["zeile"] and h["path"])
    if geaendert is not None and h["path"]:  # --seit
        if h["problem"] == "Datei nicht im MR-Stand":
            befund = "WEG: Datei gibt es nicht mehr → Diff gegen resolved_when prüfen"
        elif fehlt:
            befund = f'GEÄNDERT: {h["problem"]} → Diff gegen resolved_when prüfen'
        else:
            befund = "offen* (Datei geändert)" if h["path"] in geaendert else "offen (Datei unverändert)"
        fehlt = False
    elif not h["path"]:
        befund = "allgemeiner MR-Kommentar"
    elif h["im_diff"]:
        befund = "im Diff"
    elif h["zeile"]:
        befund = f'{h["problem"]} → wird allgemeiner Kommentar mit Link'
    else:
        befund = f'FEHLT: {h["problem"]}'
    if h["mehrfach"]:
        befund += f' (needle passt {h["mehrfach"]}×)'
    if h["status"] != "offen":
        befund += f' [{h["status"]}]'
    return befund, fehlt


def befehl_hinweise(o):
    """agent zeigen / agent pruefen: Hinweis-Datei einem MR zuordnen und die Zuordnung ausgeben."""
    pfad = os.path.abspath(o.datei)
    try:
        daten = hinweise_lesen(pfad)
    except (OSError, ValueError) as e:
        print(f"merge-train: {o.datei} nicht lesbar: {e}", file=sys.stderr); return 2
    try:
        ref, ordner = mr_fuer_hinweise(pfad, daten, o.mr)
        mr, meta = mr_meta_holen(ref)  # die einzige GitLab-Anfrage: aktuelle MR-Daten, in die Akte des Quell-Branches
        try:
            klon = remote_info(ordner)[1].lower() == (ref.projekt or "").lower()
        except Fehler:
            klon = False
        if klon:
            with akte_bearbeiten(mr) as akte:  # Repo der Hinweis-Datei als Klon merken (vor dem Seitenaufbau)
                akte["klon"] = ordner
    except Fehler as e:
        print(f"merge-train: {e}", file=sys.stderr); return 2
    try:
        _, struktur = branch_seite(mr)
    except Fehler as e:
        print(f"merge-train: {e}", file=sys.stderr); return 3
    vorstellen = None
    try:
        agent = str(daten.get("agent") or "").strip() or agent_name(o.als)
    except Fehler:
        agent, vorstellen = None, "Achtung: die JSON nennt kein „agent“ – auf der Seite steht dann nur „Agent“. " \
            "Feld \"agent\" (Modell) eintragen oder --als angeben."
    with akte_bearbeiten(mr) as akte:
        if o.befehl == "zeigen" and pfad not in akte["hinweis_dateien"]:
            akte["hinweis_dateien"].append(pfad)
        if agent and not daten.get("agent"):
            akte.setdefault("hinweis_agenten", {})[pfad] = agent
    head = struktur["refs"].get("head_sha") or ""
    geaendert, seit = None, None
    if o.seit is not None:
        seit = o.seit or str(daten.get("reviewed_commit") or "")
        if not seit:
            print("merge-train: --seit ohne Commit und kein reviewed_commit in der JSON", file=sys.stderr); return 2
        try:
            geaendert = geaenderte_dateien([struktur["ordner"]] + repo_klone(mr.repo), seit, head)
        except Fehler as e:
            print(f"merge-train: {e}", file=sys.stderr); return 2
    hinweise, _ = hinweise_aufloesen(mr, akte, struktur, nur=[pfad])
    print(f'{ref.projekt}!{ref.iid} · Stand {head[:8]} · {len(daten["markers"])} Einträge')
    print(f'Quelle: lokal ({kurzpfad(struktur["ordner"])})')
    gl_head = (meta.get("diff_refs") or {}).get("head_sha") or ""
    abweichend = stand_zu_gitlab(struktur["ordner"], mr.branch, struktur["refs"].get("commit_sha") or head, gl_head)
    if abweichend:
        print(f"Achtung: GitLab steht auf {gl_head[:8]}, der lokale Branch auf {head[:8]} – {STAND_TEXT[abweichend]}")
    if vorstellen:
        print(vorstellen)
    if geaendert is not None:
        print(f"seit {seit}: {len(geaendert)} Datei(en) geändert")
    schlecht = 0
    for h in hinweise:
        ort = f'{h["path"]}:{h["zeile"]}' if h["zeile"] else (h["path"] or "-")
        befund, fehlt = hinweis_befund(h, geaendert)
        schlecht += fehlt
        titel = (h.get("title") or "")[:50]
        print(f'{h["finding"]:<5} {ort:<60} {befund}' + (f" · {titel}" if titel else ""))
        for s in h["see_also"]:
            if s["problem"]:
                print(f'{"":<5}   siehe auch {s["path"] or "-"}: FEHLT: {s["problem"]}'); schlecht += 1
            elif s["warnung"]:
                print(f'{"":<5}   siehe auch {s["path"]}: Achtung: {s["warnung"]}')
        ohne = unbelegte_namen(h, struktur["ordner"], head)
        if ohne:
            print(f'{"":<5}   Achtung: nennt {", ".join(ohne)}, kein see_also dorthin')
    if o.befehl == "zeigen":
        im_browser(mr.url, nur_url=o.nicht_oeffnen)
    if schlecht:
        return 1
    return 3 if abweichend else 0


def agent_args(argv):
    """argv → (Parser, Namespace). Optionen gehen auch hinter den Positionsargumenten (antworten <id> --erledigt "…")."""
    ap = agent_parser()
    sub = next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    if argv and argv[0] in sub.choices:
        return ap, sub.choices[argv[0]].parse_intermixed_args(argv[1:], argparse.Namespace(befehl=argv[0]))
    return ap, ap.parse_args(argv)


def agent_main(argv):
    ap, o = agent_args(argv)
    if not o.befehl:
        ap.print_help(); return 2
    if o.aufruf is befehl_hinweise:  # meldet seine Fehler selbst (Exit 2 bzw. 3)
        return befehl_hinweise(o)
    try:
        return o.aufruf(o)
    except Fehler as e:
        print(f"merge-train: {e}", file=sys.stderr); return 2
