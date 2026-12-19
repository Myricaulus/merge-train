"""Rich-Diff für Markdown: eine geänderte Datei als gerendertes Dokument, gelöschter Text rot durchgestrichen,
neuer Text grün unterlegt.

Erst den Quelltext vergleichen, dann rendern – nie umgekehrt (kein Vergleich von fertigem HTML):
1. Beide Fassungen mit markdown_it in Blöcke zerlegen (jedes Token der obersten Ebene mit Zeilenbereich ist ein
   Block: Absatz, Überschrift, ganze Liste, Tabelle, Codeblock, Zitat, Trennlinie).
2. Die Blöcke mit SequenceMatcher über ihren Quelltext zuordnen.
3. gleiche Blöcke normal rendern, inserted in <div class="md-dazu">, deleted in <div class="md-weg">; zusammen-
   gehörige Paare, die sich ähneln (AEHNLICH), wortweise mischen (Schritt 4), sonst alt als md-weg und neu als md-dazu.
4. Wortweise: beide Quelltexte in Wörter und Leerraum zerlegen, SequenceMatcher darüber, geänderte Stücke mit
   Zeichen aus dem Unicode-Privatbereich umschließen (gelöschtes direkt vor dem neuen). Den gemischten Quelltext
   einmal rendern und erst danach die Zeichen durch <del class="md">/<ins class="md"> ersetzen. Landet ein Zeichen
   in einem Attribut (roh oder prozentkodiert als %EE%80%80 …), wird es dort ersatzlos entfernt; bleibt ein
   öffnendes ohne schließendes Zeichen übrig oder wirft das Rendern, fällt der Block auf md-weg/md-dazu zurück.
   Nie kaputtes HTML ausgeben.
5. Jeder Block trägt data-a/data-b (erste Zeile seines Bereichs, 1-basiert, alte bzw. neue Fassung).

Codeblöcke werden nicht gemischt, sondern zeilenweise zugeordnet und mit intraline markiert (Syntaxklassen über
lexer_fuer/zeilen_tokens/klasse aus syntax.py, Lexer nach Sprachname). Ohne markdown_it (MARKDOWN False) gibt es
keine Vorschau – diff_html baut dann keinen Umschalter."""
import difflib, os, re

try:
    from markdown_it import MarkdownIt
    from markdown_it.common.normalize_url import validateLink
    from markdown_it.common.utils import escapeHtml, unescapeAll
    from markdown_it.renderer import RendererHTML
    MARKDOWN = True
except ImportError:
    MARKDOWN = False

from .syntax import AEHNLICH, darstellen, intraline, zeilen_paare, zeilen_tokens

MARKDOWN_ENDUNGEN = (".md", ".markdown")
CODE_TYPEN = ("fence", "code_block")
ZU_GROSS = 200_000  # eine Datei über dieser Größe (Zeichen) bekommt keine Vorschau, sondern einen Hinweis

WEG_AUF, WEG_ZU = "\uE000", "\uE001"  # gelöschtes Stück im gemischten Quelltext
NEU_AUF, NEU_ZU = "\uE002", "\uE003"  # neues Stück im gemischten Quelltext

_MD = None
_RENDER = None  # RendererInstanz für renderInlineAsText (Alt-Text eines Bildes)


def ist_markdown(pfad):
    return bool(pfad) and os.path.splitext(pfad)[1].lower() in MARKDOWN_ENDUNGEN


def _link_offen(tokens, idx, options, env):
    """<a> wie sonst, aber mit target/rel: Links aus MRs fremder Leute öffnen sich nicht im selben Fenster."""
    token = tokens[idx]
    aus = f'<a href="{escapeHtml(token.attrGet("href") or "")}" target="_blank" rel="noopener noreferrer"'
    title = token.attrGet("title")
    if title:
        aus += f' title="{escapeHtml(title)}"'
    return aus + ">"


def _bild(tokens, idx, options, env):
    """Bild als Link mit Alt-Text (🖼 alt): nichts wird nachgeladen, weder externe (Tracking) noch relative."""
    token = tokens[idx]
    alt = _RENDER.renderInlineAsText(token.children, options, env) if token.children else (token.content or "")
    src = token.attrGet("src") or ""
    if src and validateLink(src):
        return f'<a href="{escapeHtml(src)}" target="_blank" rel="noopener noreferrer">🖼 {escapeHtml(alt)}</a>'
    return f"🖼 {escapeHtml(alt)}"


def _syntax_hervorheben(inhalt, sprache, _attrs):
    """highlight-Option von markdown_it: Codeblock mit denselben Syntaxklassen wie der Diff. None = schlicht."""
    toks = zeilen_tokens(inhalt, None, sprache=sprache) if sprache else None
    if toks is None:
        return None
    zeilen = []
    for i, roh in enumerate(inhalt.split("\n")):
        zeilen.append(darstellen(toks[i] if i < len(toks) else None, roh, [], ""))
    return "\n".join(zeilen)


def _md():
    global _MD, _RENDER
    if _MD is None:
        _RENDER = RendererHTML()
        _MD = MarkdownIt("commonmark", {"html": False, "highlight": _syntax_hervorheben}).enable("table").enable("strikethrough")
        _MD.renderer.rules["link_open"] = _link_offen
        _MD.renderer.rules["image"] = _bild
    return _MD


def md_rendern(text):
    """Markdown-Text als HTML: rohes HTML bleibt Text (html False), gefährliche Links bleibt Text
    (Standard-validateLink), Bilder werden als 🖼-Link gezeigt, Links öffnen in einem neuen Tab."""
    if not MARKDOWN or not text:
        return ""
    return _md().render(text, {})


def md_bloecke(text):
    """Text in Blöcke zerlegen. Je Block: typ (erstes Token), anfang/ende (0-basiert, ende exclusive),
    text (Quelltext mit abschließendem Zeilenumbruch), info und inhalt (bei Codeblöcken)."""
    if not text or not text.strip():
        return []
    zeilen = text.split("\n")
    bloecke, aktiv, tiefe = [], [], 0
    for t in _md().parse(text, {}):
        vor = tiefe
        tiefe += t.nesting
        if aktiv:
            aktiv.append(t)
        elif t.map is not None and vor == 0:
            aktiv = [t]
        if aktiv and tiefe == 0 and t.nesting <= 0:
            bloecke.append(_block(aktiv, zeilen))
            aktiv = []
    if aktiv:
        bloecke.append(_block(aktiv, zeilen))
    return bloecke


def _block(tokens, zeilen):
    mit_map = [t.map for t in tokens if t.map is not None]
    anfang = min(m[0] for m in mit_map)
    ende = max(m[1] for m in mit_map)
    b = {"typ": tokens[0].type, "anfang": anfang, "text": "\n".join(zeilen[anfang:ende]) + "\n", "info": "", "inhalt": ""}
    if b["typ"] in CODE_TYPEN:
        b["info"] = unescapeAll(tokens[0].info or "").strip()
        b["inhalt"] = tokens[0].content
    return b


def md_mischen(alt, neu):
    """Zwei Blockquelltexte wortweise mischen: geänderte Stücke in Private-Bereich-Zeichen (gelöschtes direkt vor
    dem neuen). Wörter und Leerraum als Token, damit der Quelltext exakt wieder zusammensetzbar bleibt."""
    ta, tb = re.findall(r"\S+|\s+", alt), re.findall(r"\S+|\s+", neu)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    aus = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            aus.append("".join(ta[i1:i2]))
        else:
            if i2 > i1:
                aus.append(WEG_AUF + "".join(ta[i1:i2]) + WEG_ZU)
            if j2 > j1:
                aus.append(NEU_AUF + "".join(tb[j1:j2]) + NEU_ZU)
    return "".join(aus)


_MARKER = re.compile(f"([{WEG_AUF}{WEG_ZU}{NEU_AUF}{NEU_ZU}])")
_ATTRZEICHEN = re.compile(f"[{WEG_AUF}{WEG_ZU}{NEU_AUF}{NEU_ZU}]|%EE%80%8[0-3]", re.IGNORECASE)


def _marker_setzen(h):
    """Gezeichnete Privatbereich-Zeichen durch <del class="md">/<ins class="md"> ersetzen; in Tags (Attribute)
    ersatzlos entfernen, roh oder prozentkodiert. None, wenn ein Zeichen offen blieb – dann fällt der Block zurück."""
    aus, del_offen, neu_offen = [], 0, 0
    for stueck in re.split(r"(<[^>]*>)", h):
        if stueck.startswith("<"):
            aus.append(_ATTRZEICHEN.sub("", stueck))
            continue
        for teil in _MARKER.split(stueck):
            if teil == WEG_AUF:
                aus.append('<del class="md">')
                del_offen += 1
            elif teil == WEG_ZU:
                if del_offen:
                    aus.append("</del>")
                    del_offen -= 1
            elif teil == NEU_AUF:
                aus.append('<ins class="md">')
                neu_offen += 1
            elif teil == NEU_ZU:
                if neu_offen:
                    aus.append("</ins>")
                    neu_offen -= 1
            elif teil:
                aus.append(teil)
    return None if del_offen or neu_offen else "".join(aus)


def _daten_inject(h, a, b):
    """data-a/data-b (erste Zeile, 1-basiert) am ersten Tag des gerenderten Blocks."""
    daten = (f' data-a="{a["anfang"] + 1}"' if a is not None else "") + (f' data-b="{b["anfang"] + 1}"' if b is not None else "")
    if not daten:
        return h
    m = re.match(r"(\s*)(<[\w-]+)", h)
    if m:
        return h[:m.end()] + daten + h[m.end():]
    return f"<div{daten}>{h}</div>" if h else ""


def _block_html(a, b, typ=None):
    """Block rendern: a = alte, b = neue Fassung (bei insert/delete eine None). typ None = unverändert,
    sonst Rahmen md-dazu/md-weg mit der DatenZeile seiner Fassung."""
    insides = md_rendern((a if a is not None else b)["text"])
    if not insides:
        return ""
    if typ:
        daten = (f' data-a="{a["anfang"] + 1}"' if a is not None else "") + (f' data-b="{b["anfang"] + 1}"' if b is not None else "")
        return f'<div class="md-{typ}"{daten}>{insides}</div>'
    return _daten_inject(insides, a, b)


def _code_toks(b):
    sprache = b["info"].split(maxsplit=1)[0] if b["info"] else ""
    return zeilen_tokens(b["inhalt"], None, sprache=sprache) if sprache else None


def _code_html(a, b):
    """Zwei Codeblöcke: Zeilen zuordnen, geänderte zeilenweise mit intraline markieren (nie über die
    Privatbereich-Zeichen), Syntaxklassen je Fassung über ihren Sprachnamen."""
    alte, neue = a["inhalt"].splitlines(), b["inhalt"].splitlines()
    sm = difflib.SequenceMatcher(None, alte, neue, autojunk=False)
    z = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            z.extend((" ", l) for l in alte[i1:i2])
        else:
            z.extend(("-", l) for l in alte[i1:i2])
            z.extend(("+", l) for l in neue[j1:j2])
    toks_a, toks_b = _code_toks(a), _code_toks(b)

    def tok(tabelle, nr):
        return tabelle[nr - 1] if tabelle and 0 < nr <= len(tabelle) else None

    aus, nr_a, nr_b, i = [], 1, 1, 0
    while i < len(z):
        if z[i][0] == " ":
            aus.append(darstellen(tok(toks_b, nr_b), z[i][1], [], ""))  # Kontext: links derselbe Text wie rechts
            nr_a += 1
            nr_b += 1
            i += 1
            continue
        weg, dazu = [], []
        while i < len(z) and z[i][0] == "-":
            weg.append(z[i][1])
            i += 1
        while i < len(z) and z[i][0] == "+":
            dazu.append(z[i][1])
            i += 1
        for ta, tb in zeilen_paare(weg, dazu):
            ba, bb = intraline(ta, tb) if ta is not None and tb is not None else ([], [])
            if ta is not None:
                aus.append(darstellen(tok(toks_a, nr_a), ta, ba, "del"))
                nr_a += 1
            if tb is not None:
                aus.append(darstellen(tok(toks_b, nr_b), tb, bb, "ins"))
                nr_b += 1
    return _daten_inject("<pre><code>" + "\n".join(aus) + ("\n" if aus else "") + "</code></pre>", a, b)


def _paar_html(a, b):
    """Zusammengehörige Blöcke einer Änderung: beide Codeblöcke zeilenweise markieren; ähnliche Paare wortweise
    mischen; sonst alte Fassung als md-weg und neue als md-dazu. Fehlt in einem Replace-Lauf eine Seite (unterschiedlich
    lange Runs), trägt der einzelne Block seinen eigenen Rahmen: gelöschter (a da, b weg) rot, neuer grün."""
    if a is None or b is None:
        return _block_html(a, b, "dazu" if a is None else "weg")
    if a["typ"] in CODE_TYPEN and b["typ"] in CODE_TYPEN:
        return _code_html(a, b)
    if difflib.SequenceMatcher(None, a["text"], b["text"], autojunk=False).ratio() >= AEHNLICH:
        try:
            roh = md_rendern(md_mischen(a["text"], b["text"]))
        except Exception:
            roh = ""
        gemischt = _marker_setzen(roh) if roh else None
        if gemischt is not None:
            return _daten_inject(gemischt, a, b)
    return _block_html(a, None, "weg") + _block_html(None, b, "dazu")


def _gleich_stueck(paar):
    """Zug unveränderter Blöcke (Paare alt/neu): mehr als 3 werden eingeklappt („… N unveränderte Abschnitte“,
    Klick klappt auf); die letzte Überschrift bleibt sichtbar, damit man weiß, wo man ist."""
    if len(paar) <= 3:
        return "".join(_block_html(a, b) for a, b in paar)
    k = max((i for i, (a, _) in enumerate(paar) if a["typ"] == "heading_open"), default=None)
    halten = [paar[k]] if k is not None else []
    versteckt = [x for i, x in enumerate(paar) if i != k]
    return ("".join(_block_html(a, b) for a, b in halten)
            + f'<details class="md-luecke"><summary>… {len(versteckt)} unveränderte Abschnitte</summary>'
            + "".join(_block_html(a, b) for a, b in versteckt) + "</details>")


def md_diff_html(alt_text, neu_text):
    """Vorschau einer geänderten Markdown-Datei: Blöcke zuordnen, markieren, Unverändertes einklappen.
    Ohne markdown_it: ""."""
    if not MARKDOWN:
        return ""
    alte, neue = md_bloecke(alt_text or ""), md_bloecke(neu_text or "")
    zuordnung = difflib.SequenceMatcher(None, [b["text"] for b in alte], [b["text"] for b in neue], autojunk=False)
    stuecke, gleich = [], []

    def zug_ende():
        if gleich:
            stuecke.append(_gleich_stueck(gleich))
            gleich.clear()

    for op, i1, i2, j1, j2 in zuordnung.get_opcodes():
        if op == "equal":
            gleich.extend(zip(alte[i1:i2], neue[j1:j2]))
            continue
        zug_ende()
        if op == "insert":
            stuecke += [_block_html(None, b, "dazu") for b in neue[j1:j2]]
        elif op == "delete":
            stuecke += [_block_html(a, None, "weg") for a in alte[i1:i2]]
        else:  # replace: Blöcke paarweise
            for k in range(max(i2 - i1, j2 - j1)):
                stuecke.append(_paar_html(alte[i1 + k] if i1 + k < i2 else None,
                                          neue[j1 + k] if j1 + k < j2 else None))
    zug_ende()
    return "".join(stuecke)
