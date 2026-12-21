"""Plugins (docs/plugin-schnittstelle.md): je ein Ordner plugins/<name>/ mit __init__.py, das PLUGIN bereitstellt. Geladen
werden nur die Namen aus der Einstellung `plugins`, und nur, wenn ihr `braucht` zur SCHNITTSTELLE passt. Ein Plugin
steuert Waggon-Arten, Quellen, Schichten, Frachtbriefe, Routen (beim Import mit server.route), JS und CSS bei. Kein
Plugin ist hier oder sonst im Kern genannt: der Ordner und die Einstellung reichen.

Ein Plugin, das nicht lädt (fehlt, Fehler beim Import, andere Schnittstelle), hält den Server nicht auf: der Grund steht
in FEHLER (HUD, merge-train status) und im Log."""
import importlib, importlib.util, pkgutil, re, sys
from ..einstellungen import KONF
from ..waggon import ARTEN
from ..frachtbrief import FRACHTBRIEFE
from .. import quellen, schicht, server, web

# (erste, zweite Zahl): Neues mit Standard (Hook, Platz, Baustein) erhöht die zweite, was ein Plugin brechen kann
# (umbenannt, andere Signatur, weggefallen) die erste. Was dazugehört, steht in docs/plugin-schnittstelle.md.
SCHNITTSTELLE = (1, 3)
NAME = re.compile(r"[a-z_]+")  # Ordnername: kein Pfad aus der Einstellung


class Plugin:
    """Was ein Plugin beisteuert. einstellungen: Standardwerte seines Abschnitts [<name>] in der Einstellung. js/css:
    Dateien in seinem Ordner, ans Bündel der Diff-Seiten gehängt (nach den Kern-Dateien, in dieser Reihenfolge).
    schichten: Instanzen von Schicht (ihr logo liest der Lader aus dem Ordner)."""

    def __init__(self, name, titel, braucht, einstellungen=None, arten=(), quellen=(), frachtbriefe=(), schichten=(),
                 js=(), css=()):
        self.name, self.titel, self.braucht = name, titel, tuple(braucht)
        self.einstellungen = dict(einstellungen or {})
        self.arten, self.quellen, self.frachtbriefe = list(arten), list(quellen), list(frachtbriefe)
        self.schichten = list(schichten)
        self.js, self.css = list(js), list(css)

    def einstellung(self, schluessel):
        """Wert aus dem Abschnitt [<name>] der Einstellung, sonst der Standard aus einstellungen."""
        abschnitt = KONF.get(self.name)
        return (abschnitt if isinstance(abschnitt, dict) else {}).get(schluessel, self.einstellungen[schluessel])


GELADEN = {}  # Name → Plugin
FEHLER = []   # je nicht geladenem Plugin ein Satz


def passt(braucht):
    """Gleiche erste Zahl, und der Kern hat mindestens die zweite."""
    return len(braucht) == 2 and braucht[0] == SCHNITTSTELLE[0] and braucht[1] <= SCHNITTSTELLE[1]


def eingeschaltet():
    """Namen aus der Einstellung `plugins` (Liste oder ein Name)."""
    p = KONF.get("plugins") or []
    return [p] if isinstance(p, str) else [n for n in p if isinstance(n, str)]


def _routen_stand():
    return dict(server.ROUTEN), list(server.PRAEFIX_ROUTEN)


def _routen_zurueck(stand):
    server.ROUTEN.clear(); server.ROUTEN.update(stand[0])
    server.PRAEFIX_ROUTEN[:] = stand[1]


def _laden(name):
    """Plugin importieren und prüfen. Rückgabe ((Plugin, JS, CSS), None) oder (None, Grund)."""
    if not NAME.fullmatch(name):
        return None, "ungültiger Name (nur a–z und _)"
    if importlib.util.find_spec(f"{__name__}.{name}") is None:
        return None, f"kein Ordner plugins/{name}/ (auf diesem Branch nicht dabei?)"
    vorher = _routen_stand()
    try:
        modul = importlib.import_module(f"{__name__}.{name}")
        p = getattr(modul, "PLUGIN", None)
        if not isinstance(p, Plugin) or p.name != name:
            raise ValueError("kein PLUGIN = Plugin(name=…) mit diesem Namen")
        if not passt(p.braucht):
            raise ValueError(f"braucht Schnittstelle {'.'.join(map(str, p.braucht))}, der Kern hat "
                             f"{'.'.join(map(str, SCHNITTSTELLE))}")
        js = "".join("\n" + pkgutil.get_data(modul.__name__, d).decode("utf-8") for d in p.js)
        css = "".join("\n" + pkgutil.get_data(modul.__name__, d).decode("utf-8") for d in p.css)
        for s in p.schichten:
            if s.logo:
                s.logo_svg = pkgutil.get_data(modul.__name__, s.logo).decode("utf-8")
    except Exception as e:  # ein kaputtes Plugin darf den Server nicht aufhalten
        _routen_zurueck(vorher)  # seine Routen gehen mit
        return None, f"{type(e).__name__}: {e}"
    return (p, js, css), None


def laden():
    """Die eingeschalteten Plugins laden und eintragen (einmal, beim Import dieses Moduls)."""
    for name in eingeschaltet():
        if name in GELADEN:
            continue
        erg, grund = _laden(name)
        if grund:
            FEHLER.append(f"Plugin {name} nicht geladen: {grund}")
            print(f"merge-train: {FEHLER[-1]}", file=sys.stderr)
            continue
        p, js, css = erg
        ARTEN.extend(p.arten)
        quellen.QUELLEN.extend(p.quellen)
        quellen.QUELLE_JE_ART.update({q.art: q for q in p.quellen})
        schicht.SCHICHTEN.extend(p.schichten)
        FRACHTBRIEFE.extend(p.frachtbriefe)
        web.buendel_erweitern(js, css)
        GELADEN[name] = p


laden()
