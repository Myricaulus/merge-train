#!/usr/bin/env python3
"""Ende-zu-Ende-Test des GitLab-Modus mit tests/fake-glab (kein echtes GitLab nötig).

Aufruf:  python3 tests/test_gitlab.py [teil …] [--behalten]     (Teile: gitlab lokal horchen arbeitsstand commitcli
         gemischt plugin logspam; ohne = alle)
Legt alles in einem Temp-Ordner an (eigene XDG-Ordner, freie Ports, Ersatz für todo und notify-send), baut merge-train
dorthin (oder nimmt MERGE_TRAIN_SKRIPT) und startet eigene Server. Welche Teile bei welcher Änderung laufen: ./testen.
"""
import glob, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
for _v in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):  # aus einem datierten Commit: Test-Commits sonst in der Zukunft
    os.environ.pop(_v, None)
sys.path.insert(0, os.path.join(HIER, "..", "werkzeug"))
from log_pruefen import log_pruefen  # noqa: E402  (LS1: Checker für die Server-Logs – je Teil am Ende)
# Teil → Teile, die er voraussetzt (gemischt braucht das Projekt aus lokal und den MR aus gitlab)
TEILE = {"gitlab": [], "lokal": [], "horchen": ["lokal"], "arbeitsstand": [], "commitcli": [], "gemischt": ["gitlab", "lokal"],
         "plugin": [], "logspam": []}
AUSWAHL = set(TEILE)
def freier_port():
    """Freier Port vom System: feste Ports stoßen mit liegengebliebenen Servern (andere Sessions, abgebrochene Läufe)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT, PORT_LOKAL, PORT_GEMISCHT, PORT_COMMITCLI = freier_port(), freier_port(), freier_port(), freier_port()
# GitLab-Modus, lokal_test, gemischt_test, commitcli_test
T = tempfile.mkdtemp(prefix="merge-train-test-")
# eigener Bau im Repo (tests/bau/, ignoriert), nicht ./merge-train: der Server des Nutzers bleibt unberührt, und der
# HUD-Stand (git log am Ort des Skripts) stimmt trotzdem
SKRIPT = os.environ.get("MERGE_TRAIN_SKRIPT") or os.path.join(HIER, "bau", f"merge-train-{os.getpid()}")
REPO = os.path.join(T, "repo")
BR1, BR2 = "gruppe/demo@feature", "gruppe/demo@zweiter"  # Branches von MR !1 und !2 (Waggon-Kennungen)
AGENT_VARS = ("AI_AGENT", "CLAUDECODE", "CURSOR_AGENT", "GEMINI_CLI", "CODEX_SANDBOX", "OPENCODE", "MERGE_TRAIN_AGENT")
ohne_agent = lambda env: {k: v for k, v in env.items() if k not in AGENT_VARS}  # kein Harness erkennbar
ENV = dict(ohne_agent(os.environ), CLAUDECODE="1", XDG_CONFIG_HOME=f"{T}/config", XDG_CACHE_HOME=f"{T}/cache", XDG_DATA_HOME=f"{T}/data",
           MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/config.toml",
           FAKE_GLAB_REPO=REPO, FAKE_GLAB_STATE=f"{T}/glab", CLAUDE_CONFIG_DIR=f"{T}/claude", COPILOT_HOME=f"{T}/copilot",
           CLAUDE_CODE_SESSION_ID="sitzung-1",
           PATH=f"{T}/bin:" + os.environ["PATH"], TODO_DIR=f"{T}/todo", TODO_LOG=f"{T}/todo.log")  # todo, notify-send: Ersatz
fehler = []

def seiten_schluessel(html):
    """MR.seite einer gebauten Seite: Schlüssel ihrer Struktur."""
    return json.JSONDecoder().raw_decode(html.split("const MR=", 1)[1])[0]["seite"]


def pruefe(bed, text):
    print(("ok   " if bed else "FEHL ") + text)
    if not bed:
        fehler.append(text)

def sh(*a, cwd=None, check=True, env=None):
    r = subprocess.run(a, cwd=cwd, capture_output=True, text=True, env=env or ENV)
    if check and r.returncode:
        raise SystemExit(f"{a}: {r.stderr}{r.stdout}")
    return r

def repo_anlegen():
    os.makedirs(REPO)
    g = lambda *a: sh("git", "-C", REPO, *a)
    g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    g("remote", "add", "origin", "git@gitlab.example.com:gruppe/demo.git")
    zeilen = [f"    // Zeile {i}" for i in range(1, 61)]
    zeilen[4] = "    public void Alt() {}"
    zeilen[49] = "    public void WeitWeg() {}"
    open(f"{REPO}/App.cs", "w").write("class App {\n" + "\n".join(zeilen) + "\n}\n")
    open(f"{REPO}/seite.html", "w").write("<p>Hallo</p>\n")
    g("add", "-A"); g("commit", "-qm", "Start")
    g("checkout", "-qb", "feature")
    zeilen[9] = "    public void Neu(int x) { Bar(x); }"
    del zeilen[19]
    open(f"{REPO}/App.cs", "w").write("class App {\n" + "\n".join(zeilen) + "\n}\n")
    open(f"{REPO}/seite.html", "w").write("<p>Hallo Welt</p>\n<p>Bar(x)</p>\n")
    open(f"{REPO}/Neu.cs", "w").write("// neu\nclass Neu { void Bar(int x) {} }\n")
    open(f"{REPO}/Modell.Designer.cs", "w").write("// generiert\nclass Modell {}\n")
    g("add", "-A"); g("commit", "-qm", "Neu und Bar\n\nMit Rumpf.")
    os.makedirs(f"{REPO}/tasks")

def get(pfad):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{pfad}", timeout=60) as r:
            return r.read().decode()
    except urllib.error.HTTPError as e:
        return e.read().decode()

def post(pfad, d):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{pfad}", json.dumps(d).encode(),
                                 {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())

def drafts():
    try:
        return json.load(open(f"{T}/glab/drafts.json"))
    except FileNotFoundError:
        return []

def server_starten(env, port, skript=None, name="server"):
    """Den Server starten (Standard: der Bau dieses Repos), seine Ausgabe nach logs/<name>.log schreiben und warten,
    bis er antwortet. Rückgabe (Prozess, Log-Datei). Am Ende des Teils: server_stop – beendet und prüft das Log."""
    os.makedirs(f"{T}/logs", exist_ok=True)
    log = open(os.path.join(f"{T}/logs", name + ".log"), "w", encoding="utf-8")
    srv = subprocess.Popen([sys.executable, skript or SKRIPT, "--server"], env=env, stdout=log, stderr=log)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1); break
        except OSError:
            time.sleep(0.1)
    return srv, log

def server_stop(srv, log, teil):
    """Den Server beenden, sein Log prüfen (log_pruefen: kein Traceback, keine Zeile öfter als zweimal) und den
    Text zurückgeben."""
    srv.terminate(); srv.wait()
    log.flush()
    text = open(log.name, encoding="utf-8", errors="replace").read()
    log.close()
    funde = log_pruefen(text)
    pruefe(not funde, f"{teil}: Server-Log ohne Spam" + ("" if not funde else " – " + "; ".join(funde)))
    return text

def pollen(port, dauer, pfade=("/api/hud?sichtbar=1",)):
    """Fragt dauer Sekunden lang die Pfade, wie eine offene Seite (der Browser fragt alle 4 s api/hud)."""
    ende = time.time() + dauer
    while time.time() < ende:
        for p in pfade:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}{p}", timeout=5).read()
            except OSError:
                pass
        time.sleep(0.5)

def abbruch(port, anfrage):
    """Eine Anfrage senden und den Socket sofort schließen, ohne die Antwort abzulesen (Webview wechselte, Seite lud neu)."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(anfrage)

FAKE_TODO = """#!/bin/sh
# Ersatz für todo: protokolliert, legt bei „neu“ den Eintrag t1 an, „erledigt“ nimmt ihn weg
echo "$*" >> "$TODO_LOG"
case "$1" in
  neu) touch "$TODO_DIR/offen/t1.md"; echo t1;;
  erledigt) rm -f "$TODO_DIR/offen/$2.md";;
esac
"""

# Alle Namen aller Module in einem Wörterbuch (die Tests rufen einzelne Funktionen direkt auf)
ALLES_LADEN = r"""
def alles_laden(skript):
    import importlib, pkgutil, sys
    sys.path.insert(0, skript)
    import merge_train
    m = {}
    for info in pkgutil.iter_modules(merge_train.__path__):
        m.update(vars(importlib.import_module("merge_train." + info.name)))
    return m
"""
exec(ALLES_LADEN)

ARBEIT_PRUEFEN = ALLES_LADEN + r"""
import json, os, subprocess, sys
def thread_pruefen(m, w):
    g = m["projekt_waggon"](w)
    fid, _ = m["faden_anlegen"]([g], "Unklar: a.py:1 und `neu.py` – fehlt.py nicht", "a.py:1",
                            [{"path": "neu.py", "line": 1, "label": "neu"}, {"path": "neu.py", "diff": "a.py"}])
    allg, _ = m["faden_anlegen"]([g], "Zusammenfassung", None)
    fehler = []
    for args in (("x", "gibtsnicht.py:1"), ("x", "a.py:99"), ("x", None, ["gibtsnicht.py"])):
        try:
            m["faden_anlegen"]([g], *args); fehler.append(False)
        except m["Fehler"]:
            fehler.append(True)
    d = m["gespraech_daten"](g)
    k = {x["id"]: x for x in d["kommentare"]}
    text, n = m["faeden_abholen"]([g], markieren=False)
    return {"faden": k.get(fid), "allg": k.get(allg), "fehler": fehler, "abholen": n}
m = alles_laden(sys.argv[1])
w = sys.argv[2]
g = lambda *a: subprocess.run(["git", "-C", w, *a], capture_output=True, text=True).stdout
vorher = (g("status", "--porcelain"), g("diff", "--cached", "--name-only"), g("rev-parse", "HEAD"))
s1 = m["arbeitsstand"](w); s2 = m["arbeitsstand"](w)
m["_ARBEIT"].clear(); s3 = m["arbeitsstand"](w)  # ohne Zwischenspeicher: gleicher Inhalt, gleicher sha
nachher = (g("status", "--porcelain"), g("diff", "--cached", "--name-only"), g("rev-parse", "HEAD"))
st, = m["branch_wagen"]()
pfad, struktur = m["branch_seite"](m["projekt_waggon"](w))
print(json.dumps({"s1": s1, "s2": s2, "s3": s3, "unveraendert": vorher == nachher, "head": vorher[2].strip(),
                  "baum": g("ls-tree", "-r", "--name-only", s1).split(), "inhalt": g("show", s1 + ":a.py"),
                  "stat": st, "fertig": m["fertig_moeglich"](m["projektname"](w)), "dateien": [d["neu"] for d in struktur["dateien"]],
                  "seite": os.path.exists(pfad), "titel": open(pfad, encoding="utf-8").read().split("<h1>")[1].split("</h1>")[0],
                  **thread_pruefen(m, w)}))
"""

def arbeitsstand_test():
    """bis = "arbeitsstand": Arbeitsverzeichnis (auch nicht committet) gegen von, ohne Index/Branch anzufassen."""
    w = f"{T}/Arbeit/klon"
    os.makedirs(w)
    g = lambda *a: sh("git", "-C", w, *a).stdout.strip()
    g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    open(f"{w}/a.py", "w").write("a = 1\n"); open(f"{w}/weg.py", "w").write("w = 1\n")
    g("add", "-A"); g("commit", "-qm", "Start")
    g("checkout", "-qb", "feature/x")
    open(f"{w}/a.py", "w").write("a = 20\n")            # andere Größe: unabhängig vom Git-Statcache
    open(f"{w}/neu.py", "w").write("n = 1\n")            # neu, nicht hinzugefügt
    os.remove(f"{w}/weg.py")                              # gelöscht
    open(f"{w}/.gitignore", "w").write("*.log\n"); open(f"{w}/x.log", "w").write("ignoriert\n")
    konf = f"{T}/config/merge-train/arbeit.toml"
    open(konf, "w").write(f'lokal = true\ngitlab = false\nprojekte = ["{T}/Arbeit/klon"]\nvon = "main"\nbis = "arbeitsstand"\n')
    env = dict(ENV, MERGE_TRAIN_CONFIG=konf, XDG_CACHE_HOME=f"{T}/cache-arbeit")
    r = subprocess.run([sys.executable, "-c", ARBEIT_PRUEFEN, SKRIPT, w], capture_output=True, text=True, env=env)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        pruefe(False, "Arbeitsstand: " + (r.stderr.strip().splitlines() or ["?"])[-1]); return
    pruefe(d["s1"] == d["s2"] == d["s3"] and d["s1"] != d["head"], "Arbeitsstand: eigener Commit, gleicher Inhalt → gleicher sha")
    pruefe(d["unveraendert"], "Arbeitsstand: Index, Arbeitsverzeichnis und Branch unverändert")
    pruefe(sorted(d["baum"]) == [".gitignore", "a.py", "neu.py"] and d["inhalt"] == "a = 20\n",
           f"Arbeitsstand: geänderte, neue und gelöschte Dateien, ignorierte nicht – {d['baum']!r}, {d['inhalt']!r}")
    pruefe(d["stat"]["dateien"] == 4 and d["stat"]["sha"] == d["s1"] and sorted(d["dateien"]) == [".gitignore", "a.py", "neu.py", "weg.py"]
           and d["seite"], "Arbeitsstand: Waggon-Statistik und Diff-Seite gegen von")
    pruefe(d["fertig"] is False, "Arbeitsstand: „fertig“ ist aus (würde von verschieben)")
    pruefe(d["titel"] == "klon: Arbeitsstand feature/x → main", "Arbeitsstand: Titel „Arbeitsstand <branch>“ – " + d["titel"])
    f, a = d["faden"] or {}, d["allg"] or {}
    pruefe(f.get("path") == "a.py" and f.get("b") == 1 and f.get("vom_agenten") and f.get("status") == "antwort"
           and a.get("path") is None and a.get("status") == "antwort", "agent thread: an der Zeile und allgemein, wartet auf den Nutzer")
    pruefe(sorted((l["t"], l["path"], l["zeile"]) for l in f.get("links") or []) == [("a.py:1", "a.py", 1), ("neu.py", "neu.py", None)],
           "agent thread: Code-Verweise im Text werden Links (unbekannte Dateien nicht)")
    pruefe([(x["path"], x["zeile"], x["vergleich"], x["problem"]) for x in f.get("see_also") or []] == [("neu.py", 1, None, None), ("neu.py", None, "a.py", None)],
           "agent thread: siehe auch und Vergleich")
    pruefe(d["fehler"] == [True, True, True] and d["abholen"] == 0, "agent thread: falsche Orte abgelehnt, nichts für den Agenten offen")
    g("add", "-A"); g("commit", "-qm", "alles")
    r = subprocess.run([sys.executable, "-c", ALLES_LADEN + "import sys; m=alles_laden(sys.argv[1]); "
                        "print(open(m['branch_seite'](m['projekt_waggon'](sys.argv[2]))[0],encoding='utf-8').read().split('<h1>')[1].split('</h1>')[0])",
                        SKRIPT, w], capture_output=True, text=True, env=env)
    pruefe(r.stdout.strip() == "klon: HEAD feature/x → main", "Arbeitsstand: ohne offene Änderungen „HEAD <branch>“ – " + r.stdout.strip() + r.stderr[-300:])

def commitcli_test():
    """„merge-train --commit [REV] [ordner]“ (RD2): einen einzelnen Commit öffnen, auch wenn claude = reviewed ist
    (der Branch hat nichts zu reviewen): URL mit vollem sha, Seite nur lesen, falsche Aufrufe mit Exit 1 bzw. 2."""
    port, proj = PORT_COMMITCLI, f"{T}/Commit/klon"
    os.makedirs(proj)
    g = lambda *a: sh("git", "-C", proj, *a).stdout.strip()
    g("init", "-q", "-b", "reviewed"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    open(f"{proj}/a.py", "w").write("x = 1\n")
    g("add", "-A"); g("commit", "-qm", "Start")
    open(f"{proj}/a.py", "w").write("x = 2\n")
    g("commit", "-qam", "Erster Commit")
    c1 = g("rev-parse", "HEAD")
    open(f"{proj}/a.py", "w").write("x = 3\n")
    g("commit", "-qam", "Zweiter Commit")
    c2 = g("rev-parse", "HEAD")
    g("checkout", "-qb", "claude")  # claude = reviewed: auf dem Branch ist nichts zu reviewen
    os.makedirs(f"{T}/Commit/ohne-git")
    konf = f"{T}/config/merge-train/commitcli.toml"
    open(konf, "w").write(f'lokal = true\ngitlab = false\nprojekte = "{T}/Commit"\nport = {port}\nbrowser = "true"\n')
    env = dict(ENV, MERGE_TRAIN_CONFIG=konf, XDG_CACHE_HOME=f"{T}/cache-commitcli")
    srv, log = server_starten(env, port, name="commitcli")
    try:
        cli = lambda *a: subprocess.run([sys.executable, SKRIPT, *a], cwd=proj, env=env, capture_output=True, text=True)
        r = cli("--commit", "--nur-datei", proj)
        pruefe(r.returncode == 0 and r.stdout.strip() == f"http://127.0.0.1:{port}/b/klon@claude?commit={c2}",
                f"commitcli: --commit → Exit 0, eine Zeile mit ?commit=HEAD – {r.stdout.strip()!r} {r.stderr.strip()!r}")
        seite = urllib.request.urlopen(r.stdout.strip(), timeout=60).read().decode()
        pruefe('id="ansicht"' in seite and "Zweiter Commit" in seite and "nur lesen" in seite
                and "außerhalb des Review-Bereichs" in seite, "commitcli: Seite liefert 200 mit Commit-Titel und „nur lesen“")
        r = cli("--commit", "HEAD~1", "--nur-datei", proj)
        pruefe(r.returncode == 0 and f"?commit={c1}" in r.stdout, f"commitcli: --commit HEAD~1 → sha von HEAD~1 – {r.stdout.strip()!r}")
        r = cli("--commit", "gibtsnicht")
        pruefe(r.returncode == 1 and r.stderr.startswith("merge-train:"), f"commitcli: unbekannter Commit → Exit 1 – {r.stderr.strip()!r}")
        r = cli("--commit", "--beobachten")
        pruefe(r.returncode == 2, "commitcli: --commit --beobachten → Exit 2")
        r = cli("--commit", "--nur-datei", f"{T}/Commit/ohne-git")
        pruefe(r.returncode == 1 and r.stderr.startswith("merge-train:"), f"commitcli: Ordner ohne Git → Exit 1 – {r.stderr.strip()!r}")
    finally:
        server_stop(srv, log, "commitcli")


def lokal_test():
    """Lokaler Projekt-Diff (claude gegen reviewed): gleiche Seite wie im GitLab-Modus, ohne glab."""
    proj = f"{T}/Projects/proj"
    os.makedirs(proj)
    g = lambda *a: sh("git", "-C", proj, *a).stdout.strip()
    g("init", "-q", "-b", "reviewed"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    open(f"{proj}/a.py", "w").write("".join(f"x{i} = {i}\n" for i in range(1, 41)))
    g("add", "-A"); g("commit", "-qm", "Start")
    g("checkout", "-qb", "claude")
    open(f"{proj}/a.py", "w").write("".join(f"x{i} = {i * 2 if i == 20 else i}\n" for i in range(1, 41)))
    open(f"{proj}/b.Designer.cs", "w").write("// generiert\n")
    g("add", "-A"); g("commit", "-qm", "Erster Schritt todo:demo")
    c1 = g("rev-parse", "HEAD")
    open(f"{proj}/a.py", "a").write("y = 1\n")
    g("commit", "-qam", "Zweiter Schritt")
    # Zweites Projekt, Riesiger Diff (mehr Dateien als ERSTE_DATEIEN): steht vor dem Serverstart im Repo-Cache
    p25 = f"{T}/Projects/proj25"
    os.makedirs(p25)
    g25 = lambda *a: sh("git", "-C", p25, *a).stdout.strip()
    g25("init", "-q", "-b", "reviewed"); g25("config", "user.email", "t@t"); g25("config", "user.name", "t")
    for i in range(25):
        open(f"{p25}/d{i:02}.txt", "w").write(f"alt {i}\n")
    g25("add", "-A"); g25("commit", "-qm", "Start")
    g25("checkout", "-qb", "claude")
    for i in range(25):
        open(f"{p25}/d{i:02}.txt", "w").write(f"neu {i}\n")
    g25("commit", "-qam", "alle geändert")
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/lokal.toml", XDG_CACHE_HOME=f"{T}/cache-lokal")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(f'lokal = true\ngitlab = false\nprojekte = "{T}/Projects"\nport = {PORT_LOKAL}\nbrowser = "true"\n')
    srv, log = server_starten(env, PORT_LOKAL, name="lokal")
    try:
        hol = lambda p: urllib.request.urlopen(f"http://127.0.0.1:{PORT_LOKAL}{p}", timeout=60).read().decode()
        seite = hol("/proj.html")
        k = open(f"{T}/cache-lokal/merge-train/schluessel").read().strip()
        pruefe('class="diffseite inline"' in seite, "lokal: Diff startet inline – Standard der Einstellung „darstellung“")
        pruefe('class="lu" data-von="1" data-bis="16"' in seite and "generierte Datei" in seite and f"?commit={c1}" in seite
               and f"?seit={c1}" in seite and "todo" in seite, "lokal: Lücken, große Dateien später, Commit-Knöpfe")
        z = json.loads(hol(f"/api/zeilen?mr=projekt:proj&k={k}&pfad=a.py&von=1&bis=99"))
        pruefe(z["ok"] and z["n"] == 41, "lokal: Kontext nachladen")
        d = json.loads(hol(f"/api/datei?mr=projekt:proj&k={k}&i=1"))
        pruefe(d["ok"] and "generiert" in d["html"], "lokal: große/generierte Datei nachladen")
        # Riesiger Diff: nur die ersten ERSTE_DATEIEN (20) stehen im HTML, der Rest lädt nach api/rest
        s25 = hol("/proj25.html")
        mr25 = json.JSONDecoder().raw_decode(s25.split("const MR=", 1)[1])[0]
        pruefe(s25.count('<details open class="datei') == 20 and "25 Datei(en)" in s25 and "5 weitere Datei(en)" in s25
               and 'id="rest-hinweis"' in s25, "lokal: Riesiger Diff – die ersten 20 sofort, Hinweis auf den Rest")
        pruefe('id="liste-fortschritt" data-gesamt="25" data-geladen="20"' in s25 and "20 von 25 Datei(en) geladen" in s25
               and 'width:80%' in s25, "lokal: Dateiliste hat den Fortschritts-Balken (20 von 25, 80 %)")
        r25 = json.loads(hol(f"/api/rest?mr=projekt:proj25&k={k}&seite={urllib.parse.quote(mr25['seite'])}"))
        pruefe(r25["ok"] and r25["von"] == 20 and len(r25["dateien"]) == 5
               and all(h for _, h in r25["dateien"]) and 'id="d20"' in r25["dateien"][0][1],
               "lokal: api/rest liefert die übrigen 5 als Einzelteile")
        s1 = hol(f"/proj.html?commit={c1}")
        pruefe('id="ansicht"' in s1 and "Erster Schritt" in s1 and 'id="d1"' in s1 and 'data-b="41"' not in s1, "lokal: Einzel-Commit-Ansicht")
        z = json.loads(hol(f"/api/zeilen?mr=projekt:proj&k={k}&pfad=a.py&von=1&bis=99&ansicht=commit:{c1}"))
        pruefe(z["ok"] and z["n"] == 40, "lokal: Kontext in der Commit-Ansicht aus dem Commit-Stand")
        s2 = hol(f"/proj.html?seit={c1}")
        pruefe('id="ansicht"' in s2 and 'id="d1"' not in s2 and 'data-b="41"' in s2 and 'data-b="20"' not in s2,
               "lokal: Seit-Ansicht zeigt nur den zweiten Schritt")
        gespraech_test(proj, env, k, hol, g)
        if "horchen" in AUSWAHL:
            horchen_waise_test(proj, env, k, hol)
            horchen_seite_zu_test(proj, env, k, hol)
            horchen_abmelden_test(proj, env, k, hol)
    finally:
        server_stop(srv, log, "lokal")
        shutil.rmtree(p25, ignore_errors=True)  # eigenes Projekt wieder weg: gemischt scannt dasselbe {T}/Projects

def gespraech_test(proj, env, k, hol, g):
    """Gespräch im lokalen Modus: Frage an einer Zeile → Feedback senden → Agent holt ab und antwortet."""
    port = PORT_LOKAL
    def post_l(pfad, d):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}", json.dumps(d).encode(),
                                     {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    agent = lambda *a, **kw: subprocess.run([sys.executable, SKRIPT, "agent", *a], cwd=proj, env=env, capture_output=True,
                                            text=True, **kw)
    head = g("rev-parse", "claude")
    seite = hol("/proj.html")
    pruefe('id="feedback"' in seite and 'id="kliste"' in seite and 'class="diffseite inline"' in seite and 'id="fertig"' in seite
           and 'id="abschliessen"' not in seite, "Gespräch: Knöpfe und Kommentarliste auf der Seite (fertig, kein Review)")
    basis = {"mr": "projekt:proj", "k": k, "sha": head}
    r = post_l("/api/kommentar", dict(basis, aktion="neu", datei=0, a=None, b=20, text="Warum mal zwei?"))
    pruefe(r["ok"] and r["review"]["faeden"][0]["status"] == "entwurf" and r["review"]["g_ausstehend"] == 1, "Gespräch: Frage an Zeile 20 als Entwurf")
    fid = r["review"]["faeden"][0]["id"]
    pruefe(not post_l("/api/kommentar", dict(basis, aktion="neu", datei=0, a=5, b=6, text="x"))["ok"], "Gespräch: unstimmige Zeile abgelehnt")
    post_l("/api/kommentar", dict(basis, aktion="neu", text="Allgemein: sieht gut aus?"))
    r = agent("feedback")
    pruefe("(nichts offen)" in r.stdout, "Gespräch: Entwürfe sieht der Agent noch nicht")
    r = post_l("/api/gespraech", dict(basis, aktion="senden"))
    log = open(env["TODO_LOG"]).read()
    pruefe(r["ok"] and "2 Nachricht(en) gesendet" in r["text"] and "als todo eingetragen" in r["text"] and r["todo"] == "t1",
           "Gespräch: Feedback senden → todo-Eintrag, weil niemand zuhört")
    pruefe("neu merge-train: Fragen/Feedback zu proj" in log and "heute t1" in log and "--prompt" in log, "Gespräch: todo neu + heute mit Prompt")
    r = agent("feedback")
    pruefe(f"[{fid}] a.py:20" in r.stdout and "x20 = 40" in r.stdout and "Nutzer (" in r.stdout and "Warum mal zwei?" in r.stdout
           and "allgemein" in r.stdout and "2 Gespräch(e) warten" in r.stdout, "Gespräch: agent feedback zeigt Ort, Code und Verlauf")
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}"))
    f1 = next(x for x in rv["faeden"] if x["id"] == fid)
    pruefe(f1["status"] == "wartet" and f1["nachrichten"][0]["abgeholt"], "Gespräch: abgeholt (✓✓) auf der Seite")
    r = agent("antworten", fid[:6], "Weil der Test das so will.")
    pruefe(r.returncode == 0 and "1 weitere(r) wartet" in r.stdout, "Gespräch: agent antworten (Anfang der id genügt)")
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}"))
    f1 = next(x for x in rv["faeden"] if x["id"] == fid)
    pruefe(f1["status"] == "antwort" and f1["nachrichten"][-1]["von"] == "claude", "Gespräch: Antwort auf der Seite")
    zug = hol("/zug.js")
    pruefe('"gs_neu": 1' in zug, "Gespräch: Zug zeigt neue Antwort")
    zug2 = hol("/zug.js")  # hier war /zug.js noch nie: der erste Ruf baut synchronous, der zweite liefert den Cache
    pruefe('"nachladen": true' in zug2, "Zug: gecachter Zug vorhanden → nachladen (Bau läuft im Hintergrund)")
    f = json.loads(hol("/api/zug?fortschritt=1"))
    pruefe(set(f) == {"laeuft", "phase", "done", "total"} and f["total"] >= 1 and isinstance(f["done"], int),
           "api/zug?fortschritt=1: Form des Bau-Fortschritts (laeuft, phase, done, total)")
    r = subprocess.run([sys.executable, SKRIPT, "status"], cwd=proj, env=env, capture_output=True, text=True)
    allg = next(x["id"] for x in rv["faeden"] if not x["path"])
    pruefe(r.returncode == 0 and "Branch claude" in r.stdout and "gegen reviewed" in r.stdout and f"[{fid}] a.py:20 · offen" in r.stdout
           and f"[{allg}] allgemein · WARTET AUF DICH" in r.stdout and "1 warten auf dich" in r.stdout
           and "Erwartet:" in r.stdout and f"agent antworten {allg}" in r.stdout and "--vergleich" in r.stdout
           and r.stdout.index("1 warten auf dich") < r.stdout.index("Erwartet:") < r.stdout.index("Offene Fäden"),
           "merge-train status: Branch, Änderungen, was zu tun ist (Zusammenfassung an den offenen allgemeinen), Fäden zuletzt")
    r = agent("antworten", fid, "--siehe", "a.py:1-2|Anfang", "--vergleich", "a.py:1-2", "a.py:3-4", "Mit Links.")
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}"))
    sa = next(x for x in rv["faeden"] if x["id"] == fid)["see_also"]
    pruefe(r.returncode == 0 and len(sa) == 2 and agent("antworten", fid, "--siehe", "fehlt.py", "x").returncode != 0,
           "agent antworten --siehe/--vergleich: hängt Links an den Faden, prüft sie")
    # Rückfrage des Nutzers, Agent hört zu
    post_l("/api/kommentar", dict(basis, aktion="antworten", id=fid, text="Und warum nicht drei?"))
    lauscher = subprocess.Popen([sys.executable, SKRIPT, "agent", "horchen", "--timeout", "30"], cwd=proj, env=env,
                                stdout=subprocess.PIPE, text=True)
    for _ in range(50):
        if json.loads(hol(f"/api/review?mr=projekt:proj&k={k}")).get("horcht"):
            break
        time.sleep(0.1)
    r = post_l("/api/gespraech", dict(basis, aktion="senden"))
    pruefe(r["ok"] and "zuhört" in r["text"] and r["todo"] is None, "Gespräch: Session hört zu → kein neuer todo-Eintrag")
    aus, _ = lauscher.communicate(timeout=30)
    pruefe(lauscher.returncode == 0 and "Und warum nicht drei?" in aus and "Weil der Test" in aus, "Gespräch: horchen gibt neue Nachricht samt Verlauf aus")
    # Nutzer schiebt etwas nach, während der Agent antwortet: antworten lehnt ab und zeigt es, dann gilt es als gelesen
    post_l("/api/kommentar", dict(basis, aktion="antworten", id=fid, text="Nachtrag"))
    post_l("/api/gespraech", dict(basis, aktion="senden"))
    r = agent("antworten", fid, "Blind")
    pruefe(r.returncode == 2 and "Nachtrag" in r.stderr and "nichts gesendet" in r.stderr,
           "Gespräch: antworten lehnt ab, wenn Ungelesenes im Faden liegt, und zeigt es")
    allg = next(x for x in rv["faeden"] if x["id"] != fid)["id"]
    agent("antworten", allg, "Ja.", "--erledigt")
    r = agent("antworten", fid, "Drei wäre zu viel.", "--erledigt")
    pruefe(r.returncode == 0 and "Blind" not in json.dumps(rv), "Gespräch: nach dem Ablehnen geht die Antwort ohne feedback durch")
    pruefe("nichts mehr offen" in r.stdout and "erledigt t1" in open(env["TODO_LOG"]).read(), "Gespräch: alles beantwortet → todo abgehakt")
    # neuer Commit: Zeile wandert mit
    alte_seite = seiten_schluessel(hol("/proj.html"))
    alt = open(f"{proj}/a.py").read()
    open(f"{proj}/a.py", "w").write("# Kopf\n# noch einer\n" + alt)
    g("commit", "-qam", "Kopfzeilen")
    neue_seite = seiten_schluessel(hol("/proj.html"))  # Seite zum neuen Stand; Fäden auf den Stand der Seite umgerechnet
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}&seite={urllib.parse.quote(neue_seite)}"))
    f1 = next(x for x in rv["faeden"] if x["id"] == fid)
    pruefe(f1["b"] == 22 and f1["im_diff"], "Gespräch: nach neuem Commit steht der Faden an Zeile 22")
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}&seite={urllib.parse.quote(alte_seite)}"))
    stand_alt, stand_neu = (json.loads(hol(f"/api/stand?mr=projekt:proj&k={k}&seite={urllib.parse.quote(s)}"))
                            for s in (alte_seite, neue_seite))
    pruefe(next(x for x in rv["faeden"] if x["id"] == fid)["b"] == 20 and stand_alt["veraltet"]
           and not stand_neu["veraltet"] and not json.loads(hol(f"/api/review?mr=projekt:proj&k={k}&seite=../x.json"))["ok"],
           "Seite mit Schlüssel: die alte rechnet gegen ihren eigenen Stand (Zeile 20) und ist veraltet, die neue nicht; "
           "fremder Schlüssel abgelehnt")
    d = json.loads(hol(f"/api/diff?mr=projekt:proj&k={k}&seite={urllib.parse.quote(alte_seite)}"))
    a_py = next((x for x in d.get("dateien", []) if 'data-pfad="a.py"' in (x["html"] or "")), None)
    pruefe(d["ok"] and not d["gleich"] and d["mr"]["seite"] == neue_seite and a_py and d["zeilen"].get("a.py") == [[1, 2]]
           and all(x["html"] is None for x in d["dateien"] if x is not a_py) and 'data-schluessel="' in a_py["html"]
           and "Stand" in d["titel"] and json.loads(hol(f"/api/diff?mr=projekt:proj&k={k}&seite={urllib.parse.quote(neue_seite)}"))["gleich"],
           "api/diff: von der alten Seite nur die geänderte Datei (samt Schlüssel), MR, Kopf und die neuen Zeilen; "
           "von der neuen: gleich")
    haken = f"{proj}/.git/hooks/pre-push"  # fertig = git push . claude:reviewed: ein scheiternder Hook ändert nichts
    open(haken, "w").write("#!/bin/sh\necho 'Test rot' >&2\nexit 1\n"); os.chmod(haken, 0o755)
    reviewed = g("rev-parse", "reviewed")
    try:
        post_l("/fertig", {"projekt": "proj", "sha": g("rev-parse", "claude"), "k": k})
        r = {"ok": True}
    except urllib.error.HTTPError as e:
        r = json.loads(e.read())
    pruefe(not r["ok"] and "Test rot" in r["text"] and g("rev-parse", "reviewed") == reviewed,
           "fertig: pre-push-Hook scheitert → Meldung mit seiner Ausgabe, reviewed unverändert")
    os.remove(haken)
    r = post_l("/fertig", {"projekt": "proj", "sha": g("rev-parse", "claude"), "k": k})
    rv = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}"))
    pruefe(r["ok"] and not rv["faeden"], "Gespräch: fertig räumt erledigte Fäden weg")

def horchen_waise_test(proj, env, k, hol):
    """Endet die Agenten-Session, hört horchen auf, und die Seite zeigt niemanden mehr als Zuhörer."""
    os.symlink("/bin/sh", f"{T}/bin/agentx")  # ein „Agent“ mit eigenem Prozessnamen
    os.makedirs(f"{T}/claude/projects/-proj")  # Transcript der Session: letzte Antwort mit 50k Tokens im Kontext
    with open(f"{T}/claude/projects/-proj/sitzung-1.jsonl", "w") as f:
        f.write(json.dumps({"type": "assistant", "isSidechain": False, "message": {"model": "m", "usage": {
            "input_tokens": 2, "cache_creation_input_tokens": 8000, "cache_read_input_tokens": 41998}}}) + "\n")
        f.write(json.dumps({"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 9}}}) + "\n")
    ag = subprocess.Popen([f"{T}/bin/agentx", "-c", f'"{sys.executable}" "{SKRIPT}" agent horchen --als Fake; true'], cwd=proj, env=env)
    wer = None
    for _ in range(50):
        wer = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}")).get("horcht")
        if wer == "Fake":
            break
        time.sleep(0.1)
    pruefe(wer == "Fake", "horchen: Seite zeigt den Zuhörer")
    kx = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}")).get("kontext") or {}
    pruefe(kx.get("tokens") == 50000 and kx.get("prozent") == 25 and kx.get("name") == "Fake" and kx.get("schwellen") == [15, 20, 25, 35],
           f"horchen: HUD bekommt den Kontext-Füllstand der Session aus dem Transcript ({kx})")
    datei = f"{T}/data/merge-train/zweige/proj/claude.horcht"
    ag.kill(); ag.wait()  # Session hart beendet: horchen ist jetzt verwaist
    for _ in range(50):
        if not os.path.exists(datei):
            break
        time.sleep(0.1)
    pruefe(not os.path.exists(datei), "horchen: beendet sich, wenn die Agenten-Session weg ist")
    danach = json.loads(hol(f"/api/review?mr=projekt:proj&k={k}"))
    pruefe(danach.get("horcht") is None, "horchen: Seite zeigt danach niemanden")
    pruefe(danach.get("kontext") is None, "horchen: und keinen Kontext-Füllstand mehr")

def still_horchen(proj, env, aus):
    """horchen unter dem Fake-Agenten (agentx aus horchen_waise_test), Ausgabe in die Datei aus."""
    return subprocess.Popen([f"{T}/bin/agentx", "-c", f'"{sys.executable}" "{SKRIPT}" agent horchen --als Fake > "{aus}"; true'],
                            cwd=proj, env=env)

def warten_bis(bedingung, n=60):
    for _ in range(n):
        if bedingung():
            return True
        time.sleep(0.1)
    return False

def horchen_seite_zu_test(proj, env, k, hol):
    """Wird die Seite geschlossen (kein Lebenszeichen mehr), hört horchen auf – aber erst, wenn sie nach dem Start da war –,
    und zwar still: kein Wort und kein Ende (das weckte den Agenten), der Waggon zeigt niemanden mehr."""
    datei, aus = f"{T}/data/merge-train/zweige/proj/claude.horcht", f"{T}/still-seite.out"
    ag = still_horchen(proj, dict(env, MERGE_TRAIN_SEITE_WEG_S="2"), aus)
    time.sleep(3)
    pruefe(os.path.exists(datei), "horchen: ohne Seite seit dem Start hört es weiter zu")
    hol(f"/api/stand?mr=projekt:proj&k={k}")  # Seite meldet sich einmal, dann nicht mehr
    pruefe(warten_bis(lambda: not os.path.exists(datei)), "horchen: hört auf, wenn die Seite kein Lebenszeichen mehr schickt")
    time.sleep(1)
    pruefe(ag.poll() is None and open(aus).read() == "", "horchen: danach stumm, endet nicht (weckt den Agenten nicht)")
    ag.kill(); ag.wait()

def horchen_abmelden_test(proj, env, k, hol):
    """„🎧 ✕“ auf der Seite: der Zuhörer ist weg, horchen merkt es und bleibt stumm, bis die Session endet."""
    aus = f"{T}/still-abmelden.out"
    ag = still_horchen(proj, env, aus)
    pruefe(warten_bis(lambda: json.loads(hol(f"/api/review?mr=projekt:proj&k={k}")).get("horcht") == "Fake"),
           "abmelden: Seite zeigt erst den Zuhörer")
    port = PORT_LOKAL
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/gespraech",
                                 json.dumps({"mr": "projekt:proj", "k": k, "aktion": "abmelden"}).encode(),
                                 {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
    r = json.loads(urllib.request.urlopen(req, timeout=60).read())
    pruefe(r["ok"] and "Fake hört nicht mehr zu" in r["text"] and r["review"].get("horcht") is None,
           "abmelden: Seite zeigt danach niemanden")
    time.sleep(2)
    pruefe(ag.poll() is None and open(aus).read() == "", "abmelden: horchen bleibt stumm und endet nicht")
    ag.kill(); ag.wait()
    pruefe(warten_bis(lambda: "horchen" not in subprocess.run(["pgrep", "-af", "agent horchen --als Fake"],
                                                              capture_output=True, text=True).stdout, 60),
           "abmelden: endet die Session, endet auch das stumme horchen")

def gemischt_test(mr):
    """Beide Quellen an: ein Zug mit lokalen Waggons und MRs, jede Seite mit den Knöpfen ihrer Quelle."""
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/gemischt.toml")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(
        f'lokal = true\ngitlab = true\nglab = "{sys.executable} {HIER}/fake-glab"\nprojekte = "{T}/Projects"\n'
        f'port = {PORT_GEMISCHT}\nbrowser = "true"\n')
    srv, log = gemischt_server(env)
    try:
        hol = lambda p: urllib.request.urlopen(f"http://127.0.0.1:{PORT_GEMISCHT}{p}", timeout=60).read().decode()
        # neuer lokaler Stand, damit der lokale Waggon wieder offen ist
        proj = f"{T}/Projects/proj"
        open(f"{proj}/c.py", "w").write("neu = 1\n")
        sh("git", "-C", proj, "add", "-A"); sh("git", "-C", proj, "commit", "-qm", "Dritter Schritt")
        zug = hol("/zug.js?akt=" + urllib.parse.quote(mr))
        z = json.loads(zug[len("window.MR_ZUG="):-1])
        quellen = {w["quelle"]: w for w in z["wagen"]}
        pruefe(set(quellen) == {"lokal", "gitlab"} and quellen["lokal"]["p"] == "proj@claude" and quellen["gitlab"]["p"] == BR1,
               "gemischt: ein Zug mit lokalem Waggon und MR")
        pruefe([w["quelle"] for w in z["wagen"]][0] == "lokal", "gemischt: lokale Waggons vorn")
        ms = hol("/mr/" + mr)
        pruefe('id="abschliessen"' in ms and 'id="fertig"' not in ms and 'data-l="neu"' not in ms and 'data-g="mrliste"' in ms,
               "gemischt: MR-Seite mit Review-Knopf und GitLab-Leitstand, Änderungen werden automatisch erkannt")
        ls_ = hol("/proj.html")
        pruefe('id="fertig"' in ls_ and 'id="abschliessen"' not in ls_ and 'data-g="mrliste"' in ls_, "gemischt: lokale Seite mit fertig")
        start = urllib.request.urlopen(f"http://127.0.0.1:{PORT_GEMISCHT}/", timeout=60)
        pruefe(start.geturl().endswith("/b/proj@claude"), "gemischt: Start springt zum offenen Waggon eines Projekts")
        # Klon eines fremden MR, zugleich lokales Projekt, Quell-Branch ausgecheckt: status zeigt das Review, thread geht zum MR
        env2 = dict(env, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/gemischt-klon.toml")
        open(env2["MERGE_TRAIN_CONFIG"], "w").write(open(env["MERGE_TRAIN_CONFIG"]).read().replace(
            f'projekte = "{T}/Projects"', f'projekte = ["{T}/Projects/proj", "{REPO}"]') + '\n[zweige.repo]\nvon = "main"\nbis = "arbeitsstand"\n')
        r = subprocess.run([sys.executable, SKRIPT, "status"], cwd=REPO, env=env2, capture_output=True, text=True)
        pruefe(r.returncode == 0 and "Review MR gruppe/demo!1" in r.stdout and f"thread -p {BR1}" in r.stdout
               and "Erwartet:" not in r.stdout, "status im Klon auf dem Quell-Branch eines fremden MR: Review statt Entwicklung")
    finally:
        server_stop(srv, log, "gemischt")
    fremd_test(mr, env2, hol)
    eigen_test(mr, env2, hol)
    mr_erstellen_test(env2, hol)
    branch_akte_test(env2)


def gemischt_server(env, name="gemischt"):
    """Eigener Server auf PORT_GEMISCHT (die Einstellung liest er nur beim Start), wartet, bis er antwortet."""
    return server_starten(env, PORT_GEMISCHT, name=name)


def mr_erstellen_test(env2, hol):
    """Branch ohne MR (docs/ein-waggon.md, Schritt 2): Knopf „MR erstellen“ auf der lokalen Seite, Vorschlag für die
    Rückfrage, pushen und anlegen, danach ein Waggon mit dem MR; ein zweites Mal wird der vorhandene übernommen."""
    srv, log = gemischt_server(env2, "mrerstellen")
    k = open(f"{T}/cache/merge-train/schluessel").read().strip()
    origin = f"{T}/origin.git"
    g = lambda *a: sh("git", "-C", REPO, *a)
    def post_l(d):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT_GEMISCHT}/api/gitlab", json.dumps(dict(d, k=k)).encode(),
                                     {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT_GEMISCHT}"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=60).read())
        except urllib.error.HTTPError as e:
            return dict(json.loads(e.read()), status=e.code)
    try:
        sh("git", "init", "-q", "--bare", origin)
        g("config", "remote.origin.pushurl", origin)
        g("push", "-q", "origin", "main")  # setzt origin/main im Klon
        g("checkout", "-qb", "zweiter", "feature")
        open(f"{REPO}/Zwei.cs", "w").write("class Zwei {}\n")
        g("add", "Zwei.cs"); g("commit", "-qm", "Zweiter Schritt")
        seite = hol("/repo.html")
        pruefe('id="mrerstellen"' in seite, "MR erstellen: Knopf auf der Seite des lokalen Waggons")
        r = post_l({"aktion": "mrplanen", "mr": "projekt:repo"})
        v = r.get("vorschlag") or {}
        pruefe(r.get("ok") and v.get("quelle") == "zweiter" and v.get("ziel") == "main" and v.get("push") == "neu"
               and not v.get("hindernisse") and v.get("commits", 0) >= 2, "MR erstellen: Vorschlag für die Rückfrage" + ("" if v else f" – {r}"))
        r = post_l({"aktion": "mrplanen", "mr": "gitlab.example.com/gruppe/demo/1"})
        pruefe(r.get("status") == 400, "MR erstellen: nur auf der Seite eines lokalen Waggons")
        r = post_l({"aktion": "mrerstellen", "mr": "projekt:repo", "ziel": "main", "titel": "  Zweiter   MR ",
                    "beschreibung": "Text", "entwurf": True})
        erstellt = json.load(open(f"{T}/glab/erstellt.json")) if os.path.exists(f"{T}/glab/erstellt.json") else []
        pruefe(r.get("ok") and r.get("url") == "/b/" + BR2 and erstellt
               and erstellt[0]["title"] == "Draft: Zweiter MR" and erstellt[0]["source_branch"] == "zweiter"
               and erstellt[0]["target_branch"] == "main", "MR erstellen: angelegt (Entwurf, Titel bereinigt)" + ("" if r.get("ok") else f" – {r}"))
        pruefe(sh("git", f"--git-dir={origin}", "rev-parse", "zweiter").stdout == g("rev-parse", "zweiter").stdout
               and g("rev-parse", "--abbrev-ref", "zweiter@{upstream}").stdout.strip() == "origin/zweiter",
               "MR erstellen: Branch neu gepusht, mit Upstream")
        z = json.loads(hol("/zug.js?akt=projekt:repo")[len("window.MR_ZUG="):-1])
        w = next((w for w in z["wagen"] if w["p"] == BR2), {})
        pruefe(sum(x["p"] == BR2 for x in z["wagen"]) == 1 and "eigener MR" in w.get("titel", ""),
               "MR erstellen: danach ein Waggon (eigener MR, ausgecheckt)")
        ap2 = f"{T}/data/merge-train/zweige/gruppe%2Fdemo/zweiter.json"  # MR in GitLab, merge-train kennt ihn noch nicht
        akte2 = json.load(open(ap2)); akte2.pop("gitlab"); akte2.pop("meta"); json.dump(akte2, open(ap2, "w"))
        r = post_l({"aktion": "mrplanen", "mr": "projekt:repo"})
        pruefe(r.get("ok") and "gibt es schon" in r.get("text", "") and r.get("url") == "/b/" + BR2,
               "MR erstellen: vorhandener MR wird übernommen statt doppelt angelegt" + ("" if r.get("ok") else f" – {r}"))
    finally:
        server_stop(srv, log, "mrerstellen")
        g("checkout", "-q", "feature"); g("branch", "-qD", "zweiter")
        g("config", "--unset", "remote.origin.pushurl")
        for ref in ("refs/remotes/origin/main", "refs/remotes/origin/zweiter"):
            sh("git", "-C", REPO, "update-ref", "-d", ref, check=False)
        for p in (f"{T}/glab/erstellt.json", f"{T}/data/merge-train/zweige/gruppe%2Fdemo/zweiter.json"):
            if os.path.exists(p):
                os.remove(p)


BRANCH_AKTE = ALLES_LADEN + r"""
import json, os, subprocess, sys
m = alles_laden(sys.argv[1]); repo = sys.argv[2]
D = m["DATEN"]
W = m["Waggon"](repo="gruppe/demo", branch="feature")
lies = lambda p: json.load(open(os.path.join(D, p)))
faden = lambda i, b=None: dict({"id": i, "nachrichten": [{"id": "n" + i, "von": "ich", "text": i, "zeit": "2026-11-27T00:00:00",
                                                          "gesendet": "2026-11-27T00:00:00", "abgeholt": "2026-11-27T00:00:00"}]},
                               **({"branch": b} if b else {}))
for o in ("lokal", "reviews", "zweige/repo"):
    os.makedirs(os.path.join(D, o))
json.dump({"mr": {"lokal": "repo"}, "struktur": "/lokal.json", "kommentare": [faden("f1", "feature"), faden("f2", "weg"), faden("f3")]},
          open(D + "/lokal/repo.json", "w"))
json.dump({"mr": {"lokal": "repo"}, "kommentare": [faden("f5", "alt")]}, open(D + "/zweige/repo/alt.json", "w"))
json.dump({"verweis": "reviews/gitlab.example.com_gruppe_demo_1.json"}, open(D + "/zweige/repo/feature.json", "w"))
json.dump({"mr": {"host": "gitlab.example.com", "projekt": "gruppe/demo", "iid": 1, "source_branch": "feature",
                  "web_url": "https://gitlab.example.com/gruppe/demo/-/merge_requests/1"},
           "meta": {"source_branch": "feature", "target_branch": "main", "state": "opened"},
           "kommentare": [{"id": "k1", "text": "Review"}, faden("f9", "feature")]},
          open(D + "/reviews/gitlab.example.com_gruppe_demo_1.json", "w"))
json.dump({"mr": {"host": "gitlab.example.com", "projekt": "gruppe/demo", "iid": 5}, "hinweis_dateien": ["/x.json"]},
          open(D + "/reviews/gitlab.example.com_gruppe_demo_5.json", "w"))
out = {}
a = m["akte_lesen"](W)
out["migriert"] = (sorted(k["id"] for k in a["kommentare"]), (a.get("gitlab") or {}).get("iid"), lies("lokal/repo.json"),
                   [k["id"] for k in lies("zweige/gruppe%2Fdemo/weg.json")["kommentare"]],
                   [k["id"] for k in lies("zweige/gruppe%2Fdemo/alt.json")["kommentare"]],
                   sorted(os.listdir(D + "/reviews")), os.path.isdir(D + "/zweige/repo"),
                   os.path.exists(D + "/vor-schritt-5/reviews/gitlab.example.com_gruppe_demo_1.json"))
out["fremd"] = sorted(k["id"] for p in m["andere_zweig_akten"](W) for k in m["faeden_von"](m["akte_lesen"](W, pfad=p)))
m["faden_antworten"]("f2", "Antwort nach dem Wechsel", ziele=[W], als="Claude")
out["antwort"] = [n["text"] for n in lies("zweige/gruppe%2Fdemo/weg.json")["kommentare"][0]["nachrichten"]]
out["abkuerzung"] = [m["Waggon"].aus_id(k) == W for k in ("gitlab.example.com/gruppe/demo/1", "projekt:repo")]
wt = repo + "-wt"
subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "-b", "wt", wt], check=True)
try:
    out["worktree"] = (os.path.realpath(wt) in m["repo_klone"]("gruppe/demo"),
                       m["branch_ort"](m["Waggon"](repo="gruppe/demo", branch="wt")) == (os.path.realpath(repo), False),
                       m["klon_waggon"](wt) == m["Waggon"](repo="gruppe/demo", branch="wt"))
finally:
    subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", wt], check=True)
    subprocess.run(["git", "-C", repo, "branch", "-qD", "wt"], check=True)
out["aufgeraeumt"] = (sorted(m["zweige_aufraeumen"](repo)), sorted(n for n in os.listdir(D + "/zweige/gruppe%2Fdemo") if n.endswith(".json")))
print(json.dumps(out))
"""


def branch_akte_test(env2):
    """Eine Akte je Branch (docs/branch-waggon.md), in eigenem Datenordner: alte Akten (je Projekt, Branch-Akten aus 4a,
    MR-Akten) werden auf zweige/<repo>/<branch>.json verteilt, MR-Akten ohne MR-Daten bleiben; fremde Fäden, Antwort auf
    einen anderen Branch, Abkürzungen, Worktree (dieselbe Akte, Arbeitsstand nur im Haupt-Klon), Aufräumen."""
    env = dict(env2, XDG_DATA_HOME=f"{T}/data-branch")
    r = subprocess.run([sys.executable, "-c", BRANCH_AKTE, SKRIPT, REPO], cwd=REPO, env=env, capture_output=True, text=True)
    try:
        o = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        pruefe(False, f"Branch-Akte: Skript lief nicht – {r.stderr[-800:]}")
        return
    pruefe(o["migriert"] == [["f1", "f3", "f9", "k1"], 1, {}, ["f2"], ["f5"], ["gitlab.example.com_gruppe_demo_5.json"], False, True],
           f"Branch-Akte: alte Akten verteilt, MR-Schicht am Quell-Branch, MR ohne Daten bleibt, Sicherung ({o['migriert']})")
    pruefe(o["fremd"] == ["f2", "f5"], "Branch-Akte: fremde Fäden aus den Akten der anderen Branches")
    pruefe(o["antwort"] == ["f2", "Antwort nach dem Wechsel"], "Branch-Akte: agent antworten findet den Faden eines anderen Branches")
    pruefe(o["abkuerzung"] == [True, True], "Branch-Akte: MR-Kennung und projekt:<name> führen zum Branch")
    pruefe(o["worktree"] == [True, True, True], f"Branch-Akte: Worktree ist ein Klon des Repos, Stand aus dem Haupt-Klon ({o['worktree']})")
    pruefe(o["aufgeraeumt"] == [["alt", "weg"], ["feature.json"]],
           f"Branch-Akte: Akten gelöschter Branches im Archiv, der mit offenem MR bleibt ({o['aufgeraeumt']})")


LOKALER_FADEN = ALLES_LADEN + r"""
import sys
m = alles_laden(sys.argv[1])
print(m["faden_anlegen"]([m["Waggon"].aus_id("projekt:repo")], "Alt lokal", "App.cs:3")[0])
"""


def fremd_test(mr, env2, hol):
    """Fremder MR, Quell-Branch ausgecheckt (docs/ein-waggon.md, Schritt 3): ein Waggon (kein lokaler „repo“), Seite auf
    dem Commit-Stand; nicht ausgecheckt sagt api/stand „nur lesen“ samt Grund, „auschecken“ holt ihn (nur sauber)."""
    srv, log = gemischt_server(env2, "fremd")
    k = open(f"{T}/cache/merge-train/schluessel").read().strip()
    g = lambda *a: sh("git", "-C", REPO, *a)
    hinweis = lambda: json.loads(hol(f"/api/stand?mr={urllib.parse.quote(mr)}&k={k}")).get("auschecken")
    def auschecken():
        req = urllib.request.Request(f"http://127.0.0.1:{PORT_GEMISCHT}/api/gitlab",
                                     json.dumps({"aktion": "auschecken", "mr": mr, "k": k}).encode(),
                                     {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT_GEMISCHT}"})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    try:
        z = json.loads(hol("/zug.js?akt=" + urllib.parse.quote(mr))[len("window.MR_ZUG="):-1])
        w = next((w for w in z["wagen"] if w["p"] == BR1), {})
        pruefe(sum(x["p"] == BR1 for x in z["wagen"]) == 1 and "im Haupt-Klon ausgecheckt" in w.get("titel", "") and w.get("ort") == "ausgecheckt"
               and "eigener MR" not in w.get("titel", ""), "fremder MR: ausgecheckt ein Waggon, kein lokaler „repo“")
        seite = hol("/mr/" + mr)
        pruefe("Arbeitsstand (nicht Committetes dabei)" not in seite and hinweis() is None,
               "fremder MR: Seite auf dem Commit-Stand, kein Hinweis, solange ausgecheckt")
        g("checkout", "-q", "main")
        h = hinweis() or {}
        pruefe(h.get("branch") == "feature" and "nur lesen" in h.get("text", ""), "nicht ausgecheckt: Hinweis „nur lesen“ mit Branch")
        open(f"{REPO}/seite.html", "a").write("<p>offen</p>\n")
        r = auschecken()
        h = hinweis() or {}
        pruefe(not r["ok"] and g("symbolic-ref", "--short", "HEAD").stdout.strip() == "main" and h.get("text", "").startswith(r["text"]),
               "auschecken: bei offenen Änderungen nicht, der Grund steht im Hinweis")
        g("checkout", "-q", "--", "seite.html")
        r = auschecken()
        pruefe(r["ok"] and r.get("neu_laden") and g("symbolic-ref", "--short", "HEAD").stdout.strip() == "feature" and hinweis() is None,
               "auschecken: sauber → ausgecheckt, Hinweis weg")
    finally:
        g("checkout", "-q", "--", "seite.html"); g("checkout", "-q", "feature")
        server_stop(srv, log, "fremd")


def eigen_test(mr, env2, hol):
    """Eigener MR, Quell-Branch ausgecheckt = ein Waggon (docs/ein-waggon.md, Schritt 1): Zug ohne lokalen Waggon, Seite
    im Arbeitsstand, Fäden ziehen um und gehen an den MR, Diskussion an lokal geänderter Zeile bleibt markiert stehen,
    „passt hier“, GitLab-Kommentar nur an Zeilen wie in GitLab."""
    srv, log = gemischt_server(env2, "eigen")  # REPO ist auch lokales Projekt (Arbeitsstand)
    liste_pfad = f"{T}/cache/merge-train/mrliste.json"
    liste_alt = open(liste_pfad).read()
    k = open(f"{T}/cache/merge-train/schluessel").read().strip()
    ap = f"{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json"
    def post_g(pfad, d):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT_GEMISCHT}{pfad}", json.dumps(dict(d, mr=mr, k=k)).encode(),
                                     {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT_GEMISCHT}"})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    def review():
        return json.loads(hol(f"/api/review?mr={urllib.parse.quote(mr)}&k={k}"))
    d950 = lambda rv: next(d for d in rv["diskussionen"] if d["diskussion"] == "d950")
    try:
        r = subprocess.run([sys.executable, "-c", LOKALER_FADEN, SKRIPT], cwd=REPO, env=env2, capture_output=True, text=True)
        alt_id = r.stdout.strip()
        pruefe(r.returncode == 0 and alt_id, "eigener MR: lokaler Faden vorher angelegt" + ("" if alt_id else f" – {r.stderr[-300:]}"))
        liste = json.loads(liste_alt)
        for it in liste["items"]:
            it["rollen"] = ["author"]
        json.dump(liste, open(liste_pfad, "w"))
        zeilen = open(f"{REPO}/App.cs").read().split("\n")
        damals = zeilen[10].strip()  # Zeile 11: dort hängt d950 (GitLab-Stand)
        zeilen[10] += " // lokal"
        open(f"{REPO}/App.cs", "w").write("\n".join(zeilen))
        z = json.loads(hol("/zug.js?akt=" + urllib.parse.quote(mr))[len("window.MR_ZUG="):-1])
        w = next((w for w in z["wagen"] if w["p"] == BR1), {})
        pruefe(sum(x["p"] == BR1 for x in z["wagen"]) == 1 and "eigener MR" in w.get("titel", ""),
               "eigener MR: im Zug nur der MR-Waggon, kein lokaler „repo“")
        seite = hol("/mr/" + mr)
        refs = json.load(open(json.load(open(ap))["struktur"]))["refs"]
        pruefe("Arbeitsstand (nicht Committetes dabei)" in seite and refs.get("arbeitsstand") and refs["head_sha"] != refs["commit_sha"]
               and "// lokal" in sh("git", "-C", REPO, "show", refs["head_sha"] + ":App.cs").stdout,
               "eigener MR: Seite zeigt den Arbeitsstand")
        akte = json.load(open(ap))
        pruefe(any(x.get("id") == alt_id for x in akte["kommentare"]), "eigener MR: Faden aus dem Klon steht in der Akte des Branches")
        rv = review()
        g = d950(rv)["geaendert"] or {}
        pruefe(d950(rv)["b"] == 11 and g.get("text") == "lokal geändert" and g.get("damals") == damals,
               "eigener MR: Diskussion an lokal geänderter Zeile bleibt dort, markiert, mit damaligem Code")
        mrj = lambda html: json.JSONDecoder().raw_decode(html.split("const MR=", 1)[1])[0]
        r = post_g("/api/kommentar", {"aktion": "anker", "diskussion": "d950", "seite": mrj(seite)["seite"]})
        rv = review()
        pruefe(r["ok"] and not d950(rv)["geaendert"] and d950(rv)["anker"] and d950(rv)["b"] == 11, "passt hier: Marke weg, neuer Anker")
        app = open(f"{REPO}/App.cs").read()
        open(f"{REPO}/App.cs", "w").write("// oben\n" + app)
        seite = hol("/mr/" + mr)
        rv = review()
        pruefe(d950(rv)["b"] == 12 and not d950(rv)["geaendert"], "passt hier: wandert vom Anker aus weiter mit")
        struktur = json.load(open(json.load(open(ap))["struktur"]))
        i_app = next(i for i, f in enumerate(struktur["dateien"]) if f["neu"] == "App.cs")
        paar = {b: a for a, b in struktur["dateien"][i_app]["paare"] if b}
        klick = lambda b, text: post_g("/api/kommentar", {"aktion": "neu", "datei": i_app, "a": paar.get(b), "b": b, "text": text,
                                                          "seite": mrj(seite)["seite"], "sha": mrj(seite)["sha"]})
        r = klick(12, "An geänderter Zeile")
        pruefe(not r["ok"] and "erst nach dem Push" in r["text"], "eigener MR: kein GitLab-Kommentar an lokal geänderter Zeile")
        r = klick(13, "An gleicher Zeile")
        km = next((x for x in (r.get("review") or {}).get("kommentare", []) if x["text"] == "An gleicher Zeile"), None)
        roh = next((x for x in json.load(open(ap))["kommentare"] if x.get("text") == "An gleicher Zeile"), {})
        pruefe(r["ok"] and km and km["b"] == 13 and roh.get("b") == 12 and (roh.get("refs") or {}).get("head_sha") ==
               json.load(open(ap))["meta"]["diff_refs"]["head_sha"],
               "eigener MR: GitLab-Kommentar an unveränderter Zeile, Position im GitLab-Stand")
        if km:
            post_g("/api/kommentar", {"aktion": "loeschen", "id": km["id"]})
        r = subprocess.run([sys.executable, SKRIPT, "agent", "thread", "--ort", "App.cs:4", "Neu im Klon"], cwd=REPO, env=env2,
                           capture_output=True, text=True)
        pruefe(r.returncode == 0 and any(x.get("nachrichten") and x["nachrichten"][0]["text"] == "Neu im Klon"
                                         for x in json.load(open(ap))["kommentare"]),
               "eigener MR: agent thread im Klon landet im MR")
        r = subprocess.run([sys.executable, SKRIPT, "status"], cwd=REPO, env=env2, capture_output=True, text=True)
        pruefe(r.returncode == 0 and "Branch feature" in r.stdout and "Erwartet:" in r.stdout and "Review MR" not in r.stdout
               and alt_id in r.stdout, "eigener MR: status zeigt Entwicklung samt Faden aus dem Klon")
    finally:
        sh("git", "-C", REPO, "checkout", "-q", "--", "App.cs")
        open(liste_pfad, "w").write(liste_alt)
        server_stop(srv, log, "eigen")

def mr_gespraech_test(mr, k, basis, struktur):
    """Fragen an einen Agenten zum MR: eigene Datei, nie im Review, agent feedback/antworten/horchen mit MR-Kennung."""
    genv = dict(ENV, PATH=f"{T}/gl-bin:" + ENV["PATH"])
    i_app = next(i for i, f in enumerate(struktur["dateien"]) if f["neu"] == "App.cs")
    vorher = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    pruefe(vorher["agenten"] == ["Claude", "Copilot"] and vorher["faeden"] == [], "MR-Gespräch: Claude (immer) und Agent aus [agenten] angeboten")
    im_klon = subprocess.Popen([sys.executable, SKRIPT, "agent", "horchen", "--als", "Copilot", "--timeout", "3"], cwd=REPO,
                               env=genv, stdout=subprocess.PIPE, text=True)
    wer = None
    for _ in range(25):
        wer = json.loads(get(f"/api/review?mr={mr}&k={k}")).get("horcht")
        if wer == "Copilot":
            break
        time.sleep(0.1)
    im_klon.communicate(timeout=30)
    pruefe(wer == "Copilot", "MR-Gespräch: horchen im Klon belauscht den MR schon vor dem ersten Faden")
    pruefe(vorher["hinweise"] and all(h["agent"] == "Claude" for h in vorher["hinweise"]),
           "Hinweise: JSON ohne agent → wer sie mit agent zeigen angemeldet hat (erkannt: Claude)")
    r = post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", an="Copilot", datei=i_app, a=None, b=11, text="Was macht Zeile 11?"))
    pruefe(r["ok"] and len(r["review"]["faeden"]) == 1 and r["review"]["g_ausstehend"] == 1, "MR-Gespräch: Frage an Copilot angelegt")
    pruefe(len(r["review"]["kommentare"]) == len(vorher["kommentare"]) and r["review"]["ausstehend"] == vorher["ausstehend"],
           "MR-Gespräch: Frage ist kein Review-Kommentar")
    f = r["review"]["faeden"][0]
    pruefe(f["b"] == 11 and f["an"] == "Copilot" and f["status"] == "entwurf", "MR-Gespräch: an Zeile 11, Entwurf")
    r = post("/api/gespraech", dict(basis, aktion="senden"))
    for _ in range(50):
        if os.path.exists(f"{T}/copilot.prompt"):
            break
        time.sleep(0.1)
    prompt = open(f"{T}/copilot.prompt").read() if os.path.exists(f"{T}/copilot.prompt") else ""
    pruefe(r["ok"] and "Copilot gestartet" in r["text"], "MR-Gespräch: senden startet den Agenten aus [agenten]")
    pruefe(f"merge-train agent feedback {BR1}" in prompt and "gruppe/demo!1" in prompt and "nichts committen" in prompt,
           "MR-Gespräch: Prompt nennt MR und verbietet Commits")
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=genv, check=False)
    pruefe(r.returncode == 0 and f'[{f["id"]}] App.cs:11' in r.stdout and "an Copilot" in r.stdout and "Was macht Zeile 11?" in r.stdout,
           "MR-Gespräch: agent feedback mit MR-Kennung")
    ap = f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'
    def autor(aid):
        a = json.load(open(ap)); a["meta"]["author"]["id"] = aid; json.dump(a, open(ap, "w"))
    autor(1)  # ich (fake-glab user id 1) bin Autor: eigener MR
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=genv, check=False)
    autor(None)
    pruefe(r.returncode == 0 and "dein eigener MR: Wünsche" in r.stdout and "committen" in r.stdout
           and "nur antworten" not in r.stdout, "eigener MR: feedback erlaubt Umsetzen und Committen")
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, "--horchen", "--als", "Copilot", "--timeout", "10", env=genv, check=False)
    pruefe(r.returncode == 0 and "Was macht Zeile 11?" in r.stdout, "feedback --horchen: was schon wartet, kommt sofort")
    r = sh(sys.executable, SKRIPT, "agent", "feedback", cwd=REPO, env=genv, check=False)
    pruefe(r.returncode == 0 and "gruppe/demo!1" in r.stdout, "MR-Gespräch: agent feedback im Klon findet den MR")
    sh("git", "-C", REPO, "checkout", "-q", "main")
    try:
        r = sh(sys.executable, SKRIPT, "agent", "feedback", cwd=REPO, env=genv, check=False)
        pruefe("gruppe/demo!1" not in r.stdout + r.stderr, "agent feedback ohne Angabe: nur der ausgecheckte Branch, kein MR daneben")
        r = sh(sys.executable, SKRIPT, "agent", "feedback", "--klon", cwd=REPO, env=genv, check=False)
        pruefe(r.returncode == 0 and "gruppe/demo!1" in r.stdout, "agent feedback --klon: auch der MR eines anderen Branches")
    finally:
        sh("git", "-C", REPO, "checkout", "-q", "feature")
    r = sh(sys.executable, SKRIPT, "status", cwd=REPO, env=genv, check=False)
    pruefe(r.returncode == 0 and "Review MR gruppe/demo!1" in r.stdout and "WARTET AUF DICH" in r.stdout
           and f"agent feedback {BR1}" in r.stdout and "Erwartet:" not in r.stdout,
           "merge-train status im MR-Klon: Review, wartender Faden, feedback mit MR")
    r2 = sh(sys.executable, SKRIPT, "status", cwd=REPO, env=ohne_agent(genv), check=False)
    r3 = sh(sys.executable, SKRIPT, "agent", "status", "--als", "Opus Test", cwd=REPO, env=ohne_agent(genv), check=False)
    pruefe("\nAgent: " in r.stdout and "Agent: nicht erkannt" in r2.stdout and "--als" in r2.stdout.split("Agent:")[1]
           and "Agent: Opus Test\n" in r3.stdout, f"merge-train status: Zeile „Agent: …“ (erkannt, nicht erkannt, --als) – {r3.stdout[:300]}")
    # Modell aus dem Session-Log des Harness: Claude Code (Transkript zur Session-id), Copilot (inuse.<PID>.lock)
    os.makedirs(f"{T}/claude/projects/demo", exist_ok=True)
    open(f"{T}/claude/projects/demo/sitzung-modell.jsonl", "w").write(
        json.dumps({"type": "assistant", "message": {"model": "claude-sonnet-5-5"}}) + "\n"
        + json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5"}}) + "\n")
    r2 = sh(sys.executable, SKRIPT, "agent", "status", cwd=REPO, env=dict(genv, CLAUDE_CODE_SESSION_ID="sitzung-modell"), check=False)
    os.makedirs(f"{T}/copilot/session-state/s1", exist_ok=True)
    open(f"{T}/copilot/session-state/s1/inuse.{os.getpid()}.lock", "w").write(str(os.getpid()))
    open(f"{T}/copilot/session-state/s1/events.jsonl", "w").write(json.dumps({"type": "tool.execution_start", "data": {"model": "mai-code-2"}}) + "\n")
    r3 = sh(sys.executable, SKRIPT, "agent", "status", cwd=REPO, env=ohne_agent(genv), check=False)
    os.remove(f"{T}/copilot/session-state/s1/inuse.{os.getpid()}.lock")
    pruefe("Agent: Claude (Opus 5.5)\n" in r2.stdout and "Agent: Copilot (MAI Code 2)\n" in r3.stdout,
           f"Agent erkannt samt Modell aus dem Session-Log (Claude Code, Copilot) – {r2.stdout[:200]} {r3.stdout[:200]}")
    r = sh(sys.executable, SKRIPT, "agent", "antworten", "abcd", "--ort", "App.cs:1", "x", env=genv, check=False)
    r2 = sh(sys.executable, SKRIPT, "agent", "thread", "zwei", "Worte", env=genv, check=False)
    pruefe(r.returncode == 2 and "Tipp: --ort gibt es nur bei thread" in r.stderr and "Tipp: Text mit Leerzeichen" in r2.stderr,
           "Aufruffehler: Tipp statt nur usage (--ort bei antworten, Text ohne Anführungszeichen)")
    r = sh(sys.executable, SKRIPT, "agent", "thread", "-p", mr, "Hallo", env=ohne_agent(genv), check=False)
    pruefe(r.returncode == 2 and "--als" in r.stderr, "Agent ohne Namen: thread verlangt --als")
    r = sh(sys.executable, SKRIPT, "agent", "antworten", f["id"][:6], "Sie loggt.", env=ohne_agent(genv), check=False)
    pruefe(r.returncode == 0 and "nichts mehr offen" in r.stdout, "MR-Gespräch: agent antworten (sucht in allen Gesprächen)")
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    m = rv["faeden"][0]["nachrichten"][-1]
    pruefe(rv["faeden"][0]["status"] == "antwort" and m["text"] == "Sie loggt." and m["wer"] == "Copilot",
           "MR-Gespräch: Antwort ohne erkennbaren Agenten unter dem gefragten (Copilot)")
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, "--horchen", "--als", "Copilot", "--timeout", "2", env=genv, check=False)
    pruefe(r.returncode == 1 and "Zeit abgelaufen" in r.stdout, "feedback --horchen: wartet nichts, horcht es")
    lauscher = subprocess.Popen([sys.executable, SKRIPT, "agent", "horchen", mr, "--als", "Copilot", "--timeout", "30"], env=genv,
                                stdout=subprocess.PIPE, text=True)
    for _ in range(50):
        if json.loads(get(f"/api/review?mr={mr}&k={k}")).get("horcht") == "Copilot":
            break
        time.sleep(0.1)
    post("/api/kommentar", dict(basis, gespraech=1, aktion="antworten", id=f["id"], text="Und warum?"))
    r = post("/api/gespraech", dict(basis, aktion="senden"))
    pruefe(r["ok"] and "zuhört (Copilot)" in r["text"], "MR-Gespräch: Copilot hört zu → übergeben")
    aus, _ = lauscher.communicate(timeout=30)
    pruefe(lauscher.returncode == 0 and "Und warum?" in aus, "MR-Gespräch: horchen mit MR-Kennung bekommt die Nachfrage")
    akte = json.load(open(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))
    pruefe(any(k.get("nachrichten") for k in akte["kommentare"]), "MR-Gespräch: Faden liegt in der Datei des Waggons")
    sh(sys.executable, SKRIPT, "agent", "antworten", f["id"], "Weil.", "--erledigt", env=genv, check=False)
    r1 = sh(sys.executable, SKRIPT, "agent", "thread", "-p", mr, "--als", "Copilot", "Stand 1", env=genv, check=False)
    r2 = sh(sys.executable, SKRIPT, "agent", "thread", "-p", mr, "--als", "Copilot", "Stand 2", env=genv, check=False)
    erst = r1.stdout.split("]")[0].lstrip("[")
    pruefe(r1.returncode == 0 and "Hinweis" not in r1.stdout and r2.returncode == 0 and "Hinweis" in r2.stdout and erst in r2.stdout,
           "agent thread: zweiter allgemeiner Faden nennt den offenen ersten (dort fortsetzen)")
    for x in (erst, r2.stdout.split("]")[0].lstrip("[")):
        sh(sys.executable, SKRIPT, "agent", "antworten", x, "--erledigt", "--als", "Copilot", env=genv, check=False)
    # GitLab-Kommentar umformulieren: draft ändern, sonst neuer draft daneben; staged nur per „übernehmen“
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    an11 = [h for h in rv["hinweise"] if h["path"] == "App.cs" and h["b"] == 11 and h["status"] == "offen"]
    km11 = [x for x in rv["kommentare"] if x["path"] == "App.cs" and x["b"] == 11 and x["status"] != "loeschen"]
    post("/api/kommentar", dict(basis, gespraech=1, aktion="antworten", id=f["id"], text="Formulier den Kommentar kürzer"))
    post("/api/gespraech", dict(basis, aktion="senden"))
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=genv, check=False)
    pruefe(r.returncode == 0 and "agent kommentar" in r.stdout
           and all(f"Agent-Hinweis h:{h['key']}" in r.stdout and h["text"] in r.stdout for h in an11)
           and all(f"GitLab-Kommentar {x['id']}" in r.stdout for x in km11) and (an11 or km11),
           "Kommentar umformulieren: feedback zeigt Kommentare/Hinweise an der Zeile des Fadens")
    hw = f"{REPO}/tasks/DEMO-1-review-markers.json"
    sicher = open(hw, encoding="utf-8").read()
    if an11:
        r = sh(sys.executable, SKRIPT, "agent", "kommentar", "h:" + an11[0]["key"][:6], "Null check missing.", env=genv, check=False)
        neu = json.loads(open(hw, encoding="utf-8").read())
        pruefe(r.returncode == 0 and "geändert" in r.stdout and any(m.get("text") == "Null check missing." for m in neu["markers"]),
               "Kommentar umformulieren: offener Hinweis → text in der Review-JSON")
        open(hw, "w", encoding="utf-8").write(sicher)
    vorher = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    n, nh = len(vorher["kommentare"]), len(vorher["hinweise"])
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", f["id"], "Shorter: add a null check.", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    neu = [h for h in rv["hinweise"] if h["text"] == "Shorter: add a null check."]
    pruefe(r.returncode == 0 and "draft" in r.stdout and len(rv["kommentare"]) == n and len(rv["hinweise"]) == nh + 1
           and neu and neu[0]["path"] == "App.cs" and neu[0]["b"] == 11 and neu[0]["status"] == "offen",
           "Kommentar umformulieren: Faden-id → neuer draft (Agent-Hinweis) an derselben Zeile, kein Review-Kommentar")
    r = post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=None, b=11, text="Original comment."))  # vom Nutzer
    km = next(x for x in r["review"]["kommentare"] if x["text"] == "Original comment.")
    n += 1
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", km["id"], "Even shorter.", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    pruefe(r.returncode == 0 and len(rv["kommentare"]) == n and any(x["id"] == km["id"] and x["text"] == km["text"] for x in rv["kommentare"])
           and any(h["text"] == "Even shorter." and h["extra"].get("ersetzt") == f"Kommentar {km['id']}" for h in rv["hinweise"]),
           "Kommentar umformulieren: staged/sent bleibt unverändert, neuer draft daneben")
    r = post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", an="Copilot", zu="h:" + neu[0]["key"], text="Kürzer?"))
    fh = next(x for x in r["review"]["faeden"] if x["nachrichten"][-1]["text"] == "Kürzer?")
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", "h:" + neu[0]["key"], "Shortest.", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    pruefe(r.returncode == 0 and len(rv["hinweise"]) == nh + 2 and any(h["text"] == "Shortest." for h in rv["hinweise"]),
           "Kommentar umformulieren: eigenen draft nochmal ändern")
    h = next(h for h in rv["hinweise"] if h["text"] == "Shortest.")
    zu = next(x for x in json.load(open(ap))["kommentare"] if x["id"] == fh["id"]).get("zu")
    pruefe(zu == "h:" + h["key"] == "h:" + neu[0]["key"],
           f"Kommentar umformulieren: Agent-Entwurf behält beim Ändern seinen key, der Faden bleibt daran – {zu}")
    post("/api/kommentar", dict(basis, gespraech=1, aktion="loeschen", id=fh["id"]))
    r = post("/api/kommentar", dict(basis, aktion="neu", hinweis=h["key"]))
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    pruefe(r["ok"] and len(rv["kommentare"]) == n + 1, "Kommentar umformulieren: staged erst durch „übernehmen“")
    pruefe(sh(sys.executable, SKRIPT, "agent", "kommentar", "h:" + h["key"], "--loeschen", env=genv, check=False).returncode == 2,
           "agent kommentar --loeschen: nur Review-Kommentare, keine drafts")
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", km["id"], "--loeschen", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    pruefe(r.returncode == 0 and f'[{km["id"]}] gelöscht' in r.stdout and not any(x["id"] == km["id"] for x in rv["kommentare"]),
           f"agent kommentar --loeschen: staged Kommentar weg wie mit „🗑 löschen“ – {r.stdout}{r.stderr}")
    for x in rv["kommentare"]:
        if x["text"] == "Shortest.":
            post("/api/kommentar", dict(basis, aktion="loeschen", id=x["id"]))
    pruefe(not os.path.exists(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.agent.json'),
           "Kommentar umformulieren: drafts in der Akte, keine eigene Datei")
    open(hw, "w", encoding="utf-8").write(sicher)
    pruefe(sh(sys.executable, SKRIPT, "agent", "kommentar", "gibtsnicht", "x", env=genv, check=False).returncode == 2,
           "Kommentar umformulieren: unbekanntes Ziel")
    # Faden an einem GitLab-Kommentar (zu): Wunsch gilt dem Kommentartext, geht nie nach GitLab
    r = post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=None, b=11, text="Long original comment."))
    km = next(x for x in r["review"]["kommentare"] if x["text"] == "Long original comment.")
    n, ausstehend = len(r["review"]["kommentare"]), r["review"]["ausstehend"]
    r = post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", an="Copilot", zu="k:" + km["id"], text="kürzer bitte"))
    fz = next((x for x in r["review"]["faeden"] if x.get("zu") == "k:" + km["id"]), None) if r["ok"] else None
    pruefe(fz and fz["path"] == "App.cs" and fz["b"] == 11 and len(r["review"]["kommentare"]) == n
           and r["review"]["ausstehend"] == ausstehend, "Faden am Kommentar: an dessen Zeile, kein Review-Kommentar")
    pruefe(not post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", zu="k:gibtsnicht", text="x"))["ok"],
           "Faden am Kommentar: unbekannter Kommentar abgelehnt")
    post("/api/gespraech", dict(basis, aktion="senden"))
    r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=genv, check=False)
    block = r.stdout.split(f'[{fz["id"]}]')[1].split("── [")[0] if fz and f'[{fz["id"]}]' in r.stdout else ""
    pruefe(f"HÄNGT AN GitLab-Kommentar {km['id']} (staged)" in block and "Long original comment." in block
           and block.count(f"GitLab-Kommentar {km['id']}") == 1, "Faden am Kommentar: feedback zeigt den Kommentar als Ziel")
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", fz["id"], "Short comment.", "--als", "Copilot (Test)", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    h = next((h for h in rv["hinweise"] if h["text"] == "Short comment."), None)
    fz2 = next(x for x in rv["faeden"] if x["id"] == fz["id"])
    pruefe(r.returncode == 0 and "erledigt" in r.stdout and h and h["agent"] == "Copilot (Test)" and fz2["zu"] == "h:" + h["key"]
           and fz2["status"] == "erledigt" and len(fz2["nachrichten"]) == 1,
           "Faden am Kommentar: agent kommentar legt draft an, Faden hängt dann daran und ist erledigt, ohne Antwort")
    r = sh(sys.executable, SKRIPT, "agent", "kommentar", fz["id"], "Shorter comment.", env=genv, check=False)
    rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
    h2 = next((h for h in rv["hinweise"] if h["text"] == "Shorter comment."), None)
    fz2 = next(x for x in rv["faeden"] if x["id"] == fz["id"])
    pruefe(r.returncode == 0 and h2 and not any(h["text"] == "Short comment." for h in rv["hinweise"]) and fz2["zu"] == "h:" + h2["key"],
           "Faden am Kommentar: hängt er an einem draft, wird dessen Text geändert (neuer key, Faden zieht mit)")
    post("/api/kommentar", dict(basis, aktion="loeschen", id=km["id"]))
    post("/api/kommentar", dict(basis, gespraech=1, aktion="loeschen", id=fz["id"]))
    open(hw, "w", encoding="utf-8").write(sicher)

def gitlab_test():
    """GitLab-Modus: agent pruefen/zeigen, MR-Seite, Review abschließen, Gespräch zum MR (mit tests/fake-glab)."""
    repo_anlegen()
    open(ENV["MERGE_TRAIN_CONFIG"], "w").write(
        f'lokal = false\nglab = "{sys.executable} {HIER}/fake-glab"\nport = {PORT}\nbrowser = "true"\n'
        f'hinweise = ["{REPO}/tasks/*-review-markers.json"]\n'
        f'[agenten]\nCopilot = "{T}/gl-bin/copilot {{prompt}}"\n')  # Gespräch zum MR: Ersatz-Agent schreibt den Prompt mit
    os.makedirs(f"{T}/gl-bin")
    open(f"{T}/gl-bin/copilot", "w").write(f'#!/bin/sh\necho "$1" > {T}/copilot.prompt\n'); os.chmod(f"{T}/gl-bin/copilot", 0o755)
    hw = f"{REPO}/tasks/DEMO-1-review-markers.json"
    json.dump({"key": "DEMO-1", "branch": "feature", "reviewed_commit": "abc", "tag": "TODO REVIEW DEMO-1",
               "notes": "Team-Thema: Logging", "failing_tests": {"#1": "AppTest.Neu"},
               "markers": [
                   {"finding": "#1", "path": "App.cs", "needle": "public void Neu(", "text": "#1 Missing null check",
                    "rationale": "siehe Ticket", "resolved_when": "Test grün", "status": "open (GitLab comment)",
                    "see_also": ["Neu.cs:2", {"path": "App.cs", "needle": "WeitWeg", "label": "Aufrufer"}, "App.cs:40-45",
                                 {"path": "Neu.cs", "diff": True, "label": "Kopie"}]},
                   {"finding": "#7", "text": "#7 General remark about the MR"},
                   {"path": "App.cs", "needle": "=public void WeitWeg() {}", "text": "K2 Rename method"},
                   {"finding": "#3", "path": "App.cs", "needle": "GibtEsNicht", "text": "#3 Weg"},
                   {"finding": "#4", "path": "seite.html", "needle": "Bar(x)", "text": "#4 Escape output",
                    "placement": None},
                   {"finding": "#5", "path": "Neu.cs", "needle": "Bar(", "text": "#5 Also here"},
                   {"finding": "#6", "path": "App.cs", "needle": "=// Zeile 9", "text": "#6 Context line"},
               ]}, open(hw, "w"))
    srv, log = server_starten(ENV, PORT, name="gitlab")
    try:
        # Agent-CLI
        r = sh(sys.executable, SKRIPT, "agent", "pruefen", hw, check=False)
        print(r.stdout, r.stderr)
        pruefe(r.returncode == 1, "pruefen meldet fehlenden needle mit Exit 1")
        pruefe("App.cs:11" in r.stdout and "im Diff" in r.stdout, "#1 auf App.cs:11 im Diff")
        pruefe("App.cs:50" in r.stdout and "allgemeiner Kommentar" in r.stdout, "K2 außerhalb des Diffs erkannt")
        pruefe("needle nicht gefunden" in r.stdout, "#3 needle nicht gefunden")
        r = sh(sys.executable, SKRIPT, "agent", "zeigen", hw, "--nicht-oeffnen", check=False)
        pruefe(f"http://127.0.0.1:{PORT}/b/gruppe/demo@feature" in r.stdout, "zeigen gibt die URL des Branches aus")
        pruefe("Quelle: lokal" in r.stdout, "Repo der Hinweis-Datei wird als lokaler Klon genutzt")
        pruefe("#7" in r.stdout and "allgemeiner MR-Kommentar" in r.stdout, "Eintrag ohne Pfad = allgemeiner Kommentar, kein FEHLT")
        pruefe(": FEHLT:" not in "".join(z for z in r.stdout.splitlines() if "siehe auch" in z), "see_also aufgelöst")
        pruefe("Achtung: Stand abc des Reviews nicht im Klon" in r.stdout,
               "see_also: reviewed_commit fehlt im Klon → Warnung, kein Fehler")
        r = sh(sys.executable, SKRIPT, "agent", "pruefen", hw, env=ohne_agent(ENV), check=False)
        pruefe("kein „agent“" in r.stdout, "pruefen: JSON ohne agent und kein Harness erkennbar → Hinweis")
        # Diff kommt immer vom Branch im Klon: lokale Änderungen und ausgecheckter Branch spielen keine Rolle
        open(f"{REPO}/App.cs", "a").write("// lokal geändert\n")
        sh("git", "-C", REPO, "stash", "-q")
        sh("git", "-C", REPO, "checkout", "-q", "main")
        sh("git", "-C", REPO, "stash", "pop", "-q")
        r = sh(sys.executable, SKRIPT, "agent", "pruefen", hw, check=False)
        pruefe("Quelle: lokal" in r.stdout and "App.cs:11" in r.stdout and r.returncode == 1, "anderer Branch ausgecheckt, Diff trotzdem vom Branch feature")
        sh("git", "-C", REPO, "checkout", "-q", "--", "App.cs")
        sh("git", "-C", REPO, "checkout", "-q", "feature")
        # Review-Update: --seit
        start = sh("git", "-C", REPO, "rev-parse", "main").stdout.strip()
        r = sh(sys.executable, SKRIPT, "agent", "pruefen", hw, "--seit", start, check=False)
        pruefe("offen* (Datei geändert)" in r.stdout and "GEÄNDERT: needle nicht gefunden" in r.stdout
               and "Datei(en) geändert" in r.stdout, "--seit zeigt geändert/offen")
        pruefe(r.returncode == 0, "--seit: weggefallene needles sind kein Fehler")
        # Seite + Review-Daten: keine GitLab-Anfrage beim Öffnen
        vorher = len(open(f"{T}/glab/aufrufe.log").readlines())
        seite = get("/mr/gitlab.example.com/gruppe/demo/1")
        get("/api/zug?akt=gitlab.example.com/gruppe/demo/1")
        pruefe(len(open(f"{T}/glab/aufrufe.log").readlines()) == vorher, "Seite und Zug ohne GitLab-Anfrage")
        pruefe('id="bahnhof"' in seite, "Güterbahnhof im Kopf")
        pruefe("Demo-Änderung &lt;b&gt;fett&lt;/b&gt;" in seite and 'data-b="10"' in seite, "MR-Seite mit Diff und escaptem Titel")
        k = open(f"{T}/cache/merge-train/schluessel").read().strip()
        mr = "gitlab.example.com/gruppe/demo/1"
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        hs = {h["finding"]: h for h in rv["hinweise"]}
        pruefe(hs["#1"]["im_diff"] and hs["#1"]["b"] == 11 and hs["#1"]["a"] is None, "#1: neue Zeile 11")
        pruefe(not hs["K2"]["im_diff"] and hs["K2"]["b"] == 50 and hs["K2"]["a"] == 51, "K2: außerhalb, alt 51 (eine Zeile gelöscht)")
        pruefe(hs["#6"]["im_diff"] and hs["#6"]["a"] == 10 and hs["#6"]["b"] == 10, "#6: Kontextzeile alt 10 / neu 10")
        pruefe(hs["#4"]["datei"] is not None and hs["#4"]["im_diff"], "#4 in seite.html")
        sa = hs["#1"]["see_also"]
        pruefe([(s["path"], s["zeile"], s["bis"], s["label"]) for s in sa[:3]] == [("Neu.cs", 2, None, None), ("App.cs", 50, None, "Aufrufer"), ("App.cs", 40, 45, None)]
               and not any(s["problem"] for s in sa[:3]), "see_also: pfad:zeile, pfad:von-bis und needle aufgelöst")
        pruefe(sa[3]["vergleich"] == "App.cs" and not sa[3]["problem"] and sa[0]["vergleich"] is None,
               "see_also mit diff: Vergleich gegen die eigene Datei des Hinweises")
        v = json.loads(get(f"/api/vergleich?mr={mr}&k={k}&a=App.cs&b=Neu.cs"))
        pruefe(v["ok"] and v["plus"] == 2 and v["minus"] == 61 and 'class="sbs"' in v["html"] and "WeitWeg" in v["html"],
               "Dateivergleich: ganze Dateien nebeneinander")
        pruefe(not json.loads(get(f"/api/vergleich?mr={mr}&k={k}&a=App.cs&b=Gibts.cs"))["ok"]
               and not json.loads(get(f"/api/vergleich?mr={mr}&k=falsch&a=App.cs&b=Neu.cs"))["ok"], "Dateivergleich: fehlende Datei, Schlüssel")
        pruefe("see_also" not in hs["#1"]["extra"] and "see_also" not in hs["#1"]["text"], "see_also nicht im Kommentartext")
        pruefe('class="lu" data-von="1" data-bis="7" data-d="0"' in seite and 'data-von="15" data-bis="17" data-d="0"' in seite
               and 'data-von="24" data-bis="61" data-d="1"' in seite, "ausgeblendete Bereiche vor, zwischen und nach den Hunks")
        z = json.loads(get(f"/api/zeilen?mr={mr}&k={k}&pfad=App.cs&von=49&bis=99"))
        pruefe(z["ok"] and z["n"] == 61 and z["von"] == 49 and z["bis"] == 61 and len(z["zeilen"]) == 13
               and "WeitWeg" in z["zeilen"][1], "Zeilen nachladen (begrenzt auf Dateiende)")
        pruefe(not json.loads(get(f"/api/zeilen?mr={mr}&k={k}&pfad=Gibts.cs&von=1&bis=2"))["ok"], "unbekannte Datei beim Nachladen")
        pruefe(not json.loads(get(f"/api/zeilen?mr={mr}&k=falsch&pfad=App.cs&von=1&bis=2"))["ok"], "Nachladen braucht Schlüssel")
        pruefe('generierte Datei' in seite and 'class="laden"' in seite and "class Modell" not in seite, "generierte Datei erst auf Klick")
        i_gen = next(i for i, f in enumerate(json.load(open(json.load(open(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))["struktur"]))["dateien"]) if f["neu"] == "Modell.Designer.cs")
        z = json.loads(get(f"/api/datei?mr={mr}&k={k}&i={i_gen}"))
        pruefe(z["ok"] and 'class="sbs"' in z["html"] and "Modell" in z["html"], "generierte Datei nachladen")
        pruefe(not json.loads(get(f"/api/datei?mr={mr}&k={k}&i=-1"))["ok"], "ungültiger Datei-Index abgelehnt")
        pruefe('class="inl"' not in seite, "Inline-Tabelle baut erst der Browser")
        pruefe(rv["quellen"][0]["notes"] == "Team-Thema: Logging" and rv["quellen"][0]["alt"], "Notizen und veralteter Stand")
        pruefe(json.loads(get(f"/api/review?mr={mr}&k=falsch"))["ok"] is False, "falscher Schlüssel abgelehnt")
        sha = rv["hinweise"][0] and json.load(open(rv and f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))
        struktur = json.load(open(sha["struktur"]))
        head = struktur["refs"]["head_sha"]
        basis = dict(mr=mr, k=k, sha=head)
        mr_gespraech_test(mr, k, basis, struktur)
        # übernehmen, anpassen, eigener Kommentar, allgemeiner Kommentar
        pruefe(post("/api/kommentar", dict(basis, aktion="neu", hinweis=hs["#1"]["key"]))["ok"], "#1 übernommen")
        pruefe(post("/api/kommentar", dict(basis, aktion="neu", hinweis=hs["K2"]["key"], text="K2 Please rename"))["ok"], "K2 angepasst übernommen")
        pruefe(post("/api/hinweis", dict(basis, aktion="verwerfen", key=hs["#5"]["key"]))["ok"], "#5 verworfen")
        i_app = next(i for i, f in enumerate(struktur["dateien"]) if f["neu"] == "App.cs")
        r = post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=21, b=None, text="Warum gelöscht?"))
        pruefe(r["ok"], "Kommentar an gelöschter Zeile 21 (alt)")
        pruefe(not post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=None, b=40, text="x"))["ok"], "Zeile außerhalb des Diffs per Klick abgelehnt")
        r = post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=41, b=40, text="Kontext"))
        pruefe(r["ok"], "Kommentar an nachgeladener Kontextzeile (alt 41 / neu 40)")
        pruefe(not post("/api/kommentar", dict(basis, aktion="neu", datei=i_app, a=40, b=40, text="x"))["ok"], "falsche alte Zeile abgelehnt")
        kx = next(x for x in r["review"]["kommentare"] if x["text"] == "Kontext")
        post("/api/kommentar", dict(basis, aktion="loeschen", id=kx["id"]))
        pruefe(not post("/api/kommentar", dict(basis, sha="alt", aktion="neu", datei=i_app, a=21, b=None, text="x"))["ok"], "veralteter Stand abgelehnt")
        r = post("/api/kommentar", dict(basis, aktion="neu", text="Insgesamt gut."))
        ks = {x["text"]: x for x in r["review"]["kommentare"]}
        pruefe(len(ks) == 4 and ks["#1 Missing null check"]["finding"] == "#1", "4 Kommentare, einer aus Agent #1")
        akte = {h["finding"]: h["status"] for h in r["review"]["hinweise"]}
        pruefe(akte["#1"] == "uebernommen" and akte["#5"] == "verworfen" and akte["#4"] == "offen", "Hinweis-Status")
        # Reihenfolge der Box „GitLab-Kommentare“ = Sende-Reihenfolge
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        kid = {x["id"]: x for x in rv["kommentare"]}
        nat = [(kid[i]["datei"] if kid[i]["datei"] is not None else -1, kid[i]["b"] or kid[i]["a"] or 0) for i in rv["reihenfolge"] if i in kid]
        pruefe(nat == sorted(nat) and len(nat) == 4 and set(rv["reihenfolge"]) >= {h["key"] for h in rv["hinweise"] if h["status"] == "offen"},
               "Reihenfolge: nach Datei und Zeile, mit offenen Hinweisen")
        gewuenscht = list(reversed(rv["reihenfolge"]))
        r = post("/api/kommentar", dict(basis, aktion="reihenfolge", ids=gewuenscht))
        pruefe(r["ok"] and r["review"]["reihenfolge"] == gewuenscht, "Reihenfolge: vom Nutzer umsortiert und gespeichert")
        pruefe(not post("/api/kommentar", dict(basis, aktion="reihenfolge", ids="x"))["ok"], "Reihenfolge: ungültige Liste abgelehnt")
        # Abschließen
        r = post("/api/abschliessen", basis)
        print(r["text"])
        d = drafts()
        pruefe(r["ok"] and len(d) == 4, "4 Draft-Notes angelegt")
        pruefe([x["note"] for x in d] == [kid[i]["text"] for i in gewuenscht if i in kid], "Draft-Notes in der Reihenfolge der Box angelegt")
        pruefe(not any("Was macht Zeile 11" in x["note"] or "Und warum" in x["note"] for x in d),
               "MR-Gespräch: Fragen an den Agenten gehen nicht nach GitLab")
        pos = {x["note"]: x["position"] for x in d}
        pruefe(pos["#1 Missing null check"]["new_line"] == 11 and "old_line" not in pos["#1 Missing null check"]
               and pos["#1 Missing null check"]["head_sha"] == head, "Position #1 (hinzugefügte Zeile: nur neu)")
        pruefe(pos["Warum gelöscht?"].get("old_line") == 21 and "new_line" not in pos["Warum gelöscht?"], "Position gelöschte Zeile")
        pruefe(pos["Insgesamt gut."] is None, "allgemeiner Kommentar ohne Position")
        pruefe(pos["K2 Please rename"]["new_line"] == 50, "außerhalb des Diffs: zuerst mit Position versucht")
        pruefe(not any(l.startswith("POST") and "bulk_publish" in l for l in open(f"{T}/glab/aufrufe.log")), "nichts veröffentlicht")
        # zweites Abschließen: nichts doppelt
        r = post("/api/abschliessen", basis)
        pruefe(r["ok"] and len(drafts()) == 4 and "Nichts zu übertragen" in r["text"], "erneutes Abschließen ohne Duplikate")
        # ändern + löschen → PUT + DELETE
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        ks = {x["text"]: x for x in rv["kommentare"]}
        post("/api/kommentar", dict(basis, aktion="aendern", id=ks["Insgesamt gut."]["id"], text="Insgesamt sehr gut."))
        r = post("/api/kommentar", dict(basis, aktion="loeschen", id=ks["Warum gelöscht?"]["id"]))
        sts = {x["text"]: x["status"] for x in r["review"]["kommentare"]}
        pruefe(sts.get("Insgesamt sehr gut.") == "geaendert" and sts.get("Warum gelöscht?") == "loeschen", "Status geändert/wird gelöscht")
        r = post("/api/abschliessen", basis)
        notes = sorted(x["note"] for x in drafts())
        pruefe(r["ok"] and len(notes) == 3 and "Insgesamt sehr gut." in notes and "Warum gelöscht?" not in notes, "PUT und DELETE in GitLab")
        # in GitLab veröffentlicht (Draft weg, Kommentar da) → nicht erneut senden
        json.dump([{"id": 900, "body": "Insgesamt sehr gut.", "author": {"id": 1}, "system": False}], open(f"{T}/glab/notes.json", "w"))
        json.dump([x for x in drafts() if x["note"] != "Insgesamt sehr gut."], open(f"{T}/glab/drafts.json", "w"))
        r = post("/api/abschliessen", basis)
        pruefe(len(drafts()) == 2 and "schon veröffentlicht" in r["text"], "veröffentlichte Entwürfe werden nicht doppelt angelegt")
        # Abbruch zwischen Anlegen in GitLab und Speichern: beim nächsten Abschließen übernehmen, nicht doppelt anlegen
        rpd = f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'
        zst = json.load(open(rpd))
        kd = next(x for x in zst["kommentare"] if x.get("gitlab_id") and not x.get("gitlab_weg") and x.get("nachrichten") is None)
        gid = kd["gitlab_id"]
        for f in ("gitlab_id", "gitlab_text", "gitlab_art"):
            kd.pop(f, None)
        json.dump(zst, open(rpd, "w"))
        n_vor = len(drafts())
        r = post("/api/abschliessen", basis)
        pruefe(r["ok"] and len(drafts()) == n_vor and "nicht doppelt" in r["text"]
               and next(x for x in json.load(open(rpd))["kommentare"] if x["id"] == kd["id"])["gitlab_id"] == gid,
               "Entwurf schon in GitLab, aber nicht gemerkt: übernommen statt doppelt angelegt")
        # Log der Anfragen an die Quellen
        logs = glob.glob(f"{T}/cache/merge-train/aussen-*.log")
        quellen_log = open(logs[0], encoding="utf-8").read() if logs else ""
        pruefe(len(logs) == 1 and " gitlab " in quellen_log and "POST /api/abschliessen" in quellen_log and "draft_notes" in quellen_log
               and " git " in quellen_log and "git cat-file --batch" in quellen_log, "Log: GitLab- und git-Anfragen mit Anlass")
        alt = f"{T}/cache/merge-train/aussen-2000-01-01.log"
        open(alt, "w").write("alt\n")
        open(f"{T}/cache/merge-train/aussen-2999-01-01.log", "w").write("")  # Zukunft bleibt
        sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=ENV, check=False)  # neuer Prozess: räumt beim ersten Eintrag auf
        heute = open(logs[0], encoding="utf-8").read()
        pruefe(not os.path.exists(alt) and os.path.exists(f"{T}/cache/merge-train/aussen-2999-01-01.log")
               and "cli agent feedback" in heute, "Log: ältere Dateien als log_tage weg, CLI mit Anlass")
        # in GitLab verworfen (Draft weg, kein Kommentar) → „↻ MR-Daten“ macht sie wieder lokal, Abschließen sendet neu
        weg = drafts()[0]["note"]
        json.dump(drafts()[1:], open(f"{T}/glab/drafts.json", "w"))
        r = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        pruefe(r["ok"] and "1 Entwurf/Entwürfe in GitLab verworfen" in r["text"]
               and next(x for x in rv["kommentare"] if x["text"] == weg or weg.endswith(x["text"]))["status"] == "neu",
               "verworfener Entwurf: MR-Daten macht ihn wieder lokal (staged)")
        r = post("/api/abschliessen", basis)
        pruefe(r["ok"] and len(drafts()) == 2 and any(x["note"] == weg for x in drafts()), "verworfener Entwurf wird neu gesendet")
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        pruefe(any(x["text"] == "Insgesamt sehr gut." and x["status"] == "weg" for x in rv["kommentare"])
               or any(x["text"] == "Insgesamt sehr gut." and x["kommentar"] for x in rv["diskussionen"]),
               "veröffentlichter bleibt sent (bzw. steht als GitLab-Thread)")
        # Antwort in GitLab, Diskussion erledigt → „↻ MR-Daten“ zeigt beides am veröffentlichten Kommentar
        json.dump([{"id": 900, "body": "Insgesamt sehr gut.", "author": {"id": 1}, "system": False, "resolvable": True,
                    "resolved": True, "resolved_by": {"name": "Autorin"}}], open(f"{T}/glab/notes.json", "w"))
        json.dump({"d900": [{"id": 901, "body": "changed this line", "author": {"id": 2}, "system": True},
                            {"id": 902, "body": "Danke, erledigt", "author": {"id": 2, "name": "Autorin"}, "system": False,
                             "created_at": "2026-11-11T08:00:00Z", "resolvable": True, "resolved": True}]},
                  open(f"{T}/glab/discussions.json", "w"))
        r = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        gl = next((x for x in rv["diskussionen"] if x["text"] == "Insgesamt sehr gut."), {})
        pruefe(r["ok"] and "1 neue Antwort(en)" in r["text"] and "1 in GitLab erledigt" in r["text"]
               and not any(x["text"] == "Insgesamt sehr gut." for x in rv["kommentare"])
               and [(m["von"], m["text"]) for m in gl.get("nachrichten", [])] == [("ich", "Insgesamt sehr gut."), ("andere", "Danke, erledigt")]
               and gl.get("stand") == "erledigt" and gl.get("wer") == "extern" and (gl.get("erledigt") or {}).get("wer") == "Autorin"
               and gl.get("url", "").endswith("#note_900"),
               "MR-Daten: veröffentlichter Kommentar als GitLab-Thread mit Antworten und Erledigt-Status")
        # Diskussion eines anderen (z. B. Reviewer im eigenen MR): auf der Seite an der Zeile, im Zug „● 1 dran“
        notes = json.load(open(f"{T}/glab/notes.json"))
        notes.append({"id": 950, "body": "Warum so?", "author": {"id": 2, "name": "Reviewerin"}, "system": False,
                      "resolvable": True, "resolved": False, "position": {"new_path": "App.cs", "new_line": 11}})
        json.dump(notes, open(f"{T}/glab/notes.json", "w"))
        r = post("/api/gitlab", dict(basis, aktion="mrliste", warten=1))
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        fremd = [d for d in rv.get("diskussionen", []) if d["text"] == "Warum so?"]
        zw = next(w for w in json.loads(get("/api/zug"))["wagen"] if w["p"] == BR1)
        pruefe(r["ok"] and fremd and fremd[0]["b"] == 11 and fremd[0]["nachrichten"][0]["wer"] == "Reviewerin"
               and fremd[0]["nachrichten"][0]["von"] == "andere" and fremd[0]["stand"] == "dran" and fremd[0]["wer"] == "extern"
               and zw["marke"] == "● 1 dran" and zw["status"] == "offen" and "Reviewer, Autor" in zw["titel"],
               "MRs: holt Diskussionen; fremde an der Zeile, im Zug „● 1 dran“, Rollen im Titel")
        # Antwort auf die Diskussion: sofort → gleich veröffentlicht; sonst lokaler Entwurf → Abschließen als Draft-Antwort
        r = post("/api/kommentar", dict(basis, aktion="antworten", diskussion="d950", text="Darum.", sofort=1))
        fremd = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and [m["text"] for m in fremd["nachrichten"]] == ["Warum so?", "Darum."] and fremd["stand"] == "wartet"
               and "Darum." in [x["body"] for x in json.load(open(f"{T}/glab/discussions.json"))["d950"]]
               and not any(k.get("antwort_auf") for k in r["review"]["kommentare"]),
               "Antwort mit sofort senden: gleich in GitLab, kein Entwurf")
        r = post("/api/kommentar", dict(basis, aktion="antworten", diskussion="d950", text="Noch was."))
        ent = [k for k in r["review"]["kommentare"] if k.get("antwort_auf") == "d950"]
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and len(ent) == 1 and ent[0]["status"] == "neu" and r["review"]["ausstehend"] == 1
               and faden["stand"] == "entwurf" and faden["wer"] == "du" and faden["nachrichten"][-1] == dict(faden["nachrichten"][-1], von="ich", gesendet=None, stufe="neu"),
               "Antwort ohne sofort: lokaler Entwurf (staged)")
        r = post("/api/abschliessen", basis)
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and any(x.get("in_reply_to_discussion_id") == "d950" and x["note"] == "Noch was." for x in drafts())
               and faden["stand"] == "gitlab_entwurf" and r["review"]["in_gitlab"] >= 1,
               "Abschließen: Antwort als Draft-Note in der Diskussion (Stand: Entwurf in GitLab)")
        # Antwortentwurf vom Agenten: agent kommentar <Diskussions-id> → draft mit reply_to, „übernehmen“ → Antwort (staged)
        jsons = {p: open(p, encoding="utf-8").read() for p in glob.glob(f"{REPO}/tasks/*.json")}
        r = sh(sys.executable, SKRIPT, "agent", "kommentar", "d950", "Weil es schnell ist.", "--als", "Claude", env=ENV, check=False)
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        aw = [h for h in rv["hinweise"] if (h.get("extra") or {}).get("reply_to") == "d950"]
        pruefe(r.returncode == 0 and "Antwortentwurf" in r.stdout and len(aw) == 1 and aw[0]["status"] == "offen"
               and aw[0]["text"] == "Weil es schnell ist." and aw[0]["b"] == 11 and f'h:{aw[0]["key"]}' in r.stdout,
               f"agent kommentar <Diskussions-id>: Antwortentwurf als draft an der Zeile der Diskussion – {r.stdout} {r.stderr}")
        r = sh(sys.executable, SKRIPT, "agent", "kommentar", "h:" + (aw[0]["key"] if aw else "x"), "Weil es schneller ist.",
               "--als", "Claude", env=ENV, check=False)
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        aw = [h for h in rv["hinweise"] if (h.get("extra") or {}).get("reply_to") == "d950"]
        pruefe(r.returncode == 0 and len(aw) == 1 and aw[0]["text"] == "Weil es schneller ist." and f'h:{aw[0]["key"]}' in r.stdout
               and all(open(p, encoding="utf-8").read() == t for p, t in jsons.items()),
               f"Antwortentwurf: per h:<key> änderbar, key bleibt, steht in der Akte statt in der Review-JSON – {r.stdout} {r.stderr}")
        r = post("/api/kommentar", dict(basis, aktion="neu", hinweis=aw and aw[0]["key"]))
        ent = [x for x in r["review"]["kommentare"] if x.get("antwort_auf") == "d950" and x["text"] == "Weil es schneller ist."]
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and len(ent) == 1 and faden["nachrichten"][-1]["text"] == "Weil es schneller ist."
               and faden["nachrichten"][-1].get("stufe") == "neu",
               "Antwortentwurf übernehmen: wird Antwort in der Diskussion (staged), kein neuer Kommentar")
        pruefe(not any(h["text"] == "Weil es schneller ist." for h in r["review"]["hinweise"]),
               "Antwortentwurf übernehmen: der Entwurf verschwindet (keine Leiche als „übernommen“)")
        # Frage zu einer fremden Diskussion („💬 an Agent“, zu d:<id>): an deren Zeile, feedback zeigt den Verlauf als
        # Ziel, agent kommentar <Faden-id> legt einen Antwortentwurf an und erledigt den Faden
        r = post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", zu="d:d950", text="Hat sie recht?"))
        fd = next((x for x in r["review"]["faeden"] if x.get("zu") == "d:d950"), None) if r["ok"] else None
        pruefe(fd and fd["path"] == "App.cs" and fd["b"] == 11 and not any(x["text"] == "Hat sie recht?" for x in r["review"]["kommentare"]),
               f"Faden an fremder Diskussion: an deren Zeile, kein Review-Kommentar – {r.get('text')}")
        pruefe(not post("/api/kommentar", dict(basis, gespraech=1, aktion="neu", zu="d:gibtsnicht", text="x"))["ok"],
               "Faden an fremder Diskussion: unbekannte Diskussion abgelehnt")
        post("/api/gespraech", dict(basis, aktion="senden"))
        r = sh(sys.executable, SKRIPT, "agent", "feedback", mr, env=ENV, check=False)
        block = r.stdout.split(f'[{fd["id"]}]')[1].split("── [")[0] if fd and f'[{fd["id"]}]' in r.stdout else ""
        pruefe("HÄNGT AN GitLab-Diskussion d950" in block and "Reviewerin: Warum so?" in block
               and "einer GitLab-Diskussion" in r.stdout, f"Faden an fremder Diskussion: feedback zeigt sie als Ziel – {block or r.stdout}")
        r = sh(sys.executable, SKRIPT, "agent", "kommentar", fd["id"] if fd else "x", "Yes, fair point.", "--als", "Claude",
               env=ENV, check=False)
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        h = next((h for h in rv["hinweise"] if h["text"] == "Yes, fair point."), None)
        fd2 = next((x for x in rv["faeden"] if fd and x["id"] == fd["id"]), {})
        pruefe(r.returncode == 0 and h and (h.get("extra") or {}).get("reply_to") == "d950" and fd2.get("zu") == "h:" + h["key"]
               and fd2.get("status") == "erledigt",
               f"Faden an fremder Diskussion: agent kommentar <Faden-id> → Antwortentwurf, Faden erledigt – {r.stdout} {r.stderr}")
        post("/api/kommentar", dict(basis, aktion="loeschen", id=ent[0]["id"])) if ent else None
        r = post("/api/kommentar", dict(basis, aktion="erledigen", diskussion="d950"))
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        # Stand bleibt gitlab_entwurf: die Antwort „Noch was.“ liegt noch als Entwurf in GitLab, das geht vor
        pruefe(r["ok"] and faden["erledigt"]["von"] == "ich" and faden["stand"] == "gitlab_entwurf",
               "✓ erledigt: Diskussion gleich in GitLab aufgelöst, von mir")
        r = post("/api/kommentar", dict(basis, aktion="wiedereroeffnen", diskussion="d950"))
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and not faden["erledigt"] and faden["stand"] != "erledigt", "wieder öffnen: in GitLab wieder offen")
        aufgeloest = lambda: json.load(open(f"{T}/glab/resolved.json")).get("d950")
        r = post("/api/kommentar", dict(basis, aktion="abhaken", diskussion="d950"))
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and faden["abgehakt"] and not faden["erledigt"] and not aufgeloest(),
               "☑ abwarten: nur in merge-train, in GitLab offen")
        r = post("/api/kommentar", dict(basis, aktion="aufhaken", diskussion="d950"))
        faden = next(d for d in r["review"]["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and not faden["abgehakt"], "↺ doch dran: Abwarten zurückgenommen")
        # andere Abrufzeit der MR-Daten (wie ein späterer Klick auf „↻ MR-Daten“): Seite nicht neu bauen
        rp0 = f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'
        get(f"/mr/{mr}"); vor = json.load(open(rp0))["struktur"]
        zst = json.load(open(rp0)); zst["meta"]["_zeit"] = "01.01. 00:00"; json.dump(zst, open(rp0, "w"))
        get(f"/mr/{mr}")
        pruefe(json.load(open(rp0))["struktur"] == vor, "MR-Daten: andere Abrufzeit baut die Seite nicht neu")
        ss = json.loads(get(f"/api/stand?mr={mr}&k={k}")).get("server") or {}
        eigen = subprocess.run(["git", "-C", os.path.join(HIER, ".."), "log", "-1", "--format=%h"], capture_output=True, text=True).stdout.strip()
        pruefe(ss.get("zeit") and ss.get("commit") == eigen, "HUD: Stand von merge-train (letzter Commit des Repos, Zeit)")
        sv = json.loads(get(f"/api/stand?mr={mr}&k={k}")).get("version")
        pruefe(sv and f'"version": "{sv}"' in get(f"/mr/{mr}"), "Version des Servers in /api/stand und auf der Seite (neuer Server → Seite lädt neu)")
        r1 = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        r2 = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        pruefe(r1["ok"] and r2["ok"] and r2["neu_laden"] is False, "MR-Daten unverändert: Seite muss nicht neu laden")
        zst = json.load(open(rp0)); zst["meta"]["title"] = "Alter Titel"; json.dump(zst, open(rp0, "w"))
        get(f"/mr/{mr}")
        r = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        pruefe(r["ok"] and r["neu_laden"] is True and "Alter Titel" not in get(f"/mr/{mr}"), "MR-Daten geändert (Titel): Seite lädt neu")
        # früher als „weg“ markiert, aber gar nicht veröffentlicht (altes Verhalten) → MR-Daten holt ihn zurück
        rp = f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'
        zst = json.load(open(rp))
        alt = next(x for x in zst["kommentare"] if x.get("gitlab_id") and x.get("nachrichten") is None and x["text"] != "Insgesamt sehr gut.")
        alt["gitlab_weg"] = True
        json.dump(zst, open(rp, "w"))
        json.dump([x for x in drafts() if x["id"] != alt["gitlab_id"]], open(f"{T}/glab/drafts.json", "w"))
        r = post("/api/gitlab", dict(basis, aktion="mrdaten"))
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        pruefe(r["ok"] and next(x for x in rv["kommentare"] if x["id"] == alt["id"])["status"] == "neu"
               and any(x["text"] == "Insgesamt sehr gut." and x["kommentar"] for x in rv["diskussionen"]),
               "fälschlich als veröffentlicht markiert: MR-Daten macht ihn wieder lokal, echter bleibt sent")
        # Fallback: GitLab lehnt Position ab → allgemeiner Kommentar mit Link
        os.environ["FAKE_GLAB_FEHLER_POSITION"] = "1"
        server_stop(srv, log, "gitlab")
        srv, log = server_starten(dict(ENV, FAKE_GLAB_FEHLER_POSITION="1"), PORT, name="gitlab-fehler")
        post("/api/kommentar", dict(basis, aktion="neu", hinweis=hs["#4"]["key"]))
        r = post("/api/abschliessen", basis)
        neu = [x for x in drafts() if "#4" in x["note"]]
        pruefe(r["ok"] and neu and neu[0]["position"] is None and "seite.html:2" in neu[0]["note"]
               and "/-/blob/" in neu[0]["note"], "abgelehnte Position → allgemeiner Kommentar mit Link")
        # Commit-Ansichten: zweiter Commit verschiebt App.cs um eine Zeile und ändert Neu.cs
        c1 = head
        app = open(f"{REPO}/App.cs").read().split("\n")
        app.insert(3, "    // eingefügt")
        open(f"{REPO}/App.cs", "w").write("\n".join(app))
        open(f"{REPO}/Neu.cs", "w").write("// neu\nclass Neu { void Bar(int y) {} }\n")
        sh("git", "-C", REPO, "commit", "-qam", "Zweiter Schritt")
        c2 = sh("git", "-C", REPO, "rev-parse", "HEAD").stdout.strip()
        seite = get(f"/mr/{mr}")
        pruefe(f"?commit={c1}" in seite and f"?seit={c1}" in seite and f"?commit={c2}" in seite
               and f"?seit={c2}" not in seite, "Commit-Liste: „nur dieser“ je Commit, „seit diesem“ außer beim letzten")
        basis2 = dict(basis, sha=c2)
        ca = f"commit:{c1}"
        s1 = get(f"/mr/{mr}?commit={c1}")
        pruefe('id="ansicht"' in s1 and "nur lesen" in s1 and '"lesen": true' in s1, "Einzel-Commit-Seite: Band, nur lesen")
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}&ansicht={ca}"))
        hs = {h["finding"]: h for h in rv["hinweise"]}
        pruefe(hs["#1"]["b"] == 11 and hs["#1"]["mr_b"] == 12 and hs["#1"]["im_diff"] and hs["#1"]["lesen"] and not hs["#1"]["unter"],
               "Commit-Ansicht: #1 von MR-Zeile 12 auf Zeile 11 nach dem Commit zurückgerechnet")
        pruefe(hs["#5"]["b"] is None and "nach diesem Commit noch geändert" in hs["#5"]["unter"],
               "Commit-Ansicht: später geänderte Zeile steht unter dem Dateinamen")
        pruefe(hs["K2"]["b"] == 50 and "außerhalb der Änderungen dieses Commits" in hs["K2"]["unter"], "Commit-Ansicht: Zeile außerhalb mit Hinweis")
        pruefe(all(x["lesen"] for x in rv["kommentare"] + rv["hinweise"]), "Commit-Ansicht: alles nur lesen")
        z1 = json.loads(get(f"/api/zeilen?mr={mr}&k={k}&pfad=App.cs&von=1&bis=99&ansicht={ca}"))
        z2 = json.loads(get(f"/api/zeilen?mr={mr}&k={k}&pfad=App.cs&von=1&bis=99"))
        pruefe(z1["n"] == 61 and z2["n"] == 62, "Kontext in der Commit-Ansicht aus dem Commit-Stand, Popup aus dem MR-Stand")
        pruefe(not post("/api/kommentar", dict(basis2, ansicht=ca, aktion="neu", text="x"))["ok"]
               and not post("/api/hinweis", dict(basis2, ansicht=ca, aktion="verwerfen", key=hs["#4"]["key"]))["ok"]
               and not post("/api/abschliessen", dict(basis2, ansicht=ca))["ok"], "Commit-Ansicht: Schreiben abgelehnt")
        sa = f"seit:{c1}"
        s2 = get(f"/mr/{mr}?seit={c1}")
        pruefe('id="ansicht"' in s2 and "Änderungen seit" in s2 and '"lesen": false' in s2, "Seit-Seite")
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}&ansicht={sa}"))
        hs = {h["finding"]: h for h in rv["hinweise"]}
        pruefe(hs["#1"]["b"] == 12 and not hs["#1"]["lesen"] and "außerhalb der Änderungen" in hs["#1"]["unter"],
               "Seit-Ansicht: #1 an MR-Zeile 12, änderbar")
        pruefe("#4" not in hs and rv["ausserhalb"] >= 1, "Seit-Ansicht: seite.html nicht geändert → nur gezählt")
        st2 = json.load(open(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))
        sv = json.load(open(next(p[:-5] + ".json" for p in [os.path.join(f"{T}/cache/merge-train/zweige", f) for f in os.listdir(f"{T}/cache/merge-train/zweige")]
                                 if f"-seit{c1[:12]}-" in p and p.endswith(".html"))))
        i_v = next(i for i, f in enumerate(sv["dateien"]) if f["neu"] == "App.cs")
        r = post("/api/kommentar", dict(basis2, ansicht=sa, aktion="neu", datei=i_v, a=None, b=4, text="Eingefügt?"))
        kn = r["ok"] and next(x for x in json.load(open(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))["kommentare"] if x.get("text") == "Eingefügt?")
        pruefe(kn and kn["b"] == 4 and kn["a"] is None, "Seit-Ansicht: Kommentar wird auf die MR-Zeile (neu 4, im MR hinzugefügt) gelegt")
        pruefe(not post("/api/kommentar", dict(basis2, ansicht=sa, aktion="neu", datei=i_v, a=3, b=None, text="x"))["ok"],
               "Seit-Ansicht: alte Seite nicht kommentierbar")
        pruefe(st2["struktur"] == json.load(open(f'{T}/data/merge-train/zweige/gruppe%2Fdemo/feature.json'))["struktur"]
               and "-seit" not in st2["struktur"] and "-commit" not in st2["struktur"], "Ansichten ändern die Struktur des MR nicht")
        # RD2: ein Commit, der vom Branch-Kopf aus erreichbar ist, ist auch außerhalb des Bereichs eine
        # commit:-Ansicht (nur lesen); abgelehnt wird, was nicht erreichbar ist (fremd: Geschwister-Zweig) oder ungültig
        baum = sh("git", "-C", REPO, "rev-parse", "main^{tree}").stdout.strip()
        fremd = sh("git", "-C", REPO, "commit-tree", baum, "-p", start, "-m", "fremd").stdout.strip()
        pruefe("gehört nicht zu diesem MR" in get(f"/mr/{mr}?commit={fremd}") and "ungültig" in get(f"/mr/{mr}?seit=xyz"),
               "nicht erreichbarer Commit / ungültige sha abgelehnt")
        s_ae = get(f"/mr/{mr}?commit={start}")
        pruefe("außerhalb des Review-Bereichs" in s_ae and "nur lesen" in s_ae and "„Start" in s_ae,
               "erreichbarer Commit außerhalb des Bereichs (main): nur lesen – „Start")
        # „direkt veröffentlichen“: anlegen, dann alle Entwürfe veröffentlichen (bulk_publish), Diskussionen gleich holen
        r = post("/api/abschliessen", dict(basis2, direkt=1))
        rv = json.loads(get(f"/api/review?mr={mr}&k={k}"))
        d950 = next(d for d in rv["diskussionen"] if d["diskussion"] == "d950")
        pruefe(r["ok"] and r["text"].startswith("In GitLab veröffentlicht") and not drafts() and rv["in_gitlab"] == 0
               and any("bulk_publish" in z for z in open(f"{T}/glab/aufrufe.log"))
               and not any(x["stand"] in ("entwurf", "gitlab_entwurf") for x in rv["kommentare"])
               and any("Eingefügt?" in x["text"] for x in rv["diskussionen"])
               and d950["stand"] == "wartet" and d950["nachrichten"][-1]["text"] == "Noch was.",
               "direkt veröffentlichen: alles in GitLab veröffentlicht und gleich als Diskussionen geholt")
        # Urteil: genehmigen geht ohne Kommentare, ein zweites Mal meldet GitLab einen Fehler; ändern lassen per GraphQL
        r = post("/api/abschliessen", dict(basis2, direkt=1, urteil="genehmigen"))
        urteile = lambda: json.load(open(f"{T}/glab/urteile.json"))
        pruefe(r["ok"] and r["text"].startswith("In GitLab genehmigt") and urteile() == ["genehmigt"]
               and not any("bulk_publish" in z for z in open(f"{T}/glab/aufrufe.log").readlines()[-3:]),
               "Genehmigen ohne Kommentare: approve, kein bulk_publish")
        r = post("/api/abschliessen", dict(basis2, direkt=1, urteil="genehmigen"))
        pruefe(r["ok"] and r["text"].startswith("In GitLab genehmigt"), "zweites Genehmigen: GitLab lehnt ab, ist aber schon genehmigt")
        eof = lambda n: json.dump(n, open(f"{T}/glab/approve_eof.json", "w"))
        json.dump([], open(f"{T}/glab/urteile.json", "w")); eof(1)
        r = post("/api/abschliessen", dict(basis2, direkt=1, urteil="genehmigen"))
        pruefe(r["ok"] and urteile() == ["genehmigt"], "Genehmigen bricht mit EOF ab: einmal neu versucht")
        json.dump([], open(f"{T}/glab/urteile.json", "w")); eof(2)
        r = post("/api/abschliessen", dict(basis2, direkt=1, urteil="genehmigen"))
        pruefe(not r["ok"] and not r["text"].startswith("Fehler") and "Genehmigen fehlgeschlagen" in r["text"]
               and "noch einmal" in r["text"] and urteile() == [], "Genehmigen scheitert zweimal: nur das Urteil als Fehler gemeldet")
        r = post("/api/abschliessen", dict(basis2, direkt=1, urteil="aendern"))
        pruefe(r["ok"] and r["text"].startswith("In GitLab Änderungen angefordert") and urteile()[-1] == "aendern",
               "Ändern lassen: GraphQL mergeRequestRequestChanges")
        pruefe(not post("/api/abschliessen", dict(basis2, urteil="weg"))["ok"], "unbekanntes Urteil abgelehnt")
        # Übersicht, Zug, lokal=false
        start = get("/")
        pruefe("Güterbahnhof" in start and "Demo-Änderung" not in start, "Startseite ohne MR-Liste (lokal = false)")
        pruefe(start.find("<head>") <= start.find("window.ruhigSetzen") < start.find("</head>"),
               "Die Startseite trägt das Kopf-Skript „weniger Bewegung“ (QR6) im <head> – vor dem ersten Malen")
        post("/api/gitlab", dict(k=k, aktion="mrliste", warten=1))
        r = post("/api/gitlab", dict(k=k, aktion="mrliste", warten=1))
        pruefe(r["ok"] and "1 unverändert" in r["text"] and "!1" not in r["text"],
               "↻ MRs: unveränderter MR (updated_at wie beim letzten Holen) wird nicht neu geholt – " + r.get("text", ""))
        os.utime(f"{T}/glab/notes.json")  # neuer Kommentar in GitLab: updated_at wächst
        nr = json.loads(get("/api/hud"))["zug"]
        r = post("/api/gitlab", dict(k=k, aktion="mrliste"))
        z = json.loads(get("/api/zug?akt=" + mr))
        pruefe(r["ok"] and "kommen nach" in r["text"] and any(w["name"].startswith("!1 demo") and "Demo-Änderung" in w["titel"]
                                                              for w in z["wagen"]) and z["zeit"],
               "Güterbahnhof holt die MR-Liste und antwortet gleich, der Zug kommt danach aus dem Cache – " + r.get("text", ""))
        for _ in range(100):  # Details im Hintergrund
            if not json.loads(get("/api/zug"))["details"]:
                break
            time.sleep(0.1)
        pruefe(not json.loads(get("/api/zug"))["details"] and json.loads(get("/api/hud"))["zug"] != nr,
               "↻ MRs: Details im Hintergrund fertig, zug_nr gewachsen (offene Seiten ziehen den Zug nach)")
        pruefe(post("/api/gitlab", dict(k=k, aktion="mrdaten", mr=mr))["ok"], "Güterbahnhof holt MR-Daten")
        # Draft-MR als bereit markieren: Knopf nur beim eigenen MR, nimmt das Präfix aus dem Titel
        liste_pfad, mr1 = f"{T}/cache/merge-train/mrliste.json", f"{T}/glab/mr1.json"
        liste_alt = open(liste_pfad).read()
        json.dump({"title": "Draft: Demo-Änderung"}, open(mr1, "w"))
        try:
            post("/api/gitlab", dict(k=k, aktion="mrdaten", mr=mr))
            seite = get("/mr/gitlab.example.com/gruppe/demo/1")
            pruefe(">Draft</span>" in seite and 'data-g="bereit"' not in seite, "Draft-MR: Badge, fremder MR ohne Knopf")
            pruefe(not post("/api/gitlab", dict(k=k, aktion="bereit", mr=mr)).get("ok")
                   and json.load(open(mr1))["title"] == "Draft: Demo-Änderung", "bereit: fremder MR abgelehnt")
            liste = json.loads(liste_alt)
            for it in liste["items"]:
                it["rollen"] = ["author"]
            json.dump(liste, open(liste_pfad, "w"))
            post("/api/gitlab", dict(k=k, aktion="mrdaten", mr=mr))
            pruefe('data-g="bereit"' in get("/mr/gitlab.example.com/gruppe/demo/1"), "eigener Draft-MR: Knopf am Badge")
            r = post("/api/gitlab", dict(k=k, aktion="bereit", mr=mr))
            seite = get("/mr/gitlab.example.com/gruppe/demo/1")
            pruefe(r["ok"] and r["neu_laden"] and "als bereit markiert" in r["text"]
                   and json.load(open(mr1))["title"] == "Demo-Änderung" and ">Draft</span>" not in seite
                   and 'data-g="bereit"' not in seite, f"bereit: Präfix weg, Seite ohne Badge ({r.get('text')})")
        finally:
            open(liste_pfad, "w").write(liste_alt)
            os.remove(mr1)
            post("/api/gitlab", dict(k=k, aktion="mrdaten", mr=mr))
        pruefe(not post("/api/gitlab", dict(k="falsch", aktion="mrliste"))["ok"], "Güterbahnhof braucht Schlüssel")
        # merge-train zeigen bei offener Seite: die Seite wechselt (geh), kein neuer Tab
        ziel = "/b/" + BR1
        pruefe(post("/api/zeigen", dict(k=k, pfad=ziel)) == {"ok": True, "offen": False}, "zeigen ohne offene Seite: Browser öffnen")
        pruefe(json.loads(get("/api/hud"))["geh"] is None, "zeigen: Abfrage ohne sichtbar zählt nicht als Seite")
        get("/api/hud?sichtbar=0")
        antwort = {}
        t = threading.Thread(target=lambda: antwort.update(post("/api/zeigen", dict(k=k, pfad=ziel))))
        t.start()
        time.sleep(0.3)
        sichtbar = json.loads(get("/api/hud?sichtbar=1"))["geh"]
        t.join(15)
        pruefe(sichtbar == ziel and antwort.get("offen") is True and json.loads(get("/api/hud?sichtbar=1"))["geh"] is None,
               f"zeigen bei offener Seite: die sichtbare holt das Ziel einmal, kein neuer Tab – {sichtbar} {antwort}")
        fremd = post("/api/zeigen", dict(k=k, pfad="//example.com/x"))
        pruefe(fremd.get("ok") is False and "nur ein Pfad" in fremd.get("text", ""), f"zeigen: nur Pfade dieses Servers – {fremd}")
        r = sh(sys.executable, SKRIPT, "irgendwas", check=False)
        pruefe(r.returncode and "abgeschaltet" in r.stderr, "lokaler Modus abgeschaltet")
        r = sh(sys.executable, SKRIPT, "--projekte", check=False)
        pruefe(r.stdout == "", "keine lokalen Projekte für die Vervollständigung")
        # Altformat (nur Array)
        alt = f"{T}/alt.json"
        json.dump([{"path": "Neu.cs", "needle": "class Neu", "text": "#9 Old format"}], open(alt, "w"))
        r = sh(sys.executable, SKRIPT, "agent", "pruefen", alt, "--mr", "https://gitlab.example.com/gruppe/demo/-/merge_requests/1", check=False)
        pruefe(r.returncode == 0 and "#9" in r.stdout and "Neu.cs:2" in r.stdout, "Altformat und --mr")
    finally:
        server_stop(srv, log, "gitlab")

def plugin_test():
    """Vertrag der Plugin-Schnittstelle (docs/plugin-schnittstelle.md) mit tests/plugin_beispiel/, als plugins/beispiel/
    in eine Kopie von src/ gelegt: Quelle, Art, Schicht, Frachtbrief, Route, Knopf, JS/CSS und jeder Hook einmal; dazu
    ein Plugin mit anderer Schnittstelle und eines, das es nicht gibt (nicht geladen, Grund im HUD, Server läuft)."""
    src, w = f"{T}/plugin/src", f"{T}/plugin/repo"
    shutil.copytree(os.path.join(HIER, "..", "src"), src, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(HIER, "plugin_beispiel"), f"{src}/merge_train/plugins/beispiel")
    os.makedirs(f"{src}/merge_train/plugins/kaputt")
    open(f"{src}/merge_train/plugins/kaputt/__init__.py", "w").write(
        "from ...server import Antwort, route\nfrom .. import Plugin\n"
        "@route('GET', 'kaputt', mit_schluessel=False)\ndef kaputt(anfrage):\n    return Antwort(200, 'da')\n"
        "PLUGIN = Plugin(name='kaputt', titel='kaputt', braucht=(9, 0))\n")
    os.makedirs(w)
    g = lambda *a: sh("git", "-C", w, *a).stdout.strip()
    g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    datei = f"{w}/skript.sh"
    open(datei, "w").write("".join(f"echo {i}\n" for i in range(1, 31)))
    g("add", "-A"); g("commit", "-qm", "Start")
    c1 = g("rev-parse", "HEAD")
    open(datei, "w").write("".join(f"echo {i * 2 if i == 15 else i}\n" for i in range(1, 31)))
    g("commit", "-qam", "Fünfzehn doppelt")
    c2 = g("rev-parse", "HEAD")
    liste = f"{T}/plugin/eintraege.json"
    json.dump([{"name": "eins", "repo": w, "basis": c1, "stand": c2}], open(liste, "w"))
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/plugin.toml", XDG_CACHE_HOME=f"{T}/cache-plugin")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(
        f'lokal = false\ngitlab = false\nplugins = ["beispiel", "kaputt", "fehlt"]\nport = {port}\nbrowser = "true"\n'
        f'[beispiel]\ndatei = "{liste}"\n')
    srv, log = server_starten(env, port, skript=src, name="plugin")
    try:
        def hol(p):
            try:
                return urllib.request.urlopen(f"http://127.0.0.1:{port}{p}", timeout=60).read().decode()
            except urllib.error.HTTPError as e:
                return f"HTTP {e.code}: " + e.read().decode()
        def post_p(pfad, d):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{pfad}", json.dumps(d).encode(),
                                         {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
            with urllib.request.urlopen(req, timeout=60) as rr:
                return json.loads(rr.read())
        hud = json.loads(hol("/api/hud"))
        gruende = " ".join(hud["server"].get("plugins") or [])
        pruefe("kaputt" in gruende and "9.0" in gruende and "fehlt" in gruende and "beispiel" not in gruende,
               "Plugin: andere Schnittstelle und fehlender Ordner nicht geladen, Grund im HUD – " + gruende)
        pruefe(hol("/kaputt").startswith("HTTP 404"), "Plugin: Routen eines nicht geladenen Plugins gibt es nicht")
        zug = json.loads(hol("/zug.js").split("=", 1)[1].rstrip(";"))
        x = next((x for x in zug["wagen"] if x["p"] == "beispiel:eins"), {})
        pruefe(x.get("quelle") == "beispiel" and x.get("datei") == "/beispiel/eins" and x.get("zeile2") == "✉ Brief"
               and x.get("fassung") == c2,
               "Plugin: Quelle bringt ihren Wagen in den Zug, Frachtbrief die Marke, fassung den Stand – " + str(x))
        cli = lambda *a: subprocess.run([sys.executable, src, *a], cwd=w, env=env, capture_output=True, text=True)
        r1, r2, r3 = cli("beispiel:eins", "--nur-datei"), cli("--nur-datei"), cli("beispiel:gibts-nicht/../x", "--nur-datei")
        start = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=60).geturl()
        pruefe(r1.stdout.strip().endswith("/beispiel/eins") and r2.stdout.strip().endswith("/beispiel/eins")
               and start.endswith("/beispiel/eins") and r3.returncode != 0 and "ungültige Kennung" in r3.stderr,
               "Plugin: merge-train <kennung> --nur-datei und ohne Projekt (offene_wagen) zeigen den Plugin-Waggon, „/“ "
               f"leitet dorthin, falsche Kennung scheitert – {r1.stdout!r} {r2.stdout!r} {r2.stderr[-200:]!r} {start} {r3.stderr[-200:]!r}")
        seite = hol("/beispiel/eins")
        pruefe(all(t in seite for t in ('id="beispiel-knopf"', "beispiel-liste", "beispiel-nach", "Brief zu eins",
                                         "getElementById('beispiel-knopf')", ".beispiel-sub"))
               and "Nach neuen Beispielen" not in seite,
               "Plugin: Seite mit Knopf, Plätzen, Frachtbrief, JS und CSS; Änderungen automatisch"
               + seite[:300] * seite.startswith("HTTP"))
        k = open(f"{T}/cache-plugin/merge-train/schluessel").read().strip()
        sk = seiten_schluessel(seite)
        st = json.loads(hol(f"/api/stand?mr=beispiel:eins&k={k}&seite={urllib.parse.quote(sk)}"))
        pruefe(st["zug"] >= 1 and not st["veraltet"], f"Plugin: zug_nr und veraltet (Hooks der Quelle) – {st}")
        logo = hol("/logo/beispiel.svg")
        pruefe(logo.startswith("<svg"), f"Plugin: Schicht lädt, ihr Logo liefert /logo/<name>.svg – {logo[:80]}")
        sc = json.loads(hol(f"/api/beispiel-schicht?mr=beispiel:eins&k={k}&seite={urllib.parse.quote(sk)}"))
        pruefe(sc["an"] and sc["extern"] == {"titel": "Beispiel-Schicht", "logo": "/logo/beispiel.svg"}
               and sc["daten"] == {"hinweis": "Daten zu eins"} and sc["aktion"] == [True, "Aktion erledigt"],
               f"Plugin: Hooks der Schicht aufrufbar (extern, daten, aktion) – {sc}")
        mb = {"mr": "beispiel:eins", "k": k, "sha": c2}
        r = post_p("/api/kommentar", dict(mb, aktion="neu", datei=0, a=None, b=15, text="Warum 30?"))
        fid = r["review"]["faeden"][0]["id"]
        try:
            fehlt = post_p("/api/beispiel", mb)
        except urllib.error.HTTPError as e:
            fehlt = dict(json.loads(e.read()), status=e.code)
        pruefe(fehlt.get("status") == 400 and fehlt.get("ok") is False and fehlt.get("text") == "Text fehlt",
               f"Plugin: Route lehnt ab (abgelehnt), ohne Text – {fehlt}")
        r = post_p("/api/beispiel", dict(mb, text="Knopf gedrückt", seite=sk))
        pruefe(r["ok"] and r["faeden"] == 2 and r["stand"] == c2 and r["bis"] == "claude" and "agent feedback beispiel:eins" in open(env["TODO_LOG"]).read(),
               "Plugin: Knopf (Route mit Waggon, anfrage.daten/seite) legt Faden an und sendet (faden_senden, todo mit Prompt), von_bis – " + str(r))
        agent = lambda *a: subprocess.run([sys.executable, src, "agent", *a], cwd=w, env=env, capture_output=True, text=True)
        r = agent("feedback")
        pruefe(f"[{fid}] skript.sh:15" in r.stdout and "Beispiel eins" in r.stdout and "Knopf gedrückt" in r.stdout,
               "Plugin: agent feedback im Repo findet den Waggon (stand_kurz) – " + (r.stdout + r.stderr)[-300:])
        r = agent("antworten", fid, "Weil.", "-p", "beispiel:eins")
        zug = json.loads(hol("/api/zug"))
        pruefe(r.returncode == 0 and next(x for x in zug["wagen"] if x["p"] == "beispiel:eins").get("gs_neu") == 1,
               "Plugin: Antwort zählt am Wagen – " + r.stderr[-300:])
        # neuer Stand von außen, ohne dass eine Seite lädt: zug_nr (4-s-Abfrage) stößt den Abruf an, die Nummer wächst,
        # die Seite ist veraltet
        alt = open(datei).read()
        open(datei, "w").write("# neu\n" + alt); g("commit", "-qam", "Kopf")
        c3 = g("rev-parse", "HEAD")
        json.dump([{"name": "eins", "repo": w, "basis": c1, "stand": c3}], open(liste, "w"))
        for _ in range(50):
            st2 = json.loads(hol(f"/api/stand?mr=beispiel:eins&k={k}&seite={urllib.parse.quote(sk)}"))
            if st2["zug"] > st["zug"]:
                break
            time.sleep(0.1)
        x2 = next((x for x in json.loads(hol("/api/zug"))["wagen"] if x["p"] == "beispiel:eins"), {})
        pruefe(st2["zug"] > st["zug"] and st2["veraltet"] and x2.get("fassung") == c3,
               f"Plugin: neuer Stand ohne Laden → zug_nr holt im Hintergrund, wächst, Seite veraltet, neue fassung "
               f"(offene Seiten holen den Wagen nach vorn) – {st2} {x2.get('fassung')}")
        hol("/beispiel/eins")  # neu gebaut
        rv = json.loads(hol(f"/api/review?mr=beispiel:eins&k={k}"))
        f1 = next((x for x in rv["faeden"] if x["id"] == fid), {})
        pruefe(f1.get("b") == 16, f"Plugin: neuer Stand, der Faden wandert mit (Zeile {f1.get('b')}, {f1.get('unter')})")
    finally:
        server_stop(srv, log, "plugin")


def logspam_test():
    """LS1: Unter Dauerfehlern füllt der Server-Log sich nicht zu: jeder Fehler höchstens einmal (bzw. wieder
    nach einem Erfolg), abgebrochene Verbindungen ergeben kein Traceback. Kurzer Takt (MT_TAKT_SEKUNDEN), eine
    Seite fragt api/hud (wie der Browser alle 4 s). Lagen: glab fehlt, glab liefert Fehler, keine Plugins,
    herdr nicht erreichbar, Client bricht ab. Gegenprobe: die Bremse aus 7571ff4 entfernen macht Lage 2 rot."""
    # GitLab an, glab fehlt im PATH: an() ist falsch, der Takt überspringt still – das Log bleibt sauber
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/logspam-glab-fehlt.toml",
               XDG_CACHE_HOME=f"{T}/cache-logspam-glab-fehlt", MT_TAKT_SEKUNDEN="1")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(f'lokal = false\ngitlab = true\nglab = "glab"\nport = {port}\n')
    srv, log = server_starten(env, port, name="logspam-glab-fehlt")
    pollen(port, 3)
    server_stop(srv, log, "logspam: glab fehlt im PATH")
    # glab da, liefert Fehler: jeder Takt derselbe Fehler – die Bremse loggt ihn einmal, nicht jeden Takt
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/logspam-fehler.toml",
               XDG_CACHE_HOME=f"{T}/cache-logspam-fehler", MT_TAKT_SEKUNDEN="1",
               FAKE_GLAB_FEHLER='glab: 500 Internal Server Error {"error": "Probe LS1"}')
    open(env["MERGE_TRAIN_CONFIG"], "w").write(
        f'lokal = false\ngitlab = true\nglab = "{sys.executable} {HIER}/fake-glab"\nport = {port}\n')
    srv, log = server_starten(env, port, name="logspam-glab-fehler")
    pollen(port, 4)
    text = server_stop(srv, log, "logspam: glab liefert Fehler")
    anzahl = text.count("MR-Liste nicht geholt")
    pruefe(anzahl == 1, f"logspam: glab liefert Fehler – Fehler einmal geloggt (Bremse), nicht jeder Takt – {anzahl}×")
    # keine Plugins: nichts geladen, Seiten bauen – das Log bleibt ganz sauber (ab GL3d: GitLab-Plugin nicht
    # geladen, alte Schlüssel in der Konfig – dann kommt die Lage „glab fehlt“ dazu, schon abgedeckt unten)
    proj = f"{T}/logspam/proj"
    os.makedirs(proj)
    g = lambda *a: sh("git", "-C", proj, *a).stdout.strip()
    g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    open(f"{proj}/a.py", "w").write("a = 1\n")
    g("add", "-A"); g("commit", "-qm", "Start")
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/logspam-ohne.toml",
               XDG_CACHE_HOME=f"{T}/cache-logspam-ohne", MT_TAKT_SEKUNDEN="1")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(
        f'lokal = true\ngitlab = false\nplugins = []\nprojekte = "{proj}"\nport = {port}\n')
    srv, log = server_starten(env, port, name="logspam-ohne-plugins")
    pollen(port, 3, pfade=("/", "/api/hud?sichtbar=1"))
    server_stop(srv, log, "logspam: keine Plugins")
    # Plugin mit Poll (herdr) nicht erreichbar: hc gibt es, scheitert – der Fehler geht in die Seite, nicht ins Log
    src = f"{T}/logspam/src"
    shutil.copytree(os.path.join(HIER, "..", "src"), src, ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(f"{T}/logspam/bin")
    hc = f"{T}/logspam/bin/hc"
    open(hc, "w").write('#!/bin/sh\necho "hc: keine herdr-App" >&2\nexit 1\n'); os.chmod(hc, 0o755)
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/logspam-herdr.toml",
               XDG_CACHE_HOME=f"{T}/cache-logspam-herdr", MT_TAKT_SEKUNDEN="1",
               PATH=f"{T}/logspam/bin:" + ENV["PATH"])
    open(env["MERGE_TRAIN_CONFIG"], "w").write(f'lokal = false\ngitlab = false\nplugins = ["herdr"]\nport = {port}\n')
    srv, log = server_starten(env, port, skript=src, name="logspam-herdr")
    pollen(port, 3, pfade=("/herdr", "/api/herdr/wagen", "/api/hud?sichtbar=1"))
    server_stop(srv, log, "logspam: herdr nicht erreichbar")
    # Client bricht Verbindungen ab: Anfrage senden, Socket schließen – kein Traceback (BrokenPipe bleibt still)
    port = freier_port()
    env = dict(ENV, MERGE_TRAIN_CONFIG=f"{T}/config/merge-train/logspam-abbruch.toml",
               XDG_CACHE_HOME=f"{T}/cache-logspam-abbruch", MT_TAKT_SEKUNDEN="1")
    open(env["MERGE_TRAIN_CONFIG"], "w").write(f'lokal = false\ngitlab = false\nport = {port}\n')
    srv, log = server_starten(env, port, name="logspam-abbruch")
    for _ in range(3):
        abbruch(port, b"GET /api/hud?sichtbar=1 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        abbruch(port, b"POST /api/kommentar HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: http://127.0.0.1\r\n"
                   b"Content-Type: application/json\r\nContent-Length: 60\r\n\r\n{\"aktion\": \"neu\", \"text\": \"x")
    pollen(port, 1)
    server_stop(srv, log, "logspam: Client bricht ab")


def main():
    teile = [a for a in sys.argv[1:] if not a.startswith("--")] or list(TEILE)
    unbekannt = [t for t in teile if t not in TEILE]
    if unbekannt:
        sys.exit(f"unbekannte Teile: {' '.join(unbekannt)} – es gibt: {' '.join(TEILE)}")
    for t in list(teile):
        teile += [v for v in TEILE[t] if v not in teile]
    if not os.environ.get("MERGE_TRAIN_SKRIPT"):
        r = subprocess.run([sys.executable, os.path.join(HIER, "..", "bauen"), "--ziel", SKRIPT], capture_output=True, text=True)
        pruefe(r.returncode == 0, "merge-train aus src/ gebaut (in den Testordner)")
    os.makedirs(f"{T}/config/merge-train"); os.makedirs(f"{T}/bin"); os.makedirs(f"{T}/todo/offen")
    open(f"{T}/bin/todo", "w").write(FAKE_TODO); os.chmod(f"{T}/bin/todo", 0o755)
    open(f"{T}/bin/notify-send", "w").write("#!/bin/sh\n"); os.chmod(f"{T}/bin/notify-send", 0o755)  # keine Desktop-Meldungen
    global AUSWAHL
    AUSWAHL = set(teile)
    try:
        if "gitlab" in teile:
            gitlab_test()
        if "lokal" in teile:
            lokal_test()
        if "arbeitsstand" in teile:
            arbeitsstand_test()
        if "commitcli" in teile:
            commitcli_test()
        if "gemischt" in teile:
            gemischt_test("gitlab.example.com/gruppe/demo/1")
        if "plugin" in teile:
            plugin_test()
        if "logspam" in teile:
            logspam_test()
        print("Teile:", " ".join(t for t in TEILE if t in teile))
    finally:
        if "--behalten" in sys.argv:
            print("Testordner:", T)
        else:
            shutil.rmtree(T, ignore_errors=True)
        if not os.environ.get("MERGE_TRAIN_SKRIPT"):
            for f in (SKRIPT, SKRIPT + ".neu"):
                if os.path.exists(f):
                    os.remove(f)
    print(f"\n{len(fehler)} Fehler" if fehler else "\nalles ok")
    return 1 if fehler else 0

sys.exit(main())
