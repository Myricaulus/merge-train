#!/usr/bin/env python3
"""Gemeinsamer Helfer für die werkzeug-Skripte: was berührt ein Commit? (--diff REV, Ticket QR8)

`beruehrt(root, rev)` liefert die geänderten Dateien und den Text der geänderten Zeilen aus
`git diff rev~ rev` – für `werkzeug/tot_finden.py` und `werkzeug/app_pruefen.py`, die damit nur die
Befunde melden, die der Reviewer-Commit tatsächlich angefasst hat.
`geaenderte_zeilen(root, rev)` liefert die Zeilennummern der neuen Seite – für `werkzeug/dubletten.py`
(QR9), das nur Paare meldet, deren eine Seite in den Zeilen des Commits liegt.
"""
import re, subprocess, sys


def _git(root, *a):
    r = subprocess.run(["git", "-C", root, *a], capture_output=True, text=True)
    if r.returncode:
        print(f"git {' '.join(a)}: {r.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return r.stdout


def beruehrt(root, rev):
    """(geänderte Dateien, Text der geänderten Zeilen) von `git diff rev~ rev`. Exit 2, wenn git streikt."""
    dateien = {z for z in _git(root, "diff", "--name-only", rev + "~", rev).split("\n") if z}
    patch = _git(root, "diff", "--no-color", rev + "~", rev)
    zeilen = "\n".join(z[1:] for z in patch.split("\n") if z[:1] in "+-" and z[:3] not in ("+++", "---"))
    return dateien, zeilen


def geaenderte_zeilen(root, rev):
    """{Datei: {Zeilennummern auf der neuen Seite}} – die +Zeilen je Hunk aus `git diff rev~ rev` (-U0)."""
    out, datei, zeile = {}, None, 0
    for z in _git(root, "diff", "--no-color", "-U0", rev + "~", rev).split("\n"):
        if z.startswith("+++ "):
            datei = z[4:].strip()
            datei = datei[2:] if datei.startswith("b/") else (None if datei == "/dev/null" else datei)
            if datei:
                out.setdefault(datei, set())
        elif z.startswith("@@"):
            m = re.search(r"\+(\d+)", z)
            if m:
                zeile = int(m.group(1))
        elif z.startswith("+") and datei:
            out[datei].add(zeile)
            zeile += 1
    return out
