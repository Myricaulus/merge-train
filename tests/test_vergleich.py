#!/usr/bin/env python3
"""Test für perf/vergleich.py (QR7): ein künstlich verlangsamter Stand muss ⚠ bringen und Exit 1.

  python3 tests/test_vergleich.py

Baut HEAD zweimal in einen Temp-Ordner (alt, neu), hängt dem neu-Stand einen Busy-Loop (300 ms) an das Ende
von src/merge_train/web/diff.js – der wird beim Bauen mit in die Seite gebacken und blockt beim Laden jedes
Dokuments 300 ms – und lässt perf/vergleich.py die beiden Ordner vergleichen (2 Runden, nur der kleine Fall).
Erwartung: Exit 1 und ⚠ bei mindestens einer load-Zeile (die Schwelle +15 % und +50 ms ist bei +300 ms
deutlich überschritten). Ohne Chromium: übersprungen (Exit 0), wie tests/test_ui.py.

Läuft in ./testen nur mit --voll (pre-push), wie tests/test_ui.py.
"""
import os, shutil, subprocess, sys, tempfile

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(HIER, "werkzeug"))
from seiten_vergleich import bauen  # noqa: E402

FRIST = 900  # s: zwei Stände bauen, je ein Server, 2 Runden – auf langsamen Rechnern etwas Luft
BUSY = "(() => { const __t = Date.now(); while (Date.now() - __t < 300) {} })();\n"


def main():
    exe = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome-stable")
    if not exe:
        print("– test_vergleich: kein Chromium gefunden, übersprungen")
        return 0
    t = tempfile.mkdtemp(prefix="merge-train-vergleich-test-")
    try:
        alt = bauen(t, "HEAD", "alt")
        neu = bauen(t, "HEAD", "neu")
        diff_js = os.path.join(neu, "src", "merge_train", "web", "diff.js")
        with open(diff_js, "a", encoding="utf-8") as f:
            f.write(BUSY)
        argv = [sys.executable, os.path.join(HIER, "perf", "vergleich.py"), alt, neu,
                "--runden", "2", "--fall", "klein", "--chrome", exe]
        try:
            r = subprocess.run(argv, capture_output=True, text=True, cwd=HIER, timeout=FRIST)
        except subprocess.TimeoutExpired:
            print(f"✗ test_vergleich: vergleich.py lief länger als {FRIST} s")
            return 1
        print(r.stdout.strip())
        if r.returncode != 1:
            print(f"✗ test_vergleich: erwarteter Exit 1 (⚠), war {r.returncode}")
            print(r.stderr.strip())
            return 1
        load_zeilen = [z for z in r.stdout.splitlines() if "load kalt" in z or "load warm" in z]
        if not load_zeilen or not any("⚠" in z for z in load_zeilen):
            print("✗ test_vergleich: keine load-Zeile mit ⚠ (verlangsamter Stand nicht erkannt)")
            return 1
        print(f"✓ test_vergleich: verlangsamter Stand bringt ⚠ bei load und Exit 1 ({len(load_zeilen)} load-Zeilen)")
        return 0
    finally:
        shutil.rmtree(t, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())