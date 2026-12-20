#!/usr/bin/env python3
"""Findet Dubletten (Ticket QR9): ähnliche Code-Blöcke in src/merge_train (Python und JS).

Python wird per `tokenize` zerlegt, JS per einfachem Tokenizer (Strings, Zahlen, Namen, Zeichen;
Kommentare vorher weg). Namen und Literale werden normalisiert – Name → N, String → S, Zahl → Z –,
Schlüsselwörter und Zeichen bleiben, sie tragen die Struktur; Importzeilen zählen nicht (sie listen
Namen, das ist Daten, kein Code). Fenster von --min Token werden gehasht, gleiche Fenster zu Blöcken
verlängert und überlappende Blöcke zusammengefasst.

Ausgabe je Paar: `A Datei:Zeile–Zeile ↔ B Datei:Zeile–Zeile, n Tokens`, sortiert nach Größe.

Aufruf: python3 werkzeug/dubletten.py [--diff REV] [--min N] [--funktionen]
  --diff REV    nur Paare, deren eine Seite in den Zeilen des Commits REV liegt (git diff REV~ REV) – REV ist
                der zu prüfende Commit selbst, nicht sein Eltern-Commit
  --min N       Fenstergröße in Token (Standard 40)
  --funktionen  Paare einordnen: liegt eine Seite in einem Baustein aus docs/funktionen.md
                („Querschnitt"), steht „Baustein `X` gibt es schon" dahinter
  Exit 0 ohne Funde, 1 mit Funden, 2 bei Fehler. Ohne Optionen: ganzer Code.
"""
import ast, io, keyword, os, re, sys, tokenize

import commit_diff  # geaenderte_zeilen(root, rev): {Datei: Zeilennummern} eines Commits

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
QUELL = ("src", "merge_train")  # was durchsucht wird: alle .py darunter und dessen web/*.js
JS_SCHLUESSELWORTER = {
    "async", "await", "break", "case", "catch", "class", "const", "continue", "default", "delete",
    "do", "else", "enum", "export", "extends", "false", "finally", "for", "function", "if", "import",
    "in", "instanceof", "let", "new", "null", "of", "return", "static", "super", "switch", "this",
    "throw", "try", "typeof", "var", "void", "while", "with", "yield",
}
JS_TOKEN = re.compile(
    r"\"(?:\\.|[^\"\\\n])*\""                  # Zeichenkette
    r"|'(?:\\.|[^'\\\n])*'"                    # Zeichenkette
    r"|`(?:\\.|[^`\\])*`"                      # Template (einfach: kein verschachteltes ${} mit Strings)
    r"|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?"    # Zahl
    r"|[A-Za-z_$][\w$]*"                       # Name
    r"|=>|\.\.\."                              # Zeichen mit Vorrang
    r"|[+\-*/%<>=!&|^~?]=?"                    # Zeichen
    r"|[{}()\[\];,.:]"                         # Zeichen
)


def lesen(pfad):
    try:
        return open(pfad, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return None


def _js_kommentare_weg(text):
    """JS-Kommentare (// und /* */) weglassen, Strings und Templates unverändert lassen;
    die Zeilenzählung bleibt dabei erhalten (Zeilenenden bleiben stehen, Blockkommentare werden
    durch ebenso viele Zeilenumbrüche ersetzt)."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'`":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                break
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            ende = n if j < 0 else j + 2
            out.append("\n" * text.count("\n", i, ende))
            i = ende
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _tokenisieren_py(text):
    out = []
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return None  # kaputte Syntax: File übersprungen
    ueber = False  # Importzeile: Importlisten sind Daten (Namen), kein Code – sie zählen hier nicht
    for t in toks:
        z = t.start[0]
        if t.type == tokenize.NEWLINE:
            ueber = False
            continue
        if t.type in (tokenize.NL, tokenize.INDENT, tokenize.DEDENT,
                      tokenize.COMMENT, tokenize.ENDMARKER, tokenize.ENCODING):
            continue
        if ueber:
            if t.type == tokenize.OP and t.string == ";":
                ueber = False  # hinter dem Semikolon geht der Code weiter
            continue
        if t.type == tokenize.NAME and t.string in ("from", "import"):
            ueber = True  # reservierte Wörter: kommen nur in Importen vor
            continue
        if t.type in (tokenize.FSTRING_START, tokenize.FSTRING_MIDDLE, tokenize.FSTRING_END):
            out.append((z, "S"))  # f-Strings: alles Literal
        elif t.type == tokenize.NAME:
            out.append((z, t.string if keyword.iskeyword(t.string) else "N"))
        elif t.type == tokenize.STRING:
            out.append((z, "S"))
        elif t.type == tokenize.NUMBER:
            out.append((z, "Z"))
        else:
            out.append((z, t.string))
    return out


def _tokenisieren_js(text):
    out = []
    text = _js_kommentare_weg(text)
    for m in JS_TOKEN.finditer(text):
        s = m.group(0)
        z = text.count("\n", 0, m.start()) + 1
        if s[0] in "\"'`":
            out.append((z, "S"))
        elif s[0].isdigit():
            out.append((z, "Z"))
        elif s[0].isalpha() or s[0] in "_$":
            out.append((z, s if s in JS_SCHLUESSELWORTER else "N"))
        else:
            out.append((z, s))
    return out


def tokenisieren(text, py):
    """[(Zeile, Token)] – relevante Token, Namen und Literale normalisiert; None bei kaputter Syntax."""
    return _tokenisieren_py(text) if py else _tokenisieren_js(text)


def dateien(root=HIER):
    """[(Pfad relativ zu root, Tokens)] – alle .py unter src/merge_train und dessen web/*.js."""
    basis = os.path.join(root, *QUELL)
    out = []
    for wurzel, unterordner, dateinamen in os.walk(basis):
        unterordner[:] = [u for u in unterordner if u != "__pycache__"]
        for d in sorted(dateinamen):
            p = os.path.join(wurzel, d)
            if d.endswith(".py"):
                py = True
            elif d.endswith(".js") and os.path.dirname(p) == os.path.join(basis, "web"):
                py = False
            else:
                continue
            text = lesen(p)
            if text is None:
                continue
            toks = tokenisieren(text, py)
            if toks:
                out.append((os.path.relpath(p, root), toks))
    return out


def _treffer(daten, min_tokens):
    """Gleiche Fenster suchen, zu Blöcken verlängern, überlappende zusammenfassen und als
    [(relA, zA, eA, relB, zB, eB, n)] liefern – n = Token im Block, sortiert nach Größe."""
    buettel = {}
    for d, (_rel, toks) in enumerate(daten):
        for i in range(len(toks) - min_tokens + 1):
            buettel.setdefault(tuple(t for _z, t in toks[i:i + min_tokens]), []).append((d, i))
    kandidaten = set()
    for lst in buettel.values():
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                d1, i1 = lst[a]
                d2, i2 = lst[b]
                if d1 == d2 and abs(i1 - i2) < min_tokens:
                    continue  # überlappende Fenster im selben File: kein eigenes Paar
                if (d1, i1) > (d2, i2):
                    d1, i1, d2, i2 = d2, i2, d1, i1
                kandidaten.add((d1, i1, d2, i2))
    treffer = set()
    for d1, i1, d2, i2 in sorted(kandidaten):
        t1, t2 = daten[d1][1], daten[d2][1]
        gleiche = d1 == d2
        xa, ya = i1 + min_tokens, i2 + min_tokens  # vorwärts vom Fensterende
        while xa < len(t1) and ya < len(t2) and t1[xa][1] == t2[ya][1] \
                and not (gleiche and xa >= i2):  # im selben File: A darf nicht in B hinein wachsen
            xa += 1
            ya += 1
        xb, yb = i1, i2  # rückwärts vom Fensteranfang
        while xb > 0 and yb > 0 and t1[xb - 1][1] == t2[yb - 1][1] \
                and not (gleiche and yb <= xa):  # B darf nicht in A hinein wachsen
            xb -= 1
            yb -= 1
        treffer.add((d1, xb, xa, d2, yb, ya))  # halboffen: [xb, xa) bzw. [yb, ya)
    fremd, gleich = [], {}
    for t in sorted(treffer):
        (gleich.setdefault(t[0], []) if t[0] == t[3] else fremd).append(t)
    zusammen = []
    for t in sorted(fremd):  # über Filepaaren: überlappende Treffer zusammenfassen
        p = zusammen[-1] if zusammen else None
        if p and p[0] == t[0] and p[3] == t[3] and t[1] < p[2] and t[4] < p[5]:
            zusammen[-1] = (p[0], min(p[1], t[1]), max(p[2], t[2]), p[3], min(p[4], t[4]), max(p[5], t[5]))
        else:
            zusammen.append(t)
    for lst in gleich.values():  # im selben File: linkestes nicht überlappendes behalten, Rest verwerfen
        behalten = []
        for t in sorted(lst):
            if not any((t[1] < k[2] and k[1] < t[2]) or (t[4] < k[5] and k[4] < t[5]) for k in behalten):
                behalten.append(t)
        zusammen += behalten
    out = []
    for d1, xb, xa, d2, yb, ya in zusammen:
        rel1, t1 = daten[d1]
        rel2, t2 = daten[d2]
        out.append((rel1, t1[xb][0], t1[xa - 1][0], rel2, t2[yb][0], t2[ya - 1][0], xa - xb))
    out.sort(key=lambda p: (-p[6], p[3], p[4], p[0], p[1]))
    return out


def finden(root=HIER, diff=None, min_tokens=40):
    """[(Datei A, Zeile A, Ende A, Datei B, Zeile B, Ende B, n)] – Paare ähnlicher Blöcke, sortiert
    nach Größe. diff: Commit-Rev – nur Paare, deren eine Seite in den Zeilen des Commits liegt."""
    daten = dateien(root)
    if not daten:
        return []
    treffer = _treffer(daten, min_tokens)
    if diff:
        geaendert = commit_diff.geaenderte_zeilen(root, diff)

        def liegt(datei, von, bis):
            zs = geaendert.get(datei)
            return bool(zs) and any(von <= z <= bis for z in zs)

        treffer = [t for t in treffer if liegt(t[0], t[1], t[2]) or liegt(t[3], t[4], t[5])]
    return treffer


def bausteine(root=HIER):
    """Namen der Bausteine aus dem Abschnitt „Querschnitt" von docs/funktionen.md: Backtick-Wörter,
    `App.`-/`Quelle.`-Präfixe abgeschnitten, Dateinamen fallen weg."""
    text = lesen(os.path.join(root, "docs", "funktionen.md"))
    if text is None:
        return set()
    teile = text.split("## Querschnitt", 1)
    if len(teile) < 2:
        return set()
    namen = set()
    for zelle in re.findall(r"`([^`]+)`", teile[1].split("\n## ", 1)[0]):
        if re.search(r"\.(py|md|js|sh|toml|css)\b", zelle):
            continue  # Dateiname, kein Funktionsname
        for n in re.findall(r"[A-Za-z_][\w]*", zelle):
            if n not in ("App", "Quelle") and len(n) > 1:
                namen.add(n)
    return namen


def einordnung(root, datei, von, bis, namen):
    """Name des Bausteins, in dem der Block [von, bis] liegt – für --funktionen.
    Python: der Block liegt innerhalb einer Definition mit Baustein-Namen.
    JS: der Block enthält die Definition einer Baustein-Funktion. None, wenn nichts passt."""
    text = lesen(os.path.join(root, datei))
    if text is None:
        return None
    if datei.endswith(".py"):
        try:
            baum = ast.parse(text)
        except SyntaxError:
            return None
        for k in ast.walk(baum):
            if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)) and k.name in namen \
                    and k.lineno <= von and bis <= (k.end_lineno or k.lineno):
                return k.name
        return None
    zeilen = text.split("\n")
    for n in sorted(namen):
        muster = re.compile(r"(?:function\s+" + re.escape(n) + r"\b|(?:const|let|var)\s+" + re.escape(n)
                            + r"\s*=|\b" + re.escape(n) + r"\s*[:=]\s*(?:async\s*)?(?:\(|function\b|[\w$]+\s*=>)"
                            r"|\b" + re.escape(n) + r"\s*\([^)]*\)\s*\{)")
        for i, z in enumerate(zeilen, 1):
            if von <= i <= bis and muster.search(z):
                return n
    return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    diff, min_tokens, funktionen = None, 40, False
    i = 0
    while i < len(argv):
        if argv[i] == "--diff":
            i += 1
            if i >= len(argv):
                print("--diff braucht eine Revision", file=sys.stderr)
                sys.exit(2)
            diff = argv[i]
        elif argv[i] == "--min":
            i += 1
            try:
                min_tokens = int(argv[i])
            except ValueError:
                min_tokens = 0
            if min_tokens < 2:
                print("--min braucht eine Zahl ab 2", file=sys.stderr)
                sys.exit(2)
        elif argv[i] == "--funktionen":
            funktionen = True
        else:
            print(f"Unbekanntes Argument: {argv[i]} "
                  f"(Aufruf: dubletten.py [--diff REV] [--min N] [--funktionen])", file=sys.stderr)
            sys.exit(2)
        i += 1
    out = finden(HIER, diff, min_tokens)
    namen = bausteine(HIER) if funktionen else ()
    for rel_a, z_a, e_a, rel_b, z_b, e_b, n in out:
        zeile = f"{rel_a}:{z_a}–{e_a} ↔ {rel_b}:{z_b}–{e_b}, {n} Tokens"
        if funktionen:
            b = einordnung(HIER, rel_a, z_a, e_a, namen) or einordnung(HIER, rel_b, z_b, e_b, namen)
            if b:
                zeile += f" – Baustein `{b}` gibt es schon"
        print(zeile)
    if diff:
        print(f"(nur Paare, deren eine Seite in den Zeilen von {diff} liegt)")
    if out:
        sys.exit(f"\n{len(out)} Paar(e) ähnlicher Blöcke (ab {min_tokens} Token)")
    print(f"Dubletten: keine ähnlichen Blöcke (ab {min_tokens} Token) in src/merge_train")


if __name__ == "__main__":
    main()