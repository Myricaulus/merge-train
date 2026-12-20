#!/usr/bin/env python3
"""Flüssigkeits-Test (QR7): misst nach, ob eine Änderung die Seite langsamer macht – zwei Stände, feste
Test-Repos, frische Browser-Profile, Median. Nur Python + Chromium (DevTools-Pipe wie perf/cdp_messung.py).

  python3 perf/vergleich.py ALT NEU [--runden 5] [--fall beides|klein|gross] [--chrome PFAD] [--json] [--erhalten]

ALT und NEU sind Git-Refs dieses Repos (werden per git archive + bauen in einen Temp-Ordner gebaut) oder
Ordner mit src/ + bauen (derselbe Weg: in den Temp-Ordner kopiert und dort gebaut – der Ordner selbst
bleibt unverändert, `HEAD .` misst den Arbeitsstand). Nie Port 8771, nie die
echten Daten: je Stand ein eigener Server (eigener freier Port, eigene XDG-Ordner), je Fall ein fest
erzeugtes Repo – „klein“ (wie test_repo in werkzeug/seiten_vergleich.py) und „gross“ (250 Dateien, damit
ERSTE_DATEIEN und restLaden greifen). Je Stand und Fall N Runden, frisches Profil je Runde; die Runden
beider Stände laufen im Wechsel (je Fall dieselbe Runde hintereinander), damit Langsam-/Schnellphasen des
Rechners beide Stände gleich treffen.

Messwerte (Median der Runden; kalt = erster Aufruf, die Seite wird neu gebaut, warm = danach):
  load kalt / load warm (ms) · erstes inhaltliches Malen warm (ms) · in Ruhe kalt: bis kein #rest-hinweis,
  kein svg.zug-lade, keine laufende Animation in #zug und keine vom Beobachter gezählte Fahrt offen (ms) ·
  Layout- und Script-Summe aus dem Trace der
  Kalt-Fahrt · lange Tasks (> 50 ms, Hauptthread) aus dem longtask-Beobachter · Ruckler: Anteil Frames
  > 33 ms während der Zug-Einfahrt (%) · Bedienung i (Inline bauen, ms) · Scrollen auf 60 % (ms) ·
  Waggon-Wechsel bis Ladung (ms; Klick auf den anderen Waggon – im kleinen Fall ist das die große Seite
  und umgekehrt – bis die Zielseite lädt) und die Fahrt bis Ruhe danach (ms, Bericht ohne ⚠: Zug-Fahrt
  und Nachladen der Zielseite hängen an Server-Bau und Rechnerlast, nicht am Stand).

Ausgabe: Tabelle Messwert | alt | neu | Δ. ⚠ erst ab +15 % und +50 ms (bei Frame-Anteilen ab
+10 Prozentpunkte); lange Tasks und die Fahrt nach dem Waggon-Wechsel sind Bericht und bekommen kein ⚠.
--json ist maschinenlesbar (Fortschrittszeilen gehen nach stderr). Exit 0 ohne ⚠, 1 mit ⚠, 2 bei Fehler.
"""
import argparse, glob, json, os, shutil, socket, statistics, subprocess, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(HIER, "werkzeug"))
sys.path.insert(0, os.path.join(HIER, "perf"))
from cdp_messung import Pipe  # noqa: E402
from seiten_vergleich import Server, bauen, test_repo  # noqa: E402

DATEIEN_GROSS = 250  # mehr als ERSTE_DATEIEN (20): der Rest lädt chargenweise nach (restLaden)

# Der Beobachter läuft im neuen Dokument vor allen Seiten-Skripten: er zeichnet jede Frame-Zeit auf,
# merkt sich die langen Tasks des Hauptthreads und JEDE WAAPI-Fahrt (element.animate) bis zu ihrem Ende –
# erst so ist „in Ruhe“ davon unabhängig, ob die erste Darstellung die Animation schon als laufend sieht
# (direkt nach animate() gibt es ein Rendering-Rennen). Fahrten des Zugs mit translateX ab 1000 ms sind
# die Einfahrt (die Ladepunkt-Fahrt ist kürzer); aus ihr und den Frames rechnet der Ruckler-Anteil.
BEOBACHTER = """
window.__frames = []; window.__fahrten = []; window.__lang = [];
requestAnimationFrame(function loop(t) { window.__frames.push(t); requestAnimationFrame(loop); });
try {
  new PerformanceObserver(list => { for (const e of list.getEntries()) window.__lang.push(e.duration); })
    .observe({ entryTypes: ["longtask"] });
} catch (_) {}
const __anim = Element.prototype.animate;
Element.prototype.animate = function (kf, opt) {
  const a = __anim.call(this, kf, opt);
  try {
    const dauer = (a.effect && a.effect.getComputedTiming().duration) || 0;
    const zug = this.id === "zug" || (this.closest && this.closest("#zug"));
    const f = { start: performance.now(), ende: null, dauer,
                einfahrt: zug && JSON.stringify(kf || []).includes("translateX") && dauer >= 1000 };
    window.__fahrten.push(f);
    a.finished.catch(() => {}).then(() => { f.ende = performance.now(); });
  } catch (_) {}
  return a;
};
"""

RUHE = ("!document.getElementById('rest-hinweis') && !document.querySelector('#zug svg.zug-lade')"
        " && (window.__fahrten || []).every(f => f.ende != null)"
        " && ![...document.querySelectorAll('#zug svg')].some(s => s.getAnimations()"
        ".some(a => a.playState === 'running'))")

RUCKLER = """
(() => {
  const f = (window.__fahrten || []).find(x => x.einfahrt && x.ende != null);
  if (!f) return null;
  const fr = window.__frames || [];
  let n = 0, ruckler = 0;
  for (let i = 1; i < fr.length; i++) {
    if (fr[i - 1] >= f.start && fr[i] <= f.ende) { n++; if (fr[i] - fr[i - 1] > 33) ruckler++; }
  }
  return n >= 5 ? Math.round((100 * ruckler) / n) : null;
})()
"""

ERSTES_BILD = ("(() => { const p = performance.getEntriesByType('paint')"
               ".find(x => x.name === 'first-contentful-paint'); return p ? Math.round(p.startTime) : null; })()")

LANG = "((window.__lang || []).filter(d => d > 50)).length"  # lange Tasks des Hauptthreads (Beobachter)

SCROLLEN = """
(() => {
  const t0 = performance.now(), ziel = document.documentElement.scrollHeight * 0.6;
  window.scrollTo(0, ziel);
  return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(Math.round(performance.now() - t0)))));
})()
"""

# Trace: Event-Namen, die summiert werden (nach einem echten Trace gewählt, --trace-demo zeigt sie).
LAYOUT_NAMEN = {"Layout"}
SCRIPT_NAMEN = {"EvaluateScript", "FunctionCall", "TimerFire", "V8.Execute", "CompileScript"}

# (Schlüssel, Zeilen-Präfix, Einheit, Art): art steuert die ⚠-Regel – "ms": +15 % und +50 ms,
# "anteil": +10 Prozentpunkte, "zaehler"/"bericht": nur Bericht, kein ⚠.
MESSWERTE = [
    ("load_kalt", "load kalt", "ms", "ms"),
    ("load_warm", "load warm", "ms", "ms"),
    ("erstes_bild", "erstes inhaltliches Malen (warm)", "ms", "ms"),
    ("in_ruhe", "in Ruhe (kalt)", "ms", "ms"),
    ("layout", "Layout (Trace)", "ms", "ms"),
    ("script", "Script (Trace)", "ms", "ms"),
    ("tasks", "lange Tasks (> 50 ms)", "", "zaehler"),  # Hauptthread, aus dem longtask-Beobachter
    ("ruckler", "Ruckler (Frames > 33 ms, Einfahrt)", "%", "anteil"),
    ("bedienung_i", "Bedienung i (Inline)", "ms", "ms"),
    ("scrollen", "Scrollen auf 60 %", "ms", "ms"),
    # Der Wechsel zerfällt in zwei Teile (QR7): die Navigation bis zur Ladung ist der Vergleichswert
    # (sie hängt am Stand), die Fahrt bis Ruhe danach ist Bericht – sie enthält Zug-Fahrt und
    # Nachladen der Zielseite und hängt an Server-Bau und Rechnerlast, nicht am Stand.
    ("waggon_wechsel", "Waggon-Wechsel bis Ladung", "ms", "ms"),
    ("waggon_fahrt", "Waggon-Fahrt bis Ruhe", "ms", "bericht"),
]


def git(ordner, *a):
    return subprocess.run(["git", "-C", ordner, *a], capture_output=True, text=True, check=True).stdout


def chrome_finden():
    for name in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome"):
        pfad = shutil.which(name)
        if pfad:
            return pfad
    treffer = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    return treffer[-1] if treffer else None


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def gross_repo(t):
    """Der große Fall: reviewed mit einem README, claude mit DATEIEN_GROSS neuen Dateien à 30 Zeilen –
    der Diff hat mehr Dateien als ERSTE_DATEIEN, die Seite lädt den Rest nach."""
    repo = os.path.join(t, "repo", "gross")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "reviewed")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    open(os.path.join(repo, "README.md"), "w", encoding="utf-8").write("# Gross\n\nNur zum Messen.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Anfang")
    git(repo, "checkout", "-qb", "claude")
    for i in range(DATEIEN_GROSS):
        with open(os.path.join(repo, f"datei_{i:03}.txt"), "w", encoding="utf-8") as f:
            f.write("".join(f"zeile {j}\n" for j in range(30)))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"{DATEIEN_GROSS} Dateien")
    return repo


def stand_bauen(t, arg, name):
    """Ein Stand: Git-Ref (per git archive aus diesem Repo bauen) oder Ordner mit src/ + bauen
    (wird wie der Arbeitsstand in den Temp-Ordner kopiert und dort gebaut – der Ordner selbst
    bleibt unverändert, `HEAD .` misst also den Arbeitsstand, ohne ihn anzufassen)."""
    if os.path.isdir(arg):
        ziel = os.path.abspath(arg)
        if not os.path.exists(os.path.join(ziel, "src")) or not os.path.exists(os.path.join(ziel, "bauen")):
            raise RuntimeError(f"{arg} ist kein Stand: erwartet src/ und bauen")
        return bauen(t, None, name, quelle=ziel)
    return bauen(t, arg, name)


class KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def waggon_kennung(srv, pfad):
    """/probe.html → die Kennung des Waggons, weiterzuleiten ist (für den Namen seiner Cache-Datei)."""
    opener = urllib.request.build_opener(KeineUmleitung)
    try:
        opener.open(srv.url(pfad), timeout=60).read()
    except urllib.error.HTTPError as e:
        ort = e.headers.get("Location", "")
        if "/b/" in ort:
            return ort.rsplit("/b/", 1)[-1]
    raise RuntimeError(f"{pfad} leitet nicht auf einen Waggon")


def cache_leeren(srv, kennung):
    """Die gebauten Seiten dieses Waggons löschen (der nächste Aufruf baut neu); die der anderen bleibt warm."""
    praefix = urllib.parse.quote(kennung, safe="") + "-"
    ordner = os.path.join(srv.ordner, "cache", "merge-train", "zweige")
    for f in glob.glob(os.path.join(ordner, praefix + "*")):
        os.remove(f)


def warmen(srv, pfade):
    """Beide Seiten und den Zug einmal bauen lassen, damit jede Runde mit demselben Stand startet."""
    for pfad in pfade:
        urllib.request.urlopen(srv.url(pfad), timeout=120).read()


def auswerten(c, s, js, promise=False):
    r = c.rufen("Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": promise}, sitzung=s)
    if "exceptionDetails" in r:
        raise RuntimeError(f"JS-Fehler: {r['exceptionDetails'].get('exception', {}).get('description')}")
    return r.get("result", {}).get("value")


def bis_ruhe(c, s, timeout=60):
    ende = time.time() + timeout
    while time.time() < ende:
        if auswerten(c, s, f"!!({RUHE})"):
            return
        time.sleep(0.05)
    raise RuntimeError("Seite nicht ruhig geworden (rest-hinweis, Lade-Icon oder Animationen bleiben)")


def laden_verbrauchen(c):
    """Alte loadEventFired-Fänge aus dem Ereignis-Puffer, damit warten() den der nächsten Fahrt erwischt."""
    c.events = [m for m in c.events if m.get("method") != "Page.loadEventFired"]


def navigate(c, s, url):
    laden_verbrauchen(c)
    t = time.time()
    c.rufen("Page.navigate", {"url": url}, sitzung=s)
    c.warten("Page.loadEventFired", s, timeout=120)
    return (time.time() - t) * 1000


def klicken(c, s, selektor):
    """Echter Mausklick auf die Mitte des Elements (wie tests/test_ui.py: scrollen, Frames, Treffer prüfen)."""
    auswerten(c, s, f"(e => e && e.scrollIntoView({{block: 'center'}}))(document.querySelector({json.dumps(selektor)}))")
    auswerten(c, s, "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))", promise=True)
    r = auswerten(c, s, f"(() => {{ const e = document.querySelector({json.dumps(selektor)}); if (!e) return null;"
                        "const r = e.getBoundingClientRect();"
                        "return [r.x + r.width / 2, r.y + r.height / 2, !!(e.disabled || e.hidden),"
                        "(() => { const o = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);"
                        "return e.contains(o) ? null : o && (o.id || o.tagName); })()]; })()")
    if r is None:
        raise RuntimeError(f"{selektor} fehlt auf der Seite")
    x, y, aus, verdeckt = r
    if aus:
        raise RuntimeError(f"{selektor} ist versteckt")
    if verdeckt:
        raise RuntimeError(f"{selektor} ist verdeckt von {verdeckt}")
    for art in ("mousePressed", "mouseReleased"):
        c.rufen("Input.dispatchMouseEvent", {"type": art, "x": x, "y": y, "button": "left", "clickCount": 1}, sitzung=s)


def trace_auslesen(c):
    """Sammelt die Trace-Events – auch die, die rufen() beim Weglesen anderer Antworten schon eingezogen hat."""
    events = []

    def ernte():
        fertig = False
        for m in list(c.events):
            if m.get("method", "").startswith("Tracing."):
                if m.get("method") == "Tracing.dataCollected":
                    events.extend(m["params"]["value"])
                elif m.get("method") == "Tracing.tracingComplete":
                    fertig = True
                c.events.remove(m)
        return fertig

    if ernte():
        return events
    ende = time.time() + 60
    while time.time() < ende:
        try:
            m = c.lesen("Trace-Events", frist=max(1.0, ende - time.time()))
        except TimeoutError:
            break
        if m.get("method") == "Tracing.dataCollected":
            events.extend(m["params"]["value"])
        elif m.get("method") == "Tracing.tracingComplete":
            break
        else:
            c.events.append(m)
    return events


def trace_werten(events):
    summen = {}
    for e in events:
        if e.get("ph") != "X" or not e.get("dur"):
            continue
        name = e.get("name") or ""
        ms = e["dur"] / 1000
        summen[name] = summen.get(name, 0) + ms
    return (round(sum(summen.get(n, 0) for n in LAYOUT_NAMEN)),
            round(sum(summen.get(n, 0) for n in SCRIPT_NAMEN)), summen)


def runde(exe, url, fall):
    """Eine Runde je Fall: frischer Browser, kalte Fahrt (Trace + Ruhe), warme Fahrt (Bild, Ruckler),
    Bedienung, Scrollen, Waggon-Wechsel (bis Ladung; Fahrt bis Ruhe danach als Bericht). Gibt
    {Messwert-Schlüssel: Wert} zurück (fehlende Werte: weggelassen;
    „_summen“ ist die Trace-Aufstellung für --trace-demo)."""
    erg = {}
    c = Pipe(exe, False)
    try:
        ziel = c.rufen("Target.createTarget", {"url": "about:blank"})["targetId"]
        s = c.rufen("Target.attachToTarget", {"targetId": ziel, "flatten": True})["sessionId"]
        c.rufen("Page.enable", sitzung=s)
        c.rufen("Page.addScriptToEvaluateOnNewDocument", {"source": BEOBACHTER}, sitzung=s)
        c.rufen("Tracing.start", {"traceConfig": {"includedCategories": ["devtools.timeline"]},
                                  "transferMode": "ReportEvents"})
        t0 = time.time()
        erg["load_kalt"] = navigate(c, s, url)
        bis_ruhe(c, s)
        erg["in_ruhe"] = (time.time() - t0) * 1000
        erg["tasks"] = auswerten(c, s, LANG)  # lange Tasks dieser Seite (Beobachter, solange sie noch lädt)
        c.senden("Tracing.end")
        layout, script, summen = trace_werten(trace_auslesen(c))
        erg["layout"], erg["script"] = layout, script
        erg["_summen"] = summen
        # warm: dieselbe Seite noch einmal (der Server-Cache hat sie, der Zug kommt nach – die Einfahrt läuft hier)
        erg["load_warm"] = navigate(c, s, url)
        ende = time.time() + 5
        while time.time() < ende:
            bild = auswerten(c, s, ERSTES_BILD)
            if bild is not None:
                erg["erstes_bild"] = bild
                break
            time.sleep(0.05)
        bis_ruhe(c, s)
        ruckler = auswerten(c, s, RUCKLER)
        if ruckler is not None:
            erg["ruckler"] = ruckler
        # Bedienung: i baut die Inline-Tabellen (darstellung ist nebeneinander)
        t = time.time()
        for art in ("keyDown", "keyUp"):
            c.rufen("Input.dispatchKeyEvent", {"type": art, "key": "i", "text": "i"}, sitzung=s)
        erg["bedienung_i"] = (time.time() - t) * 1000
        erg["scrollen"] = auswerten(c, s, SCROLLEN, promise=True)
        # Waggon-Wechsel: zum anderen Waggon – bis zur Ladung der Zielseite (der Vergleichswert) und
        # bis zur Ruhe danach (Fahrt und Nachladen, Bericht)
        zi = auswerten(c, s, "(() => { const g = [...document.querySelectorAll('#zug .wg')]"
                             ".find(x => !x.classList.contains('akt')); return g ? g.dataset.i : null; })()")
        if zi is None:
            raise RuntimeError(f"Fall {fall}: kein zweiter Waggon im Zug – der Wechsel fehlt")
        t = time.time()
        laden_verbrauchen(c)
        klicken(c, s, f'#zug .wg[data-i="{zi}"] .kasten')
        c.warten("Page.loadEventFired", s, timeout=120)
        erg["waggon_wechsel"] = (time.time() - t) * 1000
        bis_ruhe(c, s)
        erg["waggon_fahrt"] = (time.time() - t) * 1000 - erg["waggon_wechsel"]
    finally:
        c.zu()
    return erg


def messen(exe, server, pfade, runden):
    """Je Fall und Stand N Runden – die Runden beider Stände laufen im Wechsel (je Fall dieselbe Runde
    hintereinander): Langsam-/Schnellphasen des Rechners treffen beide Stände gleich, der Vergleich bleibt
    fair. Vor jeder Runde wird der Seiten-Cache des Falls bei beiden Ständen geleert, damit „kalt“ in jeder
    Runde ein echter Erster-Aufruf ist. Gibt {Fall: {Stand: {Messwert: [Werte]}}} zurück."""
    kennungen = {name: {fall: waggon_kennung(srv, pfad) for fall, pfad in pfade.items()}
                 for name, srv in server.items()}
    ergebnis = {fall: {name: {schluessel: [] for schluessel, *_ in MESSWERTE} for name in server}
                for fall in pfade}
    for i in range(runden):
        for fall, pfad in pfade.items():
            for name, srv in server.items():
                cache_leeren(srv, kennungen[name][fall])
            for name, srv in server.items():
                try:
                    erg = runde(exe, srv.url(pfad), fall)
                except RuntimeError as e:
                    raise RuntimeError(f"Stand {name} (Port {srv.port}), Fall {fall}, Runde {i + 1}: {e}") from e
                werte = ergebnis[fall][name]
                for schluessel, wert in erg.items():
                    if not schluessel.startswith("_"):
                        werte[schluessel].append(wert)
                print(f"  {fall} Runde {i + 1} ({name}): " +
                      " · ".join(f"{k} {round(v)}" for k, v in erg.items() if not k.startswith("_")),
                      flush=True, file=sys.stderr)
                if erg.get("_summen"):
                    werte.setdefault("_summen", []).append(erg["_summen"])
    return ergebnis


def warnung(art, alt, neu):
    if alt is None or neu is None:
        return False
    if art == "anteil":
        return neu - alt > 10
    if art in ("zaehler", "bericht"):
        return False
    return neu > alt * 1.15 and neu - alt > 50


def tabelle(ergebnis, runden):
    """Druckt die Tabelle und gibt die Anzahl der ⚠ zurück. ergebnis: {Fall: {Stand: {Messwert: [Werte]}}}."""
    zeilen, warns = [], 0
    for fall, staende in ergebnis.items():
        for schluessel, prae, einheit, art in MESSWERTE:
            a = statistics.median(staende["alt"][schluessel]) if staende["alt"][schluessel] else None
            n = statistics.median(staende["neu"][schluessel]) if staende["neu"][schluessel] else None
            w = warnung(art, a, n)
            warns += w
            fmt = lambda x: "–" if x is None else f"{round(x)} {einheit}".strip()
            delta = "–" if a is None or n is None else f"{round(n - a):+d} {einheit}".strip()
            zeilen.append((fall, prae, fmt(a), fmt(n), delta, w))
    spalten = max(len(prae) for _, prae, *_ in zeilen) + 2
    print(f"\n{'Fall':<8}{'Messwert': <{spalten}}{'alt':>10}{'neu':>10}{'Δ':>12}")
    letzter = None
    for fall, prae, a, n, d, w in zeilen:
        print(f"{(fall if fall != letzter else ''):<8}{prae: <{spalten}}{a:>10}{n:>10}{d:>12}{'  ⚠' if w else ''}")
        letzter = fall
    print(f"\n{warns} Warnung(en)" if warns else "\nkeine Warnungen – die Schwelle hält")
    return warns


def tabelle_json(ergebnis, runden, alt_name, neu_name):
    erg = {"alt": alt_name, "neu": neu_name, "runden": runden, "faelle": {}, "warnungen": 0}
    for fall, staende in ergebnis.items():
        erg["faelle"][fall] = {}
        for schluessel, prae, einheit, art in MESSWERTE:
            a = statistics.median(staende["alt"][schluessel]) if staende["alt"][schluessel] else None
            n = statistics.median(staende["neu"][schluessel]) if staende["neu"][schluessel] else None
            w = warnung(art, a, n)
            erg["warnungen"] += w
            erg["faelle"][fall][schluessel] = {"alt": a, "neu": n, "delta": None if a is None or n is None else round(n - a),
                                               "einheit": einheit, "warnung": w}
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    return erg["warnungen"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("alt")
    ap.add_argument("neu")
    ap.add_argument("--runden", type=int, default=5)
    ap.add_argument("--fall", choices=("beides", "klein", "gross"), default="beides")
    ap.add_argument("--chrome", default=None)
    ap.add_argument("--json", action="store_true", help="maschinenlesbar ausgeben")
    ap.add_argument("--erhalten", action="store_true", help="Temp-Ordner am Ende liegen lassen")
    ap.add_argument("--trace-demo", action="store_true", help=argparse.SUPPRESS)  # Entwicklung: Event-Namen zeigen
    o = ap.parse_args(argv)
    t = tempfile.mkdtemp(prefix="merge-train-vergleich-")
    try:
        code = vergleich(o, t)
    except Exception as e:
        print(f"FEHL: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        print(f"Ordner mit den Ständen und Logs: {t}", file=sys.stderr)
        return 2
    if o.erhalten or code == 2:
        print(f"Temp-Ordner: {t}", file=sys.stderr)
    else:
        shutil.rmtree(t, ignore_errors=True)
    return code


def vergleich(o, t):
    exe = o.chrome or chrome_finden()
    if not exe:
        raise RuntimeError("kein Chromium gefunden (--chrome PFAD)")
    # Beide Repos liegen immer an (der Zug hat immer zwei Waggons – der Waggon-Wechsel braucht einen zweiten);
    # --fall entscheidet nur, welcher Seiten gemessen wird.
    repos = {"klein": test_repo(t), "gross": gross_repo(t)}
    pfade = {"klein": "/probe.html", "gross": "/gross.html"}
    if o.fall != "beides":
        pfade = {o.fall: pfade[o.fall]}
    staende = {"alt": stand_bauen(t, o.alt, "alt"), "neu": stand_bauen(t, o.neu, "neu")}
    server = {}
    try:
        for name, ordner in staende.items():
            port = freier_port()
            konfig = (f'projekte = ["{repos["klein"]}", "{repos["gross"]}"]\ngitlab = false\nport = {port}\n'
                      f'leerlauf = 300\ndarstellung = "nebeneinander"\nfeedback_befehl = "true"\n')
            srv = Server(ordner, repos["klein"], port, konfig)
            server[name] = srv
            warmen(srv, ("/probe.html", "/gross.html", "/zug.js"))
            print(f"Stand {name} ({o.alt if name == 'alt' else o.neu}), Server Port {port}:", flush=True, file=sys.stderr)
        ergebnis = messen(exe, server, pfade, o.runden)
    finally:
        for srv in server.values():
            srv.zu()
    if o.trace_demo:
        for fall, staende in ergebnis.items():
            for stand, werte in staende.items():
                for ev_name, ms in sorted(werte.get("_summen", [{}])[-1].items(), key=lambda x: -x[1])[:30]:
                    print(f"{fall}/{stand}: {ms:9.1f} ms  {ev_name}")
        return 0
    warns = tabelle_json(ergebnis, o.runden, o.alt, o.neu) if o.json else tabelle(ergebnis, o.runden)
    return 1 if warns else 0  # Exit 1 bei mindestens einem ⚠ (die Zahl der ⚠ steht in der Ausgabe)


if __name__ == "__main__":
    sys.exit(main())