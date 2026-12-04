"""Frachtbrief: was ein Waggon mitführt, ohne selbst Diff zu sein (docs/plugins.md, „Plugin-Arten“), etwa das Ticket zum
Branch oder der Anlass eines Laufs. Ein Geber ist eine Unterklasse von Frachtbrief in FRACHTBRIEFE. Die Seite zeigt jeden
Brief über dem Diff (Teil „frachtbrief“ unter dem Kopf, scrollt mit weg, auch im Tausch), der Wagen im Zug seine Marke
als zweite Zeile und Titel samt Stand im Tooltip."""
import html

FELDER = ("titel", "text", "link", "stand", "marke", "leer")


class Frachtbrief:
    name = titel = None

    def an(self):
        return True

    def frachtbrief(self, waggon):
        """Brief zum Waggon oder None: {titel, text, link, stand, marke, leer}, nur titel muss sein. text: langer Text
        (vorformatiert), link: http(s)-Adresse nach außen, stand: Stand beim Anbieter (kurz), marke: zweite Zeile am Wagen
        (ohne: der Wagen bleibt, wie seine Quelle ihn baut), leer: Hinweis, dass etwas fehlt (blass). Läuft bei jedem
        Zug- und Seitenbau: nur Gepuffertes lesen (holen in Quelle.vorher_holen)."""
        return None


FRACHTBRIEFE = []


def frachtbriefe(waggon):
    """Die Briefe aller eingeschalteten Geber zum Waggon, jeder auf FELDER beschränkt (unbekannte Felder fallen weg)."""
    briefe = []
    for geber in FRACHTBRIEFE:
        if geber.an():
            b = geber.frachtbrief(waggon)
            if b and b.get("titel"):
                briefe.append({f: b.get(f) for f in FELDER})
    return briefe


def link_sicher(link):
    """Nur http(s)-Adressen werden Links (kein javascript: o. ä. aus fremden Daten)."""
    return isinstance(link, str) and link.startswith(("https://", "http://"))


def frachtbrief_html(briefe):
    """Die Briefe über dem Diff: Titel (verlinkt, wenn link sicher ist), Stand, Text."""
    e = html.escape
    teile = []
    for b in briefe:
        titel = e(str(b["titel"]))
        if link_sicher(b.get("link")):
            titel = f'<a href="{e(b["link"])}" target="_blank" rel="noopener">{titel}</a>'
        stand = f' <span class="badge">{e(str(b["stand"]))}</span>' if b.get("stand") else ""
        text = f'<pre>{e(str(b["text"]))}</pre>' if b.get("text") else ""
        teile.append(f'<div class="frachtbrief{" leer" if b.get("leer") else ""}"><b>{titel}</b>{stand}{text}</div>')
    return "".join(teile)


def frachtbrief_wagen(wagen, briefe):
    """Wagen im Zug (wagen_eintrag) um die Briefe ergänzen: Marke als zweite Zeile, Titel und Stand im Tooltip."""
    for b in briefe:
        if b.get("marke"):
            wagen["zeile2"] = str(b["marke"])[:80]
        zeile = str(b["titel"]) + (f' ({b["stand"]})' if b.get("stand") else "")
        wagen["titel"] = f'{wagen.get("titel") or ""}\n{zeile}'.strip()
    return wagen
