#!/usr/bin/env python3
"""UI-Tests im echten Browser: Knöpfe der Diff-Seite klicken und prüfen, was beim Server ankommt.

  python3 tests/test_ui.py [fall[:teil] …]      Fälle: lokal, ohne, mr, mr-ohne, gemischt und die der Plugins
                                                (Standard: alle; die Fälle des Kerns mit allen Teilen des Kerns,
                                                gemischt und die der Plugins nur mit ihren, NUR_TEILE)

Fälle: lokal (Test-Repo aus werkzeug/seiten_vergleich.py, „senden“ startet einen Befehl), ohne (dasselbe, aber kein
Agent eingerichtet), mr (MR !1 über tests/fake-glab, Agent Claude aus [agenten]), mr-ohne (MR ohne Agent), gemischt (der Klon von
!1 als lokales Projekt, für „MR erstellen“). Dazu die Fälle und Teile der Plugins dieses Branches
(src/merge_train/plugins/<name>/tests/ui.py, plugin_faelle; docs/plugin-schnittstelle.md, „Tests“). Baut den Arbeitsstand aus src/ in
einen Temp-Ordner, startet je Fall einen eigenen Server (eigener Port und Daten, nie der des Nutzers) und ein frisches
headless Chromium (DevTools über --remote-debugging-pipe, ohne Node). Ohne Chromium: übersprungen (Exit 0).
JS-Fehler auf der Seite (Runtime.exceptionThrown) lassen jeden Teil scheitern.

Hänger: Jeder Teil meldet „▶ fall:teil“, bevor er beginnt, und „✓ fall:teil (n s)“ bzw. „✗ …“ danach. Ein CDP-Aufruf
ohne Antwort bricht nach Pipe.FRIST ab (perf/cdp_messung.py), ein Teil nach TEIL_FRIST Sekunden (Umgebung
MT_UI_FRIST); beides wird ein ✗ mit Stack, und die übrigen Teile laufen weiter. Die gemessenen Dauern stehen in
.git/merge-train-ui-dauer (JSON, „fall:teil“ → Sekunden des letzten grünen Laufs); ./testen --liste zeigt sie.
"""
import glob, importlib.util, json, os, shutil, signal, subprocess, sys, tempfile, time, traceback, urllib.parse
import urllib.request

HIER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path[:0] = [os.path.join(HIER, "werkzeug"), os.path.join(HIER, "perf")]
from cdp_messung import Pipe  # noqa: E402
from log_pruefen import log_pruefen  # noqa: E402  (LS1: Server-Log je Fall prüfen)
from seiten_vergleich import Server, bauen, git, test_repo  # noqa: E402


def chromium():
    for name in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome"):
        if shutil.which(name):
            return shutil.which(name)
    treffer = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    return treffer[-1] if treffer else None


class Browser:
    def __init__(self, exe):
        self.c = Pipe(exe, False)
        ziel = self.c.rufen("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.s = self.c.rufen("Target.attachToTarget", {"targetId": ziel, "flatten": True})["sessionId"]
        self.c.rufen("Page.enable", sitzung=self.s)
        self.c.rufen("Runtime.enable", sitzung=self.s)

    def laden(self, url):
        self.c.rufen("Page.navigate", {"url": url}, sitzung=self.s)
        self.c.warten("Page.loadEventFired", self.s)

    def js(self, ausdruck):
        r = self.c.rufen("Runtime.evaluate", {"expression": ausdruck, "returnByValue": True, "awaitPromise": True},
                         sitzung=self.s)
        if "exceptionDetails" in r:
            raise AssertionError(f"JS-Fehler in {ausdruck!r}: {r['exceptionDetails'].get('exception', {}).get('description')}")
        return r.get("result", {}).get("value")

    def warten_bis(self, ausdruck, timeout=8):
        ende = time.time() + timeout
        while time.time() < ende:
            if self.js(f"!!({ausdruck})"):
                return
            time.sleep(0.1)
        meldung = self.js("typeof App === 'undefined' ? document.title : App.meldung.textContent")
        raise AssertionError(f"wurde nicht wahr: {ausdruck} (Meldung der Seite: {meldung!r})")

    def tippen(self, text):
        self.c.rufen("Input.insertText", {"text": text}, sitzung=self.s)

    def taste(self, taste):
        for art in ("keyDown", "keyUp"):
            self.c.rufen("Input.dispatchKeyEvent", {"type": art, "key": taste, **({"text": taste} if len(taste) == 1 and art == "keyDown" else {})},
                         sitzung=self.s)

    def klicken(self, selektor):
        """Echter Mausklick auf die Mitte des Elements (trifft nur, was sichtbar und nicht verdeckt ist)."""
        # erst scrollen und zwei Frames warten: das Scrollen kann das Layout noch verschieben (Seitenleiste wird ganz
        # oben um den Himmel kürzer), dann erst die Koordinaten nehmen
        self.js(f"(e => e && e.scrollIntoView({{block: 'center'}}))(document.querySelector({json.dumps(selektor)}))")
        self.js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        r = self.js(f"(() => {{ const e = document.querySelector({json.dumps(selektor)}); if (!e) return null;"
                    "const r = e.getBoundingClientRect();"
                    "const x = r.x + r.width / 2, y = r.y + r.height / 2, oben = document.elementFromPoint(x, y);"
                    "return [x, y, e.disabled || e.hidden, e.contains(oben) ? null : oben && oben.outerHTML.slice(0, 120)]; })()")
        if r is None:
            raise AssertionError(f"{selektor} fehlt auf der Seite")
        x, y, aus, verdeckt = r
        if aus:
            raise AssertionError(f"{selektor} ist ausgegraut oder versteckt")
        if verdeckt:
            raise AssertionError(f"{selektor} ist verdeckt von {verdeckt}")
        for art in ("mousePressed", "mouseReleased"):
            self.c.rufen("Input.dispatchMouseEvent", {"type": art, "x": x, "y": y, "button": "left", "clickCount": 1},
                         sitzung=self.s)

    def fehler(self):
        """JS-Ausnahmen der Seite seit dem letzten Aufruf."""
        f = [m["params"]["exceptionDetails"] for m in self.c.events if m.get("method") == "Runtime.exceptionThrown"]
        self.c.events = [m for m in self.c.events if m.get("method") != "Runtime.exceptionThrown"]
        return [(d.get("exception") or {}).get("description") or d.get("text") for d in f]

    def zu(self):
        self.c.zu()


class Fall:
    """Ein Server mit einer Seite: mr = Kennung für die API, pfad = URL der Seite."""
    def __init__(self, srv, mr, pfad, startet, ziel, repo):
        """ziel: (Zielbranch, Datei, Zeile, Text dort) – eine Zeile, die im Stand der Seite anders lautet (siehe_ziel).
        repo: das Repo bzw. der Klon des Waggons."""
        self.srv, self.mr, self.pfad, self.startet, self.ziel, self.repo = srv, mr, pfad, startet, ziel, repo

    def faeden(self):
        q = urllib.parse.urlencode({"mr": self.mr, "k": self.srv.schluessel})
        return json.loads(urllib.request.urlopen(self.srv.url(f"/api/review?{q}")).read())["faeden"]

    def horcht(self):
        q = urllib.parse.urlencode({"mr": self.mr, "k": self.srv.schluessel})
        return json.loads(urllib.request.urlopen(self.srv.url(f"/api/review?{q}")).read()).get("horcht")

    def gesendet(self):
        return [m for k in self.faeden() for m in k["nachrichten"] if m["von"] == "ich" and m.get("gesendet")]

    def gesendet_warten(self, n, timeout=8):
        ende = time.time() + timeout
        while time.time() < ende:
            if len(self.gesendet()) >= n:
                return
            time.sleep(0.1)
        raise AssertionError(f"nach {timeout} s nicht {n} gesendet: {self.faeden()}")

    def entwurf(self, text):
        d = self.srv.post("/api/kommentar", {"mr": self.mr, "aktion": "neu", "gespraech": 1, "an": "Claude", "text": text})
        assert d.get("ok"), d


def fall_lokal(t, port, agent=True):
    ordner = bauen(t, None)
    repo = test_repo(t)
    for i in range(60):  # genug Dateien, dass die Liste links scrollt
        open(os.path.join(repo, f"viele_{i:02}.txt"), "w").write("".join(f"zeile {j}\n" for j in range(30)))
    # mehr Zeilen als SPAETER_ZEILEN: bleibt auch im nachgeladenen Rest zugeklappt (teil_rest)
    open(os.path.join(repo, "viele_gross.txt"), "w").write("".join(f"zeile {j}\n" for j in range(3001)))
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "viele Dateien")
    konfig = f'projekte = ["{repo}"]\ngitlab = false\nport = {port}\nleerlauf = 300\ndarstellung = "nebeneinander"\n' + ('feedback_befehl = "true"\n' if agent else "")
    return Fall(Server(ordner, repo, port, konfig), "projekt:probe", "/probe.html", agent,
                ("reviewed", "README.md", 3, "Nur zum Vergleichen."), repo)


def fall_mr(t, port, agent=True, lokal=False):
    """MR !1 über fake-glab. lokal: der Klon ist zugleich lokales Projekt mr-repo (Arbeitsstand gegen main)."""
    ordner = bauen(t, None)
    repo = os.path.join(t, "mr-repo")
    os.makedirs(os.path.join(repo, "tasks"))
    git(repo, "init", "-q", "-b", "main"); git(repo, "config", "user.email", "t@t"); git(repo, "config", "user.name", "t")
    git(repo, "remote", "add", "origin", "git@gitlab.example.com:gruppe/demo.git")
    open(os.path.join(repo, "App.cs"), "w").write("".join(f"// Zeile {i}\n" for i in range(1, 31)))
    open(os.path.join(repo, "bleibt.txt"), "w").write("".join(f"zeile {i}\n" for i in range(1, 41)))  # unverändert: liegt nie im Diff (Popup-Test der md-Links)
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "Start"); git(repo, "checkout", "-qb", "feature")
    open(os.path.join(repo, "App.cs"), "w").write("".join(f"// Zeile {i}{' neu' if i == 10 else ''}\n" for i in range(1, 31)))
    git(repo, "add", "App.cs"); git(repo, "commit", "-qm", "Neu")
    hw = os.path.join(repo, "tasks", "DEMO-1-review-markers.json")
    json.dump({"key": "DEMO-1", "branch": "feature", "agent": "Claude",
               "markers": [{"path": "App.cs", "needle": "Zeile 10 neu", "text": "Hinweis"}]}, open(hw, "w"))
    os.makedirs(os.path.join(t, "glab"))
    # mr_liste_minuten = 0: kein automatischer Listentakt – fake-glab filtert die Rollen nicht heraus und würde !1
    # als reviewer UND autor merken, damit wäre eigener_mr für alle späteren Teile false (anker, bereit)
    konfig = ((f'lokal = true\nprojekte = ["{repo}"]\n' if lokal else 'lokal = false\n') +
              f'glab = "{sys.executable} {HIER}/tests/fake-glab"\nport = {port}\nleerlauf = 300\ndarstellung = "nebeneinander"\n'
              f'browser = "true"\nhinweise = ["{repo}/tasks/*-review-markers.json"]\nmr_liste_minuten = 0\n' + ('[agenten]\nClaude = "true"\n' if agent else "")
              + ('[zweige."mr-repo"]\nvon = "main"\nbis = "arbeitsstand"\n' if lokal else ""))
    srv = Server(ordner, repo, port, konfig, {"FAKE_GLAB_REPO": repo, "FAKE_GLAB_STATE": os.path.join(t, "glab")})
    subprocess.run([sys.executable, os.path.join(ordner, "merge-train"), "agent", "zeigen", hw, "--nicht-oeffnen"],
                   env=dict(srv.umgebung, MERGE_TRAIN_AGENT="Claude"), capture_output=True, check=True, cwd=repo)
    return Fall(srv, "gitlab.example.com/gruppe/demo/1", "/mr/gitlab.example.com/gruppe/demo/1", agent,
                ("main", "App.cs", 10, "// Zeile 10"), repo)


def fall_gemischt(t, port):
    """Beide Quellen: die Seite des lokalen Waggons mr-repo (Klon von MR !1 mit GitLab-Origin), für „MR erstellen“."""
    f = fall_mr(t, port, lokal=True)
    return Fall(f.srv, "projekt:mr-repo", "/mr-repo.html", f.startet, f.ziel, f.repo)


FAELLE = {"lokal": fall_lokal, "ohne": lambda t, port: fall_lokal(t, port, agent=False), "mr": fall_mr,
          "mr-ohne": lambda t, port: fall_mr(t, port, agent=False), "gemischt": fall_gemischt}
NUR_TEILE = {"gemischt": ["mrerstellen"]}  # ohne Angabe laufen nur diese (die übrigen decken lokal und mr ab)


def seite(b, f, vorher=False, sofort=False):
    b.laden(f.srv.url(f.pfad))
    # Both comfort settings are set to known values (sofort as parameter, direkt on): the unknown state is only
    # exercised in the "optionen" part, there it is cleared explicitly.
    b.js(f"localStorage.promptVorher = {'1' if vorher else chr(39) * 2}; localStorage.sofort = {'1' if sofort else chr(39) * 2};"
         f" localStorage.direkt = '1'")
    b.laden(f.srv.url(f.pfad))
    b.warten_bis("typeof App !== 'undefined' && typeof App.zeichnen === 'function' || document.getElementById('feedback')")
    b.warten_bis("!document.getElementById('rest-hinweis')", timeout=30)  # Riesiger Diff: den Rest abgewartet


def dialog_text(b):
    b.warten_bis("document.querySelector('dialog.prompt-dialog[open] pre')")
    return b.js("[...document.querySelectorAll('dialog.prompt-dialog summary, dialog.prompt-dialog pre')]"
                ".map(x => x.textContent).join('\\n')")


def dialog_zu(b, knopf):
    b.js(f"[...document.querySelectorAll('dialog.prompt-dialog button')].find(x => x.textContent === '{knopf}').click()")
    b.warten_bis("!document.querySelector('dialog.prompt-dialog')")


def teil_senden(b, f):
    """„An Agent senden“ schickt den Entwurf ab (ohne Vorschau)."""
    vorher = len(f.gesendet())
    f.entwurf("Warum mal zwei?")
    seite(b, f)
    assert b.js("[...document.querySelectorAll('label.sofort')].every(l => l.closest('#ui-box'))"), \
        "Header ist entschlackt: kein „sofort senden“-Häkchen mehr (nur noch im Dialog)"
    b.warten_bis("!document.getElementById('feedback').disabled")
    b.klicken("#feedback")
    f.gesendet_warten(vorher + 1)


def teil_vorschau(b, f):
    """Mit „vor dem Senden zeigen“: erst der Dialog mit dem Text beim Abholen (auch ohne Agent), abbrechen sendet
    nichts, „senden“ schon."""
    f.entwurf("Vorschau bitte")
    vorher = len(f.gesendet())
    seite(b, f, vorher=True)
    b.warten_bis("!document.getElementById('feedback').disabled")
    b.klicken("#feedback")
    text = dialog_text(b)
    assert "Vorschau bitte" in text and "beim Abholen" in text, text
    assert ("Startprompt" in text) == f.startet, text
    dialog_zu(b, "abbrechen")
    time.sleep(1)
    assert len(f.gesendet()) == vorher, "abbrechen hat gesendet"
    b.klicken("#feedback")
    b.warten_bis("document.querySelector('dialog.prompt-dialog[open] .pd-senden')")
    b.klicken("dialog.prompt-dialog .pd-senden")
    f.gesendet_warten(vorher + 1)


def teil_zuletzt(b, f):
    """„📨“ nach dem Senden: was noch nicht abgeholt ist (so bekommt es der Agent) und ggf. der Startprompt."""
    f.entwurf("Und was kam an?")
    vorher = len(f.gesendet())
    seite(b, f)
    b.warten_bis("!document.getElementById('feedback').disabled")
    b.klicken("#feedback")
    f.gesendet_warten(vorher + 1)
    b.klicken("#prompt")
    text = dialog_text(b)
    assert "Und was kam an?" in text and "noch nicht abgeholt" in text, text
    assert ("Startprompt" in text) == f.startet, text
    dialog_zu(b, "schließen")


def neue_box(b):
    """Klick auf die Nummer der ersten sichtbaren Zeile der neuen Seite: neue Eingabebox."""
    assert b.js("(() => { document.getElementById('ui-zeile')?.removeAttribute('id');"
                "const td = [...document.querySelectorAll('main tr[data-b] td.n')].find(td => td.offsetParent &&"
                " td.textContent.trim() === td.closest('tr').dataset.b); if (td) td.id = 'ui-zeile'; return !!td; })()"), \
        "keine sichtbare Zeile mit Nummer"
    b.klicken("#ui-zeile")
    b.warten_bis("document.activeElement && document.activeElement.matches('main .kbox textarea')")
    b.js("document.getElementById('ui-box')?.removeAttribute('id'); document.activeElement.closest('.kbox').id = 'ui-box'")


def teil_eingabe(b, f):
    """Leere Eingabebox: Klicks im Rahmen (Beschriftung „sofort senden“, Häkchen) lassen sie offen, ein Klick daneben
    schließt sie."""
    seite(b, f)
    neue_box(b)
    b.klicken("#ui-box label.sofort")
    assert b.js("!!document.querySelector('#ui-box textarea')"), "Klick auf „sofort senden“ schließt die Box"
    b.klicken("#ui-box label.sofort input")
    assert b.js("!!document.querySelector('#ui-box textarea')"), "Klick aufs Häkchen schließt die Box"
    stil = b.js("(() => { const k = document.createElement('button'); k.disabled = true; document.querySelector('#ui-box .knoepfe')"
                ".append(k); const st = getComputedStyle(k), w = [st.borderTopStyle, st.cursor]; k.remove(); return w; })()")
    assert stil == ["dashed", "not-allowed"], f"ausgegrauter Knopf nicht deutlich: {stil}"
    b.klicken("#ui-box .kk > span")
    assert b.js("!!document.querySelector('#ui-box textarea')"), "Klick in den Rahmen schließt die Box"
    b.js("(() => { const td = [...document.querySelectorAll('main td.c')].reverse().find(td => td.offsetParent &&"
         " !td.closest('.kbox')); td.scrollIntoView({block: 'center'}); td.id = 'ui-daneben'; })()")
    b.klicken("#ui-daneben")
    b.warten_bis("!document.querySelector('#ui-box textarea')")


def teil_faden(b, f):
    """Neue Frage an einer Zeile mit „sofort senden“: der Knopf „an Claude“ legt den Faden an und sendet ihn."""
    vorher = len(f.gesendet())
    seite(b, f, sofort=True)
    neue_box(b)
    b.tippen("Frage aus der Box")
    knopf = b.js("(() => { const bs = [...document.querySelectorAll('#ui-box button')], k = bs.find(x => x.textContent === 'an Claude') || (App.kann.review ? null : bs.find(x => x.classList.contains('haupt')));"
                 "if (k) k.id = 'an-claude'; return !!k; })()")
    assert knopf, "kein Knopf „an Claude“: " + str(b.js("[...document.querySelectorAll('#ui-box button')].map(x => x.textContent)"))
    b.klicken("#an-claude")
    f.gesendet_warten(vorher + 1)


def teil_loeschen(b, f):
    """Faden löschen, während darin ein Antwort-Feld offen ist: der Faden verschwindet trotzdem."""
    f.entwurf("Gleich weg")
    seite(b, f)
    b.js("window.confirm = () => true")
    sel = "[...document.querySelectorAll('.kbox.gs')].find(x => x.textContent.includes('Gleich weg'))"
    b.warten_bis(sel)
    b.js(f"(() => {{ const k = {sel}; [...k.querySelectorAll('button')].find(x => /antworten/.test(x.textContent)).click(); }})()")
    b.warten_bis(f"{sel}.querySelector('textarea')")
    b.js(f"[...{sel}.querySelectorAll('button')].find(x => x.textContent === '🗑' && x.title.startsWith('ganzes')).click()")
    b.warten_bis(f"!{sel}")


def teil_liste(b, f):
    """Klick auf einen Faden in der Liste, während seine Dateibox zugeklappt ist: sie geht auf, der Faden ist zu sehen."""
    seite(b, f)
    neue_box(b)
    b.tippen("Aus der Liste")
    b.js("[...document.querySelectorAll('#ui-box button')].find(x => x.classList.contains('haupt') || x.textContent === 'an Claude').click()")
    sel = "[...document.querySelectorAll('.kbox.gs')].find(x => x.textContent.includes('Aus der Liste'))"
    b.warten_bis(sel)
    b.js(f"{sel}.closest('details.datei').open = false; scrollTo(0, 0)")  # (Rechtecke meldet Chromium trotzdem)
    b.js("[...document.querySelectorAll('.ke')].find(x => x.textContent.includes('Aus der Liste')).id = 'ui-eintrag'")
    b.klicken("#ui-eintrag")
    b.warten_bis(f"{sel}.closest('details.datei').open")
    b.warten_bis(f"(r => r.top >= 0 && r.bottom <= innerHeight)({sel}.getBoundingClientRect())")


def teil_seitenleiste(b, f):
    """Ganz oben (Bahnhof mit Himmel) passt die Dateiliste ins Fenster; selbst gescrollt bleibt sie stehen, auch wenn
    danach die Seite ein Stück scrollt (ohne Dateiwechsel)."""
    seite(b, f)
    b.js("scrollTo(0, 0)")
    time.sleep(0.3)
    unten = b.js("[document.getElementById('liste').getBoundingClientRect().bottom, innerHeight]")
    assert unten[0] <= unten[1], f"Liste ragt unten aus dem Fenster: {unten}"
    if not b.js("(l => l.scrollHeight > l.clientHeight)(document.getElementById('liste'))"):
        return  # zu wenige Dateien zum Scrollen (MR-Fall)
    b.js("(l => l.scrollTop = l.scrollHeight)(document.getElementById('liste'))")
    time.sleep(0.2)
    ende = "(l => l.scrollTop + l.clientHeight)(document.getElementById('liste'))"  # wächst die Liste, sinkt scrollTop
    vorher = b.js(ende)
    b.js("scrollBy(0, 40)")
    time.sleep(0.3)
    nachher = b.js(ende)
    assert nachher == vorher, f"Liste sprang beim Scrollen der Seite: {vorher} → {nachher}"


def teil_dateifilter(b, f):
    """Filter der Dateiliste: Endung im Klappmenü „Filter ▾“ ausblenden (Liste und Diff, nach Neuladen noch aus), j
    springt über Ausgefiltertes; Häkchen „abgehakte“ außen im Titel, „alle Endungen zeigen“ lässt es stehen."""
    seite(b, f)
    b.js("Object.keys(localStorage).filter(k => k.startsWith('filter:dateien:')).forEach(k => localStorage.removeItem(k))")
    b.laden(f.srv.url(f.pfad))
    b.warten_bis("!document.getElementById('rest-hinweis')", timeout=30)  # Riesiger Diff: den Rest abgewartet
    haken = "document.querySelector('.dfilter-menue input[data-filter=\"{}\"]')"
    gezeigt = "[...document.querySelectorAll('.datei')].filter(d => !d.closest('#popup') && getComputedStyle(d).display !== 'none').map(d => d.dataset.pfad)"
    alle = b.js(gezeigt)
    b.klicken("#liste h2 .dfilter")
    b.warten_bis("!document.querySelector('.dfilter-menue').hidden")
    lage = b.js("[document.querySelector('.dfilter-menue').getBoundingClientRect().right,"
                " document.getElementById('liste').getBoundingClientRect().right]")
    assert lage[0] <= lage[1], f"Filtermenü ragt über die Liste hinaus nach rechts: {lage}"
    assert "null" not in b.js("document.querySelector('.dfilter-menue').textContent"), "„null“ im Filtermenü"
    endungen = b.js("[...document.querySelectorAll('.dfilter-menue input')].map(x => x.dataset.filter)")
    if len(endungen) < 2:
        return  # nur eine Endung (MR-Fall)
    e = endungen[0]
    b.js(haken.format(e) + ".id = 'ui-filter'")
    b.klicken("#ui-filter")
    assert b.js("!document.querySelector('.dfilter-menue').hidden"), "Menü schließt beim Klick auf ein Häkchen"
    rest = b.js(gezeigt)
    assert rest and all(not p.lower().endswith(e) for p in rest), f"{e} nicht ausgeblendet: {rest[:5]}"
    assert b.js("[...document.querySelectorAll('#liste a')].filter(a => getComputedStyle(a).display !== 'none').length") == len(rest)
    assert "/" in b.js("document.querySelector('#liste h2').textContent")
    assert "Filter (1)" in b.js("document.querySelector('#liste h2 .dfilter').textContent")
    b.taste("Escape")
    b.warten_bis("document.querySelector('.dfilter-menue').hidden")
    b.laden(f.srv.url(f.pfad))
    b.warten_bis("!document.getElementById('rest-hinweis')", timeout=30)  # Riesiger Diff: den Rest abgewartet
    assert b.js(gezeigt) == rest, "Filter nach dem Neuladen vergessen"
    b.js("scrollTo(0, 0)")
    b.taste("j")
    time.sleep(0.3)
    oben = b.js("(() => { const g = document.getElementById('kopf').getBoundingClientRect().bottom + 20;"
                "return [...document.querySelectorAll('.datei')].filter(d => getComputedStyle(d).display !== 'none' && d.getBoundingClientRect().top <= g).pop()?.dataset.pfad })()")
    assert oben in rest, f"j landete auf {oben}"
    # abgehakte ausblenden, dann „alle zeigen“
    erste = rest[0]
    b.js(f"document.querySelector('.datei[data-pfad=\"{erste}\"] summary .haken').click()")
    b.warten_bis(f"document.querySelector('.datei[data-pfad=\"{erste}\"]').classList.contains('abgehakt')")
    b.klicken("#liste h2 .dabgehakt input")  # außen im Titel, nicht im Menü
    assert erste not in b.js(gezeigt), "abgehakte Datei nicht ausgeblendet"
    assert b.js("document.querySelector('.dfilter-menue').hidden"), "Häkchen „abgehakte“ öffnet das Menü"
    b.klicken("#liste h2 .dfilter")  # die Endung ist seit oben noch aus
    b.js("[...document.querySelectorAll('.dfilter-menue button')].find(x => x.textContent === 'alle Endungen zeigen').click()")
    assert erste not in b.js(gezeigt), "„alle Endungen zeigen“ darf „abgehakte“ nicht zurücksetzen"
    b.taste("Escape")
    b.klicken("#liste h2 .dabgehakt input")
    assert b.js(gezeigt) == alle, "nicht wieder alles gezeigt"
    assert b.js(f"document.querySelector('.datei[data-pfad=\"{erste}\"]').open"), "eingeblendete abgehakte Datei nicht aufgeklappt"
    b.js(f"document.querySelector('.datei[data-pfad=\"{erste}\"] summary .haken').click()")
    b.warten_bis(f"!document.querySelector('.datei[data-pfad=\"{erste}\"]').classList.contains('abgehakt')")


def teil_darstellung(b, f):
    """Darstellung: die Testfälle stehen auf „nebeneinander“ (Einstellung „darstellung“); die Taste i schaltet auf
    inline – pro Datei eine Inline-Tabelle gebaut –, die Wahl merkt die Seite für diesen Browser (localStorage.inline),
    i schaltet zurück. Den Start-Default aus der Einstellung deckt test_gitlab ab (Server rendert die body-Klasse)."""
    seite(b, f)
    assert not b.js("document.body.classList.contains('inline')"), "Testfall startet nicht nebeneinander"
    b.taste("i")
    b.warten_bis("document.body.classList.contains('inline') && document.querySelector('main .datei table.inl')")
    assert b.js("localStorage.inline === '1'"), "Umschalten auf inline ist nicht gemerkt"
    b.taste("i")
    b.warten_bis("!document.body.classList.contains('inline')")
    assert b.js("localStorage.inline === ''"), "Zurückschalten ist nicht gemerkt"
    b.js("localStorage.removeItem('inline')")  # Spätere Teile starten ohne eigene Wahl


def teil_abhaken(b, f):
    """Abhaken einer Datei, in der man liest (Anfang über dem Kopf): die nächste offene Datei steht danach oben, wie mit
    j, abgehakte dazwischen übersprungen (Issue #4). Abhaken einer Datei, deren Anfang man sieht, springt nicht."""
    seite(b, f)
    b.js("Object.keys(localStorage).filter(k => k.startsWith('filter:dateien:')).forEach(k => localStorage.removeItem(k))")
    b.laden(f.srv.url(f.pfad))
    b.warten_bis("!document.getElementById('rest-hinweis')", timeout=30)  # Riesiger Diff: den Rest abgewartet
    d = "document.querySelector('.datei[data-pfad=\"{}\"]')"
    kopf = "document.getElementById('kopf').getBoundingClientRect().bottom"
    pfade = b.js("[...document.querySelectorAll('.datei')].filter(d => !d.closest('#popup')).map(d => d.dataset.pfad)")
    if len(pfade) < 3:
        return  # MR-Fall: eine Datei
    i = next((i for i, p in enumerate(pfade[:-2]) if b.js(f"{d.format(p)}.open && {d.format(p)}.offsetHeight > 400")), None)
    assert i is not None, f"keine lange Datei mit zwei weiteren dahinter: {pfade[:8]}"
    erste, zweite, dritte = pfade[i:i + 3]
    b.js(d.format(zweite) + ".querySelector('summary .haken').click()")  # schon abgehakt: wird übersprungen
    b.warten_bis(d.format(zweite) + ".classList.contains('abgehakt')")
    for _ in range(3):  # der Kopf wird beim Scrollen kürzer (Himmel), also nachmessen
        b.js(f"scrollBy(0, {d.format(erste)}.getBoundingClientRect().top - {kopf} + 200)")
        time.sleep(0.1)
    assert b.js(f"{d.format(erste)}.getBoundingClientRect().top < {kopf} - 5"), "nicht in die Datei gescrollt"
    b.js(d.format(erste) + ".querySelector('summary .haken').click()")
    b.warten_bis(d.format(erste) + ".classList.contains('abgehakt')")
    b.warten_bis(f"Math.abs({d.format(dritte)}.getBoundingClientRect().top - {kopf} - 8) < 4")
    assert b.js(d.format(dritte) + ".open"), "nächste offene Datei nicht aufgeklappt"
    # Anfang im Blick: kein Sprung
    for p in (erste, zweite):
        b.js(d.format(p) + ".querySelector('summary .haken').click()")
        b.warten_bis("!" + d.format(p) + ".classList.contains('abgehakt')")
    b.js(f"{d.format(erste)}.open = true; {d.format(erste)}.scrollIntoView({{block: 'start'}})")
    time.sleep(0.1)
    y = b.js("scrollY")
    b.js(d.format(erste) + ".querySelector('summary .haken').click()")
    b.warten_bis(d.format(erste) + ".classList.contains('abgehakt')")
    time.sleep(0.2)
    assert b.js("scrollY") == y, "Abhaken einer Datei, deren Anfang man sieht, hat gesprungen"
    b.js(d.format(erste) + ".querySelector('summary .haken').click()")
    b.warten_bis("!" + d.format(erste) + ".classList.contains('abgehakt')")


# ein null/undefined, das als Text in der Seite gelandet ist (append/replaceChildren machen daraus „null“); das Test-Repo
# enthält die Wörter nicht
NULL_TEXT = ("(() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), r = [];"
             "while (w.nextNode()) if (/^(null|undefined)$/.test(w.currentNode.nodeValue.trim()))"
             " r.push(w.currentNode.parentElement.outerHTML.slice(0, 100)); return r.slice(0, 3); })()")


def teil_abmelden(b, f):
    """„🎧 ✕“ neben „An Agent senden“: der Zuhörer ist weg, die horchen-Instanz bleibt stumm und endet nicht (ihr Ende
    weckte den Agenten). Der „Agent“ ist eine Shell mit eigenem Prozessnamen, damit merge-train die Session erkennt."""
    t = tempfile.mkdtemp(prefix="merge-train-agentx-")
    os.symlink("/bin/sh", os.path.join(t, "agentx"))
    aus, exe = os.path.join(t, "aus"), os.path.join(f.srv.ordner, "merge-train")
    befehl = f'"{sys.executable}" "{exe}" agent horchen "{f.mr.removeprefix("projekt:")}" --als Fake > "{aus}"; true'
    # Was die Teile davor an Fragen hinterlassen haben, abholen: sonst gibt horchen das sofort aus und meldet sich nicht an
    subprocess.run([sys.executable, exe, "agent", "feedback", f.mr.removeprefix("projekt:"), "--als", "Fake"],
                   env=f.srv.umgebung, capture_output=True, check=True)
    ag = subprocess.Popen([os.path.join(t, "agentx"), "-c", befehl], env=f.srv.umgebung)
    try:
        ende = time.time() + 8
        while f.horcht() != "Fake" and time.time() < ende:
            time.sleep(0.1)
        assert f.horcht() == "Fake", f"horchen hat sich nicht angemeldet (Exit {ag.poll()}, Ausgabe: {open(aus).read()[:300]!r})"
        seite(b, f)
        b.warten_bis("!document.getElementById('abmelden').hidden")
        b.klicken("#abmelden")
        b.warten_bis("document.getElementById('abmelden').hidden")
        assert f.horcht() is None, "nach „🎧 ✕“ hört noch jemand zu"
        time.sleep(1.5)
        assert ag.poll() is None and open(aus).read() == "", "horchen hat sich beendet oder etwas ausgegeben"
    finally:
        ag.kill(); ag.wait(); shutil.rmtree(t, ignore_errors=True)


def teil_siehe_ziel(b, f):
    """Siehe auch mit @ziel (Datei aus dem Zielbranch): Link „… @<ziel>“, das Popup zeigt die Zeile von dort, der
    Vergleich stellt den Stand der Seite dem Ziel gegenüber."""
    ziel, pfad, zeile, dort = f.ziel
    f.srv.agent("thread", "-p", f.mr.removeprefix("projekt:"), "--als", "Claude", "--ort", f"{pfad}:{zeile}",
                "--siehe", f"{pfad}:{zeile}@ziel|auf dem Ziel", "--vergleich", pfad, f"{pfad}@ziel|gegen Ziel", "Wie steht es auf dem Ziel?")
    seite(b, f)
    finde = "[...document.querySelectorAll('.sa a')].find(a => a.textContent === '{}')"
    b.warten_bis(finde.format(f"auf dem Ziel @{ziel}"))
    b.js(finde.format(f"auf dem Ziel @{ziel}") + ".click()")
    b.warten_bis("document.querySelector('#popup tr.ziel td.c')")
    kopf, info, text = b.js("[document.querySelector('#popup .pk b').textContent, document.querySelector('#popup .pk .sub').textContent,"
                            " document.querySelector('#popup tr.ziel td.c').textContent]")
    assert kopf.endswith(f"{pfad}:{zeile} @{ziel}") and f"Stand {ziel} " in info, (kopf, info)
    assert text == dort, f"Popup zeigt nicht die Zeile vom Ziel: {text!r}"
    b.js("document.querySelector('#popup .pk button[title^=\"schließen\"]').click()")
    b.js(finde.format(f"⇄ gegen Ziel @{ziel}") + ".click()")
    b.warten_bis("document.querySelector('#popup.vergleich .vkopf')")
    b.warten_bis("!document.querySelector('#popup .pk .sub').textContent.includes('lädt')")
    kopf, info = b.js("[document.querySelector('#popup .vkopf').textContent, document.querySelector('#popup .pk .sub').textContent]")
    assert kopf.endswith(f"{pfad} @{ziel}") and "Unterschied" in info, (kopf, info)
    b.js("document.querySelector('#popup .pk button[title^=\"schließen\"]').click()")


def teil_tausch(b, f):
    """Neuer Stand ohne Neuladen: die neue Datei steht an ihrem Platz in Diff und Liste, eingerahmt; die geänderte mit
    offenem Feld wartet (Marke „geändert“), Feld und Text bleiben, die Scroll-Lage auch. Ist das Feld zu, kommt die neue
    Fassung. Fehlt der Seite eine Datei, holt sie alle, ohne neu zu laden. Lokal merkt die Seite den Commit selbst, beim
    MR stößt der Test an (wie „↻ MR-Daten“)."""
    lokal = f.mr.startswith("projekt:")
    datei, neu, anker = ("lib/rechnen.py", "neu/dazu.txt", "viele_30.txt") if lokal else ("App.cs", "Neu.cs", None)
    seite(b, f)
    sel = f"document.querySelector('.datei[data-pfad=\"{datei}\"]')"
    assert b.js(f"(() => {{ const td = [...{sel}.querySelectorAll('table.sbs tr[data-b] td.n')].find(td => "
                "td.textContent.trim() === td.closest('tr').dataset.b); if (td) td.id = 'ui-zeile'; return !!td; })()"), \
        f"keine Zeilennummer in {datei}"
    b.klicken("#ui-zeile")
    b.warten_bis("document.activeElement && document.activeElement.matches('main .kbox textarea')")
    b.tippen("bleibt stehen")
    lage = "(() => { const r = document.querySelector('.datei[data-pfad=\"%s\"] tr[data-b=\"5\"]'); return r && r.getBoundingClientRect().top; })()" % anker
    if anker:
        b.js(f"document.querySelector('.datei[data-pfad=\"{anker}\"] tr[data-b=\"5\"]').scrollIntoView({{block: 'start'}});"
             "scrollBy(0, -document.getElementById('kopf').offsetHeight - 40)")
        vorher = b.js(lage)
    b.js("window.ohneNeuladen = 1")
    seite_vorher = b.js("App.waggon.seite")
    pfad = os.path.join(f.repo, datei)
    open(pfad, "a").write("# neu dazu\n" if lokal else "// neu dazu\n")
    os.makedirs(os.path.dirname(os.path.join(f.repo, neu)) or f.repo, exist_ok=True)
    open(os.path.join(f.repo, neu), "w").write("".join(f"neu {i}\n" for i in range(1, 6)))
    git(f.repo, "add", "-A"); git(f.repo, "commit", "-qm", "noch eine Datei")
    if not lokal:
        b.js("App.neuHolen('MR-Daten geholt')")
    b.warten_bis(f"document.querySelector('main .datei[data-pfad=\"{neu}\"] tr.neu-rahmen')", timeout=15)
    assert b.js("window.ohneNeuladen === 1"), "Seite wurde neu geladen"
    assert b.js("App.waggon.seite") != seite_vorher, "MR.seite nicht auf dem neuen Stand"
    assert b.js(f"{sel}.classList.contains('wartet') && !!{sel}.querySelector('.wartet-marke')"), "geänderte Datei ohne Marke"
    assert b.js(f"{sel}.querySelector('textarea').value") == "bleibt stehen", "Text im offenen Feld verloren"
    assert b.js(f"!!document.querySelector('#liste a[title=\"{neu}\"]') && App.dateien.length === document.querySelectorAll('main .datei').length"), \
        "neue Datei fehlt in der Liste oder App.dateien"
    if anker:
        nachher = b.js(lage)
        assert abs(nachher - vorher) < 3, f"Scroll-Lage verrutscht: {vorher} → {nachher}"
    b.js(f"{sel}.querySelector('tr.kr').remove()")  # Feld zu
    b.warten_bis(f"{sel} && !{sel}.classList.contains('wartet') && {sel}.textContent.includes('neu dazu')")
    # der Seite fehlt eine Datei, die der Server bei ihr vermutet: sie holt alle (alle=1), statt neu zu laden
    b.js(f"(() => {{ const d = App.dateien.find(x => x.dataset.pfad === '{neu}'); App.dateien.splice(App.dateien.indexOf(d), 1); "
         "d.remove(); })()")
    open(pfad, "a").write("# noch mehr\n" if lokal else "// noch mehr\n")
    git(f.repo, "commit", "-qam", "noch mehr")
    if not lokal:
        b.js("App.neuHolen('MR-Daten geholt')")
    b.warten_bis(f"document.querySelector('main .datei[data-pfad=\"{neu}\"]') && {sel}.textContent.includes('noch mehr')", timeout=15)
    assert b.js("window.ohneNeuladen === 1"), "Seite wurde neu geladen, obwohl ihr nur eine Datei fehlte"


def teil_rest(b, f):
    """Riesiger Diff: die Seite steht sofort mit den ersten ERSTE_DATEIEN (20) Dateien, der Rest lädt nach, sobald
    sie gerendert ist (#rest-hinweis verschwindet); danach sind alle Dateien im DOM und in der Liste – und die im
    Rest zugeklappte große Datei folgt ihrer Regel wie immer: „Diff laden“ auf Klick."""
    b.laden(f.srv.url(f.pfad))
    b.warten_bis("App.waggon", timeout=10)
    if not b.js("App.waggon.dateien > 20"):
        return  # weniger Dateien als ERSTE_DATEIEN: nichts nachzuladen
    assert b.js("!!document.getElementById('liste-fortschritt')"), \
        "kein Fortschritts-Balken in der Dateiliste, solange der Rest nachlädt"
    b.warten_bis("!document.getElementById('rest-hinweis')", timeout=30)
    assert b.js("!document.getElementById('liste-fortschritt')"), "der Balken ist nicht mit dem Rest weg"
    ges = "document.querySelectorAll('main .datei').length"
    assert b.js(f"{ges} === App.dateien.length && {ges} === document.querySelectorAll('#liste a').length"), \
        "nach dem Nachladen nicht alle Dateien im DOM bzw. in der Liste"
    assert b.js("App.waggon.dateien") == b.js(ges), "Gesamtzahl (MR.dateien) passt nicht zum Diff"
    gross = f"document.querySelector('.datei[data-pfad=\"viele_gross.txt\"]')"
    assert b.js(f"!!({gross}) && !!({gross}.querySelector('.spaet button'))"), "große Datei im Rest ist nicht zugeklappt"
    b.klicken('.datei[data-pfad="viele_gross.txt"] .spaet button')
    b.warten_bis(f"{gross} && {gross}.querySelector('table.sbs, table.inl')", timeout=10)


def blockiere(b, muster):
    """Hält den ersten Fetch, dessen URL `muster` enthält (alle folgenden laufen echt). Löst die Blockade, indem der
    gehaltenen Anfrage der echte Fetch nachgereicht wird; gibt die Skript-Kennung zurück, die der Aufrufer wieder
    entfernt, sobald die Blockade nicht mehr gebraucht wird (spätere Seiten laden dann ohne Blockade)."""
    skript = ("(() => { const echt = window.fetch; let geblockt = 0; const loose = [];"
              " window.fetch = (u, ...r) => { const p = String((u && u.url) || u);"
              f"  if (!geblockt && p.includes({json.dumps(muster)})) {{ geblockt = 1;"
              "    return new Promise(res => loose.push(() => res(echt(u, ...r)))); }"
              "  return echt(u, ...r); };"
              " window.blockadeLoesen = () => loose.splice(0).forEach(lose => lose()); })()")
    return b.c.rufen("Page.addScriptToEvaluateOnNewDocument", {"source": skript}, sitzung=b.s)["identifier"]


def teil_zug_lade(b, f):
    """Zug nachlädt: Baut der Server den Zug im Hintergrund neu (nachladen von /zug.js), steht am Eingang ein
    Lade-Icon statt des alten Zugs – Sprechblase mit Mini-Lok, deren Hintergrund sich tortenstück artig nach dem
    Bau-Fortschritt füllt (api/zug?fortschritt=1, Phase und Prozent im Text). Ist der frische Zug da, fährt er von
    links herein. Fragt ein Leitstand-Knopf („↻ MRs“, nur mit GitLab), trägt jeder Waggon solange ein
    „wird aktualisiert“-Zeichen, bis der frische Zug gezeichnet hat. QR2 (nur im mr-Fall): Das Icon steht an der
    Schurre, Bahnhof und Schild „Abstellgleis“ stehen dabei, das Auge (#auge) liegt der Blase nicht über die
    Titelzeile und während der Einfahrt nicht über die Waggonnamen – es kommt erst, wenn der Zug steht. Den
    zweiten Waggon (!2 am Branch „zwei“) und den abgestellten Wagen (!1 aufs Abstellgleis, damit das Auge eine
    Zahl hat) stellt der Teil selbst her und räumt danach auf."""
    qr2 = f.pfad.startswith("/mr/")
    url1 = "https://gitlab.example.com/gruppe/demo/-/merge_requests/1"
    url2 = "https://gitlab.example.com/gruppe/demo/-/merge_requests/2"
    wagen2 = {"web_url": url2, "title": "Zweiter Schritt", "changes_count": "1", "rollen": ["reviewer"],
              "updated_at": "2026-12-19T00:00:00.000000Z"}
    if qr2:
        zustand = f.srv.umgebung["FAKE_GLAB_STATE"]
        liste_pfad = os.path.join(f.srv.ordner, "cache", "merge-train", "mrliste.json")
        erstellt_pfad = os.path.join(zustand, "erstellt.json")
        zweige = os.path.join(f.srv.ordner, "data", "merge-train", "zweige", "gruppe%2Fdemo")
        akte_zwei, akte_eins = os.path.join(zweige, "zwei.json"), os.path.join(zweige, "feature.json")
        liste_da = os.path.exists(liste_pfad)
        liste_alt = open(liste_pfad).read() if liste_da else None
        akte_eins_alt = open(akte_eins).read() if os.path.exists(akte_eins) else None
    try:
        if qr2:
            # Schmales Fenster: bei der Einfahrt fährt der Waggon auch unter das Auge (links, 66/144)
            b.c.rufen("Emulation.setDeviceMetricsOverride",
                      {"width": 600, "height": 900, "deviceScaleFactor": 1, "mobile": False}, sitzung=b.s)
            if not liste_da:  # Alleinelau: die Liste, die „↻ MRs“ gebracht hätte (!1 mit beiden Rollen)
                json.dump({"items": [{"web_url": url1, "title": "Demo-Änderung <b>fett</b>", "changes_count": "3",
                                      "rollen": ["reviewer", "author"], "updated_at": "2026-12-19T00:00:00.000000Z"}],
                           "zeit": "19.12. 00:00"}, open(liste_pfad, "w"))
            git(f.repo, "branch", "-f", "zwei", "main")
            json.dump([{"iid": 2, "source_branch": "zwei", "target_branch": "main", "title": "Zweiter Schritt",
                        "web_url": url2}], open(erstellt_pfad, "w"))
            wagen2["sha"] = git(f.repo, "rev-parse", "zwei").strip()
            liste = json.load(open(liste_pfad))
            liste["items"].append(wagen2)
            json.dump(liste, open(liste_pfad, "w"))
        b.laden(f.srv.url(f.pfad))
        b.warten_bis("App.waggon && document.querySelector('#zug .wg')", timeout=15)  # den Zug einmal bauen (synchronous)
        if qr2:
            # QR2: !1 aufs Abstellgleis – das Auge hat eine Zahl und steht im Weg, solange es nicht verborgen ist.
            # Kam dieser erste Besuch als Site-Reload mit nachgeladenem Zug herein, steht der Zug erst nach der
            # Einfahrt still: auf einen Klick während der Einfahrt (der Waggon steht sonst außerhalb des Kastens)
            # warten, sonst verfehlt der Mausklick die Kupplung
            b.warten_bis("[...document.querySelectorAll('#zug svg')].every(s => s.getAnimations()"
                         ".every(a => a.playState !== 'running'))", timeout=15)
            b.klicken('#zug .wg[data-i="0"] .kupplung')
            b.warten_bis("!document.getElementById('auge').hidden", timeout=10)
        # Den ersten Fang des frischen Zugs festhalten: die Seite bleibt am Lade-Icon, bis die Blockade gelöst wird
        ident = blockiere(b, "warten=1")
        try:
            b.laden(f.srv.url(f.pfad))
            b.warten_bis("document.querySelector('#zug svg.zug-lade')", timeout=15)
            b.warten_bis("(document.querySelector('#zug .lade-phase') || {}).textContent", timeout=5)
            phase = b.js("document.querySelector('#zug .lade-phase').textContent")
            assert phase and " · " in phase and phase.endswith(" %"), f"das Lade-Icon zeigt keinen Fortschritt: {phase!r}"
            assert b.js("!!document.querySelector('#zug .lade-torte-bg')"), "im Lade-Icon fehlt die Torte (Hintergrund)"
            assert b.js("!!document.getElementById('auge')"), "während des Nachladens fehlt das Auge"
            if qr2:
                assert b.js("!!document.querySelector('#anlage .bh-wegweiser text') && "
                            "document.querySelector('#anlage .bh-wegweiser text').textContent === 'Abstellgleis'"), \
                    "beim Lade-Icon fehlt das Schild „Abstellgleis“ am Bahnhof"
                assert b.js("document.getElementById('auge').hidden"), \
                    "das Auge liegt beim Lade-Icon der Blase über die Titelzeile"
                treffer = b.js("(() => { const t = document.querySelector('#zug svg.zug-lade .lade-titel')"
                               ".getBoundingClientRect();"
                               " const e = document.elementFromPoint(t.left + t.width / 2, t.top + t.height / 2);"
                               " return e && e.closest('svg.zug-lade') ? 'blase' : e && (e.id || e.tagName); })()")
                assert treffer == 'blase', f"über der Titelzeile der Blase liegt etwas anderes: {treffer!r}"
                b.c.rufen("Emulation.setEmulatedMedia",
                          {"features": [{"name": "prefers-color-scheme", "value": "dark"}]}, sitzung=b.s)
                feld = b.js("getComputedStyle(document.querySelector('#zug svg.zug-lade .lade-titel')).fill")
                assert feld == "rgb(230, 237, 243)", f"im dunklen Design ist der Titel der Blase nicht hell: {feld!r}"
                b.c.rufen("Emulation.setEmulatedMedia", {"features": []}, sitzung=b.s)
        finally:
            b.c.rufen("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ident}, sitzung=b.s)
        b.js("App.zugHolen(true)")  # der Blocker hält nur den ersten Fang: jetzt darf der frische Zug ankommen
        b.warten_bis("document.querySelector('#zug .wg') && !document.querySelector('#zug svg.zug-lade')", timeout=15)
        assert b.js("(document.querySelector('#zug svg') || {getAnimations: () => []}).getAnimations().length") >= 1, \
            "der frische Zug ist nicht von links hereingefahren (keine Ankunfts-Animation)"
        if qr2:
            assert b.js("document.getElementById('auge').hidden"), \
                "während der Einfahrt steht das Auge – es läge den Waggons über die Namen"
            b.warten_bis("[...document.querySelectorAll('#zug svg')].every(s => s.getAnimations()"
                         ".every(a => a.playState !== 'running'))", timeout=15)
            assert b.js("!document.getElementById('auge').hidden"), \
                "nach der Einfahrt fehlt das Auge am Abstellgleis"
        # Sagt der Browser „weniger Bewegung“ (Einstellung am Gerät), fährt der Zug nicht herein. Vor „↻ MRs“:
        # dessen Listenholen überschreibt die gemerkte Liste (fake-glab kennt nur !1)
        b.c.rufen("Emulation.setEmulatedMedia",
                  {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, sitzung=b.s)
        try:
            b.laden(f.srv.url(f.pfad))
            b.warten_bis("document.querySelector('#zug .wg')", timeout=15)
            assert b.js("(document.querySelector('#zug svg') || {getAnimations: () => []}).getAnimations().length") == 0, \
                "bei vorgeschriebener reduzierter Bewegung fährt der Zug trotzdem herein"
        finally:
            b.c.rufen("Emulation.setEmulatedMedia", {"features": []}, sitzung=b.s)
        if not b.js("!!document.querySelector('#bahnhof button[data-g=\"mrliste\"]')"):
            return  # ohne GitLab (lokaler Fall) gibt es keinen Knopf, der die Markierung auslösen könnte
        # „↻ MRs”: solange GitLab antwortet, trägt jeder Waggon das „wird aktualisiert“-Zeichen; der frische Zug
        # nimmt es beim Zeichnen einfach mit weg
        ident = blockiere(b, "/api/gitlab")
        try:
            b.laden(f.srv.url(f.pfad))  # das Blockade-Skript erst auf dieser Seite fassen lassen
            b.warten_bis("document.querySelector('#zug .wg')", timeout=15)
            b.klicken('#bahnhof button[data-g="mrliste"]')
            b.warten_bis("document.querySelectorAll('#zug .wg').length > 0 && document.querySelectorAll('#zug .wg .aktualisierung')"
                         ".length === document.querySelectorAll('#zug .wg').length", timeout=10)
            assert b.js("getComputedStyle(document.querySelector('#zug .aktualisierung .akwirbel')).animationName") == "drehen", \
                "der Wirbel „wird aktualisiert“ dreht sich nicht"
        finally:
            b.c.rufen("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ident}, sitzung=b.s)
        b.js("window.blockadeLoesen()")
        b.warten_bis("!document.querySelector('#zug .aktualisierung')", timeout=20)
    finally:
        if qr2:
            b.c.rufen("Emulation.clearDeviceMetricsOverride", sitzung=b.s)
            git(f.repo, "branch", "-qD", "zwei")
            for p in (erstellt_pfad, akte_zwei):
                os.path.exists(p) and os.remove(p)
            if akte_eins_alt is not None:  # die Akte kann schon vor dem Klick da sein: den Inhalt zurückstellen
                open(akte_eins, "w").write(akte_eins_alt)
            else:
                os.path.exists(akte_eins) and os.remove(akte_eins)
            if liste_da:
                open(liste_pfad, "w").write(liste_alt)
            else:
                os.path.exists(liste_pfad) and os.remove(liste_pfad)


def teil_bewegung(b, f):
    """Bewegung (QR3, QR6): die Geräte-Einstellung (prefers-reduced-motion) oder das Häkchen in der Tafel
    (localStorage.bewegung) landet in der Klasse html.ruhig – die CSS-Regeln gegen die Fahrten hängen an ihr:
    auf #laden rieselt das Band nicht, rüttelt nicht, fällt nicht; der Schwenk in die Gleisansicht schaltet
    sofort um, ohne html.schwenkt. Das Umschalten in der Tafel wirkt sofort, ohne den Site neu zu laden. QR6: die
    Klasse steht vor dem ersten Malen – ein Inline-Skript im <head> (web.py: RUHIG_SKRIPT) setzt sie, nicht das
    Bündel am Ende des Body."""
    # Kein Vor-Check auf #schild: er lief früher auf der Seite vom letzten Teil (oder about:blank) und machte
    # den Teil zu jedem ersten Lauf zum leeren ✓. gleisansicht.js:24 legt #schild auf jeder Seite mit .szene an,
    # und fehlt es doch, scheitert der Klick unten laut.
    # QR6: der Beobachter läuft im neuen Dokument vor allen Seiten-Skripten und merkt sich, ob der Body noch
    # nicht da war, als die Klasse kam – dann kam sie aus dem Kopf, nicht aus dem Bündel. Er beobachtet das
    # Dokument selbst (das gibt es schon, wenn dieses Skript läuft; das <html>-Element noch nicht).
    ident = b.c.rufen("Page.addScriptToEvaluateOnNewDocument",
                      {"source": "new MutationObserver(() => { if (window.__ruhigFrueh === undefined"
                                 " && document.documentElement && document.documentElement.classList"
                                 ".contains('ruhig')) window.__ruhigFrueh = !document.body;"
                                 " }).observe(document, {subtree: true, attributes: true,"
                                 " attributeFilter: ['class']});"},
                      sitzung=b.s)["identifier"]
    b.c.rufen("Emulation.setEmulatedMedia",
              {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, sitzung=b.s)
    try:
        b.laden(f.srv.url(f.pfad))
        b.warten_bis("document.querySelector('#zug svg')", timeout=15)
        frueh, ruhig = b.js("[window.__ruhigFrueh, document.documentElement.classList.contains('ruhig')]")
        assert frueh is True and ruhig is True, \
            f"html.ruhig kam nicht vor dem ersten Malen (Beobachter: {frueh!r}, Klasse: {ruhig!r}) – sie muss " \
            "aus dem Inline-Skript im Kopf stehen, nicht aus dem Bündel am Ende des Body"
        assert b.js("!document.getAnimations().some(a => ['band', 'ruetteln', 'fallen'].includes(a.animationName))"), \
            "Mit Geräte-Einstellung reduce laufen die Fahrten schon in den ersten Bildern"
    finally:
        b.c.rufen("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ident}, sitzung=b.s)
        b.c.rufen("Emulation.setEmulatedMedia", {"features": []}, sitzung=b.s)
    try:
        # Ohne Häkchen und ohne Geräte-Einstellung: wie heute – auf #laden läuft das Band
        b.laden(f.srv.url(f.pfad) + "#laden")
        b.warten_bis("document.querySelector('#zug svg') && document.querySelector('.szene.laedt')", timeout=15)
        b.warten_bis("document.getAnimations().some(a => a.animationName === 'band')", timeout=10)
        # Die Geräte-Einstellung allein wirkt ebenso wie das Häkchen: der Listener setzt die Klasse
        b.c.rufen("Emulation.setEmulatedMedia",
                  {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]}, sitzung=b.s)
        b.warten_bis("document.documentElement.classList.contains('ruhig') && !document.getAnimations()"
                     ".some(a => ['band', 'ruetteln', 'fallen'].includes(a.animationName))", timeout=10)
        b.c.rufen("Emulation.setEmulatedMedia", {"features": []}, sitzung=b.s)
        b.warten_bis("!document.documentElement.classList.contains('ruhig')", timeout=10)
        # Das Häkchen in der Tafel: Umschalten ohne Neuladen – die Klasse folgt sofort, das Band steht
        b.klicken('#optionen')
        b.warten_bis("!document.getElementById('optionen-tafel').hidden", timeout=10)
        b.klicken('#optionen-tafel input.tafel-haken.bewegung')
        b.warten_bis("document.documentElement.classList.contains('ruhig') && !document.getAnimations()"
                     ".some(a => ['band', 'ruetteln', 'fallen'].includes(a.animationName))", timeout=10)
        assert b.js("localStorage.bewegung === '1'"), "das Häkchen in der Tafel ist nicht gemerkt"
        # Schwenk in die Gleisansicht: sofort umschalten, ohne Schwenk
        b.klicken('#schild')
        b.warten_bis("document.body.classList.contains('gleis-auf')", timeout=10)
        assert b.js("!document.documentElement.classList.contains('schwenkt')"), \
            "mit weniger Bewegung rutscht der Schwenk statt sofort umzuschalten (html.schwenkt)"
        # Zurücknehmen: das Band läuft wieder, die Klasse ist fort
        b.klicken('#optionen-tafel input.tafel-haken.bewegung')
        b.warten_bis("!document.documentElement.classList.contains('ruhig')", timeout=10)
        assert b.js("localStorage.bewegung === '0'"), "das Zurücknehmen merkt die Bewegung nicht fort"
    finally:
        b.c.rufen("Emulation.setEmulatedMedia", {"features": []}, sitzung=b.s)


def teil_schmal(b, f):
    """Schmales Fenster (QR5): ist die Szene zu schmal für die Stellwerk-Kabine, sind HUD und Gerüst fort –
    das hidden-Attribut darf nicht von einer display-Regel überstimmt werden (#hud{display:flex}), und beim
    svg-Gerüst setzt hud.js das Attribut direkt (SVGElement hat kein hidden-IDL). Über dem Ersatz-⚙ in der
    Leitstand-Reihe liegt nichts: elementFromPoint über seiner Mitte trifft den Knopf, ein echter Mausklick
    (Input.dispatchMouseEvent) öffnet die Optionen-Tafel. Bei breiter Fensterbreite steht das HUD wieder."""
    b.c.rufen("Emulation.setDeviceMetricsOverride",
              {"width": 520, "height": 700, "deviceScaleFactor": 1, "mobile": False}, sitzung=b.s)
    try:
        b.laden(f.srv.url(f.pfad))
        b.warten_bis("document.querySelector('#zug svg')", timeout=15)
        assert b.js("document.getElementById('hud').hasAttribute('hidden') && document.body.classList"
                    ".contains('mit-hud') === false"), "Bei 520 px sollte das HUD verborgen sein"
        assert b.js("getComputedStyle(document.getElementById('hud')).display") == "none", \
            "Das verborgene HUD steht ungestylt oben links (display: flex schlägt das hidden-Attribut)"
        assert b.js("document.getElementById('hud-bau').hasAttribute('hidden')"), \
            "Am HUD-Gerüst fehlt das hidden-Attribut (svg hat kein hidden-IDL-Attribut, hud.js setzt es direkt)"
        assert b.js("getComputedStyle(document.getElementById('hud-bau')).display") == "none", \
            "Das verborgene HUD-Gerüst zeichnet weiter über die Szene"
        r = b.js("(() => { const e = document.getElementById('optionen-notfall'), q = e.getBoundingClientRect();"
                 "const t = document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2);"
                 "return [e.contains(t), t && (t.id || t.tagName)]; })()")
        assert r[0], f"Über dem Ersatz-⚙ liegt etwas anderes ({r[1]}) – ein Klick fehlt daneben"
        b.klicken('#optionen-notfall')  # echter Mausklick, nicht element.click()
        b.warten_bis("!document.getElementById('optionen-tafel').hidden", timeout=5)
        assert b.js("!document.getElementById('optionen-tafel').hidden"), \
            "Ein echter Klick auf das Ersatz-⚙ öffnet die Optionen-Tafel nicht"
        b.js("document.getElementById('optionen-tafel').hidden = true")
        # Audit desselben Musters: .split trägt display:inline-flex – verborgen muss der Rahmen ganz verschwinden
        if b.js("!!document.querySelector('.split')"):
            war = b.js("document.querySelector('.split').hidden")
            b.js("document.querySelector('.split').hidden = true")
            assert b.js("getComputedStyle(document.querySelector('.split')).display") == "none", \
                "Der verborgene Abschluss-Rahmen (.split) steht weiter (display:inline-flex schlägt hidden)"
            b.js(f"document.querySelector('.split').hidden = {str(war).lower()}")
        # Breite zurück: das HUD kommt, die Tafel sitzt unter der Kabine
        b.c.rufen("Emulation.clearDeviceMetricsOverride", sitzung=b.s)
        b.warten_bis("document.body.classList.contains('mit-hud')", timeout=10)
        assert b.js("getComputedStyle(document.getElementById('hud')).display") == "flex", \
            "Breit genug: das HUD steht wieder"
    finally:
        b.c.rufen("Emulation.clearDeviceMetricsOverride", sitzung=b.s)


def teil_zugbleibt(b, f):
    """Site-Reload oder Waggon-Wechsel (QR1): Hereinfahren – Lade-Icon am Eingang und Zufahrt von links – gibt es nur
    beim Site-Reload (der erste Aufruf im Tab zählt wie ein Reload, auch die Navigation auf die eigene Seite). Beim
    Waggon-Wechsel bleibt der Zug stehen: bis zum frischen Zug trägt jeder Waggon „wird aktualisiert“, und er fährt
    zügig (translateX auf #zug svg, höchstens ~700 ms) zum Ladepunkt, bis der neue aktive Waggon unter der Schurre
    steht. Den zweiten Waggon (!2 am Branch „zwei“) stellt
    der Teil selbst her – Eintrag in der gemerkten MR-Liste, MR-Daten für fake-glab (erstellt.json), Branch – und räumt
    danach auf. Nur im mr-Fall (GitLab + fake-glab)."""
    if not f.pfad.startswith("/mr/"):
        return
    zustand = f.srv.umgebung["FAKE_GLAB_STATE"]
    liste_pfad = os.path.join(f.srv.ordner, "cache", "merge-train", "mrliste.json")
    akte_zwei = os.path.join(f.srv.ordner, "data", "merge-train", "zweige", "gruppe%2Fdemo", "zwei.json")
    url1 = "https://gitlab.example.com/gruppe/demo/-/merge_requests/1"
    url2 = "https://gitlab.example.com/gruppe/demo/-/merge_requests/2"
    liste_da = os.path.exists(liste_pfad)
    liste_alt = open(liste_pfad).read() if liste_da else None
    try:
        # Schmales Fenster: mit zwei Waggons ist der Zug scrollbar, der Wechsel springt visuell (scrollLeft steht auf dem aktiven Waggon)
        b.c.rufen("Emulation.setDeviceMetricsOverride",
                  {"width": 600, "height": 900, "deviceScaleFactor": 1, "mobile": False}, sitzung=b.s)
        if not liste_da:  # Alleinelau: die Liste, die „↻ MRs“ gebracht hätte (!1 mit beiden Rollen – fake-glab filtert nicht)
            json.dump({"items": [{"web_url": url1, "title": "Demo-Änderung <b>fett</b>", "changes_count": "3",
                                  "rollen": ["reviewer", "author"], "updated_at": "2026-12-19T00:00:00.000000Z"}],
                       "zeit": "19.12. 00:00"}, open(liste_pfad, "w"))
        git(f.repo, "branch", "-f", "zwei", "main")
        json.dump([{"iid": 2, "source_branch": "zwei", "target_branch": "main", "title": "Zweiter Schritt",
                    "web_url": url2}], open(os.path.join(zustand, "erstellt.json"), "w"))
        liste = json.load(open(liste_pfad))
        liste["items"].append({"web_url": url2, "title": "Zweiter Schritt", "changes_count": "1", "rollen": ["reviewer"],
                               "source_branch": "zwei", "sha": git(f.repo, "rev-parse", "zwei").strip(),
                               "updated_at": "2026-12-19T00:00:00.000000Z"})
        json.dump(liste, open(liste_pfad, "w"))
        # Seite mit !1: der Hintergrundbau (mit der erweiterten Liste) bringt den zweiten Waggon, die Seite holt ihn
        b.laden(f.srv.url(f.pfad))
        b.warten_bis("document.querySelectorAll('#zug .wg').length === 2", timeout=20)
        # Kam die Seite wie ein Site-Reload hierher (gleiche URL), fährt der frische Zug herein: dessen Fahrt abwarten,
        # ein Mausklick während der Zug fährt, geht daneben
        b.warten_bis("[...document.querySelectorAll('#zug svg')].every(s => s.getAnimations()"
                     ".every(a => a.playState !== 'running'))", timeout=15)
        # Fang des frischen Zugs festhalten: die Seite bleibt beim alten Zug mit den „wird aktualisiert“-Zeichen
        ident = blockiere(b, "warten=1")
        try:
            zi = b.js("(() => { const g = [...document.querySelectorAll('#zug .wg')].find(x => !x.classList.contains('akt'));"
                      " return g ? g.dataset.i : null; })()")
            assert zi is not None, "kein zweiter Waggon im Zug, zu dem gewechselt werden könnte"
            b.klicken(f'#zug .wg[data-i="{zi}"] .kasten')
            # Sofort nach dem Wechsel die Fahrt prüfen, sie läuft noch (höchstens ~700 ms)
            b.warten_bis(f"location.pathname !== {json.dumps(f.pfad)} && document.querySelector('#zug svg')", timeout=15)
            try:
                b.c.warten("Page.loadEventFired", b.s)  # das Laden des Wechsels verbrauchen, sonst poppt der nächste b.laden diesen alten Fang
            except TimeoutError:
                raise AssertionError("Der Klick auf den Waggon hat die Seite nicht neu geladen")
            fahrt = b.js("(() => { const svg = document.querySelector('#zug svg');"
                         " const a = svg.getAnimations().find(x => x.effect &&"
                         " x.effect.getKeyframes().some(k => (k.transform || '').includes('translateX')));"
                         " return a && [a.effect.getComputedTiming().duration, a.playState]; })()")
            assert fahrt, "Beim Waggon-Wechsel fährt der Zug nicht zum Ladepunkt (keine translateX-Animation auf #zug svg)"
            assert fahrt[0] is not None and fahrt[0] <= 700, \
                f"Die Fahrt zum Ladepunkt dauert {fahrt[0]} ms – höchstens ~700 ms, kein Hereinfahren von links"
            assert b.js("!document.querySelector('#zug svg.zug-lade')"), \
                "Beim Waggon-Wechsel steht das Lade-Icon – das gibt es nur beim Site-Reload"
            b.warten_bis("document.querySelectorAll('#zug .wg').length === 2 && document.querySelectorAll('#zug .wg .aktualisierung')"
                         ".length === 2", timeout=10)
            b.js("window.blockadeLoesen()")
            # Frischer Zug: die Neuzeichnung kommt erst nach der Fahrt (sonst würde der Zug springen), das Zeichen verschwindet
            b.warten_bis("!document.querySelector('#zug .aktualisierung')", timeout=20)
        finally:
            b.c.rufen("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ident}, sitzung=b.s)
        # Site-Reload: Lade-Icon am Eingang, dann fährt der frische Zug von links herein
        ident = blockiere(b, "warten=1")
        try:
            b.c.rufen("Page.reload", sitzung=b.s)
            try:
                b.c.warten("Page.loadEventFired", b.s)
            except TimeoutError:
                raise AssertionError("Der Site-Reload hat die Seite nicht neu geladen")
            b.warten_bis("document.querySelector('#zug svg.zug-lade')", timeout=15)
            b.js("window.blockadeLoesen()")
            b.warten_bis("document.querySelector('#zug .wg') && !document.querySelector('#zug svg.zug-lade')", timeout=20)
            assert b.js("(document.querySelector('#zug svg') || {getAnimations: () => []}).getAnimations().length") >= 1, \
                "Nach dem Site-Reload ist der frische Zug nicht von links hereingefahren"
        finally:
            b.c.rufen("Page.removeScriptToEvaluateOnNewDocument", {"identifier": ident}, sitzung=b.s)
    finally:
        b.c.rufen("Emulation.clearDeviceMetricsOverride", sitzung=b.s)
        git(f.repo, "branch", "-qD", "zwei")
        for p in (os.path.join(zustand, "erstellt.json"), akte_zwei):
            os.path.exists(p) and os.remove(p)
        if liste_da:
            open(liste_pfad, "w").write(liste_alt)
        else:
            os.path.exists(liste_pfad) and os.remove(liste_pfad)


def teil_optionen(b, f):
    """Optionen-Schalttafel (⚙) und Komfort-Entscheidung: der Header trägt kein „sofort senden“-Häkchen mehr;
    das Zahnrad öffnet die Tafel unter der HUD-Kabine (ist sie zu schmal, in der Leitstand-Reihe), die Schalter
    schreiben localStorage (Komfort über review.js, Bewegung über bewegt in zug.js). Das Komfort-Popup kommt beim
    ersten GitLab-Versand mit offener Entscheidung – okay übernimmt die angezeigten Werte, „später entscheiden“
    (und Escape) lässt sie offen, gesendet wird in beiden Fällen defensiv, der Versand wartet darauf. QR4: Der
    Merker „schon gefragt“ wird nur durch eine aktive Handlung gesetzt, ein Site-Reload löscht ihn – nach F5 wird
    wieder gefragt, ohne Reload nicht; solange das Popup offen ist, stapelt kein zweiter Versand eines überein.
    Läuft zuletzt: der GitLab-Entwurf am Ende bleibt als Nebenwirkung stehen und stört keine Teile mehr."""
    seite(b, f)
    assert b.js("[...document.querySelectorAll('label.sofort')].every(l => l.closest('#ui-box'))"), \
        "Header ist entschlackt: kein „sofort senden“-Häkchen mehr"
    b.warten_bis("document.getElementById('optionen')", timeout=10)
    b.js("document.getElementById('optionen').click()")
    b.warten_bis("!document.getElementById('optionen-tafel').hidden", timeout=5)
    schalte = lambda name, an: b.js(
        f"(() => {{ const c = document.querySelector('#optionen-tafel .tafel-haken.{name}');"
        f" c.checked = {str(an).lower()}; c.dispatchEvent(new Event('change')); }})()"
    )
    schalte('sofort', True)
    assert b.js("localStorage.sofort") == "1", "Schalter „sofort senden“ schreibt nicht"
    assert b.js("[...document.querySelectorAll('.sofort-haken')].every(c => c.checked)"), "Dialog-Häkchen zieht nicht mit"
    schalte('sofort', False)
    assert b.js("localStorage.sofort") == "0"
    schalte('bewegung', True)
    assert b.js("localStorage.bewegung") == "1"
    schalte('bewegung', False)
    assert b.js("localStorage.bewegung") == "0"
    # Das Popup: Sitzung frisch, Entscheidungen offen – „Entscheidung jetzt einholen“ fragt, okay übernimmt
    b.js("sessionStorage.removeItem('komfortPopup'); localStorage.removeItem('sofort'); localStorage.removeItem('direkt');"
         " App.komfortGezeichnet?.()")
    b.js("[...document.querySelectorAll('#optionen-tafel button')].find(x => x.textContent.includes('einholen')).click()")
    b.warten_bis("document.querySelector('.komfort')", timeout=5)
    assert b.js("document.querySelectorAll('.komfort .komfort-haken').length") == 2, "Popup zeigt nicht beide offenen Einstellungen"
    assert b.js("[...document.querySelectorAll('.komfort .komfort-haken')].every(c => c.checked)"), "Komfort nicht vorausgewählt"
    b.klicken(".komfort-knoepfe .haupt")
    b.warten_bis("!document.querySelector('.komfort')", timeout=5)
    assert b.js("localStorage.sofort") == "1" and b.js("localStorage.direkt") == "1", "okay hat nicht übernommen"
    # „später entscheiden“ lässt offen – und auf dieser Seite kommt das Popup nicht wieder (Merker gesetzt)
    b.js("sessionStorage.removeItem('komfortPopup'); localStorage.removeItem('sofort'); localStorage.removeItem('direkt');")
    b.js("App.komfortFragen(() => {})")
    b.warten_bis("document.querySelector('.komfort')", timeout=5)
    b.klicken(".komfort-knoepfe button:not(.haupt)")
    b.warten_bis("!document.querySelector('.komfort')", timeout=5)
    assert b.js("localStorage.sofort === undefined && localStorage.direkt === undefined"), \
        "„später entscheiden“ hat entschieden (die Einstellungen bleiben offen)"
    b.js("App.komfortFragen(() => {})")
    assert b.js("!document.querySelector('.komfort')"), "das Popup kam ohne Reload wieder"
    # Der Versand wartet auf die Entscheidung: „Review abschließen“ holt das Popup, ehe er sendet (nur GitLab:
    # der Knopf steht nur auf GitLab-Seiten; f.mr ist die Kennung, nicht der Pfad – „projekt:“ = lokaler Waggon)
    if not f.mr.startswith("projekt:"):
        d = f.srv.post("/api/kommentar", {"mr": f.mr, "aktion": "neu", "text": "Entwurf fürs Popup"})
        assert d.get("ok"), d
        seite(b, f)
        b.warten_bis("document.getElementById('abschliessen') && !document.getElementById('abschliessen').disabled", timeout=10)
        b.js("sessionStorage.removeItem('komfortPopup'); localStorage.removeItem('sofort'); localStorage.removeItem('direkt')")
        b.klicken("#abschliessen")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        b.klicken(".komfort-knoepfe button:not(.haupt)")  # später entscheiden: der Versand geht defensiv weiter
        # Geht der Versand zu Ende (dataset.laeuft setzt der Handler vorher, nimmt .then wieder weg)? Der Knopf
        # ist danach wieder disabled – die Entwürfe sind übertragen, nichts mehr zu übertragen.
        b.warten_bis("!document.querySelector('.komfort') && !document.getElementById('abschliessen').dataset.laeuft",
                     timeout=20)
    # QR4: „später entscheiden“ und Escape senden defensiv (der Versand geht, die Einstellung bleibt unbekannt);
    # der Merker wird nur durch eine aktive Handlung gesetzt und ein Site-Reload löscht ihn – nach F5 wird
    # wieder gefragt, ohne Reload nicht. Solange das Popup offen ist, geht ein zweiter Versand sofort, aber es
    # stapelt sich kein zweites Popup überein. Der fetch-Spy zeichnet die Versand-Requests auf (echt gesendet wird).
    if not f.mr.startswith("projekt:"):
        bereit = "typeof App !== 'undefined' && typeof App.kommentarAktion === 'function'"
        spy = ("window.__posts = []; const _f = window.fetch;"
               " window.fetch = (u, ...r) => { const p = String((u && u.url) || u);"
               " if (p.includes('/api/kommentar') || p.includes('/api/abschliessen')) window.__posts.push(p);"
               " return _f(u, ...r); };")
        frisch = ("sessionStorage.removeItem('komfortPopup');"
                  " localStorage.removeItem('sofort'); localStorage.removeItem('direkt');")
        # void: der Versand gibt ein Versprechen zurück, das erst nach der Antwort löst – b.js wartet auf
        # Versprechen (awaitPromise), ohne void hinge der Aufruf bis zum Klick fest
        versand = lambda text: b.js(f"void App.kommentarAktion({{aktion: 'neu', text: {json.dumps(text)}}})")
        b.js(frisch + spy)
        # Die Knöpfe sagen, ob gesendet wird: „später entscheiden“ (mit Tooltip) und „okay (übernehmen)“
        versand("QR4 Knöpfe")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        kn = b.js("[...document.querySelectorAll('.komfort-knoepfe button')].map(x => [x.textContent, x.title])")
        assert kn == [["später entscheiden", "Die Einstellungen bleiben offen, gesendet wird defensiv,"
                       " und nach dem nächsten Site-Reload wird wieder gefragt."], ["okay (übernehmen)", ""]], \
            f"Die Knöpfe sagen nicht, was sie tun: {kn}"
        b.klicken(".komfort-knoepfe button:not(.haupt)")  # später entscheiden
        b.warten_bis("window.__posts.length === 1", timeout=10)
        assert b.js("window.__posts[0].includes('/api/kommentar')"), "„später entscheiden“ hat den Versand gehemmt"
        assert b.js("localStorage.sofort === undefined && localStorage.direkt === undefined"), \
            "„später entscheiden“ hat entschieden (die Einstellungen bleiben offen)"
        # Escape: dasselbe – der Versand geht, nichts wird gesetzt
        b.js("window.__posts = []; " + frisch)
        versand("QR4 Escape")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        b.taste("Escape")
        b.warten_bis("window.__posts.length === 1", timeout=10)
        assert b.js("localStorage.sofort === undefined && localStorage.direkt === undefined"), \
            "Escape hat entschieden (die Einstellungen bleiben offen)"
        # Ohne Reload kommt das Popup nicht wieder (der Merker ist durch die Handlung oben gesetzt)
        b.js("window.__posts = []")
        versand("QR4 ohne Reload")
        b.warten_bis("window.__posts.length === 1", timeout=10)
        assert b.js("!document.querySelector('.komfort')"), "Das Popup kam ohne Reload wieder"
        # Site-Reload (F5): der Merker ist fort – beim nächsten Versand wird wieder gefragt. Der Marker
        # verhindert das Rennen: die erste Abfrage könnte noch das alte Dokument treffen (dort steht App).
        b.js("window.__vorReload = 1; location.reload()")
        b.warten_bis(bereit + " && window.__vorReload === undefined", timeout=20)
        b.js(spy)
        versand("QR4 nach Reload")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        assert b.js("!sessionStorage.komfortPopup"), \
            "Der Merker wird schon vor der Antwort gesetzt (nur eine aktive Handlung darf ihn setzen)"
        # Die Seite wird ohne Klick neu geladen: die Frage gilt nicht als gestellt – beim nächsten Versand kommt sie
        b.js("window.__vorReload = 1; location.reload()")
        b.warten_bis(bereit + " && window.__vorReload === undefined", timeout=20)
        b.js(spy)
        versand("QR4 nach Reload ohne Klick")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        b.klicken(".komfort-knoepfe button:not(.haupt)")  # antworten: der Versand dieses Versands geht jetzt
        b.warten_bis("window.__posts.length === 1", timeout=10)
        # Zwei Versände kurz nacheinander, solange das Popup offen ist: nur ein Popup, der zweite geht sofort.
        # frisch: der Klick oben hat den Merker gesetzt – ohne ihn kommt für den ersten Versand kein Popup.
        b.js(frisch + "window.__posts = []")
        versand("QR4 eins")
        b.warten_bis("document.querySelector('.komfort')", timeout=5)
        versand("QR4 zwei")
        b.warten_bis("window.__posts.length === 1", timeout=5)  # der zweite Versand ging sofort, ohne zweites Popup
        assert b.js("document.querySelectorAll('.komfort').length") == 1, "Zwei Popups übereinander"
        b.klicken(".komfort-knoepfe button:not(.haupt)")  # später entscheiden: jetzt geht der erste Versand
        b.warten_bis("window.__posts.length === 2", timeout=10)


def teil_aussen(b, f):
    """Faden außerhalb der Änderungen (steht erst unter dem Dateinamen): Klick in der Liste und auf einen Siehe-auch-Link
    dorthin klappen den Kontext auf, der Faden steht an seiner Zeile, kein Popup."""
    pfad, von, bis = ("lib/rechnen.py", 32, 34) if f.mr.startswith("projekt:") else ("App.cs", 24, 26)
    _, zpfad, zeile, _ = f.ziel
    p = f.mr.removeprefix("projekt:")
    f.srv.agent("thread", "-p", p, "--als", "Claude", "--ort", f"{pfad}:{von}-{bis}", "Faden außen")
    f.srv.agent("thread", "-p", p, "--als", "Claude", "--ort", f"{zpfad}:{zeile}", "--siehe", f"{pfad}:{von}-{bis}|zum Außenfaden",
                "Siehe dort")
    sel = "[...document.querySelectorAll('.kbox.gs')].find(x => x.textContent.includes('Faden außen'))"
    an_zeile = (f"({sel} && !{sel}.closest('.kunter') && document.querySelector('tr.kx[data-b=\"{von}\"]')"
                f" && !document.getElementById('popup'))")
    for klick in ("[...document.querySelectorAll('.ke')].find(x => x.textContent.includes('Faden außen'))",
                  "[...document.querySelectorAll('.sa a')].find(a => a.textContent === 'zum Außenfaden')"):
        seite(b, f)
        # Der Faden hängt am Quelltext und steht in dessen Tabelle: bei einer Markdown-Datei (Vorschau ist Standard)
        # vorher auf Quelltext stellen, sonst ist die Tabelle (und der Kasten darin) versteckt
        b.js(f"App.mdQuelltext(App.dateien.find(d => d.dataset.pfad === {json.dumps(zpfad)}))")
        b.warten_bis(f"{sel} && {sel}.closest('.kunter') && {klick}")
        b.js(f"{klick}.id = 'ui-aussen'")
        b.klicken("#ui-aussen")
        b.warten_bis(an_zeile)


def mr_liste_vergessen(f):
    """Die gemerkte MR-Liste löschen. fake-glab filtert die Rollen nicht heraus: ein „↻ MRs“ (oder der Listentakt)
    merkt !1 als reviewer UND autor, damit wäre eigener_mr false. Wer einen eigenen MR spielt (anker, bereit),
    beginnt ohne Liste – wie in einem frischen Fall, wo die Rollenfallback-Akte greift."""
    pfad = os.path.join(f.srv.ordner, "cache", "merge-train", "mrliste.json")
    os.path.exists(pfad) and os.remove(pfad)


def teil_anker(b, f):
    """Eigener MR, Quell-Branch ausgecheckt (Arbeitsstand): eine GitLab-Diskussion an einer lokal geänderten Zeile steht
    markiert „lokal geändert“ an ihrer Stelle; „passt hier“ macht den Ort zum Anker, die Marke verschwindet. Nur MR."""
    if f.mr.startswith("projekt:"):
        return
    mr_liste_vergessen(f)
    zustand = f.srv.umgebung["FAKE_GLAB_STATE"]
    ap = os.path.join(f.srv.ordner, "data", "merge-train", "zweige", "gruppe%2Fdemo", "feature.json")
    json.dump([{"id": 960, "body": "Warum hier?", "author": {"id": 2, "name": "Reviewerin"}, "system": False, "resolvable": True,
                "resolved": False, "position": {"new_path": "App.cs", "new_line": 10}}], open(os.path.join(zustand, "notes.json"), "w"))
    r = f.srv.post("/api/gitlab", {"mr": f.mr, "aktion": "mrdaten"})
    assert r.get("ok"), r
    akte = json.load(open(ap)); akte["meta"]["author"]["id"] = 1; json.dump(akte, open(ap, "w"))  # fake-glab: ich = 1
    app = os.path.join(f.repo, "App.cs")
    alt = open(app).read()
    open(app, "w").write(alt.replace("// Zeile 10 neu", "// Zeile 10 neu, lokal"))
    try:
        seite(b, f)
        sel = "[...document.querySelectorAll('.kbox.gl')].find(x => x.textContent.includes('Warum hier?'))"
        b.warten_bis(f"{sel} && {sel}.querySelector('.geaendert button.passt')")
        assert "lokal geändert" in b.js(f"{sel}.querySelector('.geaendert').textContent")
        b.js(f"{sel}.querySelector('.geaendert button.passt').id = 'ui-passt'")
        b.klicken("#ui-passt")
        b.warten_bis(f"{sel} && !{sel}.querySelector('.geaendert')")
    finally:
        open(app, "w").write(alt)
        akte = json.load(open(ap)); akte["meta"]["author"]["id"] = None; json.dump(akte, open(ap, "w"))


def teil_hinweisfaden(b, f):
    """Faden an einem Agent-Hinweis (zu h:<key>), Hinweis übernommen, Review „direkt veröffentlicht“: der Faden steht
    danach in der Box der GitLab-Diskussion, nicht lose an der Zeile. Nur MR mit Agent."""
    if not f.pfad.startswith("/mr/") or not f.startet:
        return
    basis = {"mr": f.mr, "sha": git(f.repo, "rev-parse", "HEAD").strip()}
    rv = lambda: json.loads(urllib.request.urlopen(f.srv.url(f"/api/review?{urllib.parse.urlencode({'mr': f.mr, 'k': f.srv.schluessel})}")).read())
    h = next(h for h in rv()["hinweise"] if h["status"] == "offen")
    for d in ({"gespraech": 1, "aktion": "neu", "an": "Claude", "zu": "h:" + h["key"], "text": "Faden am Hinweis"},
              {"aktion": "neu", "hinweis": h["key"]}):
        r = f.srv.post("/api/kommentar", dict(basis, **d))
        assert r.get("ok"), r
    r = f.srv.post("/api/abschliessen", dict(basis, direkt=1))
    assert r.get("ok"), r
    assert any(d.get("hinweis") == h["key"] for d in rv()["diskussionen"]), "Diskussion ohne ihren Hinweis"
    seite(b, f)
    sel = "[...document.querySelectorAll('.kbox.gs:not(.gl)')].find(x => x.textContent.includes('Faden am Hinweis'))"
    b.warten_bis(sel)
    assert b.js(f"!!{sel}.closest('.anhang')?.closest('.kbox.gl')"), "Faden am Hinweis hängt nicht an seiner Diskussion"


def teil_auschecken(b, f):
    """MR, dessen Quell-Branch im Klon nicht (mehr) ausgecheckt ist: Hinweis „nur lesen“ unter den Commits, der Knopf
    darin checkt ihn aus, danach ist der Hinweis weg. Nur MR."""
    if not f.pfad.startswith("/mr/"):
        return
    seite(b, f)  # erster Besuch: steht schon auf feature (merkt sich „ausgecheckt“)
    git(f.repo, "checkout", "-q", "main")
    try:
        b.warten_bis("document.querySelector('#auscheck button[data-g=\"auschecken\"]')")
        assert "nur lesen" in b.js("document.getElementById('auscheck').textContent")
        b.klicken('#auscheck button[data-g="auschecken"]')
        b.warten_bis("!document.getElementById('auscheck')")
        assert git(f.repo, "symbolic-ref", "--short", "HEAD").strip() == "feature"
    finally:
        git(f.repo, "checkout", "-q", "feature")


def teil_mrerstellen(b, f):
    """„MR erstellen“ auf der Seite eines Branches ohne MR (nur Fall gemischt): Rückfrage im Dialog mit Ziel-Branch und
    Titel, „erstellen“ pusht, legt !2 an, und die Seite zeigt den Branch mit MR-Schicht; kennt merge-train den MR !1 zum
    Branch noch nicht, wird er übernommen."""
    if f.mr != "projekt:mr-repo":
        return
    origin = os.path.join(os.path.dirname(f.repo), "origin.git")
    zustand = f.srv.umgebung["FAKE_GLAB_STATE"]
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    git(f.repo, "config", "remote.origin.pushurl", origin); git(f.repo, "push", "-q", "origin", "main")
    git(f.repo, "checkout", "-qb", "zweiter")
    open(os.path.join(f.repo, "Zwei.cs"), "w").write("class Zwei {}\n")
    git(f.repo, "add", "Zwei.cs"); git(f.repo, "commit", "-qm", "Zweiter Schritt")
    try:
        seite(b, f)
        b.klicken("#mrerstellen")
        b.warten_bis("document.querySelector('dialog.mr-dialog[open]')")
        werte = b.js("['.md-ziel', '.md-titel'].map(s => document.querySelector('.mr-dialog ' + s).value)")
        assert werte == ["main", "Zweiter"], werte  # zwei Commits gegen main: Titel aus dem Branch
        assert "neu nach origin" in b.js("document.querySelector('.mr-dialog .md-hinweise').textContent")
        b.js("document.querySelector('.mr-dialog .md-titel').value = 'Aus dem Browser'")
        b.klicken(".mr-dialog .md-erstellen")
        b.warten_bis("location.pathname === '/b/gruppe/demo@zweiter' && document.readyState === 'complete' "
                     "&& document.getElementById('abschliessen')", timeout=15)  # mit MR-Schicht, nicht die Startseite mit Fehler
        erstellt = json.load(open(os.path.join(zustand, "erstellt.json")))
        assert erstellt[0]["title"] == "Aus dem Browser" and erstellt[0]["source_branch"] == "zweiter", erstellt
        git(f.repo, "checkout", "-q", "feature")
        ap = os.path.join(f.srv.ordner, "data", "merge-train", "zweige", "gruppe%2Fdemo", "feature.json")
        akte = json.load(open(ap)); akte.pop("gitlab"); akte.pop("meta"); json.dump(akte, open(ap, "w"))  # MR !1 noch unbekannt
        seite(b, f)
        b.klicken("#mrerstellen")
        b.warten_bis("location.pathname === '/b/gruppe/demo@feature' && document.readyState === 'complete' "
                     "&& document.getElementById('abschliessen')", timeout=15)
    finally:
        git(f.repo, "checkout", "-q", "feature"); git(f.repo, "branch", "-qD", "zweiter")
        git(f.repo, "config", "--unset", "remote.origin.pushurl")
        for ref in ("refs/remotes/origin/main", "refs/remotes/origin/zweiter"):
            subprocess.run(["git", "-C", f.repo, "update-ref", "-d", ref])
        for p in (os.path.join(zustand, "erstellt.json"),
                  os.path.join(f.srv.ordner, "data", "merge-train", "zweige", "gruppe%2Fdemo", "zweiter.json")):
            if os.path.exists(p):
                os.remove(p)


def teil_bereit(b, f):
    """Eigener Draft-MR: „↻ MR-Daten“ bringt den Knopf „✓ als bereit markieren“ am Badge, sein Klick nimmt in GitLab das
    Präfix aus dem Titel, und der Kopf kommt ohne Badge und Knopf per Tausch. Nur MR."""
    if not f.pfad.startswith("/mr/"):
        return
    mr_liste_vergessen(f)
    mr1 = os.path.join(f.srv.umgebung["FAKE_GLAB_STATE"], "mr1.json")
    json.dump({"title": "Draft: Fertig bald", "author": {"id": 1, "name": "Test Er"}}, open(mr1, "w"))  # fake-glab: ich
    try:
        f.srv.post("/api/gitlab", {"mr": f.mr, "aktion": "mrdaten"})
        seite(b, f)
        b.warten_bis("document.querySelector('#titel button[data-g=\"bereit\"]')")
        b.klicken('#titel button[data-g="bereit"]')
        b.warten_bis("!document.querySelector('#titel .badge') && document.getElementById('titel').textContent"
                     ".includes('Fertig bald')", timeout=15)
        assert json.load(open(mr1))["title"] == "Fertig bald"
    finally:
        os.remove(mr1)
        f.srv.post("/api/gitlab", {"mr": f.mr, "aktion": "mrdaten"})  # wieder fremder MR ohne Draft


def eigener_wagen(b, f):
    """Der Wagen der Seite im frisch gebauten Zug (api/zug mit akt: ein MR steht auch ohne MR-Liste drin)."""
    if not b.js("window.App && App.waggon && App.waggon.id"):
        seite(b, f)
    wid = b.js("App.waggon.id")
    wagen = json.loads(urllib.request.urlopen(f.srv.url("/api/zug?akt=" + urllib.parse.quote(wid))).read())["wagen"]
    w = next((w for w in wagen if w["p"] == wid), None)
    assert w, f"Wagen {wid} nicht im Zug: {[w['p'] for w in wagen]}"
    return w


def abstellen(b, f, ab=True):
    w = eigener_wagen(b, f)
    d = f.srv.post("/api/abstellen", {"p": w["p"], "ab": ab, "fingerabdruck": w["fingerabdruck"]})
    assert d.get("ok"), d


def teil_abkuppeln(b, f):
    """Die Kupplung hinter dem eigenen Wagen stellt ihn ab: er fährt weg, das Auge im Gebäude zeigt 1, und auch nach
    dem Neuladen fehlt er im Zug."""
    seite(b, f)
    try:
        b.warten_bis("document.querySelector('#zug .wg.akt .kupplung') && document.getElementById('auge').hidden")
        # erst abwarten, bis der Zug angekommen ist (zugAnkommen, 1,5 s): während der Einfahrt steht die Kupplung
        # außerhalb des Fensters, ein Mausklick würde daneben gehen
        b.warten_bis("[...document.querySelectorAll('#zug svg')].every(s => s.getAnimations().every(a => a.playState !== 'running'))")
        b.klicken("#zug .wg.akt .kupplung")
        b.warten_bis("!document.querySelector('#zug .wg.akt') && !document.getElementById('auge').hidden"
                     " && document.getElementById('auge').textContent.includes('1')")
        assert eigener_wagen(b, f).get("abgestellt"), "Server hat den Wagen nicht abgestellt"
        seite(b, f)
        b.warten_bis("!document.querySelector('#zug .wg.akt') && !document.getElementById('auge').hidden")
    finally:
        abstellen(b, f, False)


def teil_auge(b, f):
    """Auge auf: die Leiste zeigt den abgestellten Wagen (nicht im Zug), die Suche filtert sofort (Treffer, kein Treffer
    mit Hinweis), Auge zu: Leiste weg; „ankuppeln“ in der Leiste holt den Wagen zurück, Leiste und Auge verschwinden."""
    abstellen(b, f)
    try:
        seite(b, f)
        b.warten_bis("!document.getElementById('auge').hidden && !document.querySelector('#zug .wg.akt')")
        assert b.js("!document.getElementById('abstell')"), "Leiste ist ohne Klick offen"
        b.klicken("#auge")
        b.warten_bis("document.querySelector('#abstell .wg.akt .ankuppeln')")
        assert b.js("!document.querySelector('#zug .wg.akt')"), "abgestellter Wagen steht im Zug"
        b.js("(() => { const i = document.querySelector('#abstell input'); i.value = 'gibt-es-nicht-xyz'; "
             "i.dispatchEvent(new Event('input')); })()")
        b.warten_bis("!document.querySelector('#abstell .wg') && document.querySelector('#abstell .leer')")
        b.js("(() => { const i = document.querySelector('#abstell input'); i.value = ''; "
             "i.dispatchEvent(new Event('input')); })()")
        b.warten_bis("document.querySelector('#abstell .wg.akt')")
        b.klicken("#auge")
        b.warten_bis("!document.getElementById('abstell')")
        b.klicken("#auge")
        b.warten_bis("document.querySelector('#abstell .wg.akt .ankuppeln')")
        b.klicken("#abstell .wg.akt .ankuppeln")
        b.warten_bis("document.querySelector('#zug .wg.akt') && document.getElementById('auge').hidden"
                     " && !document.getElementById('abstell')")
        assert not eigener_wagen(b, f).get("abgestellt"), "Server hat den Wagen nicht angekuppelt"
    finally:
        abstellen(b, f, False)


def teil_ankuppeln(b, f):
    """Ein abgestellter Wagen, an dem sich von außen etwas ändert (neuer Commit), kuppelt von selbst an: er steht wieder
    im Zug, mit Meldung, ohne dass die Seite neu lädt."""
    abstellen(b, f)
    try:
        seite(b, f)
        b.warten_bis("!document.getElementById('auge').hidden && !document.querySelector('#zug .wg.akt')")
        b.js("window.ohneNeuladen = 1")
        datei = "lib/rechnen.py" if f.mr.startswith("projekt:") else "App.cs"
        open(os.path.join(f.repo, datei), "a").write("# von außen\n" if datei.endswith(".py") else "// von außen\n")
        git(f.repo, "commit", "-qam", "von außen")
        b.js("App.zugHolen()")
        b.warten_bis("document.querySelector('#zug .wg.akt') && document.getElementById('auge').hidden"
                     " && (localStorage.ankunft || '').includes(App.waggon.id)", timeout=15)  # gemeldet (Meldung wechselt)
        assert b.js("window.ohneNeuladen === 1"), "Seite wurde neu geladen"
    finally:
        abstellen(b, f, False)


def teil_leerwagen(b, f):
    """Ein Projekt ohne Änderungen (status „leer“) steht nicht im Zug, sondern blass in der Leiste am Auge, ohne
    „ankuppeln“ und unter den abgestellten; das Auge zeigt sich auch ohne abgestellten Wagen."""
    seite(b, f)
    w = eigener_wagen(b, f)
    leer = json.dumps(dict(w, p="projekt:leerdemo@claude", status="leer", zeile2="ohne Änderungen", plus=0, minus=0,
                           repo="leerdemo", branch="claude", abgestellt=None))
    ab = json.dumps(dict(w, abgestellt="2026-12-11T10:00:00", repo="demo", branch="claude"))
    b.js(f"App.zugSetzen([{leer}])")
    b.warten_bis("!document.getElementById('auge').hidden && !document.querySelector('#zug .wg')")
    assert b.js("document.getElementById('auge').textContent").endswith(" 0")
    b.klicken("#auge")
    b.warten_bis("document.querySelector('#abstell .wg.leerwagen')")
    assert b.js("!document.querySelector('#abstell .leerwagen .ankuppeln, #abstell .leerwagen .kupplung')"), "leerer Wagen hat eine Kupplung"
    b.js(f"App.zugSetzen([{leer}, {ab}])")
    b.warten_bis("document.querySelectorAll('#abstell .wg').length === 2")
    assert b.js("document.querySelector('#abstell svg .wg').classList.contains('leerwagen')") is False, "leerer Wagen steht oben"


def teil_gleisansicht(b, f):
    """Große Ansicht des Abstellgleises: das Schild schwenkt vom Diff zu den Gleisen (Bahnhof samt Zug fährt hinaus, der
    Wegweiser „Bahnhof“ führt zurück; Kopf bleibt, #abstellgleis in der
    Adresse, auch nach dem Neuladen); Klick auf den abgestellten Wagen zeigt Git-Zustand, Commits und den offenen Faden
    mit Diff-Kontext (Ort hervorgehoben); „⛓ ankuppeln“ in den Details holt ihn zurück, Esc führt zum Bahnhof."""
    seite(b, f)
    neue_box(b)
    b.tippen("Faden fürs Gleis")
    assert b.js("(() => { const bs = [...document.querySelectorAll('#ui-box button')], k = bs.find(x => x.textContent === 'an Claude')"
                " || bs.find(x => x.classList.contains('haupt')); if (k) k.id = 'an-claude'; return !!k; })()"), "kein Knopf zum Anlegen"
    b.klicken("#an-claude")
    ende = time.time() + 8
    while not any(k["text"] == "Faden fürs Gleis" for k in f.faeden()):
        assert time.time() < ende, "Faden nicht angelegt"
        time.sleep(0.1)
    abstellen(b, f)
    try:
        seite(b, f)
        b.warten_bis("document.getElementById('schild') && !document.querySelector('#zug .wg.akt')")
        b.klicken("#schild")
        b.warten_bis("document.body.classList.contains('gleis-auf') && document.querySelector('#gleisansicht .gleis .wg.akt')")
        assert b.js("location.hash") == "#abstellgleis"
        # Schwenk (View Transition, ~1 s): danach ist die Klasse weg und das Bild im Kopf nach rechts gewandert
        b.warten_bis("!document.documentElement.classList.contains('schwenkt')", timeout=4)
        assert b.js("parseFloat(getComputedStyle(document.querySelector('.szene')).getPropertyValue('--schwenk'))") > 0, \
            "Hintergrund nicht geschwenkt"
        assert b.js("getComputedStyle(document.querySelector('.szene #zug')).translate") not in ("none", "0px"), "Zug nicht hinausgefahren"
        b.klicken("#schild-zurueck")  # Wegweiser „Bahnhof“ in der Abstellgleis-Welt führt zurück
        b.warten_bis("!document.body.classList.contains('gleis-auf') && !document.documentElement.classList.contains('schwenkt')", timeout=4)
        b.klicken("#schild")
        b.warten_bis("document.body.classList.contains('gleis-auf') && document.querySelector('#gleisansicht .gleis .wg.akt')"
                     " && !document.documentElement.classList.contains('schwenkt')", timeout=4)
        assert b.js("getComputedStyle(document.querySelector('.rahmen')).display") == "none", "Diff noch zu sehen"
        assert b.js("!!document.querySelector('#kopf #zug')"), "Kopf mit Zug fehlt"
        b.js("document.querySelector('#gleisansicht .wg.akt .kasten').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        b.warten_bis("document.querySelector('#gleisansicht .gdetails .dkontext tr.ort')", timeout=15)
        assert b.js("document.querySelector('#gleisansicht .wg.akt').classList.contains('gewaehlt')")
        text = b.js("document.querySelector('#gleisansicht .gdetails').textContent")
        for stueck in ("Git-Zustand", "Commits (", "Offene Fäden (", "Faden fürs Gleis", "Ziel → Branch"):
            assert stueck in text, f"{stueck!r} fehlt in den Details: {text[:400]}"
        assert not b.js(NULL_TEXT), "„null“ in den Details: " + str(b.js(NULL_TEXT))
        b.laden(f.srv.url(f.pfad + "#abstellgleis"))
        b.warten_bis("document.body.classList.contains('gleis-auf') && document.querySelector('#gleisansicht .wg.akt')")
        b.js("document.querySelector('#gleisansicht .wg.akt .kasten').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
        b.warten_bis("[...document.querySelectorAll('#gleisansicht .gdetails button')].some(x => x.textContent === '⛓ ankuppeln')")
        b.js("[...document.querySelectorAll('#gleisansicht .gdetails button')].find(x => x.textContent === '⛓ ankuppeln').click()")
        b.warten_bis("document.querySelector('#zug .wg.akt') && !document.querySelector('#gleisansicht .wg.akt')"
                     " && !document.querySelector('#gleisansicht .gdetails').children.length")
        b.js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        b.warten_bis("!document.getElementById('gleisansicht') && !document.body.classList.contains('gleis-auf')")
        assert b.js("location.hash") == "", "Adresse behält #abstellgleis"
    finally:
        abstellen(b, f, False)


def teil_leistenbalken(b, f):
    """Viele abgestellte Wagen: die Leiste am Auge scrollt, ihr Scrollbalken liegt nicht über „⛓ ankuppeln“; die
    fertigen stehen unter den offenen, auch wenn sie später abgestellt wurden."""
    seite(b, f)
    w = eigener_wagen(b, f)
    viele = json.dumps([dict(w, p=f"demo@b{i}", abgestellt=f"2026-12-11T10:{i:02}:00", repo="demo", branch=f"b{i}",
                             status="fertig" if i % 3 == 0 else "offen") for i in range(15)])
    b.js(f"App.zugSetzen({viele})")
    b.warten_bis("!document.getElementById('auge').hidden")
    b.klicken("#auge")
    b.warten_bis("document.querySelectorAll('#abstell .ankuppeln').length === 15")
    leiste = "document.getElementById('abstell')"
    assert b.js(f"{leiste}.scrollHeight > {leiste}.clientHeight"), "Leiste scrollt nicht – Test zeigt nichts"
    ueber = b.js(f"(() => {{ const l = {leiste}, r = l.getBoundingClientRect(), innen = r.left + l.clientLeft + l.clientWidth;"
                 " return [...l.querySelectorAll('.ankuppeln circle')].map(c => c.getBoundingClientRect().right - innen)"
                 ".filter(d => d > 0.5); })()")
    assert not ueber, f"⛓ ragt unter den Scrollbalken: {ueber[:3]} px"
    folge = b.js("[...document.querySelectorAll('#abstell .wg')].map(g => g.classList.contains('fertig') ? 'f' : 'o').join('')")
    assert folge == "o" * 10 + "f" * 5, f"fertige nicht unter den offenen: {folge}"


def teil_ticketbild(b, f):
    """Das Ticket-Bildchen eines Wagens mit gesetztem ticket_system/ticket_zustand: Klassen für Rahmen und Hintergrund,
    Tooltip, Klick auf http(s) öffnet, andere Adressen nicht; MR-Wagen ohne Remote zeigt den Fuchs ohne Link."""
    seite(b, f)
    w = json.dumps(dict(eigener_wagen(b, f), ticket="JIRA-7", ticket_system="jira", ticket_zustand="review",
                        ticket_titel="Titel", ticket_url="javascript:alert(1)", remote_art=None, remote_url=None,
                        remote_name=None, quelle="gitlab", ort=None))
    b.js(f"App.zugSetzen([{w}])")
    b.warten_bis("document.querySelector('#zug .tkrahmen.sys-jira.zu-review')")
    tip = b.js("document.querySelector('#zug .tkrahmen').parentNode.querySelector('title').textContent")
    assert tip == "JIRA-7 · jira · in Review · Titel", tip
    assert b.js("!document.querySelector('#zug .link')"), "javascript:-Adresse ist ein Link"
    assert b.js("document.querySelector('#zug svg.bild title').textContent") == "GitLab-MR, Host unbekannt"
    for system, zustand in (("gitea", None), (None, "zu"), ("git-bug", "in_arbeit")):
        b.js(f"App.zugSetzen([{w.replace('jira', system or 'x').replace('review', zustand or 'x')}])")
        b.warten_bis(f"document.querySelector('#zug .tkrahmen.sys-{system or 'unbekannt'}.zu-{zustand or 'unbekannt'}')")
    b.js("App.zugSetzen([" + w.replace("javascript:alert(1)", "https://example.org/t/1") + "])")
    b.warten_bis("document.querySelector('#zug .link[data-feld=ticket_url]')")


def teil_ortbild(b, f):
    """Ort des Branches am Remote-Bildchen: ausgecheckt (grüner Hintergrund, Punkt bei Arbeitsstand), lokal (nichts),
    fern (blass); Tooltip nennt Pfad und Zahlen."""
    seite(b, f)
    basis = dict(eigener_wagen(b, f), remote_art="gitlab", remote_url="https://gitlab.example/g/p/-/tree/x",
                 remote_name="gitlab.example/g/p", quelle="gitlab")
    def zeigen(**felder):
        b.js("App.zugSetzen([" + json.dumps(dict(basis, **felder)) + "])")
        b.warten_bis("document.querySelector('#zug .link[data-feld=remote_url]')")
        return b.js("""(() => { const g = document.querySelector('#zug .link[data-feld=remote_url]');
            return [!!g.querySelector('.ort-aus'), !!g.querySelector('.ort-punkt'), !!g.querySelector('.ort-fern'),
                    g.querySelector('title').textContent]; })()""")
    assert zeigen(ort="ausgecheckt", ort_pfad="/x/repo", geaendert=2, neu=1) == [
        True, True, False, "ausgecheckt in /x/repo, 2 geändert, 1 neu\nRemote: gitlab.example/g/p"]
    aus, punkt, fern, tip = zeigen(ort="ausgecheckt", ort_pfad="/x/repo", geaendert=0, neu=0)
    assert (aus, punkt, fern) == (True, False, False) and tip.startswith("ausgecheckt in /x/repo\n"), tip
    assert zeigen(ort="lokal", geaendert=0, neu=0) == [False, False, False, "lokal, nicht ausgecheckt\nRemote: gitlab.example/g/p"]
    aus, punkt, fern, tip = zeigen(ort="fern", geaendert=0, neu=0)
    assert (aus, punkt, fern) == (False, False, True) and tip.startswith("nicht lokal, nur in GitLab"), tip
    assert b.js("getComputedStyle(document.querySelector('#zug .ort-fern')).opacity") == "0.4"
    zeigen(ort="ausgecheckt", ort_pfad="/x/repo", geaendert=0, neu=0)
    assert b.js("getComputedStyle(document.querySelector('#zug .ort-aus')).fill") != "none"


def teil_mdvorschau(b, f):
    """Markdown-Vorschau (RD1, Abnahmetest A11): README.md (ein Wort geändert) zeigt die gerenderte Vorschau statt
    der Tabelle, der Umschalter schaltet (ohne den Kopf zuzuklappen), die Wahl bleibt in localStorage.mdVorschau,
    Taste m schaltet zurück; x.py (kein Markdown) hat keinen Umschalter. Inline-Modus (i) und Vorschau stören sich
    nicht: in der Vorschau bleibt sie Vorschau, im Quelltext mit „i“ zeigt die Inline-Tabelle. Links in der Vorschau
    (relativ zum Ordner der Datei): x.py liegt im Diff – der Klick springt dorthin; bleibt.txt liegt außerhalb – der
    Klick öffnet das Popup mit der ganzen Datei."""
    readme = os.path.join(f.repo, "README.md")
    geaendert = os.path.exists(readme)
    links = "\n[sie auch x.py](x.py) und [bleibt.txt](bleibt.txt).\n"  # relative Links: einer im, einer außerhalb des Diff
    if geaendert:
        # auf den Basis-Stand zurück und dort ein Wort ändern: der Diff zeigt dann genau ein geändertes Wort
        git(f.repo, "checkout", "-q", f.ziel[0], "--", "README.md")
        roh = open(readme).read()  # erst lesen, dann schreiben: open(…, "w") kürzt sofort
        open(readme, "w").write(roh.replace("Vergleichen.", "Vergleich.") + links)
    else:
        open(readme, "w").write("# Doku\n\nNur zum Vergleichen.\n" + links)  # hier neu: ganze Vorschau ohne Markierung
    open(os.path.join(f.repo, "x.py"), "w").write("def x():\n    return 1\n")
    git(f.repo, "add", "-A")
    git(f.repo, "commit", "-qm", "Markdown für die Vorschau")
    seite(b, f)
    md = ".datei[data-pfad=\"README.md\"]"
    b.warten_bis(f"document.querySelector('{md} .md-vorschau')")
    sichtbar = lambda sel: b.js(f"getComputedStyle(document.querySelector('{md} {sel}')).display") != "none"
    assert sichtbar(".md-vorschau") and not sichtbar("table.sbs"), "Vorschau ist nicht die Standard-Ansicht"
    assert b.js(f"document.querySelector('{md} .md-umschalter').textContent") == "⌨ Quelltext"
    if geaendert:
        assert "Vergleich." in b.js(f"document.querySelector('{md} ins.md').textContent")
    assert b.js("!document.querySelector('.datei[data-pfad=\"x.py\"] .md-umschalter')"), "x.py hat einen Umschalter"
    # Klick auf „⌨ Quelltext“: Tabelle sichtbar, Vorschau nicht – und der Kopf klappt nicht zu
    b.klicken(f"{md} .md-umschalter")
    b.warten_bis(f"document.querySelector('{md}').classList.contains('md-quelltext')")
    assert not sichtbar(".md-vorschau") and sichtbar("table.sbs")
    assert b.js(f"document.querySelector('{md}').open"), "Klick auf den Umschalter hat den Kopf zugeklappt"
    # Seite neu öffnen: Quelltext bleibt gewählt (localStorage.mdVorschau)
    b.laden(f.srv.url(f.pfad))
    b.warten_bis(f"document.querySelector('{md}').classList.contains('md-quelltext')")
    assert not sichtbar(".md-vorschau") and sichtbar("table.sbs")
    # Taste m: wieder Vorschau
    b.taste("m")
    b.warten_bis(f"!document.querySelector('{md}').classList.contains('md-quelltext')")
    assert sichtbar(".md-vorschau") and not sichtbar("table.sbs")
    # Inline-Modus (i) stört die Vorschau nicht
    b.taste("i")
    b.warten_bis("document.body.classList.contains('inline')")
    assert sichtbar(".md-vorschau") and not sichtbar("table.inl")
    b.klicken(f"{md} .md-umschalter")
    b.warten_bis(f"document.querySelector('{md}').classList.contains('md-quelltext')")
    assert sichtbar("table.inl") and not sichtbar(".md-vorschau"), "im Quelltext mit inline zeigt die Inline-Tabelle"
    b.taste("i")
    # Links in der Vorschau: die Inline-Runde endete im Quelltext, also zurück in die Vorschau. x.py liegt im Diff –
    # der Klick springt dorthin (zuDatei: macht die Datei auf) statt in ein neues Fenster zu zeigen; bleibt.txt liegt
    # außerhalb des Diff – der Klick öffnet das Popup mit der ganzen Datei aus dem Head-Stand.
    b.taste("m")
    b.warten_bis(f"!document.querySelector('{md}').classList.contains('md-quelltext')")
    b.js(f"document.querySelector('.datei[data-pfad=\"x.py\"]').open = false")  # zu: der Sprung macht sie wieder auf
    b.klicken(f"{md} .md-vorschau a[href='x.py']")
    b.warten_bis(f"document.querySelector('.datei[data-pfad=\"x.py\"]').open")
    assert not b.js("document.getElementById('popup')"), "Sprung in den Diff hat ein Popup geöffnet"
    b.klicken(f"{md} .md-vorschau a[href='bleibt.txt']")
    b.warten_bis("document.getElementById('popup')")
    b.warten_bis("document.getElementById('popup').textContent.includes('zeile 40')")
    assert b.js("document.querySelector('#popup .pk b').textContent") == "aus der Vorschau – bleibt.txt"
    b.taste("Escape")
    b.warten_bis("!document.getElementById('popup')")


TEILE = {"senden": teil_senden, "vorschau": teil_vorschau, "zuletzt": teil_zuletzt, "eingabe": teil_eingabe,
         "faden": teil_faden, "loeschen": teil_loeschen, "liste": teil_liste, "seitenleiste": teil_seitenleiste, "dateifilter": teil_dateifilter,
         "darstellung": teil_darstellung,
         "abhaken": teil_abhaken, "abmelden": teil_abmelden, "siehe_ziel": teil_siehe_ziel, "tausch": teil_tausch,
         "rest": teil_rest, "zug_lade": teil_zug_lade, "zugbleibt": teil_zugbleibt, "bewegung": teil_bewegung,
         "schmal": teil_schmal,
         "aussen": teil_aussen, "anker": teil_anker, "auschecken": teil_auschecken, "hinweisfaden": teil_hinweisfaden,
         "mrerstellen": teil_mrerstellen, "bereit": teil_bereit, "abkuppeln": teil_abkuppeln, "auge": teil_auge,
         "ankuppeln": teil_ankuppeln, "ticketbild": teil_ticketbild, "leerwagen": teil_leerwagen, "ortbild": teil_ortbild,
         "gleisansicht": teil_gleisansicht, "leistenbalken": teil_leistenbalken, "mdvorschau": teil_mdvorschau,
         "optionen": teil_optionen}


def plugin_faelle():
    """Fälle und Teile der Plugins dieses Branches dazunehmen: je src/merge_train/plugins/<name>/tests/ui.py mit FAELLE,
    TEILE und NUR_TEILE (jeder Fall eines Plugins nennt dort seine Teile). Sie holen sich die Helfer hier mit
    `from test_ui import …` (Browser, Fall, seite …) und aus werkzeug/seiten_vergleich.py (Server, bauen, git)."""
    sys.modules.setdefault("test_ui", sys.modules[__name__])
    for pfad in sorted(glob.glob(os.path.join(HIER, "src", "merge_train", "plugins", "*", "tests", "ui.py"))):
        name = pfad.split(os.sep)[-3]
        spec = importlib.util.spec_from_file_location(f"plugin_ui_{name}", pfad)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        FAELLE.update(m.FAELLE); TEILE.update(m.TEILE); NUR_TEILE.update(m.NUR_TEILE)


TEIL_FRIST = int(os.environ.get("MT_UI_FRIST", 180))


class TeilHaengt(Exception):
    pass


def _haengt(_sig, _rahmen):
    raise TeilHaengt(f"Teil läuft länger als {TEIL_FRIST} s (MT_UI_FRIST)")


def dauer_datei():
    r = subprocess.run(["git", "-C", HIER, "rev-parse", "--git-common-dir"], capture_output=True, text=True)
    return os.path.join(HIER, r.stdout.strip(), "merge-train-ui-dauer") if r.returncode == 0 else None


def dauern_eintragen(neu):
    """Dauern grüner Teile in .git/merge-train-ui-dauer übernehmen (die übrigen Einträge bleiben)."""
    pfad = dauer_datei()
    if not pfad or not neu:
        return
    try:
        alt = json.load(open(pfad))
    except (OSError, ValueError):
        alt = {}
    alt.update(neu)
    with open(pfad + ".neu", "w") as d:
        json.dump(dict(sorted(alt.items())), d, indent=0)
    os.replace(pfad + ".neu", pfad)


def main():
    kern_teile = list(TEILE)
    plugin_faelle()
    plan = {}
    for fall, _, teil in [a.partition(":") for a in sys.argv[1:]] or [(fall, "", "") for fall in FAELLE]:
        plan.setdefault(fall, []).extend([teil] if teil else NUR_TEILE.get(fall, kern_teile))
    plan = list(plan.items())
    falsch = [f"{fall}:{t}" for fall, ts in plan for t in ts if fall not in FAELLE or t not in TEILE]
    if falsch:
        sys.exit(f"unbekannt: {' '.join(falsch)} (Fälle: {' '.join(FAELLE)}; Teile: {' '.join(TEILE)})")
    exe = chromium()
    if not exe:
        print("test_ui: kein Chromium gefunden – übersprungen")
        return 0
    t = tempfile.mkdtemp(prefix="merge-train-ui-")
    gescheitert = 0
    dauern = {}
    signal.signal(signal.SIGALRM, _haengt)
    for i, (fall, teile) in enumerate(plan):
        os.makedirs(os.path.join(t, fall))
        f = FAELLE[fall](os.path.join(t, fall), 8797 + i)
        b = Browser(exe)
        try:
            for name in teile:
                print(f"▶ {fall}:{name}", flush=True)
                t0 = time.time()
                signal.alarm(TEIL_FRIST)
                try:
                    TEILE[name](b, f)
                    fehler = b.fehler()
                    assert not fehler, "JS-Fehler: " + " | ".join(fehler)
                    assert not b.js(NULL_TEXT), "„null“/„undefined“ als Text auf der Seite: " + str(b.js(NULL_TEXT))
                    signal.alarm(0)
                    dauern[f"{fall}:{name}"] = round(time.time() - t0, 1)
                    print(f"✓ {fall}:{name} ({time.time() - t0:.0f} s)", flush=True)
                except AssertionError as e:
                    signal.alarm(0)
                    gescheitert += 1
                    print(f"✗ {fall}:{name} ({time.time() - t0:.0f} s): {e}  (JS-Fehler: {b.fehler() or 'keine'})", flush=True)
                except (TeilHaengt, TimeoutError, RuntimeError, EOFError) as e:  # Hänger, CDP ohne Antwort, Chromium weg
                    signal.alarm(0)
                    gescheitert += 1
                    print(f"✗ {fall}:{name} ({time.time() - t0:.0f} s): {type(e).__name__}: {e}\n"
                          + "".join(traceback.format_list([r for r in traceback.extract_tb(e.__traceback__)
                                                           if r.name not in ("main", "_haengt")][-5:])), flush=True)
                    if isinstance(e, (TimeoutError, EOFError)):  # Chromium antwortet nicht mehr: frisch starten
                        b.zu(); b = Browser(exe)
        finally:
            signal.alarm(0)
            b.zu(); f.srv.zu()
            funde = log_pruefen(open(os.path.join(f.srv.ordner, "server.log"), encoding="utf-8", errors="replace").read())
            if funde:  # LS1: kein Traceback, keine Zeile öfter als zweimal – auch der Server-Log muss sauber sein
                gescheitert += 1
                print(f"✗ {fall}: Server-Log: " + "; ".join(funde), flush=True)
    dauern_eintragen(dauern)
    if gescheitert:
        print(f"Server-Log und Daten: {t}")
        return 1
    shutil.rmtree(t, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
