"""CSS, JavaScript und Bilder der Seiten (liegen als Dateien in web/)."""
import base64, pkgutil


def _text(name):
    return "\n" + pkgutil.get_data(__package__, "web/" + name).decode("utf-8")


CSS = _text("basis.css")
CSS_REVIEW = _text("review.css")
# Seiten-Skripte, in dieser Reihenfolge in einem <script> (jede Datei in eigener Funktion, gemeinsam nur über App):
# Diff-Seiten alle, Startseite nur JS_START.
JS_DATEIEN = ("app.js", "navigation.js", "zeichnungen.js", "zug.js", "gleisansicht.js", "diff.js", "review.js", "review_gitlab.js", "hud.js", "toasts.js", "bahnhof.js",
              "beobachten.js", "tausch.js")
JS_START_DATEIEN = ("app.js", "zeichnungen.js", "zug.js", "gleisansicht.js", "bahnhof.js", "hud.js", "toasts.js")
JS = "".join(_text(n) for n in JS_DATEIEN)
JS_START = "".join(_text(n) for n in JS_START_DATEIEN)
FAVICON = _text("favicon.svg")
# Weniger Bewegung (QR6): die Klasse html.ruhig am <html> muss vor dem ersten Malen stehen – das Inline-Skript
# im Kopf der Seiten (RUHIG_SKRIPT, gleich nach dem <style>) setzt sie aus beiden Signalen (Tafel-Häkchen
# localStorage.bewegung und Geräte-Einstellung) und hört auf Wechsel der Geräte-Einstellung. web/zug.js liest
# nur noch die Klasse (bewegt), das Tafel-Häkchen ruft window.ruhigSetzen noch einmal auf (web/hud.js). Der
# Ausdruck steht genau einmal hier: das Bündel (Ende des Body) rechnet ihn nicht noch einmal.
RUHIG_AUSDRUCK = ("(function(){try{if(localStorage.bewegung==='1')return true}catch(_){}"
                  "return matchMedia('(prefers-reduced-motion: reduce)').matches})()")
RUHIG_SKRIPT = ("window.ruhigSetzen=()=>document.documentElement.classList.toggle('ruhig'," + RUHIG_AUSDRUCK +
                ");window.ruhigSetzen();"
                "try{matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change',window.ruhigSetzen)}catch(_){}")


def buendel_erweitern(js, css):
    """JS und CSS eines geladenen Plugins an die Bündel der Diff-Seiten hängen (plugins.laden; die Seiten lesen
    web.JS und web.CSS_REVIEW beim Bauen)."""
    global JS, CSS_REVIEW
    JS += js
    CSS_REVIEW += css


def bild(name):
    """Bild aus web/ als Text (SVG), z. B. das Logo einer Quelle."""
    return _text(name).strip()
ICON = '<link rel="icon" type="image/svg+xml" href="/favicon.svg">'
BAHNHOF_BILD = base64.b64encode(pkgutil.get_data(__package__, "web/bahnhof.webp")).decode()  # für eine data:-URL
