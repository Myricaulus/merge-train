"""Die Seiten bauen: Diff-Seite eines Branches (mit oder ohne MR-Schicht) bzw. eines Waggons aus einem Plugin, Güterbahnhof mit Zug,
Startseite."""
import hashlib, html, json, os, re, shlex, shutil
import urllib.parse
from .einstellungen import KONF, ORDNER, SKRIPT, ersetzen, schluessel
from .waggon import BRANCH_ART, Fehler, Waggon
from .git import INHALT, blobs, git, git_commits, inhalt, kurzpfad, STAND_TEXT, stand_zu_gitlab, wip_name, wip_sha, zerlegen
from .syntax import vorab_lexen
from .zeilen import paare_und_hunks
from . import web as web_dateien  # JS und CSS: beim Bauen lesen, Plugins hängen an (buendel_erweitern)
from .web import BAHNHOF_BILD, CSS, ICON, JS_START
from .diff_html import datei_html, datei_schluessel, spaeter_grund, zeilenzahl
from .akte import STRUKTUR, akte_bearbeiten, akte_lesen, struktur_lesen
from .gitlab import eigener_mr, gitlab_klon
from .mr_ref import mr_von
from .zweig import branch_refs, projekt_von
from .ansichten import ansicht_aufloesen, ansicht_html
from .frachtbrief import frachtbrief_html, frachtbriefe

COMMITS_SICHTBAR = 10  # so viele Commits zeigt die Liste offen, ältere stehen zugeklappt darunter
ERSTE_DATEIEN = 20  # so viele Datei-Diffs stehen sofort im Seiten-HTML (seite_bauen); bei mehr lädt die Seite den
                   # Rest nach, sobald sie gerendert ist (#rest-hinweis, api/rest → rest_daten, web/diff.js restLaden)


def commits_html(commits, knoepfe=None):
    """commits: Liste (kurz-sha, zeit, betreff, rumpf[, sha]), älteste zuerst. Gezeigt neueste oben, die ältesten nach
    COMMITS_SICHTBAR zugeklappt. knoepfe(i, commit) → HTML hinter dem Betreff (i: Index in commits)."""
    def nachricht(b):
        b = re.sub(r"\n*Co-Authored-By:.*", "", b, flags=re.I).strip()
        return f'<div class="nachricht">{html.escape(b)}</div>' if b else ""
    if not commits:
        return '<div class="sub">keine Commits</div>'
    zeilen = [f'<div class="commit"><code>{html.escape(c[0])}</code> <b>{html.escape(c[2])}</b> '
              f'<span class="sub">{html.escape(c[1])}</span>{knoepfe(i, c) if knoepfe else ""}{nachricht(c[3])}</div>'
              for i, c in reversed(list(enumerate(commits)))]
    offen, alt = zeilen[:COMMITS_SICHTBAR], zeilen[COMMITS_SICHTBAR:]
    return "".join(offen) + (f'<details class="commits-alt"><summary class="sub">{len(alt)} ältere Commit(s)</summary>'
                             f'{"".join(alt)}</details>' if alt else "")


def dateiliste_html(dateien):
    fl, letzter = [], None
    for n, d in enumerate(dateien):
        ordner, name = os.path.split(d["neu"])
        if ordner != letzter:
            fl.append(f'<div class="sub" style="padding:6px 10px 0">{html.escape(ordner or "/")}</div>'); letzter = ordner
        fl.append(f'<a href="#d{n}" title="{html.escape(d["neu"])}"><span class="zahl"><span class="kz"></span><span class="p">+{d["plus"]}</span> '
                  f'<span class="m">−{d["minus"]}</span></span>{html.escape(name)}'
                  f'{" <span class=sub>(" + d["status"] + ")</span>" if d["status"] != "geändert" else ""}</a>')
    return fl


def branch_seite(w, ansicht=None):
    """Seite eines Branches aus seinem Klon (im Cache je Stand), mit MR-Schicht im Kopf und mit deren Kommentaren, sobald
    MR-Daten geholt sind. Rückgabe (html-pfad, struktur). Keine GitLab-Anfrage."""
    akte = akte_lesen(w)
    klon, refs = branch_refs(w, akte)
    mr = mr_von(akte) if KONF["gitlab"] else None
    meta = akte.get("meta") or {} if mr else None
    commit = refs.get("commit_sha") or refs["head_sha"]  # Arbeitsstand: GitLab kennt nur den letzten Commit
    if mr:
        # Cache-Schlüssel nur aus dem, was die Seite zeigt: der Abrufzeitpunkt (_zeit) steht nur in der Warnung bei
        # abweichendem Stand – sonst würde jedes „MR-Daten holen“ die ganze Seite neu bauen; dazu der Stand der Meldung
        # (ein Push aus dem Terminal ändert ihn, ohne dass sich Kopf oder MR-Daten ändern)
        stand = stand_zu_gitlab(klon, w.branch, commit, (meta.get("diff_refs") or {}).get("head_sha"))
        draft = bool(meta.get("draft") or meta.get("work_in_progress"))
        kopf = {**{k: v for k, v in meta.items() if k != "_zeit" or stand}, "_stand": stand,
                "_bereit_knopf": draft and eigener_mr(w, akte)}
        html_fn, commits = (lambda *a: mr_html(w, mr, meta, kopf["_bereit_knopf"], *a)), git_commits(klon, refs["base_sha"], commit) if refs.get("arbeitsstand") else None
    else:
        p = projekt_von(w, akte)
        kopf = {"von": refs["ziel"], "wip": bool(wip_sha(klon, refs["ziel"])), "fertig": w.kann["fertig"],
                "mr_knopf": bool(KONF["gitlab"] and gitlab_klon(klon))}
        html_fn, commits = (lambda *a: branch_html(w, p, kopf, *a)), None
    mh = hashlib.sha1(json.dumps(kopf, sort_keys=True).encode()).hexdigest()[:6]
    praefix = os.path.join(BRANCH_ORDNER, f'{w.dateiname}-{refs["head_sha"][:12]}-{refs["base_sha"][:12]}-{mh}')
    pfad, struktur = seite_bauen(w.id, klon, refs, praefix, html_fn, ansicht, commits)
    if not ansicht:
        with akte_bearbeiten(w) as a:  # Kommentare, Hinweise und Gespräch beziehen sich immer auf den ganzen Diff
            a["struktur"] = praefix_json(praefix)
    return pfad, struktur


def mr_html(w, mr, meta, bereit_knopf, dateien, commits, texte, struktur):
    slug = w.id
    head = struktur["refs"]["head_sha"]
    ans = struktur.get("ansicht")
    web = meta.get("web_url") or ""
    autor = (meta.get("author") or {}).get("name", "")
    beschr = (meta.get("description") or "").strip()
    cl = (f'<div class="commit"><b>Beschreibung</b><div class="nachricht">{html.escape(beschr)}</div></div>' if beschr else "") \
        + commits_html(commits, commit_knoepfe(w.url, commits, ans))
    leer = '<div class="leer">Keine Änderungen in diesem Merge-Request.</div>' if not dateien else ""
    lesen = bool(ans and ans["art"] == "commit")
    daten = seiten_daten(struktur, len(dateien), projekt=slug, web_url=web)
    klick = ("nur lesen" if lesen else "Klick auf Zeilennummer (rechts): Kommentar" if ans
             else "Klick auf Zeilennummer: Kommentar")
    hilfe = (f'<div class="hilfe">{klick}<br><kbd>n</kbd> nächster MR · '
             '<kbd>←</kbd>/<kbd>→</kbd> Datei<br><kbd>i</kbd> inline · <kbd>m</kbd> Vorschau · <kbd>z</kbd> zu/auf · '
             '<kbd>c</kbd> Commits</div>')
    ah = ansicht_html(w.url, "ganzer MR", ans) if ans else ""
    abw = stand_html(struktur["ordner"], w.branch, meta, struktur["refs"].get("commit_sha") or head)
    titel = f'{mr.projekt}!{mr.iid}'
    entwurf = ('<span class="badge">Draft</span> ' + (BEREIT_KNOPF if bereit_knopf else "")
               if meta.get("draft") or meta.get("work_in_progress") else "")
    return diff_seite(titel=f'!{mr.iid} {html.escape(meta.get("title") or "")}', sid=slug, lesen=lesen, daten=daten,
                      head=head, dateien=dateien, texte=texte, commits=commits, h1=f'{entwurf}{html.escape(meta.get("title") or "")}',
                      commits_titel="Beschreibung &amp; Commits", commits_liste=cl, nach_commits=abw + ah,
                      nach_h1=f'\n<a class="gl-link" href="{html.escape(web)}" target="_blank" rel="noopener">{html.escape(titel)} ↗</a>',
                      sub_vor=f'{html.escape(w.branch)} → {html.escape(meta.get("target_branch") or "")} · {html.escape(autor)} ·\n',
                      nach_sub=f'\n<span class="sub quelle-ok" title="Diff und Inhalte aus dem lokalen Klon">· lokal: {html.escape(kurzpfad(struktur["ordner"]))}</span>'
                               + arbeitsstand_html(struktur["refs"]),
                      hilfe=hilfe, leer=leer)


def arbeitsstand_html(refs):
    """Eigener MR mit im Haupt-Klon ausgechecktem Quell-Branch: die Seite zeigt den Arbeitsstand (docs/ein-waggon.md)."""
    if not refs.get("arbeitsstand"):
        return ""
    sauber = refs["head_sha"] == refs.get("commit_sha")
    return (' <span class="sub" title="Eigener MR, Quell-Branch im Haupt-Klon ausgecheckt">· '
            + ("eigener MR, ausgecheckt" if sauber else "eigener MR · Arbeitsstand (nicht Committetes dabei)") + "</span>")


# Neben dem Draft-Badge, nur beim eigenen MR: nimmt in GitLab das Draft-Präfix aus dem Titel (bereit_aktion in server.py)
BEREIT_KNOPF = ('<button data-g="bereit" data-meldung="markiere als bereit …" title="Draft-Präfix in GitLab aus dem Titel '
                'nehmen (wie „Mark as ready“)">✓ als bereit markieren</button> ')


# Knopf in der Meldung je Stand (stand_zu_gitlab): data-g = Aktion in api/gitlab, data-frage = erst bestätigen
STAND_KNOPF = {
    "origin_voraus": '<button data-g="aktualisieren" data-meldung="hole origin …" title="git fetch, Quell-Branch '
                     'vorspulen (ausgecheckt samt Submodulen)">⇣ lokal aktualisieren</button>',
    "gepusht": '<button data-g="mrdaten" title="GitLab-Stand dieses MR neu holen">↻ MR-Daten</button>',
    "lokal_voraus": '<button data-g="pushen" data-meldung="pushe …" title="git push origin {b} (nur vorspulen)">'
                    '⇡ pushen</button>',
    "umgeschrieben": '<button data-g="pushen" data-meldung="pushe …" data-frage="{b} mit Force-Push überschreiben? '
                     'Nur, wenn origin noch auf {gl} steht (--force-with-lease)." title="git push '
                     '--force-with-lease={b}:{gl} origin {b}">⇡ force-push (with lease)</button>'}


def stand_html(ordner, branch, meta, head):
    """Meldung über den Diffs, wenn der lokale Quell-Branch nicht auf dem zuletzt geholten GitLab-Stand steht: rot,
    wenn lokal etwas fehlt oder auseinandergelaufen ist; sonst (lokal weiter, schon gepusht) als Hinweis."""
    gl = (meta.get("diff_refs") or {}).get("head_sha")
    art = stand_zu_gitlab(ordner, branch, head, gl)
    if not art:
        return ""
    e = html.escape
    knopf = STAND_KNOPF.get(art, "").format(b=e(branch), gl=e(gl[:8]))
    klasse = "warn" if art in ("origin_voraus", "abweichend") else "warn lokal"
    return (f'<div class="{klasse}">GitLab stand beim letzten Holen ({e(meta.get("_zeit") or "?")}) auf {e(gl[:8])}, '
            f'lokal ist {e(head[:8])}: {e(STAND_TEXT[art])}. {knopf}</div>')


def leitstand_html():
    """Knöpfe im Leitstand: je eingeschalteter Quelle."""
    from .quellen import QUELLEN  # quellen braucht seite
    knoepfe = ""
    wo = (["lokalen Änderungen"] if KONF["lokal"] else []) + [q.schaut_nach for q in QUELLEN if q.schaut_nach and q.an()]
    if wo:  # lädt die Seite neu: lokal ist dann alles frisch, zug.js holt die anderen Quellen neu
        knoepfe += f'<button data-l="neu" title="Nach neuen {" und ".join(wo)} schauen">↻ Änderungen</button>'
    if KONF["gitlab"]:
        fehlt = not shutil.which((shlex.split(KONF["glab"]) or ["glab"])[0])
        def knopf(aktion, text, titel):  # ohne glab ausgegraut: der Bahnhof steht, aber es fährt nichts
            if fehlt:
                return f'<button data-g="{aktion}" disabled title="glab fehlt ({html.escape(KONF["glab"])}) – siehe README">{text}</button>'
            return f'<button data-g="{aktion}" title="{titel}">{text}</button>'
        knoepfe += (knopf("mrliste", "↻ MRs", "MRs, bei denen ich Reviewer bin, aus GitLab holen")
                    + knopf("mrdaten", "↻ MR-Daten", "Titel, Beschreibung, Branches und GitLab-Stand dieses MR neu holen"))
    return knoepfe


def gleise_html():
    """Kopf: der Güterbahnhof über die ganze Breite. Kulisse (bahnhof.webp), davor Verladegebäude und Förderband
    (zeichnet zeichnungen.js in #anlage, weil das Band bis zur Bildschirmmitte reicht) und der Zug; links außerhalb
    die Abstellgleis-Welt (#abstellwelt), die beim Schwenk hereinkommt. Im Leitstand die Knöpfe
    der eingeschalteten Quellen: lokal nach neuen Änderungen schauen, GitLab nur auf Knopfdruck fragen."""
    titel = "Güterbahnhof" + (": GitLab wird nur hier (und beim Abschließen) gefragt" if KONF["gitlab"] else "")
    return (f'<div class="gleise szene" style="--bild:url(data:image/webp;base64,{BAHNHOF_BILD})">'
            '<div id="abstellwelt"><svg aria-hidden="true"></svg></div><svg id="anlage" aria-hidden="true"></svg>'
            f'<div id="bahnhof" title="{titel}"><div class="bh-knoepfe">{leitstand_html()}</div><span id="bhzeit"></span></div>'
            '<div id="zug"></div></div>')


# Beide Modi bauen ihre Seite gleich: Diff, Commits und Inhalte aus dem Klon, Kontext und große Dateien nachladbar,
# Commit-Ansichten. Sie unterscheiden sich nur im Kopf (MR-Daten/Kommentare bzw. „fertig“).

def seiten_ordner(art):
    """Cache-Ordner der Seiten einer Waggon-Art (dort und nur dort liegen ihre Strukturen, struktur_der_seite)."""
    return os.path.normpath(os.path.join(ORDNER, art.ordner))


BRANCH_ORDNER = seiten_ordner(BRANCH_ART)


# Stand des Skripts und der Einstellung (Leitstand-Knöpfe, Agenten): ändert sich eins, werden Seiten neu gebaut
VERSION = str(int(os.path.getmtime(SKRIPT))) + "-" + \
    hashlib.sha1(json.dumps(KONF, sort_keys=True, default=str).encode()).hexdigest()[:6]


def praefix_json(praefix, ans=None):
    return praefix + (f'-{ans["art"]}{ans["sha"][:12]}' if ans else "") + f"-{VERSION}.json"


def diff_vorbereiten(ordner, von, bis, dateien):
    """Inhalte der Diff-Dateien holen (ein cat-file-Aufruf) und zum Rendern vorab lexen – zugeklappte Dateien
    (spaeter_grund) bleiben davon aus, ihr Text kommt mit „Diff laden“. Rückgabe: je Datei (alter, neuer) Text."""
    def benoetigt(d):
        if d["binaer"] or not d["hunks"]:
            return None, None
        return (f'{von}:{d["alt"]}' if d["status"] != "neu" else None,
                f'{bis}:{d["neu"]}' if d["status"] != "gelöscht" else None)
    for spec, text in blobs(ordner, [s for d in dateien for s in benoetigt(d) if s]).items():
        sha, _, pfad = spec.partition(":")
        INHALT[(ordner, sha, pfad)] = text
    def texte(d):
        a, b = benoetigt(d)
        if a is None and b is None:
            return None, None
        return (inhalt(ordner, *a.split(":", 1)) or "" if a else "", inhalt(ordner, *b.split(":", 1)) or "" if b else "")
    tx = [texte(d) for d in dateien]
    vorab_lexen([(t, d[k]) for d, (a, b) in zip(dateien, tx) if d["hunks"] and not spaeter_grund(d)
                 for t, k in ((a if d["minus"] else None, "alt"), (b, "neu")) if t])
    return tx


def seite_bauen(sid, ordner, refs, praefix, html_fn, ansicht=None, commits=None):
    """Seite für base..head (bzw. eine Commit-Ansicht) bauen, im Cache je Stand. html_fn(dateien, commits, texte, struktur).
    commits: die Liste unter „Commits“, Standard base..head. Eine Ansicht nennt die Struktur der ganzen Seite
    (MR.seite), die baut sie mit. Rückgabe (html-pfad, struktur)."""
    if ansicht and not struktur_lesen(praefix_json(praefix)):
        seite_bauen(sid, ordner, refs, praefix, html_fn, None, commits)
    ans = ansicht_aufloesen(ordner, refs, *ansicht) if ansicht else None
    stamm = praefix_json(praefix, ans)[:-5]
    fertig = os.path.exists(stamm + ".html") and struktur_lesen(stamm + ".json")
    if fertig:
        return stamm + ".html", fertig
    von, bis = (ans["von"], ans["bis"]) if ans else (refs["base_sha"], refs["head_sha"])
    dateien = zerlegen(git(ordner, "-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff",
                           "--full-index", "-M", "-U3", von, bis))
    if commits is None:
        commits = git_commits(ordner, refs["base_sha"], refs["head_sha"])
    # Bei vielen Dateien steht nur ERSTE_DATEIEN sofort im HTML (die Seite soll nutzbar schnell offen sein),
    # den Rest holt rest_daten auf Anfrage; ihre Inhalte (bn) fehlen der Struktur bis dahin.
    erste = ERSTE_DATEIEN if len(dateien) > ERSTE_DATEIEN else None
    tx = diff_vorbereiten(ordner, von, bis, dateien[:erste])
    struktur = {"id": sid, "refs": refs, "ordner": ordner, "praefix": praefix, "ansicht": ans, "dateien": []}
    for i, d in enumerate(dateien):
        paare, hunks = paare_und_hunks(d)
        neu_text = tx[i][1] if i < len(tx) else None
        struktur["dateien"].append({"alt": d["alt"], "neu": d["neu"], "status": d["status"], "schluessel": datei_schluessel(d),
                                    "paare": paare, "hunks": hunks, "bn": zeilenzahl(neu_text) or None})
    if erste:
        struktur["erste"] = erste
    ersetzen(stamm + ".html", html_fn(dateien, commits, tx, struktur))
    ersetzen(stamm + ".json", json.dumps(struktur, ensure_ascii=False))
    STRUKTUR[stamm + ".json"] = struktur
    return stamm + ".html", struktur


def seiten_schluessel(pfad):
    """Schlüssel einer gebauten Seite (MR.seite): Pfad ihrer Struktur (der ganzen Seite, auch in einer Ansicht) im
    Cache-Ordner. Damit adressiert die Seite ihre eigene Struktur (seiten_struktur), auch wenn inzwischen eine neuere
    gebaut ist."""
    return os.path.relpath(pfad, ORDNER) if pfad else None


def struktur_der_seite(waggon, seite):
    """Struktur der Seite mit Schlüssel seite (seiten_schluessel), None, wenn es sie nicht (mehr) gibt oder sie zu
    einem anderen Waggon gehört."""
    pfad = os.path.normpath(os.path.join(ORDNER, str(seite or "")))
    if not pfad.endswith(".json") or os.path.dirname(pfad) != seiten_ordner(waggon.art):
        return None
    struktur = struktur_lesen(pfad)
    return struktur if struktur and struktur.get("id") == waggon.id else None


def seiten_daten(struktur, n, **mehr):
    """const MR = … für die Seite (kann: was der Waggon kann, siehe Quellen; seite: Schlüssel ihrer Struktur)."""
    from .schicht import extern_von  # schicht nennt keinen Anbieter; die Kern-Schicht meldet sich selbst an
    sid, head, ans = struktur["id"], struktur["refs"]["head_sha"], struktur.get("ansicht")
    waggon = Waggon.aus_id(sid)
    return json.dumps(dict(mehr, id=sid, sha=head, k=schluessel(), dateien=n, kann=waggon.kann, version=VERSION,
                           seite=seiten_schluessel(praefix_json(struktur["praefix"])),
                           ich=KONF["ich_symbol"], extern=extern_von(waggon),
                           beobachten=bool(KONF["beobachten"]), ansicht=f'{ans["art"]}:{ans["sha"]}' if ans else "",
                           lesen=bool(ans and ans["art"] == "commit")), ensure_ascii=False)


def commit_knoepfe(url, commits, ans):
    """Je Commit „nur dieser“ / „seit diesem“ (beim letzten Commit nur „nur dieser“)."""
    def knoepfe(i, c):
        sha = c[4] if len(c) > 4 else ""
        if not sha:
            return ""
        akt = ans["art"] if ans and ans["sha"] == sha else None
        out = (f'<a class="ck{" akt" if akt == "commit" else ""}" href="{html.escape(url)}?commit={sha}" '
               f'title="nur die Änderungen dieses Commits (nur lesen)">nur dieser</a>')
        if i < len(commits) - 1:
            out += (f'<a class="ck{" akt" if akt == "seit" else ""}" href="{html.escape(url)}?seit={sha}" '
                    f'title="alle Änderungen nach diesem Commit bis zum aktuellen Stand">seit diesem</a>')
        return f'<span class="cks">{out}</span>'
    return knoepfe


def dateien_html(dateien, texte):
    """Die Diffs der ersten len(texte) Dateien: seite_bauen rendert bei vielen nur ERSTE_DATEIEN sofort (texte
    endet dort), den Rest liefert rest_daten nach – die Datei selbst steht schon in der Liste."""
    return "".join(datei_html(n, d, *texte[n], luecken=True, spaeter=spaeter_grund(d)) for n, d in enumerate(dateien[:len(texte)]))


def rest_daten(struktur):
    """Die zunächst nicht gerenderten Datei-Diffs einer Seite (ab struktur["erste"]) als Einzelteile – dieselbe Form
    wie der Tausch sie liefert (seiten_teile: [Schlüssel, html]) – bauen, je Stand im Cache neben der Seite
    (stamm + ".rest.json"). Nebenbei steht die Zeilenzahl (bn) der Dateien in der Struktur, damit Kontext-Nachladen
    ihre Dateilänge kennt. Die zugeklappte Regel (spaeter_grund) gilt für jeden Teil."""
    erste = struktur.get("erste")
    if not erste:
        return {"ok": True, "von": 0, "dateien": []}
    stamm = praefix_json(struktur["praefix"], struktur.get("ansicht"))[:-5]
    pfad = stamm + ".rest.json"
    if os.path.exists(pfad):
        try:
            return json.load(open(pfad, encoding="utf-8"))
        except (OSError, ValueError):
            pass  # kaputt oder halbfertig: neu bauen
    ans = struktur.get("ansicht")
    von, bis = (ans["von"], ans["bis"]) if ans else (struktur["refs"]["base_sha"], struktur["refs"]["head_sha"])
    ordner = struktur["ordner"]
    dateien = zerlegen(git(ordner, "-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff",
                           "--full-index", "-M", "-U3", von, bis))[erste:]
    tx = diff_vorbereiten(ordner, von, bis, dateien)
    teile = [[datei_schluessel(d), datei_html(erste + k, d, *tx[k], luecken=True, spaeter=spaeter_grund(d))]
             for k, d in enumerate(dateien)]
    for k in range(len(dateien)):
        struktur["dateien"][erste + k]["bn"] = zeilenzahl(tx[k][1]) or None
    erg = {"ok": True, "von": erste, "dateien": teile}
    ersetzen(pfad, json.dumps(erg, ensure_ascii=False))
    ersetzen(stamm + ".json", json.dumps(struktur, ensure_ascii=False))
    STRUKTUR[stamm + ".json"] = struktur
    return erg


# ---- Branch ohne MR-Schicht (gegen von seines Projekts, z. B. claude gegen reviewed)

def stand_name(w, refs):
    """Titel für den Stand: im Arbeitsstand „Arbeitsstand <branch>“ (nicht Committetes dabei) bzw. „HEAD <branch>“
    (sauber), sonst der Branch."""
    if not refs.get("arbeitsstand"):
        return w.branch
    return f"{'HEAD' if refs['head_sha'] == refs.get('commit_sha') else 'Arbeitsstand'} {w.branch}"


def branch_html(w, projekt, kopf, dateien, commits, texte, struktur):
    head = struktur["refs"]["head_sha"]
    von = kopf["von"]
    ans = struktur.get("ansicht")
    todos = sorted(set(re.findall(r"todo:([\w.-]+)", " ".join(c[2] + " " + c[3] for c in commits))))
    cl = commits_html(commits, commit_knoepfe(w.url, commits, ans))
    td = ('<div class="todos">todos: ' + "".join(f"<code>{html.escape(t)}</code>" for t in todos) + "</div>"
          if todos else "")
    leer = f'<div class="leer">Keine Unterschiede – {html.escape(von)} ist auf dem Stand von {html.escape(w.branch)}.</div>' \
        if not dateien else ""
    lesen = bool(ans and ans["art"] == "commit")
    daten = seiten_daten(struktur, len(dateien), projekt=w.id, ordner_projekt=projekt)
    klick = "nur lesen" if lesen else "Klick auf Zeilennummer: Frage/Kommentar an Claude"
    fertig_kbd = "<kbd>Enter</kbd> fertig · " if kopf["fertig"] else ""
    hilfe = (f'<div class="hilfe">{klick}<br>{fertig_kbd}<kbd>n</kbd> nächstes Projekt<br>'
             '<kbd>←</kbd>/<kbd>→</kbd> Datei · <kbd>i</kbd> inline · <kbd>m</kbd> Vorschau<br>'
             '<kbd>z</kbd> zu/auf · <kbd>c</kbd> Commits</div>')
    ah = ansicht_html(w.url, "ganzer Branch", ans) if ans else ""
    mr_knopf = ('<button id="mrerstellen" title="Merge-Request in GitLab für diesen Branch anlegen – fragt vorher nach '
                'Ziel-Branch und Titel; gibt es schon einen, wird er übernommen">MR erstellen</button>'
                if kopf["mr_knopf"] and not lesen else "")
    return diff_seite(titel=f"MR {html.escape(w.name)}", knoepfe_mehr=mr_knopf, sid=w.id, lesen=lesen, daten=daten, head=head,
                      dateien=dateien, texte=texte, commits=commits,
                      h1=f"{html.escape(projekt or w.repo)}: {html.escape(stand_name(w, struktur['refs']))} → "
                         f"{html.escape(wip_name(von) if kopf['wip'] else von)}",
                      fertig_titel=f"{html.escape(von)} auf diesen Stand setzen und zum nächsten Projekt",
                      commits_titel="Commits", commits_liste=cl, unter_commits=td, nach_commits=ah, hilfe=hilfe, leer=leer,
                      nach_sub=f'\n<span class="sub quelle-ok" title="Diff und Inhalte aus diesem Klon">· {html.escape(kurzpfad(struktur["ordner"]))}</span>')


def diff_seite(*, titel, sid, lesen, daten, head, dateien, texte, commits, h1, commits_titel, commits_liste, fertig_titel="",
               nach_h1="", sub_vor="", nach_sub="", unter_commits="", nach_commits="", hilfe="", leer="", knoepfe_mehr="",
               liste_mehr=""):
    """Die eine Diff-Seite für alle Quellen: Güterbahnhof im Kopf, Titelzeile, Commits, Seitenleiste mit Kommentaren und
    Dateiliste, Diff. Die Knöpfe richten sich danach, was der Waggon kann (Quelle), weitere bringt die Quelle mit
    (knoepfe_mehr, etwa „MR erstellen“; ein Teil für den Tausch, verdrahtet über App.knoepfeEinrichten), die Titelzeile
    liefert die Quelle. liste_mehr steht unter der Dateiliste (etwa Dateien ohne Diff). Unter dem Kopf (scrollt mit
    weg) stehen die Frachtbriefe des Waggons (frachtbrief.py)."""
    waggon = Waggon.aus_id(sid)
    kann = waggon.kann
    plus = sum(d["plus"] for d in dateien); minus = sum(d["minus"] for d in dateien)
    # Nicht sofort gerendert (ERSTE_DATEIEN, s. dateien_html): die Seite lädt den Rest nach, sobald sie gerendert ist
    rest = len(dateien) - len(texte)
    hinweis = f'<div id="rest-hinweis" class="leer">{rest} weitere Datei(en) werden nachgeladen …</div>' if rest > 0 else ""
    # Fortschritts-Balken der Dateiliste: wie viel vom Diff schon im DOM ist, während der Rest nachlädt
    # (web/diff.js färbt ihn pro Charge und nimmt ihn am Ende weg, der Tausch nimmt ihn einfach mit weg).
    balken = ""
    if rest > 0:
        geladen = len(texte)
        balken = (f'<div id="liste-fortschritt" data-gesamt="{len(dateien)}" data-geladen="{geladen}" '
                  f'title="{geladen} von {len(dateien)} Datei(en) geladen">'
                  f'<i style="width:{round(100 * geladen / len(dateien))}%"></i></div>')
    # Wie der Diff startet: die Einstellung (KONF „darstellung“) gibt den Default vor (body-Klasse, kein Flackern);
    # wer per Taste i schon einmal umgeschaltet hat, gilt für diesen Browser (localStorage.inline, web/navigation.js).
    klassen = "diffseite" + (" inline" if KONF["darstellung"] == "inline" else "")
    knoepfe = ('<button id="feedback" hidden disabled title="Entwürfe (Fragen/Wünsche) an den Agenten schicken – bleiben privat">'
               'An Agent senden</button>\n'
               '<button id="prompt" hidden title="Was ging an den Agenten? Die zuletzt zugestellten Prompts (horchen, Start). '
               'Dort lässt sich einschalten, dass „An Agent senden“ den Prompt vorher zeigt">📨</button>\n'
               '<button id="starten" hidden title="Konsole mit dem Agenten im Klon öffnen (todo los)">▶ Session starten</button>\n'
               '<button id="abmelden" hidden title="Zuhören beenden: die Session bekommt davon nichts mit (kein Request). '
               'Wieder zuhören: der Session „hör zu“ sagen">🎧 ✕</button>')
    knoepfe += f'\n<span id="knoepfe-mehr">{teil("knoepfe_mehr", knoepfe_mehr)}</span>'
    if kann["fertig"]:
        knoepfe += f'\n<button id="fertig"{" hidden" if lesen else ""} title="{fertig_titel}">fertig ✓</button>'
    if kann["review"]:
        knoepfe += (f'\n<button id="abschliessen"{" hidden" if lesen else ""} title="Kommentare als Entwürfe („Review starten“) '
                    'in den MR übertragen – veröffentlicht wird erst in GitLab">Review abschließen → GitLab</button>')
    titel_zeile = (f'<h1>{h1}</h1>{nach_h1}\n<span class="sub">{sub_vor}{len(commits)} Commit(s) · {len(dateien)} Datei(en) · '
                   f'<span class="p">+{plus}</span> <span class="m">−{minus}</span> · Stand {html.escape(head[:8])}</span>{nach_sub}')
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8">{ICON}
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{titel}</title>
<style>{CSS}{web_dateien.CSS_REVIEW}</style><script>{web_dateien.RUHIG_SKRIPT}</script><script src="/zug.js?akt={urllib.parse.quote(sid)}"></script></head><body class="{klassen}">
<header id="kopf">{gleise_html()}<div class="zeile"><div id="titel">{teil("titel", titel_zeile)}</div>
<span id="rvstand" class="sub"></span><span id="meldung"></span>
<span class="kopfknoepfe">{knoepfe}</span></div>
<details id="commits"><summary>{commits_titel}</summary>{teil("commits", f'<div class="liste">{commits_liste}</div>{unter_commits}')}</details><div id="nachcommits">{teil("nach_commits", nach_commits)}</div></header>
<div id="frachtbrief">{teil("frachtbrief", frachtbrief_html(frachtbriefe(waggon)))}</div>
<div class="rahmen"><aside class="seite"><div class="box">{hilfe}<details id="kliste" class="kliste" open hidden><summary>GitLab-Kommentare</summary><div></div></details><details id="kliste-gl" class="kliste" open hidden><summary>GitLab-Diskussionen</summary><div></div></details><details id="kliste-ki" class="kliste" open hidden><summary>KI-Threads</summary><div></div></details></div>
<nav id="liste"><h2>Dateien ({len(dateien)})</h2>{balken}{teil("liste", "".join(dateiliste_html(dateien)) + liste_mehr)}</nav></aside>
<main>{teil("leer", leer)}{teil("dateien", dateien_html(dateien, texte))}{hinweis}</main></div>
<script>const MR={daten};{web_dateien.JS}</script></body></html>"""


def teil(name, inhalt):
    """Teil der Diff-Seite, den der Tausch (api/diff, seiten_teile) neu liefert: zwischen Markern im HTML."""
    return f"<!--teil:{name}-->{inhalt}<!--/teil:{name}-->"


_TEIL = re.compile(r"<!--teil:(\w+)-->(.*?)<!--/teil:\1-->", re.S)
_DATEI_ANFANG = re.compile(r'<details open class="datei" [^>]*data-schluessel="([0-9a-f]+)"')


def seiten_teile(pfad):
    """Die Teile (teil) einer gebauten Diff-Seite und MR (const MR) für den Tausch: {mr, titel, commits, frachtbrief,
    nach_commits, knoepfe_mehr, liste, leer, dateien: [(schluessel, html)]}. Code steht im HTML escapet, die Marker kommen darin nicht vor."""
    roh = open(pfad, encoding="utf-8").read()
    teile = dict(_TEIL.findall(roh))
    alle = teile.pop("dateien", "")
    anfang = list(_DATEI_ANFANG.finditer(alle))
    teile["dateien"] = [(m.group(1), alle[m.start():anfang[i + 1].start() if i + 1 < len(anfang) else len(alle)])
                        for i, m in enumerate(anfang)]
    teile["mr"] = json.JSONDecoder().raw_decode(roh.split("<script>const MR=", 1)[1])[0]
    return teile


def ansicht_struktur(haupt, ansicht):
    """Struktur der Ansichts-Seite zur Hauptseite (erzeugt sie bei Bedarf)."""
    from .quellen import quelle  # quellen braucht seite
    struktur = struktur_lesen(praefix_json(haupt["praefix"], {"art": ansicht[0], "sha": ansicht[1]}))
    if struktur is None:
        waggon = Waggon.aus_id(haupt["id"])
        return quelle(waggon).seite(waggon, ansicht=ansicht)[1]
    return struktur


def startseite(text="", sid=""):
    """Start: Güterbahnhof und der gemischte Zug, mit GitLab dazu ein Feld zum Öffnen eines MR. sid: Kennung der Seite,
    die nicht kam (text sagt, warum); „↻ MR-Daten“ nur, wenn sie eine Schicht tragen kann (Branch, MR ohne MR-Daten)."""
    try:
        schicht = bool(Waggon.aus_id(sid).branch) if sid else False
    except Fehler:
        schicht = True  # MR-Kennung ohne MR-Daten
    daten = json.dumps({"id": sid, "projekt": sid, "sha": "", "k": schluessel(), "dateien": 0,
                        "kann": {"review": False, "fertig": False, "committen": False, "schicht": schicht}})
    mr_feld = ('<p class="sub">Waggon im Zug wählen. Neue MRs holt „↻ MRs“ im Güterbahnhof.</p>'
               '<form action="/mr-oeffnen"><p><label>MR öffnen (URL oder gruppe/projekt!42):<br>'
               '<input name="u" autofocus placeholder="https://gitlab…/-/merge_requests/42"></label></p></form>'
               if KONF["gitlab"] else '<p class="sub">Waggon im Zug wählen.</p>')
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8">{ICON}<title>merge-train</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{CSS}{web_dateien.CSS_REVIEW}.uebersicht{{max-width:900px;margin:30px auto;padding:0 16px}}
.uebersicht input{{width:100%;font:14px ui-monospace,monospace;padding:6px 8px;border:1px solid var(--rand);border-radius:6px;background:var(--bg);color:var(--fg)}}</style>
<script>{web_dateien.RUHIG_SKRIPT}</script>
<script src="/zug.js?akt={urllib.parse.quote(sid)}"></script></head>
<body class="start"><header id="kopf">{gleise_html()}<div class="zeile"><span id="meldung"></span></div></header>
<main class="uebersicht">{f'<p class="warn">{html.escape(text)}</p>' if text else ""}{mr_feld}
</main><script>const MR={daten};{JS_START}</script></body></html>"""
