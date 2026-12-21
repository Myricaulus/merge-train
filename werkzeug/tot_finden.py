#!/usr/bin/env python3
"""Findet toten Code (Ticket QR8): jede def/Klasse in src/merge_train/**.py, deren Name sonst nirgends vorkommt.

Gesucht wird rein textlich im Korpus src/, tests/, testen, bauen (ohne was git ignoriert) – Code, Zeichen und Kommentare zählen alle
(jedes Vorkommen; besser zu nachsichtig als ein Fehlalarm: ein Name, der in zwei Defs vorkommt, wird nie
gemeldet). Einstiegspunkte sind ausgenommen, jede Ausnahme mit Grund:
  - Dunder-Namen (__init__, __repr__ …): das Python-Protokoll nennt sie.
  - @route-dekorierende Funktionen: die Routen-Tabelle (server.ROUTEN, PRAEFIX_ROUTEN) ruft sie auf, nur der
    Dekorator kennt den Namen.
  - Testklassen und test_-Methoden in test_*.py: unittest findet sie beim Namen (Lader, Sammelklasse).
  - AUSNAHMEN unten: Schnittstellen-Methoden, die die Stdlib beim Namen nennt.

Aufruf: python3 werkzeug/tot_finden.py [--diff REV] [--hinweis]
  --diff REV   nur Befunde in Dateien/Namen, die der Commit REV berührt (git diff REV~ REV), für den Reviewer –
               REV ist der zu prüfende Commit selbst, nicht sein Eltern-Commit
  --hinweis    Befunde werden gedruckt, der Exit bleibt 0 (Hinweis-Modus für einen gezielten Blick;
               ./pruefen zählt toten Code als Befund)
  Exit 0 ohne Befunde, 1 mit Befunden, 2 bei Fehler. Ohne Optionen: ganzer Code.
"""
import ast, os, re, subprocess, sys

import commit_diff  # beruehrt(root, rev): geänderte Dateien und Zeilen eines Commits

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
KORPUS = ("src", "tests", "testen", "bauen")  # worin Namen gezählt werden (Ticket QR8)
ART = {"FunctionDef": "def", "AsyncFunctionDef": "async def", "ClassDef": "class"}

# Schnittstellen-Methoden, die die Stdlib beim Namen nennt – jede Ausnahme mit Grund.
AUSNAHMEN = {
    "log_message": "BaseHTTPRequestHandler: die Stdlib nennt sie beim Loggen",
    "do_GET": "BaseHTTPRequestHandler: die Stdlib ruft do_<VERB> beim Empfang auf",
    "do_POST": "BaseHTTPRequestHandler: die Stdlib ruft do_<VERB> beim Empfang auf",
}


def lesen(pfad):
    try:
        return open(pfad, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return None  # Binärdateien und Fehlende: übersprungen


def ignoriert(root):
    """Was git in root ignoriert (.gitignore, .git/info/exclude), relativ zu root, Ordner mit „/“ am Ende: lokale
    Reste wie ein ausgeschlossener Plugin-Ordner gehören nicht zum Code. Kein Git-Repo: nichts."""
    r = subprocess.run(["git", "-C", root, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory",
                        "-z"], capture_output=True, text=True)
    return tuple(p for p in r.stdout.split("\0") if p) if r.returncode == 0 else ()


def dateien_unter(ordner, root=None, weg=()):
    """Dateien unter ordner, ohne __pycache__ und ohne die Pfade aus weg (relativ zu root, siehe ignoriert)."""
    def raus(p, ordner=False):
        rel = os.path.relpath(p, root) + ("/" if ordner else "")
        return any(rel == w or rel.startswith(w) and w.endswith("/") for w in weg)
    for wurzel, unterordner, dateien in os.walk(ordner):
        unterordner[:] = [u for u in unterordner if u != "__pycache__" and not raus(os.path.join(wurzel, u), True)]
        for d in sorted(dateien):
            if not raus(os.path.join(wurzel, d)):
                yield os.path.join(wurzel, d)


def korpus(root=HIER):
    """{Pfad relativ zu root: Text} – alle Textdateien unter den KORPUS-Ordnern; fehlende Ordner beißet nichts."""
    out, weg = {}, ignoriert(root)
    for name in KORPUS:
        pfad = os.path.join(root, name)
        if os.path.isfile(pfad):
            t = lesen(pfad)
            if t is not None:
                out[name] = t
        for p in dateien_unter(pfad, root, weg):
            t = lesen(p)
            if t is not None:
                out[os.path.relpath(p, root)] = t
    return out


def definitionen(root=HIER):
    """(Datei relativ zu root, Zeile, Name, Art, Dekoronamen) je def/Klasse in src/merge_train/**.py."""
    for p in dateien_unter(os.path.join(root, "src", "merge_train"), root, ignoriert(root)):
        if not p.endswith(".py"):
            continue
        text = lesen(p)
        if text is None:
            continue
        try:
            baum = ast.parse(text)
        except SyntaxError as e:
            print(f"{os.path.relpath(p, root)}:{e.lineno}: Syntaxfehler – tot_finden braucht gültiges Python: {e.msg}",
                  file=sys.stderr)
            sys.exit(2)
        for k in ast.walk(baum):
            if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                dekos = set()
                for d in k.decorator_list:
                    n = d.func if isinstance(d, ast.Call) else d
                    while isinstance(n, ast.Attribute):
                        n = n.value
                    if isinstance(n, ast.Name):
                        dekos.add(n.id)
                yield os.path.relpath(p, root), k.lineno, k.name, ART[type(k).__name__], dekos


def finden(root=HIER, diff=None):
    """[(Datei, Zeile, Name, Meldung)] – Definitionen, deren Name im Korpus höchstens einmal (im Def-Selbst) vorkommt.
    diff: Commit-Rev – nur Befunde in Dateien/Namen, die der Commit berührt (commit_diff.beruehrt)."""
    texte = korpus(root)
    gefunden = []
    for rel, zeile, name, art, dekos in definitionen(root):
        if name in AUSNAHMEN or (name.startswith("__") and name.endswith("__")):
            continue  # Ausnahme mit Grund in AUSNAHMEN; Dunder nennt das Python-Protokoll
        if "route" in dekos:
            continue  # Routen-Tabelle: nur der Dekorator kennt den Namen
        if os.path.basename(rel).startswith("test_") and (name.startswith("test_") or art == "class"):
            continue  # Testdatei: unittest findet Klassen und test_-Methoden beim Namen (Einstiegspunkte)
        n = sum(len(re.findall(r"(?<!\w)" + re.escape(name) + r"(?!\w)", t)) for t in texte.values())
        if n > 1:
            continue
        gefunden.append((rel, zeile, name, f"{rel}:{zeile}: {art} {name} – der Name kommt im Korpus"
                                           f" ({', '.join(KORPUS)}) nur hier vor"))
    if diff:
        dateien, zeilen = commit_diff.beruehrt(root, diff)
        gefunden = [f for f in gefunden
                    if f[0] in dateien or re.search(r"(?<!\w)" + re.escape(f[2]) + r"(?!\w)", zeilen)]
    return gefunden


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    diff, hinweis = None, False
    i = 0
    while i < len(argv):
        if argv[i] == "--diff":
            i += 1
            if i >= len(argv):
                print("--diff braucht eine Revision", file=sys.stderr)
                sys.exit(2)
            diff = argv[i]
        elif argv[i] == "--hinweis":
            hinweis = True
        else:
            print(f"Unbekanntes Argument: {argv[i]} (Aufruf: tot_finden.py [--diff REV] [--hinweis])", file=sys.stderr)
            sys.exit(2)
        i += 1
    gefunden = finden(HIER, diff)
    for _, _, _, meldung in gefunden:
        print(meldung)
    if diff:
        print(f"(nur Befunde in Dateien/Namen, die {diff} berührt)")
    if gefunden:
        if hinweis:
            print(f"{len(gefunden)} tote Definition(en) – Hinweis, kein Exit 1")
        else:
            sys.exit(f"\n{len(gefunden)} tote Definition(en)")
    else:
        print("Toter Code: keine ungenutzte Definition in src/merge_train")


if __name__ == "__main__":
    main()