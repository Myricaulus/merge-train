"""Agent-Hinweise (drafts) aus den review-markers.json lesen und auf Zeilen der Seite auflösen."""
import glob, hashlib, json, os, re
from .einstellungen import KONF
from .waggon import Fehler
from .git import fehlt_grund, git, inhalt
from .zeilen import alt_zeile, bereich_vorwaerts, im_diff
from .diff_html import zeilenzahl
from .akte import datei_index
from .gitlab import mr_ref, mr_von

def stand_waehlen(ordner, head, ref, ziel):
    """"ref" eines Verweises → (Commit, Name für die Seite) bzw. (None, Problem). "ziel" = Zielbranch (ziel: sein Ref
    im Klon, z. B. origin/main bzw. von), "basis" = Merge-Basis von MR-Stand und Ziel, sonst ein Ref oder Commit."""
    def sha(r):
        return (git(ordner, "rev-parse", "--verify", "-q", f"{r}^{{commit}}", check=False) or "").strip() or None
    if ref in ("ziel", "basis"):
        z = sha(ziel) if ziel else None
        if not z:
            return None, f"Zielbranch {ziel} nicht im Klon" if ziel else "kein Zielbranch bekannt"
        if ref == "ziel":
            return z, ziel.removeprefix("origin/")
        b = (git(ordner, "merge-base", head, z, check=False) or "").strip() if head else ""
        return (b, "Basis") if b else (None, "keine gemeinsame Basis mit dem Zielbranch")
    return (sha(ref), ref) if sha(ref) else (None, f"Stand {ref} nicht im Klon")


HINWEIS_FELDER = {"finding", "title", "path", "needle", "text", "rationale", "resolved_when", "line", "see_also", "agent"}


def pfad_norm(p):
    p = str(p or "").strip().replace("\\", "/")
    return p[2:] if p.startswith("./") else p


def ort_lesen(s):
    """„pfad“, „pfad:zeile“ oder „pfad:von-bis“ → (pfad, zeile|None, bis|None)."""
    m = re.fullmatch(r"(.+?)(?::(\d+)(?:-(\d+))?)?", str(s).strip())
    if not m:
        return "", None, None
    return m.group(1), int(m.group(2)) if m.group(2) else None, int(m.group(3)) if m.group(3) else None


def ort_mitziehen(ordner, seit, head, path, zeile, bis):
    """Zeilenangabe aus dem Stand seit (reviewed_commit) auf head umrechnen. Rückgabe (zeile, bis, warnung|None)."""
    if not (seit and head and zeile) or head.startswith(seit):
        return zeile, bis, None
    if git(ordner, "cat-file", "-e", f"{seit}^{{commit}}", check=False) is None:
        return zeile, bis, f"Stand {seit} des Reviews nicht im Klon – Zeilen evtl. veraltet"
    z, e, geaendert = bereich_vorwaerts(ordner, seit, head, path, zeile, bis)
    return z, e, (f"{'Bereich' if bis else 'Zeile'} seit dem Review ({seit[:8]}) geändert" if geaendert else None)


def see_also_aufloesen(ordner, head, eintraege, tag, eigene=None, seit=None, ziel=None):
    """see_also: Liste aus "pfad", "pfad:zeile", "pfad:von-bis" oder {"path", "line"|"needle", "end", "label", "diff"}
    → Zeilen im MR-Stand. Nur für merge-train (Links/Popup), nie Teil des GitLab-Kommentars.
    "diff": true vergleicht die eigene Datei des Hinweises mit dieser (Popup nebeneinander), "diff": "pfad" bzw.
    "pfad:von-bis" eine andere (bzw. nur deren Bereich); mit "end" vergleicht die Gegenseite nur ihren Bereich.
    seit (reviewed_commit): Zeilenangaben (nicht needle) beziehen sich auf diesen Stand und werden auf head
    umgerechnet; ist dazwischen etwas im Bereich geändert, steht das in „warnung“ (kein Fehler).
    "ref": die Datei aus einem anderen Stand (stand_waehlen: "ziel", "basis", Ref) – Zeilen gelten dort, die Seite
    zeigt sie „auf <name>“; die Gegenseite eines "diff" bleibt im MR-Stand. ziel: Ref des Zielbranchs (refs["ziel"]).
    Dateien in Submodulen liest inhalt aus dem Submodul."""
    if isinstance(eintraege, (str, dict)):
        eintraege = [eintraege]
    out = []
    for e in eintraege if isinstance(eintraege, list) else []:
        if isinstance(e, str):
            p, z, b = ort_lesen(e)
            e = {"path": p, "line": z, "end": b}
        if not isinstance(e, dict):
            continue
        path, zeile, problem, warnung = pfad_norm(e.get("path")), None, None, None
        stand, name = head, None
        if e.get("ref") and head:
            stand, name = stand_waehlen(ordner, head, str(e["ref"]), ziel)
            if not stand:
                problem, name = name, None
        if isinstance(e.get("line"), int) and e["line"] > 0:
            zeile = e["line"]
        bis = e.get("end") if isinstance(e.get("end"), int) and zeile and e["end"] > zeile else None
        if not path:
            problem = "kein Pfad"
        elif head and stand:
            t = inhalt(ordner, stand, path)
            if t is None:
                problem = fehlt_grund(ordner, stand, path, f"auf {name}" if name else "im MR-Stand")
            elif zeile:
                if not name:
                    zeile, bis, warnung = ort_mitziehen(ordner, seit, head, path, zeile, bis)
                if zeile > zeilenzahl(t):
                    problem = f"Zeile {zeile} gibt es nicht ({zeilenzahl(t)} Zeilen)"
            elif e.get("needle"):
                z = needle_zeilen(t, str(e["needle"]), tag)
                zeile = z[0] if z else None
                problem = None if z else "needle nicht gefunden" + needle_anderswo(ordner, head, path, str(e["needle"]), tag, ziel, name)
                if zeile and isinstance(e.get("end"), int) and e["end"] > zeile:
                    bis = e["end"]
        gegen = gz = gb = None
        if e.get("diff"):
            gegen, gz, gb = ort_lesen(e["diff"]) if isinstance(e["diff"], str) else (eigene, None, None)
            gegen = pfad_norm(gegen)
            tg = inhalt(ordner, head, gegen) if head and gegen else None
            if not gegen:
                problem = problem or "diff: Hinweis hat keine eigene Datei – Pfad angeben"
            elif head and not problem and tg is None:
                problem = "diff: " + fehlt_grund(ordner, head, gegen, "im MR-Stand").replace("Datei", gegen, 1)
            elif tg is not None and gz:
                gb = gb if gb and gb > gz else None
                gz, gb, w = ort_mitziehen(ordner, seit, head, gegen, gz, gb)
                warnung = warnung or (w and f"diff {gegen}: {w}")
                if gz > zeilenzahl(tg):
                    problem = problem or f"diff: Zeile {gz} gibt es in {gegen} nicht ({zeilenzahl(tg)} Zeilen)"
        out.append({"path": path, "zeile": zeile, "bis": bis, "label": e.get("label"), "problem": problem,
                    "warnung": warnung, "vergleich": gegen, "vzeile": gz, "vbis": gb,
                    **({"ref": name, "sha": stand} if name else {})})
    return out


def needle_anderswo(ordner, head, path, needle, tag, ziel, name):
    """Zusatz zu „needle nicht gefunden“ im MR-Stand: steht sie auf dem Zielbranch, "ref": "ziel" vorschlagen."""
    z = None if name or not ziel else stand_waehlen(ordner, head, "ziel", ziel)[0]
    t = z and inhalt(ordner, z, path)
    return f' – steht aber auf {ziel.removeprefix("origin/")}: "ref": "ziel" angeben' if t and needle_zeilen(t, needle, tag) else ""


# Namen im Hinweis-Text, die einen Beleg brauchen: Bezeichner in Backticks (auch a.b.C(), der letzte Teil zählt) und
# CamelCase-Namen mit Klammer oder auf Async; Schlüsselwörter und Kurzes nicht
NAME_BACKTICK = re.compile(r"`([A-Za-z_][\w.:]*)(?:\(\w*\))?`")
NAME_CAMEL = re.compile(r"\b([A-Za-z_]\w*[a-z0-9][A-Z]\w*)\s*\(|\b(\w+Async)\b")
KEIN_NAME = {"null", "true", "false", "none", "None", "undefined", "this", "self", "await", "async", "void", "string",
             "return", "const", "var", "let", "new", "int", "bool"}


def genannte_namen(text):
    """Bezeichner, die ein Hinweis-Text nennt (NAME_BACKTICK, NAME_CAMEL), in der Reihenfolge des Textes, ohne Doppelte."""
    namen = [m.group(1).replace("::", ".").split(".")[-1] for m in NAME_BACKTICK.finditer(text)]
    namen += [a or b for a, b in NAME_CAMEL.findall(text)]
    return [n for n in dict.fromkeys(namen) if len(n) > 2 and n not in KEIN_NAME]


def unbelegte_namen(h, ordner, head):
    """Namen aus genannte_namen(h["text"]), zu denen der Hinweis keinen Link hat: sie stehen weder im Block des Markers
    (Zeile bis "end") noch in einem see_also (Bereich, ohne Zeile die ganze Datei, mit "diff" auch die Gegenseite) und
    sind kein Dateiname dort. Für die Warnung in „agent pruefen“: der Beleg fehlt, bevor der Nutzer danach fragt."""
    namen = genannte_namen(h["text"])
    if not namen or not head:
        return []

    def stueck(path, stand, von, bis):
        t = inhalt(ordner, stand, path) if path else None
        if t is None or not von:
            return t or ""
        return "\n".join(t.splitlines()[von - 1:bis or von])

    ende = (h.get("extra") or {}).get("end")
    orte = [(h["path"], head, h["zeile"], ende if isinstance(ende, int) and ende > (h["zeile"] or 0) else None)] if h["zeile"] else []
    for s in h["see_also"]:
        orte.append((s["path"], s.get("sha") or head, s["zeile"], s["bis"]))
        if s["vergleich"]:
            orte.append((s["vergleich"], head, s["vzeile"], s["vbis"]))
    belege = "\n".join([stueck(*o) for o in orte] + [os.path.basename(o[0] or "") for o in orte + [(h["path"],)]])
    return [n for n in namen if not re.search(rf"\b{re.escape(n)}\b", belege)]


_HW_CACHE = {}


def hinweise_lesen(pfad):
    """Hinweis-Datei lesen und vereinheitlichen (auch Altformat: nur das markers-Array)."""
    info = os.stat(pfad)
    k = (pfad, info.st_mtime_ns, info.st_size)
    if k in _HW_CACHE:
        return _HW_CACHE[k]
    daten = json.load(open(pfad, encoding="utf-8-sig"))
    if isinstance(daten, list):
        daten = {"markers": daten}
    if not isinstance(daten, dict) or not isinstance(daten.get("markers", []), list):
        raise ValueError("erwartet ein Objekt mit „markers“-Liste (oder nur die Liste)")
    for i, m in enumerate(daten.get("markers") or []):
        if not isinstance(m, dict):
            raise ValueError(f"markers[{i}] ist kein Objekt")
        if not str(m.get("text") or "").strip():
            raise ValueError(f"markers[{i}]: „text“ fehlt")
    daten.setdefault("markers", [])
    _HW_CACHE[k] = daten
    return daten


def hinweis_passt(pfad, mr, branch):
    try:
        h = hinweise_lesen(pfad)
    except (OSError, ValueError):
        return False
    if h.get("mr"):
        try:
            ref = mr_ref(h["mr"], os.path.dirname(pfad))
        except Fehler:
            return False
        return bool(mr and ref.iid == mr.iid and ref.projekt.lower() == mr.projekt.lower())
    return bool(h.get("branch")) and h["branch"] == branch


def hinweis_dateien(waggon, akte):
    dateien = [p for p in akte["hinweis_dateien"] if os.path.exists(p)]
    mr = mr_von(akte)
    if not mr:
        return dateien
    for muster in KONF["hinweise"]:
        for p in sorted(glob.glob(os.path.expanduser(muster))):
            p = os.path.abspath(p)
            if p not in dateien and hinweis_passt(p, mr, waggon.branch):
                dateien.append(p)
    return dateien


def needle_zeilen(text, needle, tag):
    rx = re.compile(r"\s*(//|<!--) " + re.escape(tag) + r"(?![0-9A-Za-z]).*$") if tag else None
    out = []
    for nr, text_zeile in enumerate(text.split("\n"), 1):
        if rx:
            text_zeile = rx.sub("", text_zeile)
        if (text_zeile.strip() == needle[1:].strip()) if needle.startswith("=") else (needle in text_zeile):
            out.append(nr)
    return out


def hinweise_aufloesen(mr, akte, struktur, nur=None):
    """Hinweise aller Dateien und die Agent-Entwürfe der Akte (agent_entwuerfe, ohne nur) auf Zeilen des MR-Stands
    abbilden. Rückgabe (hinweise, quellen)."""
    hinweise, quellen = [], []
    head = (struktur or {}).get("refs", {}).get("head_sha")
    for pfad in (nur if nur is not None else hinweis_dateien(mr, akte)):
        try:
            h = hinweise_lesen(pfad)
        except (OSError, ValueError) as e:
            quellen.append({"datei": pfad, "fehler": f"nicht lesbar: {e}", "anzahl": 0}); continue
        name = h.get("key") or os.path.basename(pfad)
        agent = str(h.get("agent") or (akte.get("hinweis_agenten") or {}).get(pfad) or "").strip()  # wer die JSON schrieb
        quellen.append({"datei": pfad, "key": h.get("key"), "notes": h.get("notes"), "anzahl": len(h["markers"]),
                        "reviewed_commit": h.get("reviewed_commit"), "reviewed_at": h.get("reviewed_at"),
                        "failing_tests": h.get("failing_tests"),
                        "alt": bool(head and h.get("reviewed_commit") and not head.startswith(str(h["reviewed_commit"])))})
        for nr, m in enumerate(h["markers"]):
            hinweise += marker_aufloesen(m, akte, struktur, name, agent, str(h.get("tag") or ""),
                                         str(h.get("reviewed_commit") or "") or None, {"json": pfad, "nr": nr})
    if nur is None:
        for e in akte.get("agent_entwuerfe") or []:
            hinweise += marker_aufloesen(e, akte, struktur, "merge-train", "", "", None,
                                         {"json": None, "nr": None, "entwurf": e["id"]}, key=e["id"])
    return hinweise, quellen


ENTWURF_FELDER = {"id", "erstellt"}  # Verwaltung eines Agent-Entwurfs in der Akte, nicht unter „Details“


def marker_aufloesen(m, akte, struktur, name, agent, tag, reviewed, herkunft, key=None):
    """Ein Marker (aus einer Review-JSON oder ein Agent-Entwurf der Akte) → Hinweise, einer je Zeile seiner needle.
    herkunft: json/nr (Marker in der Datei, für „agent kommentar h:<key>“) bzw. entwurf (id in agent_entwuerfe);
    key: fester key (Entwurf), sonst aus Quelle und Inhalt."""
    head = (struktur or {}).get("refs", {}).get("head_sha")
    ordner = (struktur or {}).get("ordner")
    text = str(m.get("text") or "").strip()
    fid = str(m.get("finding") or (re.match(r"(#\d+|K\d+)\b", text) or [""])[0])  # ID nur noch lokal, nicht mehr im Text nötig
    path = pfad_norm(m.get("path"))
    needle = str(m.get("needle") or "")
    ohne = HINWEIS_FELDER | (ENTWURF_FELDER if key else set())
    basis = {"finding": fid, "text": text, "rationale": m.get("rationale"), "resolved_when": m.get("resolved_when"),
             "extra": {k: v for k, v in m.items() if k not in ohne}, "path": path, "quelle": name,
             "agent": str(m.get("agent") or agent).strip() or None, **herkunft,
             "see_also": see_also_aufloesen(ordner, head, m.get("see_also"), tag, path, reviewed,
                                             (struktur or {}).get("refs", {}).get("ziel")),
             "title": str(m.get("title") or "").strip() or None}
    zeilen, problem = [], None
    if not path:
        pass  # allgemeiner Hinweis zum MR
    elif isinstance(m.get("line"), int) and m["line"] > 0:
        zeilen = [m["line"]]
    elif not head:
        problem = "MR-Stand unbekannt"
    else:
        t = inhalt(ordner, head, path)
        if t is None:
            problem = "Datei nicht im MR-Stand"
        elif not needle:
            problem = "kein needle"
        else:
            zeilen = needle_zeilen(t, needle, tag)
            if not zeilen:
                problem = "needle nicht gefunden"
    i = datei_index(struktur, path)
    f = struktur["dateien"][i] if i is not None else None
    out = []
    for j, zeile in enumerate(zeilen or [None]):
        k = (key if not j else f"{key}-{j}") if key else \
            hashlib.sha1(f"{name}|{fid}|{path}|{needle}|{text}|{j}".encode()).hexdigest()[:12]
        a = alt_zeile(f, zeile) if f and zeile else None
        zeile_im_diff = bool(f and zeile and im_diff(f, a, zeile))
        zeilen_problem = problem or (None if zeile_im_diff else ("Zeile außerhalb des Diffs" if f else "Datei nicht im Diff") if zeile else None)
        out.append(dict(basis, key=k, zeile=zeile, datei=i, a=a, b=zeile, im_diff=zeile_im_diff, problem=zeilen_problem,
                        mehrfach=len(zeilen) if len(zeilen) > 1 else None, status=akte["hinweise"].get(k, "offen")))
    return out
