#!/usr/bin/env python3
"""Prüft, wie die Seiten-Skripte über das globale App zusammenhängen (läuft in ./pruefen, ohne Biome und ohne Node).

Jede Datei in src/merge_train/web/*.js steckt in einer eigenen Funktion und sieht die anderen nur über App. Geprüft wird
je Seite das Bündel in der Reihenfolge aus web.py (JS_DATEIEN, JS_START_DATEIEN):

  - Jedes gelesene App.x wird von irgendeiner Datei bereitgestellt (App.x = …, Object.assign(App, {…}), app.js).
  - Was eine Datei beim Laden aus App herausnimmt (const {x} = App), stellt eine früher geladene Datei bereit.
    Was später kommt, nur beim Aufruf lesen (App.x).
  - Was zwei Dateien setzen (toasts.js ersetzt melden), nimmt niemand beim Laden heraus: man bekäme die alte Fassung.
  - Der Kopfkommentar jeder Datei stimmt: „Braucht von App: …“ nennt genau, was sie liest, „Stellt bereit: …“
    (samt „Ersetzt: …“) genau, was sie setzt. Andere Wörter im Kommentar stören nicht, nur Namen, die es in App gibt.

Toter Code (QR8) – als Hinweis (Exit 0 in ./pruefen), bis die Grundlast aus dem ersten Lauf abgearbeitet ist:
  - App.x bereitgestellt, nirgends gelesen – auch nicht textlich in tests/, den Plugin-Ordnern und src/*.py
    (Zeichen, die JS ausgeben).
  - Funktionen einer JS-Datei, die in ihr nie wieder erwähnt werden (Deklarationen und const-Zuweisungen).

Aufruf: python3 werkzeug/app_pruefen.py [--diff REV]   --diff REV: nur Befunde in Dateien/Namen, die der Commit
berührt (git diff REV~ REV), für den Reviewer – REV ist der zu prüfende Commit selbst, nicht sein Eltern-Commit.
Ohne: ganzer Code. Exit 1 bei Befunden.
"""
import ast, os, re, sys

import commit_diff  # beruehrt(root, rev): geänderte Dateien und Zeilen eines Commits (--diff REV)

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
# QR8: Funde zu totem Code sind ein Hinweis, ./pruefen bleibt Exit 0, bis die Grundlast abgearbeitet ist
# (Ticket QR13). Dann auf False: ein Hinweis wird wie ein Befund gewertet.
TOT_HINT = True


def buendel(root=HIER):
    """Seite → Dateien ihres Bündels (Pfade relativ zu web/): aus web.py, dazu je Plugin die Diff-Seite mit seinen *.js
    dahinter (src/merge_train/plugins/<name>/ und das Beispiel tests/plugin_beispiel/; plugins.laden hängt sie so an)."""
    web = os.path.join(root, "src", "merge_train", "web")
    baum = ast.parse(open(os.path.join(root, "src", "merge_train", "web.py"), encoding="utf-8").read())
    listen = {z.targets[0].id: ast.literal_eval(z.value) for z in baum.body
              if isinstance(z, ast.Assign) and isinstance(z.targets[0], ast.Name) and z.targets[0].id.endswith("_DATEIEN")}
    seiten = {"Diff-Seite": listen["JS_DATEIEN"], "Startseite": listen["JS_START_DATEIEN"]}
    for o in plugin_ordner(root):
        js = sorted(f for f in os.listdir(o) if f.endswith(".js"))
        if js:
            seiten["Diff-Seite + " + os.path.basename(o)] = list(listen["JS_DATEIEN"]) + [
                os.path.relpath(os.path.join(o, f), web) for f in js]
    return seiten


def plugin_ordner(root=HIER):
    plugins = os.path.join(root, "src", "merge_train", "plugins")
    ordner = [os.path.join(plugins, n) for n in sorted(os.listdir(plugins))
              if os.path.isdir(os.path.join(plugins, n)) and n != "__pycache__"] if os.path.isdir(plugins) else []
    beispiel = os.path.join(root, "tests", "plugin_beispiel")
    return ordner + ([beispiel] if os.path.isdir(beispiel) else [])


def zeigen(datei, root=HIER):
    """Pfad einer Datei aus buendel() für Meldungen, relativ zum Repo."""
    return os.path.relpath(os.path.join(root, "src", "merge_train", "web", datei), root)


def ohne_kommentare(text):
    return re.sub(r"(^|\s)//[^\n]*", r"\1", text)


def kopf(text):
    """Kommentarzeilen vor dem ersten Code, als ein Text."""
    zeilen = []
    for z in text.split("\n"):
        if not z.startswith("//"):
            break
        zeilen.append(z[2:].strip())
    return " ".join(zeilen)


def namen_in(text):
    return {m.group(1) for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)(?!\w|\.\w)", text)}


def bereitgestellt(name, code):
    out = {m.group(1) for m in re.finditer(r"\bApp\.(\w+)\s*=(?!=)", code)}
    for m in re.finditer(r"Object\.assign\(\s*App\s*,\s*\{([^}]*)\}", code):
        out |= {e.split(":")[0].strip() for e in m.group(1).split(",") if e.strip()}
    if name == "app.js":  # Schlüssel des Objekts selbst
        literal = re.search(r"const App = \{\n(.*?)\n\};", code, re.S)
        out |= {m.group(1) for m in re.finditer(r"^  (\w+)\s*[:(]", literal.group(1) if literal else "", re.M)}
    return out


def beim_laden(code):
    """Namen, die die Datei beim Laden aus App herausnimmt: const {a, b: c} = App."""
    out = set()
    for m in re.finditer(r"\{([^{}]*)\}\s*=\s*App\b(?!\.)", code):
        out |= {e.split(":")[0].strip() for e in m.group(1).split(",") if e.strip()}
    return out


def beim_aufruf(code):
    return {m.group(1) for m in re.finditer(r"\bApp\.(\w+)\b(?!\s*=(?!=))", code)}


def teil(kopftext, anfang, enden):
    i = kopftext.find(anfang)
    if i < 0:
        return None
    rest = kopftext[i + len(anfang):]
    stopp = min([rest.find(e) for e in enden if rest.find(e) >= 0] or [len(rest)])
    return rest[:stopp]


def lese_korpus(root=HIER):
    """{Pfad relativ zu root: Text} – wo ein App.x auch außerhalb des Bündels gelesen werden kann: tests/, die
    Plugin-Ordner und die src-Module (Zeichen, die JS ausgeben). Nicht lesbare Dateien (Binär) übersprungen."""
    out = {}
    for o in [os.path.join(root, "tests")] + plugin_ordner(root):
        for wurzel, _, dateien in os.walk(o):
            for d in dateien:
                p = os.path.join(wurzel, d)
                try:
                    out[os.path.relpath(p, root)] = open(p, encoding="utf-8").read()
                except (OSError, UnicodeDecodeError):
                    pass
    src = os.path.join(root, "src", "merge_train")
    for f in sorted(os.listdir(src)) if os.path.isdir(src) else []:
        if f.endswith(".py"):
            p = os.path.join(src, f)
            try:
                out[os.path.relpath(p, root)] = open(p, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                pass
    return out


def setze_zeile(name, code):
    """Zeile der ersten Zuweisung App.name = … in code, sonst 0."""
    for m in re.finditer(r"\bApp\." + re.escape(name) + r"\s*=(?!=)", code):
        return code[:m.start()].count("\n") + 1
    return 0


def tote_funktionen(code):
    """(Zeile, Name) je Funktion, die in code nie wieder erwähnt wird: `function`-Deklarationen und const/let/var-
    Zuweisungen einer Funktion (Pfeilfunktion, function-Ausdruck). Der Kopfkommentar ist schon raus
    (ohne_kommentare); eine Erwähnung in einem String zählt als Erwähnung."""
    out = []
    for mu in (r"^[ \t]*(?:async\s+)?function\s+(\w+)\s*\(",
               r"^[ \t]*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\(|function\b|\w+\s*=>)"):
        for m in re.finditer(mu, code, re.M):
            name = m.group(1)
            if len(re.findall(r"(?<!\w)" + re.escape(name) + r"(?!\w)", code)) <= 1:
                out.append((code[:m.start()].count("\n") + 1, name))
    return out


def pruefe(root=HIER, diff=None):
    """(Befunde, Hinweise, (Zahl der App-Namen, Zahl der Dateien)). Je Fund (Datei relativ zu web/, Name oder
    None, Meldung) – die Meldung beginnt mit dem Dateinamen. Befunde: die Prüfungen oben. Hinweise: toter Code
    (ungelesene App-Namen, JS-Funktionen ohne zweite Erwähnung), kein Exit 1, bis die Grundlast steht (TOT_HINT).
    diff: Commit-Rev – nur Funde in Dateien/Namen, die der Commit berührt."""
    seiten = buendel(root)
    web = os.path.join(root, "src", "merge_train", "web")
    dateien = sorted({f for d in seiten.values() for f in d})
    code = {f: ohne_kommentare(open(os.path.join(web, f), encoding="utf-8").read()) for f in dateien}
    kopftext = {f: kopf(open(os.path.join(web, f), encoding="utf-8").read()) for f in dateien}
    setzt = {f: bereitgestellt(f, code[f]) for f in dateien}
    laden = {f: beim_laden(code[f]) for f in dateien}
    aufruf = {f: beim_aufruf(code[f]) - setzt[f] for f in dateien}
    alle = set().union(*setzt.values())
    befunde, hinweise = [], []

    for f in dateien:
        for n in sorted((laden[f] | aufruf[f]) - alle):
            befunde.append((f, n, f"{f}: liest App.{n}, das keine Datei setzt"))
    for seite, reihe in seiten.items():
        for i, f in enumerate(reihe):
            frueher = set().union(*(setzt[g] for g in reihe[:i]))
            for n in sorted(laden[f] - frueher):
                spaeter = [g for g in reihe[i + 1:] if n in setzt[g]]
                if n in alle:
                    befunde.append((f, n, f"{f} ({seite}): nimmt {n} beim Laden aus App, gesetzt erst "
                                   f"{'in ' + ', '.join(spaeter) if spaeter else 'auf einer anderen Seite'} – App.{n} beim Aufruf lesen"))
    mehrfach = {n for n in alle if sum(n in setzt[f] for f in dateien) > 1}
    for f in dateien:
        for n in sorted(laden[f] & mehrfach):
            befunde.append((f, n, f"{f}: nimmt {n} beim Laden aus App, aber {n} wird später ersetzt – App.{n} beim Aufruf lesen"))

    for f in dateien:
        k = kopftext[f]
        braucht = teil(k, "Braucht von App:", ["Stellt bereit:", "Ersetzt:"])
        stellt = (teil(k, "Stellt bereit:", ["Ersetzt:", "Braucht von App:"]) or "") + " " + \
                 (teil(k, "Ersetzt:", ["Stellt bereit:", "Braucht von App:"]) or "")
        if braucht is None and f != "app.js":
            befunde.append((f, None, f"{f}: Kopfkommentar ohne „Braucht von App:“"))
            continue
        gelesen = laden[f] | aufruf[f]
        genannt = namen_in(braucht or "") & alle
        for n in sorted(gelesen - genannt):
            befunde.append((f, n, f"{f}: liest App.{n}, im Kopf fehlt es unter „Braucht von App“"))
        for n in sorted(genannt - gelesen):
            befunde.append((f, n, f"{f}: Kopf nennt {n} unter „Braucht von App“, die Datei liest es nicht"))
        if f == "app.js":
            continue
        genannt = namen_in(stellt) & alle
        for n in sorted(setzt[f] - genannt):
            befunde.append((f, n, f"{f}: setzt App.{n}, im Kopf fehlt es unter „Stellt bereit“"))
        for n in sorted(genannt - setzt[f]):
            befunde.append((f, n, f"{f}: Kopf nennt {n} unter „Stellt bereit“, die Datei setzt es nicht"))

    # Toter Code (QR8): App-Namen, die bereitgestellt, aber nirgends gelesen werden, und Funktionen, die in
    # ihrer Datei nie wieder erwähnt werden. Gelesen zählt auch textlich: tests/, plugins/, src/*.py.
    geladen = set().union(*(beim_laden(code[f]) | beim_aufruf(code[f]) for f in dateien))
    lese = lese_korpus(root)
    for n in sorted(alle - geladen):
        if any(re.search(r"App\." + re.escape(n) + r"\b", t) for t in lese.values()):
            continue
        liefert = [f for f in dateien if n in setzt[f]]
        hinweise.append((liefert[0], n, f"{liefert[0]}: App.{n} in Zeile {setze_zeile(n, code[liefert[0]])}"
                                        f" bereitgestellt, nirgends gelesen"))
    for f in dateien:
        for z, name in tote_funktionen(code[f]):
            hinweise.append((f, name, f"{f}: Funktion {name} (Zeile {z}) kommt in der Datei nie wieder vor"))

    if diff:
        geaendert, zeilen = commit_diff.beruehrt(root, diff)

        def beruehrt(datei, name):
            return zeigen(datei, root) in geaendert or \
                bool(name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", zeilen))

        befunde = [x for x in befunde if beruehrt(x[0], x[1])]
        hinweise = [x for x in hinweise if beruehrt(x[0], x[1])]
    return befunde, hinweise, (len(alle), len(dateien))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    diff = None
    i = 0
    while i < len(argv):
        if argv[i] == "--diff":
            i += 1
            if i >= len(argv):
                print("--diff braucht eine Revision", file=sys.stderr)
                sys.exit(2)
            diff = argv[i]
        else:
            print(f"Unbekanntes Argument: {argv[i]} (Aufruf: app_pruefen.py [--diff REV])", file=sys.stderr)
            sys.exit(2)
        i += 1
    befunde, hinweise, (namen, dateien) = pruefe(HIER, diff)
    if diff:
        print(f"(nur Funde in Dateien/Namen, die {diff} berührt)")
    for datei, _, meldung in befunde:
        print(zeigen(datei) + meldung[len(datei):])
    if hinweise:
        print("Hinweise (toter Code, QR8 – kein Exit 1, bis die Grundlast abgearbeitet ist):")
        for datei, _, meldung in hinweise:
            print(zeigen(datei) + meldung[len(datei):])
    if befunde:
        sys.exit(f"\n{len(befunde)} Befund(e) zu App")
    if hinweise and not TOT_HINT:
        sys.exit(f"\n{len(hinweise)} Hinweis(e) zu totem Code")
    print(f"App: {namen} Namen, {dateien} Dateien, Kopfkommentare und Ladereihenfolge stimmen"
          + (f", {len(hinweise)} Hinweis(e) zu totem Code" if hinweise else ""))


if __name__ == "__main__":
    main()
