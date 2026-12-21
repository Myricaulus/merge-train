"""Prüfer für Server-Logs der Tests (LS1): Bei einem dauerhaften Fehler (Befehl fehlt, Anbieter nicht erreichbar,
Plugin fehlt) darf der Server nicht bei jedem Takt oder jeder Anfrage dasselbe ins Log schreiben, und abgebrochene
Verbindungen dürfen keine Tracebacks erzeugen.

  from log_pruefen import log_pruefen
  funde = log_pruefen(open("server.log", encoding="utf-8").read())   # [] = sauber

Geprüft wird ein Log eines Tests (je Server-Start eine Datei, `server_starten` in tests/test_gitlab.py):
- kein „Traceback (most recent call last)“, außer ein Muster in erwartet passt darauf;
- keine Zeile öfter als MAX_WIEDERHOLUNGEN-mal – normalisiert (Zeitstempel, Hosts mit Port, Commit-shas, Pfade
  und Zahlen ersetzt), denn derselbe Fehler mit anderem Zeitstempel ist derselbe Fehler; passt ein Muster in
  erwartet auf eine der Zeilen, darf sie öfter vorkommen;
- OBERGRENZE_ZEILEN nicht leere Zeilen: grobe Notbremse gegen ein Log, das wächst.

erwartet ist ein Iterable aus Regex-Mustern; ein Fund entfällt, wenn ein Muster auf seinen Text passt.
"""
import re

MAX_WIEDERHOLUNGEN = 2  # dieselbe Zeile darf zweimal vorkommen (etwa nach einem Neustart), nicht öfter
OBERGRENZE_ZEILEN = 300  # grobe Notbremse: ein Testlauf schreibt nur wenige Zeilen
TRACEBACK = "Traceback (most recent call last)"

# Nacheinander ersetzt (längere Muster zuerst): Zeitstempel, Host:Port, shas, Pfade, Zahlen
NORMALISIERUNGEN = [
    (r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?", "<zeit>"),
    (r"\d{2}:\d{2}:\d{2}(?:[.,]\d+)?", "<zeit>"),
    (r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "<host>"),
    (r"\b[0-9a-f]{7,40}\b", "<sha>"),
    (r"/\S+", "<pfad>"),
]


def normalisieren(zeile):
    """Eine Zeile auf das Wesentliche zurückführen: das, was je Lauf anders ist (Zeit, Port, sha, Pfad, Zahl),
    wird ersetzt – gleiche Fehler mit unterschiedlichen Zeitstempeln werden gleiche Zeilen."""
    for muster, ersatz in NORMALISIERUNGEN:
        zeile = re.sub(muster, ersatz, zeile)
    return re.sub(r"\d+", "N", zeile)


def log_pruefen(text, erwartet=()):
    """Funde in einem Server-Log: Liste von Texten, leer = sauber. erwartet: Muster, deren Treffer durchgehen."""
    muster = [re.compile(m) for m in erwartet]

    def durch(z):
        return any(m.search(z) for m in muster)

    funde = []
    zeilen = [z for z in text.splitlines() if z.strip()]
    for z in zeilen:
        if TRACEBACK in z and not durch(z):
            funde.append(f"Traceback: {z.strip()}")
            break  # einer genügt: das Log ist dreckig
    zaehlliste = {}
    for z in zeilen:
        zaehlliste.setdefault(normalisieren(z), []).append(z)
    for gruppe in zaehlliste.values():
        if len(gruppe) > MAX_WIEDERHOLUNGEN and not any(durch(z) for z in gruppe):
            funde.append(f"{len(gruppe)}× dieselbe Zeile: {gruppe[0].strip()[:120]}")
    if len(zeilen) > OBERGRENZE_ZEILEN:
        funde.append(f"Log hat {len(zeilen)} Zeilen (Obergrenze {OBERGRENZE_ZEILEN})")
    return funde
