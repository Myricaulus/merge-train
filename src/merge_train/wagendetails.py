"""Waggon-Details ohne Diff für die große Ansicht des Abstellgleises (docs/gueterbahnhof.md, 6c1): Git-Zustand, Commits
und offene Fäden mit Diff-Kontext."""
from .waggon import Fehler
from .git import git, git_commits, inhalt, kurzpfad
from .zeilen import diff_enden
from .seite import praefix_json, seiten_schluessel
from .quellen import akten_waggon, quelle
from .gespraech import gespraech_daten

KONTEXT = 3  # Zeilen vor und nach dem Ort eines Fadens
RAND = 5  # bei einem langen Bereich: so viele Zeilen ab dem Anfang und bis zum Ende
ZEILE_MAX = 300  # Zeichen je Zeile im Kontext


def _zeilen(ordner, sha, pfad):
    text = inhalt(ordner, sha, pfad) if pfad else None
    return text.replace("\r\n", "\n").split("\n") if text is not None else []


def _zeile(zeilen, n):
    return zeilen[n - 1][:ZEILE_MAX] if n and 0 < n <= len(zeilen) else ""


def faden_kontext(struktur, f):
    """Diff-Kontext eines Fadens f (wie gespraech_daten ihn liefert): Zeilen [typ, alt, neu, text, ort] mit typ „ “, „+“,
    „-“ oder „…“ (Lücke); ort: gehört zum Ort des Fadens. Im Diff die Diffzeilen um den Ort, außerhalb der Änderungen
    die Zeilen der Datei im Stand der Seite, ohne Ort im Stand keine."""
    if not f.get("path") or f.get("datei") is None or not (f.get("a") or f.get("b")) or f.get("problem") and not f.get("b"):
        return []
    d = struktur["dateien"][f["datei"]]
    von, bis = diff_enden(struktur)
    ordner = struktur["ordner"]
    neu = _zeilen(ordner, bis, d["neu"]) if d["status"] != "gelöscht" else []
    b, ab = f.get("b"), f.get("ab") or f.get("b")
    if not f.get("im_diff"):
        if not b or b > len(neu):
            return []
        nummern = sorted(set(range(max(1, ab - KONTEXT), min(ab + RAND, b) + 1)) |
                         set(range(max(ab, b - RAND), min(len(neu), b + KONTEXT) + 1)))
        zeilen, vorher = [], None
        for n in nummern:
            if vorher is not None and n > vorher + 1:
                zeilen.append(["…", None, None, "", False])
            zeilen.append([" ", None, n, _zeile(neu, n), ab <= n <= b])
            vorher = n
        return zeilen
    alt = _zeilen(ordner, von, d["alt"]) if d["status"] != "neu" else []
    paare = d["paare"]
    treffer = (lambda p: p[1] == b) if b else (lambda p: p[0] == f.get("a") and p[1] is None)
    ziel = next((j for j, p in enumerate(paare) if treffer(p)), None)
    if ziel is None:
        return []
    anfang = next((j for j, p in enumerate(paare) if p[1] == ab), ziel) if b else ziel
    indizes = sorted(set(range(max(0, anfang - KONTEXT), min(anfang + RAND, ziel) + 1)) |
                     set(range(max(anfang, ziel - RAND), min(len(paare), ziel + KONTEXT + 1))))
    zeilen, letzte_a, letzte_b, vorher = [], None, None, None
    for j in indizes:
        a, n = paare[j]
        sprung = vorher is not None and j > vorher + 1
        sprung = sprung or (a and letzte_a and a > letzte_a + 1) or (n and letzte_b and n > letzte_b + 1)
        if sprung:
            zeilen.append(["…", None, None, "", False])
        typ = " " if a and n else "-" if n is None else "+"
        zeilen.append([typ, a, n, _zeile(neu, n) if n else _zeile(alt, a), anfang <= j <= ziel])
        letzte_a, letzte_b, vorher = a or letzte_a, n or letzte_b, j
    return zeilen


def git_zustand(struktur):
    """Git-Zustand des Stands einer Seite: Klon, Ziel, Basis und Kopf, Commits voraus/hinter dem Ziel."""
    refs, ordner = struktur["refs"], struktur["ordner"]
    kopf = refs.get("commit_sha") or refs["head_sha"]
    zahlen = (git(ordner, "rev-list", "--left-right", "--count", f'{refs.get("start_sha") or refs["base_sha"]}...{kopf}',
                  check=False) or "").split()
    hinter, voraus = (int(zahlen[0]), int(zahlen[1])) if len(zahlen) == 2 else (None, None)
    return {"ordner": kurzpfad(ordner), "ziel": refs.get("ziel"), "basis": refs["base_sha"][:8], "kopf": kopf[:8],
            "arbeitsstand": bool(refs.get("arbeitsstand")), "voraus": voraus, "hinter": hinter}


def wagen_details(w):
    """Details eines Wagens aus dem Zug (Kennung p) für die große Ansicht: {ok, git, commits (neueste zuerst), faeden
    (offene, mit kontext), text (warum etwas fehlt)}. Baut bei Bedarf die Seite des Wagens (gecacht), damit Fäden und
    Kontext auf ihrem Stand stehen."""
    waggon = akten_waggon(w)
    if not waggon:
        return {"ok": False, "text": "Wagen unbekannt – neu laden"}
    try:
        _, struktur = quelle(waggon).seite(waggon)
    except Fehler as e:
        return {"ok": True, "git": None, "commits": [], "faeden": [], "text": str(e)}
    refs = struktur["refs"]
    commits = git_commits(struktur["ordner"], refs["base_sha"], refs.get("commit_sha") or refs["head_sha"])
    gespraech = gespraech_daten(waggon, seite=seiten_schluessel(praefix_json(struktur["praefix"])))
    faeden = [dict(f, kontext=faden_kontext(struktur, f)) for f in gespraech.get("kommentare") or []
              if f["status"] != "erledigt"]
    return {"ok": True, "git": git_zustand(struktur),
            "commits": [{"sha": c[0], "zeit": c[1], "betreff": c[2]} for c in reversed(commits)],
            "faeden": [{k: f.get(k) for k in ("id", "path", "a", "b", "ab", "im_diff", "problem", "damals", "status", "stand",
                                              "wer", "an", "nachrichten", "kontext")} for f in faeden],
            "text": None if gespraech.get("ok") else gespraech.get("text")}
