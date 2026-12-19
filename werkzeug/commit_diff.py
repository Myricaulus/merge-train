#!/usr/bin/env python3
"""Gemeinsamer Helfer für die werkzeug-Skripte: was berührt ein Commit? (--diff REV, Ticket QR8)

`beruehrt(root, rev)` liefert die geänderten Dateien und den Text der geänderten Zeilen aus
`git diff rev~ rev` – für `werkzeug/tot_finden.py` und `werkzeug/app_pruefen.py`, die damit nur die
Befunde melden, die der Reviewer-Commit tatsächlich angefasst hat.
"""
import subprocess, sys


def beruehrt(root, rev):
    """(geänderte Dateien, Text der geänderten Zeilen) von `git diff rev~ rev`. Exit 2, wenn git streikt."""
    def git(*a):
        r = subprocess.run(["git", "-C", root, *a], capture_output=True, text=True)
        if r.returncode:
            print(f"git {' '.join(a)}: {r.stderr.strip()}", file=sys.stderr)
            sys.exit(2)
        return r.stdout

    dateien = {z for z in git("diff", "--name-only", rev + "~", rev).split("\n") if z}
    patch = git("diff", "--no-color", rev + "~", rev)
    zeilen = "\n".join(z[1:] for z in patch.split("\n") if z[:1] in "+-" and z[:3] not in ("+++", "---"))
    return dateien, zeilen