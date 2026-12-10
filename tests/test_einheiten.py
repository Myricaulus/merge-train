#!/usr/bin/env python3
"""Einzeltests für die Logik von merge-train – ohne Server und ohne glab, in unter einer Sekunde. Laufen gegen src/.

Aufruf:  python3 tests/test_einheiten.py [Klasse …]     (vor tests/test_gitlab.py; welche Klassen wann: ./testen)

Für Zeilen-Arithmetik, Diff-Zerlegung und see_also legt der Test ein kleines Git-Repo im Temp-Ordner an. Akten liegen
im Temp-Ordner (XDG_DATA_HOME), GitLab ersetzt ein Fake für review_gitlab.glab.
"""
from pathlib import Path
import contextlib, glob, io, os, re, shutil, subprocess, sys, tempfile, threading, unittest, urllib.parse

T = tempfile.mkdtemp(prefix="merge-train-einheiten-")
open(f"{T}/leer.toml", "w").write(f'projekte = "{T}/projekte"\n')  # nie ~/Projects des Nutzers durchsuchen
os.makedirs(f"{T}/projekte")
os.environ.update(MERGE_TRAIN_CONFIG=f"{T}/leer.toml", XDG_CACHE_HOME=f"{T}/cache", XDG_DATA_HOME=f"{T}/data",
                  XDG_CONFIG_HOME=f"{T}/config")  # nie die Einstellung oder Daten des Nutzers lesen
os.makedirs(f"{T}/bin")
for _p in ("notify-send", "todo"):  # keine Desktop-Meldungen, keine todo-Einträge des Nutzers
    open(f"{T}/bin/{_p}", "w").write("#!/bin/sh\nexit 1\n" if _p == "todo" else "#!/bin/sh\n"); os.chmod(f"{T}/bin/{_p}", 0o755)
os.environ.update(PATH=f"{T}/bin:" + os.environ["PATH"], TODO_DIR=f"{T}/todo")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "werkzeug"))

from merge_train.waggon import ARTEN, Fehler, KennungArt, Waggon
from merge_train.git import branch_aktualisieren, branch_pushen, origin_voraus, stand_zu_gitlab, zerlegen
from merge_train.diff_html import md_vorschau, spaeter_grund
from merge_train.seite import dateien_html
from merge_train.md_diff import ZU_GROSS, md_diff_html, md_rendern
from merge_train.syntax import PYGMENTS
from merge_train.zeilen import (alt_zeile, bereich_anfang_vorwaerts, bereich_vorwaerts, im_diff, kontext_zeile, paare_und_hunks, zeile_vorwaerts,
                                zurueck_diffs)
from merge_train.akte import ausstehend, ist_sent, ist_staged, kommentar_status
from merge_train.hinweise import genannte_namen, needle_zeilen, see_also_aufloesen, unbelegte_namen
from merge_train.review import gitlab_reihenfolge, vergleich_daten
from merge_train.review_gitlab import Schritt, abschluss_planen, entwuerfe_abgleichen, schritt_eintragen
from merge_train.einstellungen import DATEN, schluessel
from merge_train.zuhoerer import transcript_stand
from merge_train.akte import akte_bearbeiten, akte_datei, akte_lesen, aktion_ausfuehren, faeden_von, kommentar_anhaengen, projekt_akte_bearbeiten
from merge_train.gespraech import gespraech_aktion
from merge_train.server import Anfrage, bearbeiten
from merge_train import review
from merge_train import review_gitlab
from merge_train import frachtbrief
import app_pruefen, tot_finden, dubletten  # noqa: E402  (QR8/QR9: Prüf-Skripte, laufen gegen einen Temp-Baum)
import seiten_vergleich  # noqa: E402  (QR11: StandBauenTest – einen Ordner als Stand bauen)
import log_pruefen  # noqa: E402  (LS1: Checker für die Server-Logs der Tests)


def git(*a):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True, text=True, check=True).stdout


REPO = f"{T}/repo"
ALT = [f"z{i}" for i in range(1, 21)]
# Stand B gegenüber A: Zeile 3 geändert, nach Zeile 10 eine eingefügt, Zeile 15 gelöscht (20 Zeilen bleiben 20)
NEU = ALT[:2] + ["z3 neu"] + ALT[3:10] + ["eingefügt"] + ALT[10:14] + ALT[15:]


def repo_anlegen():
    os.makedirs(REPO)
    git("init", "-q", "-b", "main"); git("config", "user.email", "t@t"); git("config", "user.name", "t")
    schreib = lambda p, t: open(f"{REPO}/{p}", "w", encoding="utf-8").write(t)
    schreib("a.txt", "\n".join(ALT) + "\n"); schreib("bleibt.txt", "x\n"); schreib("weg.txt", "w1\nw2\n")
    schreib("alt name.txt", "\n".join(f"u{i}" for i in range(30)) + "\n")
    git("add", "-A"); git("commit", "-qm", "A")
    a = git("rev-parse", "HEAD").strip()
    schreib("a.txt", "\n".join(NEU) + "\n")
    os.remove(f"{REPO}/weg.txt")
    schreib("Ümlaut mit leer.txt", "neu\n")
    open(f"{REPO}/bild.bin", "wb").write(bytes(range(256)))
    git("mv", "alt name.txt", "neuer name.txt")
    git("add", "-A"); git("commit", "-qm", "B")
    b = git("rev-parse", "HEAD").strip()
    git("rm", "-q", "a.txt"); git("commit", "-qm", "C")
    return a, b, git("rev-parse", "HEAD").strip()


A, B, C = repo_anlegen()
DIFF = zerlegen(git("-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff", "-M", "-U3", A, B))


def datei(name):
    d = next(d for d in DIFF if d["neu"] == name)
    paare, hunks = paare_und_hunks(d)
    return dict(d, paare=paare, hunks=hunks, bn=len(NEU))


# ---- Der Kern ohne Plugins: Sicherheitsnetz für die GitLab-Anbindung als Plugin (GL2/GL3)

class KernOhnePluginsTest(unittest.TestCase):
    """Der Kern mit plugins = [] (die Test-Einstellung lädt nichts) antwortet: Startseite, Branch-Seite, api/stand,
    api/hud. Heute liefert er noch GitLab-Teile (Kern-Code); die Prüfung „keine GitLab-Schicht“ kommt mit GL3d dazu."""

    def frage(self, methode, pfad, **daten):
        return bearbeiten(Anfrage(methode, pfad, "", daten, None))

    def test_kern_antwortet(self):
        from merge_train import plugins
        self.assertEqual(plugins.GELADEN, {})  # Bau mit plugins = []
        self.assertIn(self.frage("GET", "").status, (200, 302))  # Startseite
        w = Waggon(repo="repo", branch="main")
        with akte_bearbeiten(w) as akte:
            akte["klon"] = REPO  # die Seite baut aus dem Test-Repo
        with projekt_akte_bearbeiten("repo") as pa:
            pa["zweige"] = {"von": "main", "bis": "main"}
        seite = self.frage("GET", f"b/{w.id}")
        self.assertEqual(seite.status, 200)  # Branch-Seite
        self.assertIn(b"<!doctype html>", seite.inhalt.lower())
        self.assertTrue(akte_lesen(w).get("struktur"))  # die Seite wurde aus dem Klon gebaut
        k = schluessel()
        self.assertEqual(self.frage("GET", "api/stand", mr=w.id, k=k).status, 200)
        self.assertEqual(self.frage("GET", "api/hud", mr=w.id).status, 200)


class Zerlegen(unittest.TestCase):
    def test_status_und_namen(self):
        akte = {d["neu"]: d["status"] for d in DIFF}
        self.assertEqual(akte["a.txt"], "geändert")
        self.assertEqual(akte["weg.txt"], "gelöscht")
        self.assertEqual(akte["Ümlaut mit leer.txt"], "neu")
        self.assertEqual(akte["neuer name.txt"], "umbenannt")
        self.assertEqual(next(d for d in DIFF if d["neu"] == "neuer name.txt")["alt"], "alt name.txt")

    def test_binaer(self):
        d = next(d for d in DIFF if d["neu"] == "bild.bin")
        self.assertTrue(d["binaer"])
        self.assertEqual(d["hunks"], [])

    def test_zaehler(self):
        d = next(d for d in DIFF if d["neu"] == "a.txt")
        self.assertEqual((d["plus"], d["minus"]), (2, 2))


class Zeilen(unittest.TestCase):
    f = datei("a.txt")

    def test_alt_zeile(self):
        self.assertIsNone(alt_zeile(self.f, 3))    # geändert: neue Fassung hat keine alte Zeile
        self.assertIsNone(alt_zeile(self.f, 11))   # eingefügt
        self.assertEqual(alt_zeile(self.f, 12), 11)  # nach der Einfügung: eins verschoben
        self.assertEqual(alt_zeile(self.f, 7), 7)    # zwischen den Hunks (Kontext)
        self.assertEqual(alt_zeile(self.f, 20), 20)  # hinter allem: +1 −1 gleicht sich aus
        self.assertEqual(alt_zeile(self.f, 15), 14)  # z14: Einfügung davor
        self.assertEqual(alt_zeile(self.f, 16), 16)  # z16: Einfügung und Löschung davor gleichen sich aus

    def test_im_diff(self):
        self.assertTrue(im_diff(self.f, None, 11))   # eingefügt
        self.assertTrue(im_diff(self.f, 3, None))    # alte Fassung der geänderten Zeile
        self.assertTrue(im_diff(self.f, 15, None))   # gelöscht
        self.assertTrue(im_diff(self.f, 11, 12))     # Kontext im Hunk
        self.assertFalse(im_diff(self.f, None, 7))
        self.assertFalse(im_diff(self.f, 11, 13))    # falsches Paar

    def test_kontext_zeile(self):
        self.assertTrue(kontext_zeile(self.f, 7, 7))
        self.assertFalse(kontext_zeile(self.f, 6, 7))
        self.assertFalse(kontext_zeile(self.f, 11, 12))  # steht im Hunk, ist kein nachgeladener Kontext
        self.assertFalse(kontext_zeile(self.f, 21, 21))  # hinter dem Dateiende

    def test_zeile_vorwaerts(self):
        v = lambda b, bis=B: zeile_vorwaerts(REPO, A, bis, "a.txt", b)
        self.assertEqual(v(11), 12)     # Faden unter der Einfügung wandert mit
        self.assertEqual(v(10), 10)     # darüber bleibt er
        self.assertIsNone(v(3))         # an der geänderten Zeile: seitdem geändert
        self.assertIsNone(v(15))        # gelöscht
        self.assertEqual(v(14), 15)     # unter der Einfügung, über der Löschung
        self.assertEqual(v(16), 16)     # unter beiden
        self.assertEqual(v(7), 7)
        self.assertIsNone(v(5, C))      # Datei gelöscht
        self.assertEqual(zeile_vorwaerts(REPO, A, A, "a.txt", 3), 3)
        self.assertEqual(zeile_vorwaerts(REPO, A, B, "bleibt.txt", 1), 1)  # Datei unverändert

    def test_transcript_stand(self):
        import json
        pfad = os.path.join(T, "sitzung.jsonl")
        def dazu(*zeilen):
            with open(pfad, "a") as f:
                f.writelines(json.dumps(z) + "\n" for z in zeilen)
        u = lambda n: {"input_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": n - 1}
        dazu({"type": "user", "message": {"content": "mach mal"}},
             {"type": "assistant", "message": {"stop_reason": "tool_use", "usage": u(250_000)}})
        st = transcript_stand(pfad)
        self.assertEqual((st.tokens, st.groesster, st.arbeitet), (250_000, 250_000, True))
        dazu({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"preTokens": 300_000, "postTokens": 12_000}},
             {"type": "assistant", "message": {"stop_reason": "end_turn", "usage": u(40_000)}},
             {"type": "ai-title"})  # Metadaten danach ändern nichts
        st = transcript_stand(pfad)
        self.assertEqual((st.tokens, st.groesster, st.arbeitet), (40_000, 300_000, False))
        dazu({"type": "user", "message": {"content": [{"type": "text", "text": "noch was"}]}})
        self.assertTrue(transcript_stand(pfad).arbeitet)
        dazu({"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}},
             {"type": "assistant", "isSidechain": True, "message": {"stop_reason": "tool_use"}})  # Subagent zählt nicht
        self.assertFalse(transcript_stand(pfad).arbeitet)
        with open(pfad, "a") as f:
            f.write('{"type": "user", "message": {"content": "halbe Zei')  # noch nicht fertig geschrieben
        self.assertFalse(transcript_stand(pfad).arbeitet)

    def test_bereich_vorwaerts(self):
        v = lambda z, e=None: bereich_vorwaerts(REPO, A, B, "a.txt", z, e)
        self.assertEqual(v(5, 7), (5, 7, False))     # über allen Änderungen
        self.assertEqual(v(11, 13), (12, 14, False))  # unter der Einfügung: nur verschoben
        self.assertEqual(v(11), (12, None, False))
        self.assertEqual(v(9, 12), (9, 13, True))    # Einfügung im Bereich
        self.assertEqual(v(14, 16), (15, 16, True))  # Zeile 15 im Bereich gelöscht
        self.assertEqual(v(3), (3, None, True))      # geändert
        self.assertEqual(bereich_vorwaerts(REPO, A, C, "a.txt", 5, 7), (5, 7, True))  # Datei weg

    def test_bereich_wandert_mit(self):
        v = lambda ab, b_neu: bereich_anfang_vorwaerts(REPO, A, B, "a.txt", ab, b_neu)
        self.assertEqual(v(9, 15), 9)   # 9–14 → 9–15: die Einfügung liegt im Bereich
        self.assertEqual(v(11, 15), 12)  # ganz unter der Einfügung
        self.assertIsNone(v(3, 10))     # Anfang geändert: nur noch die letzte Zeile
        self.assertIsNone(v(None, 10))  # kein Bereich
        self.assertIsNone(v(12, 12))    # Anfang nicht mehr vor dem Ende

    def test_zurueck_diffs(self):
        r = zurueck_diffs(REPO, A, B, ["a.txt", "bleibt.txt"])
        self.assertEqual(set(r), {"a.txt"})  # unveränderte fehlen
        self.assertEqual(r["a.txt"]["status"], "geändert")
        self.assertIn([None, 11], r["a.txt"]["paare"])
        self.assertEqual(zurueck_diffs(REPO, A, B, []), {})


def kommentar(**k):
    return dict({"id": "k1", "text": "Text", "path": "a.txt", "b": 5}, **k)


class Stufen(unittest.TestCase):
    def test_kommentar_status(self):
        self.assertEqual(kommentar_status(kommentar()), "neu")
        self.assertEqual(kommentar_status(kommentar(gitlab_id=1, gitlab_text="Text")), "uebertragen")
        self.assertEqual(kommentar_status(kommentar(gitlab_id=1, gitlab_text="alt")), "geaendert")
        self.assertEqual(kommentar_status(kommentar(gitlab_id=1, gitlab_text="Text", gitlab_weg=True)), "weg")
        self.assertEqual(kommentar_status(kommentar(gitlab_id=1, geloescht=True)), "loeschen")
        self.assertEqual(kommentar_status(kommentar(geloescht=True, gitlab_weg=True)), "loeschen")  # löschen geht vor

    def test_staged_sent(self):
        for k, staged in [(kommentar(), True), (kommentar(gitlab_id=1, gitlab_text="alt"), True),
                          (kommentar(gitlab_id=1, geloescht=True), True), (kommentar(gitlab_id=1, gitlab_text="Text"), False),
                          (kommentar(gitlab_id=1, gitlab_text="Text", gitlab_weg=True), False)]:
            self.assertEqual(ist_staged(k), staged, k)
            self.assertEqual(ist_sent(k), not staged, k)

    def test_ausstehend_ohne_faeden(self):
        akte = {"kommentare": [kommentar(), kommentar(id="k2", gitlab_id=1, gitlab_text="Text"),
                             {"id": "f1", "nachrichten": [], "text": "x"}]}
        self.assertEqual(ausstehend(akte), 1)


def mr_akte(projekt, iid, branch="feature", host="gitlab.example", repo=None, **felder):
    """Branch mit MR-Schicht, wie nach „MR-Daten holen“ (frische Akte). repo: Repo-Kennung, Standard der Projektpfad."""
    w = Waggon(repo=repo or projekt.lower(), branch=branch)
    if os.path.exists(akte_datei(w)):
        os.remove(akte_datei(w))
    with akte_bearbeiten(w) as akte:
        akte["gitlab"] = {"host": host, "projekt": projekt, "iid": iid, "source_branch": branch, "target_branch": "main",
                          "web_url": f"https://{host}/{projekt}/-/merge_requests/{iid}", "titel": ""}
        akte["meta"] = {"source_branch": branch, "target_branch": "main", "state": "opened"}
        akte.update(felder)
    return w


class FrachtbriefTest(unittest.TestCase):
    """Frachtbrief (frachtbrief.py): nur bekannte Felder, Text escapet, Link nur http(s), Marke als zweite Zeile am Wagen."""
    class Geber(frachtbrief.Frachtbrief):
        name = "test"

        def frachtbrief(self, waggon):
            if waggon.branch != "DEMO-1-x":
                return None
            return {"titel": "DEMO-1 <b>", "text": "a & b", "link": "javascript:alert(1)", "stand": "In Arbeit",
                    "marke": "DEMO-1 · In Arbeit", "fremd": "weg"}

    def setUp(self):
        frachtbrief.FRACHTBRIEFE.append(self.Geber())
        self.addCleanup(frachtbrief.FRACHTBRIEFE.clear)

    def test_brief_seite_und_wagen(self):
        self.assertEqual(frachtbrief.frachtbriefe(Waggon("r", "main")), [])
        briefe = frachtbrief.frachtbriefe(Waggon("r", "DEMO-1-x"))
        self.assertEqual(len(briefe), 1)
        self.assertNotIn("fremd", briefe[0])
        h = frachtbrief.frachtbrief_html(briefe)
        self.assertIn("DEMO-1 &lt;b&gt;", h)
        self.assertIn("a &amp; b", h)
        self.assertNotIn("javascript", h)
        self.assertIn('href="https://x/1"', frachtbrief.frachtbrief_html([dict(briefe[0], link="https://x/1")]))
        w = frachtbrief.frachtbrief_wagen({"titel": "Branch", "zeile2": "alt"}, briefe)
        self.assertEqual((w["zeile2"], w["titel"]), ("DEMO-1 · In Arbeit", "Branch\nDEMO-1 <b> (In Arbeit)"))


class TestArt(KennungArt):
    """Waggon-Art wie aus einem Plugin (WaggonTest trägt sie für die Dauer des Tests in ARTEN ein)."""
    praefix, titel, ordner = "testart:", "Testart", "testart"
    MUSTER = r"[a-z][a-z.]*(/[a-z.]+)?"


class DraftTest(unittest.TestCase):
    def test_ohne_draft(self):
        """„als bereit markieren“ nimmt jedes Draft-Präfix vom Titelanfang, sonst nichts."""
        from merge_train.gitlab import ohne_draft
        for alt, neu in (("Draft: Titel", "Titel"), ("[Draft] Titel", "Titel"), ("(draft) Titel", "Titel"),
                         ("WIP: Titel", "Titel"), ("Draft - Titel", "Titel"), ("Draft: WIP: Titel", "Titel"),
                         ("Titel mit Draft: drin", "Titel mit Draft: drin"), ("Drafting", "Drafting"), ("", "")):
            self.assertEqual(ohne_draft(alt), neu, alt)


class WaggonTest(unittest.TestCase):
    def setUp(self):
        ARTEN.append(TEST_ART)
        self.addCleanup(ARTEN.remove, TEST_ART)

    def test_kennung_hin_und_zurueck(self):
        for kennung in ("merge-train@claude", "gruppe/sub@feature/x", "testart:skript.sh", "testart:geraet/x"):
            self.assertEqual(Waggon.aus_id(kennung).id, kennung)
        w = Waggon.aus_id("testart:geraet/skript.sh")
        self.assertEqual((w.kennung, w.name, w.url, w.dateiname, w.art),
                         ("testart:geraet/skript.sh", "geraet/skript.sh", "/testart/geraet/skript.sh", "geraet%2Fskript.sh", TEST_ART))
        w = Waggon.aus_id("gruppe/sub/projekt@a@b")
        self.assertEqual((w.repo, w.branch, w.name), ("gruppe/sub/projekt", "a@b", "projekt@a@b"))

    def test_abkuerzung_mr(self):
        """Alte MR-Kennung, MR-URL, gruppe/projekt!42: der Branch, dessen Akte den MR trägt – sonst unbekannt."""
        w = mr_akte("G/Kennung", 4, branch="feat")
        for k in ("gitlab.example/G/Kennung/4", "https://gitlab.example/G/Kennung/-/merge_requests/4", "g/kennung!4"):
            self.assertEqual(Waggon.aus_id(k), w, k)
        with self.assertRaises(Fehler):
            Waggon.aus_id("gitlab.example/G/Kennung/5")

    def test_ungueltig(self):
        for kennung in ("@x", "a@", "a/../b@x", "a//b@x", "a@x/../y", "kaputt", "projekt:gibts-nicht", "h/g/p/1",
                        "testart:A", "testart:a/..", "testart:", "andere:x@y"):
            with self.assertRaises(Fehler, msg=kennung):
                Waggon.aus_id(kennung)

    def test_dict(self):
        for w in (Waggon(repo="g/p", branch="feature/x"), Waggon(kennung="testart:s")):
            self.assertEqual(Waggon.aus_dict(w.als_dict()), w)

    def test_dateiname(self):
        for w in (Waggon(repo="g/p q", branch="a/b"), Waggon(repo="a", branch="b")):
            self.assertRegex(w.dateiname, r"^[\w.%-]+$")
        self.assertNotEqual(Waggon(repo="a/b", branch="c").dateiname, Waggon(repo="a", branch="b/c").dateiname)

    def test_kann(self):
        self.assertTrue(mr_akte("g/kann", 1).kann["review"])
        self.assertFalse(Waggon(repo="g/ohne", branch="x").kann["review"])

    def test_kern_ohne_plugin_namen(self):
        """Der Kern nennt kein Plugin (docs/plugins.md): nichts davon außerhalb von plugins/<name>/ (die Pathspec
        plugins/*/* nimmt alles darunter aus, den Lader plugins/__init__.py nicht)."""
        r = subprocess.run(["git", "grep", "-n", "-i", "-E", "myrling|myrbote", "--", "src/merge_train",
                            ":!src/merge_train/plugins/*/*"], capture_output=True, text=True,
                           cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        self.assertEqual(r.stdout, "")


TEST_ART = TestArt()


class Abschliessen(unittest.TestCase):
    def test_planen(self):
        akte = {"kommentare": [
            kommentar(id="neu", text="ganz neu"),
            kommentar(id="da", text="schon in GitLab"),              # Entwurf dort, nur nicht gemerkt
            kommentar(id="geaendert", text="neu", gitlab_id=11, gitlab_text="alt"),
            kommentar(id="gleich", text="x", gitlab_id=12, gitlab_text="x"),
            kommentar(id="loeschen", gitlab_id=13, geloescht=True),
            kommentar(id="entfernen", gitlab_id=99, geloescht=True),  # in GitLab schon weg
            kommentar(id="veroeffentlicht", gitlab_id=98, gitlab_text="Text", gitlab_weg=True),
            {"id": "faden", "text": "privat", "nachrichten": []}]}
        vorhanden = {11: {"id": 11}, 12: {"id": 12}, 13: {"id": 13},
                     20: {"id": 20, "note": "**[`a.txt:5`](link)**\n\nschon in GitLab"}}
        s = abschluss_planen(akte, vorhanden, {"loeschen": 0, "neu": 1})
        self.assertEqual([(x.id, x.art) for x in s],
                         [("loeschen", "loeschen"), ("neu", "anlegen"), ("da", "uebernehmen"), ("geaendert", "aendern"),
                          ("entfernen", "entfernen")])
        da = next(x for x in s if x.id == "da")
        self.assertEqual((da.gitlab_id, da.gitlab_art), (20, "allgemein"))
        self.assertEqual(next(x for x in s if x.id == "neu").kommentar["text"], "ganz neu")

    def test_ein_entwurf_nur_einmal_uebernommen(self):
        akte = {"kommentare": [kommentar(id="a", text="gleich"), kommentar(id="b", text="gleich")]}
        s = abschluss_planen(akte, {5: {"id": 5, "note": "gleich", "position": {"new_line": 5}}}, {})
        self.assertEqual([x.art for x in s], ["uebernehmen", "anlegen"])
        self.assertEqual(s[0].gitlab_art, "position")

    def test_eintragen(self):
        akte = {"kommentare": [kommentar(id="k", text="getippt, während gesendet wurde")]}
        ok = schritt_eintragen(akte, Schritt("anlegen", "k", "a.txt:5", "gesendet"), 7, "position")
        self.assertTrue(ok)
        self.assertEqual(kommentar_status(akte["kommentare"][0]), "geaendert")  # nichts still überschrieben
        self.assertFalse(schritt_eintragen(akte, Schritt("anlegen", "weg", "allgemein", "x"), 8, "mr"))

    def test_eintragen_loeschen(self):
        akte = {"kommentare": [kommentar(id="weg", gitlab_id=1, geloescht=True),
                             kommentar(id="zurueck", gitlab_id=2, gitlab_text="Text")]}  # währenddessen wiederhergestellt
        schritt_eintragen(akte, Schritt("loeschen", "weg", "a.txt:5", "Text", 1), None, None)
        schritt_eintragen(akte, Schritt("loeschen", "zurueck", "a.txt:5", "Text", 2), None, None)
        self.assertEqual([k["id"] for k in akte["kommentare"]], ["zurueck"])
        self.assertEqual(kommentar_status(akte["kommentare"][0]), "neu")

    def test_abgleich(self):
        akte = {"kommentare": [kommentar(id="pub", text="veröffentlicht", gitlab_id=1, gitlab_text="veröffentlicht"),
                             kommentar(id="verw", text="verworfen", gitlab_id=2, gitlab_text="verworfen"),
                             kommentar(id="da", gitlab_id=3, gitlab_text="Text")]}
        self.assertEqual(entwuerfe_abgleichen(akte, {3: {}}, None), (0, []))  # nichts geholt: nichts ändern
        self.assertEqual(kommentar_status(akte["kommentare"][1]), "uebertragen")
        self.assertEqual(entwuerfe_abgleichen(akte, {3: {}}, ["**[`a.txt:5`](l)**\n\nveröffentlicht"]), (1, ["a.txt:5"]))
        self.assertEqual([kommentar_status(k) for k in akte["kommentare"]], ["weg", "neu", "uebertragen"])
        self.assertNotIn("ohne_position", akte["kommentare"][1])  # verworfenes Review: Position bleibt erlaubt

    def test_abgleich_nach_veroeffentlichen(self):
        akte = {"kommentare": [kommentar(id="zeile", gitlab_id=1, gitlab_text="Text", gitlab_art="position"),
                             kommentar(id="allg", text="Mit Link", gitlab_id=2, gitlab_text="Mit Link", gitlab_art="allgemein")]}
        self.assertEqual(entwuerfe_abgleichen(akte, {}, [], gerade_veroeffentlicht=True), (0, ["a.txt:5", "a.txt:5"]))
        self.assertEqual([k.get("ohne_position") for k in akte["kommentare"]], [True, None])

    def test_position_moeglich(self):
        struktur = {"dateien": [{"alt": "alt.txt", "neu": "a.txt", "status": "umbenannt"}]}
        self.assertTrue(review.position_moeglich(struktur, kommentar()))
        self.assertTrue(review.position_moeglich(struktur, kommentar(path="neu.txt", old_path="alt.txt")))
        self.assertFalse(review.position_moeglich(struktur, kommentar(path="b.txt")))  # Datei nicht im MR-Diff
        self.assertTrue(review.position_moeglich(None, kommentar(path="b.txt")))  # Diff unbekannt: versuchen
        self.assertFalse(review.position_moeglich(None, kommentar(ohne_position=True)))

    def test_reihenfolge(self):
        kom = [{"id": "k1", "datei": 0, "b": 5, "status": "neu"}, {"id": "k2", "datei": 1, "b": 1, "status": "neu"},
               {"id": "k3", "datei": 0, "b": 1, "status": "loeschen"}]
        hinweise = [{"key": "h1", "datei": 0, "b": 9, "status": "offen"}, {"key": "h2", "datei": None, "status": "offen"},
                    {"key": "h3", "datei": 0, "b": 2, "status": "verworfen"}]
        self.assertEqual(gitlab_reihenfolge({}, kom, hinweise), ["h2", "k1", "h1", "k2"])  # allgemein zuerst, dann Datei/Zeile
        # vom Nutzer sortiert bleibt, Unbekanntes fällt weg; Neues vor dem ersten, der natürlich später kommt
        self.assertEqual(gitlab_reihenfolge({"reihenfolge": ["k2", "weg", "k1"]}, kom, hinweise), ["h2", "h1", "k2", "k1"])


class Hinweise(unittest.TestCase):
    TEXT = "void Foo() {\n  Foo();  // TODO REVIEW X-1\n  Bar(Foo);\n}"

    def test_needle(self):
        self.assertEqual(needle_zeilen(self.TEXT, "Foo(", ""), [1, 2])
        self.assertEqual(needle_zeilen(self.TEXT, "=Foo();", "TODO REVIEW X-1"), [2])  # Tag-Kommentar abgeschnitten
        self.assertEqual(needle_zeilen(self.TEXT, "=Foo();", ""), [])
        self.assertEqual(needle_zeilen(self.TEXT, "=  }  ", ""), [4])  # = vergleicht ohne Leerraum am Rand
        self.assertEqual(needle_zeilen(self.TEXT, "GibtEsNicht", ""), [])

    def test_see_also(self):
        r = see_also_aufloesen(REPO, B, ["a.txt:5", "a.txt:5-7", "./a.txt", {"path": "a.txt", "needle": "eingefügt", "label": "L"},
                                         {"path": "a.txt", "diff": True}, "fehlt.txt", "a.txt:99",
                                         {"path": "a.txt", "needle": "GibtEsNicht"}, {"path": "a.txt", "diff": "fehlt.txt"}],
                               "", eigene="bleibt.txt")
        kurz = [(x["path"], x["zeile"], x["bis"], x["problem"]) for x in r]
        self.assertEqual(kurz[:4], [("a.txt", 5, None, None), ("a.txt", 5, 7, None), ("a.txt", None, None, None),
                                    ("a.txt", 11, None, None)])
        self.assertEqual(r[3]["label"], "L")
        self.assertEqual(r[4]["vergleich"], "bleibt.txt")
        self.assertEqual([x["problem"] for x in r[5:]], ["Datei nicht im MR-Stand", "Zeile 99 gibt es nicht (20 Zeilen)",
                                                         "needle nicht gefunden", "diff: fehlt.txt nicht im MR-Stand"])
        self.assertEqual(see_also_aufloesen(REPO, B, {"path": "a.txt", "diff": True}, "")[0]["problem"],
                         "diff: Hinweis hat keine eigene Datei – Pfad angeben")

    def test_unbelegte_namen(self):
        """Namen im Text ohne Link: nicht im Block des Markers, nicht in einem see_also-Bereich, kein Dateiname dort."""
        self.assertEqual(genannte_namen("`Foo.BarBaz()` ruft EnsureFoo (), dann LadeAsync; `null`, `x = 1`, `ab`, `Foo::Qux`"),
                         ["BarBaz", "Qux", "EnsureFoo", "LadeAsync"])
        text = "`z5` und `z12` und `z17` und `bleibt` und `GibtEsNicht()`"
        h = {"text": text, "path": "a.txt", "zeile": 4, "extra": {"end": 5},
             "see_also": see_also_aufloesen(REPO, B, ["a.txt:12-13", "bleibt.txt"], "")}
        self.assertEqual(unbelegte_namen(h, REPO, B), ["z17", "GibtEsNicht"])  # z5 im Block, z12 im Bereich, bleibt = Datei
        self.assertEqual(unbelegte_namen(dict(h, path="", zeile=None, see_also=[]), REPO, B),
                         ["z12", "z17", "bleibt", "GibtEsNicht"])  # allgemeiner Hinweis ohne Links

    def test_see_also_seit_review(self):
        """Zeilen beziehen sich auf reviewed_commit: verschoben → umgerechnet, im Bereich geändert → Warnung."""
        r = see_also_aufloesen(REPO, B, ["a.txt:11-13", "a.txt:9-12", {"path": "a.txt", "needle": "z12"},
                                         {"path": "a.txt", "line": 11, "end": 13, "diff": "a.txt:3-4"}], "", seit=A[:8])
        kurz = [(x["zeile"], x["bis"], x["warnung"]) for x in r]
        self.assertEqual(kurz[0], (12, 14, None))
        self.assertEqual(kurz[1], (9, 13, f"Bereich seit dem Review ({A[:8]}) geändert"))
        self.assertEqual(kurz[2], (13, None, None))  # needle: schon im neuen Stand gesucht, nichts umzurechnen
        self.assertEqual((r[3]["vergleich"], r[3]["vzeile"], r[3]["vbis"]), ("a.txt", 3, 4))
        self.assertEqual(r[3]["warnung"], f"diff a.txt: Bereich seit dem Review ({A[:8]}) geändert")
        self.assertEqual(see_also_aufloesen(REPO, B, ["a.txt:11"], "", seit=B)[0]["zeile"], 11)  # gleicher Stand
        self.assertIn("nicht im Klon", see_also_aufloesen(REPO, B, ["a.txt:11"], "", seit="deadbeef")[0]["warnung"])

    def test_see_also_ref(self):
        """"ref": Datei aus einem anderen Stand (Ziel, Basis, Ref); needle nur auf dem Ziel → Vorschlag."""
        r = see_also_aufloesen(REPO, B, [{"path": "weg.txt", "line": 2, "ref": A}, {"path": "weg.txt", "needle": "w2", "ref": "ziel"},
                                         {"path": "a.txt", "needle": "z15"}, {"path": "a.txt", "ref": "basis"},
                                         {"path": "a.txt", "ref": "gibtsnicht"}, {"path": "weg.txt", "ref": "ziel", "diff": True},
                                         {"path": "neuer name.txt", "ref": "ziel"}],
                               "", eigene="a.txt", ziel=A)
        kurz = [(x["zeile"], x.get("ref"), x.get("sha"), x["problem"]) for x in r]
        self.assertEqual(kurz[0], (2, A, A, None))
        self.assertEqual(kurz[1], (2, A, A, None))
        self.assertEqual(kurz[2][3], f'needle nicht gefunden – steht aber auf {A}: "ref": "ziel" angeben')
        self.assertEqual(kurz[3][1:], ("Basis", A, None))
        self.assertEqual(kurz[4], (None, None, None, "Stand gibtsnicht nicht im Klon"))
        self.assertEqual((r[5]["vergleich"], r[5]["sha"], r[5]["problem"]), ("a.txt", A, None))  # MR-Stand ⇄ Ziel
        self.assertEqual(kurz[6][3], f"Datei nicht auf {A}")
        self.assertEqual(see_also_aufloesen(REPO, B, [{"path": "a.txt", "ref": "ziel"}], "")[0]["problem"], "kein Zielbranch bekannt")
        st = {"ordner": REPO, "refs": {"base_sha": A, "head_sha": B}}
        self.assertEqual(review.zeilen_daten(st, "weg.txt", 1, 9, A)["n"], 2)
        self.assertFalse(review.zeilen_daten(st, "weg.txt", 1, 9)["ok"])
        v = vergleich_daten(st, "a.txt", "a.txt", stand_b=A)
        self.assertEqual((v["ok"], v["plus"], v["minus"]), (True, 2, 2))

    def test_see_also_submodul(self):
        """Dateien in Submodulen: aus dem Submodul-Repo im Stand laut Gitlink; fehlt der Stand, sagt das die Meldung."""
        sub, haupt = f"{T}/sm-sub", f"{T}/sm-haupt"
        g = lambda o, *a: subprocess.run(["git", "-C", o, "-c", "user.email=t@t", "-c", "user.name=t", "-c", "protocol.file.allow=always", *a],
                                         capture_output=True, text=True, check=True).stdout
        os.makedirs(f"{sub}/lib"); os.makedirs(haupt)
        g(sub, "init", "-q"); Path(f"{sub}/lib/x.txt").write_text("eins\nzwei\n"); g(sub, "add", "-A"); g(sub, "commit", "-qm", "x")
        g(haupt, "init", "-q"); g(haupt, "submodule", "add", "-q", sub, "ext/sub"); g(haupt, "commit", "-qm", "s")
        h = g(haupt, "rev-parse", "HEAD").strip()
        r = see_also_aufloesen(haupt, h, ["ext/sub/lib/x.txt:2", {"path": "ext/sub/lib/x.txt", "needle": "eins"}, "ext/sub/fehlt.txt"], "")
        self.assertEqual([(x["zeile"], x["problem"]) for x in r[:2]], [(2, None), (1, None)])
        self.assertIn("ext/sub: Datei nicht im Submodul", r[2]["problem"])
        g(f"{haupt}/ext/sub", "commit", "-q", "--allow-empty", "-m", "y"); g(haupt, "commit", "-qam", "s2")
        neu = g(f"{haupt}/ext/sub", "rev-parse", "HEAD").strip()
        g(f"{haupt}/ext/sub", "reset", "-q", "--hard", "HEAD~1"); g(f"{haupt}/ext/sub", "reflog", "expire", "--expire=now", "--all")
        g(f"{haupt}/ext/sub", "gc", "-q", "--prune=now")
        r = see_also_aufloesen(haupt, g(haupt, "rev-parse", "HEAD").strip(), ["ext/sub/lib/x.txt"], "")
        self.assertEqual(r[0]["problem"], f"Stand {neu[:8]} des Submoduls ext/sub nicht im Klon (git -C ext/sub fetch)")

    def test_siehe_eintrag_ref(self):
        from merge_train.agent_cli import siehe_eintrag
        self.assertEqual(siehe_eintrag("a.txt:3-5@ziel|L"), {"path": "a.txt", "line": 3, "end": 5, "ref": "ziel", "label": "L"})
        self.assertEqual(siehe_eintrag("a.txt@origin/main"), {"path": "a.txt", "ref": "origin/main"})
        self.assertEqual(siehe_eintrag("node_modules/@types/x.d.ts:2"), {"path": "node_modules/@types/x.d.ts", "line": 2})

    def test_vergleich_bereiche(self):
        st = {"ordner": REPO, "refs": {"base_sha": A, "head_sha": B}}
        r = vergleich_daten(st, "a.txt", "a.txt", (2, 4), (12, 14))
        self.assertTrue(r["ok"])
        self.assertEqual((r["a"], r["b"], r["plus"], r["minus"]), ([2, 4], [12, 14], 3, 3))
        self.assertIn('<td class="n">2</td>', r["html"])   # Nummern der Datei, nicht des Ausschnitts
        self.assertIn('<td class="n">14</td>', r["html"])
        self.assertIn("Bereiche sind gleich", vergleich_daten(st, "a.txt", "a.txt", (5, 7), (5, 7))["html"])
        ganz = vergleich_daten(st, "a.txt", "bleibt.txt")
        self.assertEqual((ganz["a"], ganz["b"], ganz["plus"], ganz["minus"]), (None, None, 1, 20))


# ---- Akte: Speichern, Ablehnen, kaputte Datei, Sperre

def frische_akte(name, branch="main"):
    w = Waggon(repo=name, branch=branch)
    for p in [akte_datei(w)] + glob.glob(akte_datei(w) + ".kaputt-*"):
        os.remove(p) if os.path.exists(p) else None
    return w


class AkteTest(unittest.TestCase):
    def test_speichert_nur_bei_aenderung(self):
        w = frische_akte("speichern")
        with akte_bearbeiten(w):
            pass
        self.assertFalse(os.path.exists(akte_datei(w)))  # nichts geändert: keine Datei
        with akte_bearbeiten(w) as akte:
            akte["x"] = 1
        self.assertEqual(akte_lesen(w)["x"], 1)
        with akte_bearbeiten(w, speichern=False) as akte:
            akte["x"] = 2
        self.assertEqual(akte_lesen(w)["x"], 1)
        with self.assertRaises(KeyError):
            with akte_bearbeiten(w) as akte:
                akte["x"] = 3
                raise KeyError
        self.assertEqual(akte_lesen(w)["x"], 1)  # Ausnahme: nicht gespeichert

    def test_abgelehnte_aktion_speichert_nichts(self):
        w = frische_akte("ablehnen")
        def halb(akte):
            akte["x"] = "halb geändert"
            return False, "abgelehnt"
        self.assertEqual(aktion_ausfuehren(w, halb), (False, "abgelehnt"))
        self.assertNotIn("x", akte_lesen(w))
        def ganz(akte):
            akte["x"] = "ganz"
            return True, "gut"
        self.assertEqual(aktion_ausfuehren(w, ganz), (True, "gut"))
        self.assertEqual(akte_lesen(w)["x"], "ganz")

    def test_kaputte_datei_wird_beiseitegelegt(self):
        w = frische_akte("kaputt")
        os.makedirs(os.path.dirname(akte_datei(w)), exist_ok=True)
        with open(akte_datei(w), "w") as f:
            f.write("{kaputt")
        self.assertEqual(akte_lesen(w)["kommentare"], [])  # nur lesen: liegen lassen
        with open(akte_datei(w)) as f:
            self.assertEqual(f.read(), "{kaputt")
        with contextlib.redirect_stderr(io.StringIO()) as meldung, akte_bearbeiten(w) as akte:
            akte["x"] = 1
        self.assertIn("ist kaputt", meldung.getvalue())
        beiseite = glob.glob(akte_datei(w) + ".kaputt-*")
        self.assertEqual(len(beiseite), 1)
        with open(beiseite[0]) as f:
            self.assertEqual(f.read(), "{kaputt")
        self.assertEqual(akte_lesen(w)["x"], 1)

    def test_sperre_gilt_auch_fuer_andere_prozesse(self):
        w = frische_akte("sperre")
        versuch = "import fcntl, sys; fcntl.flock(open(sys.argv[1], 'a'), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        anderer = lambda: subprocess.run([sys.executable, "-c", versuch, os.path.join(DATEN, ".sperre")],
                                         capture_output=True).returncode
        with akte_bearbeiten(w):
            with akte_bearbeiten(w):  # verschachtelt im selben Thread: keine Selbstblockade
                pass
            self.assertNotEqual(anderer(), 0)
        self.assertEqual(anderer(), 0)


# ---- Server: bearbeiten() und Routen (ohne HTTP)

class RoutenTest(unittest.TestCase):
    def frage(self, methode, pfad, **daten):
        return bearbeiten(Anfrage(methode, pfad, "", daten, None))

    def test_ping_und_unbekannt(self):
        self.assertEqual((self.frage("GET", "ping").status, self.frage("GET", "ping").inhalt), (200, "merge-train"))
        self.assertEqual(self.frage("GET", "gibt/es/nicht").status, 404)
        self.assertEqual(self.frage("POST", "api/gibtsnicht").status, 404)

    def test_falscher_schluessel(self):
        for methode, pfad in (("GET", "api/review"), ("POST", "api/kommentar")):
            a = self.frage(methode, pfad, mr="x@main", k="falsch")
            self.assertEqual(a.status, 403)
            self.assertTrue(a.typ.startswith("application/json"), pfad)

    def test_fehler_nach_art(self):
        a = self.frage("POST", "api/kommentar", k=schluessel(), mr="kaputt")  # ungültige Kennung
        self.assertEqual((a.status, a.typ.split(";")[0]), (400, "application/json"))
        a = self.frage("POST", "api/gespraech", k=schluessel(), mr="x@main", aktion="gibtsnicht")
        self.assertEqual(a.status, 400)
        self.assertIn("unbekannte Aktion", a.inhalt)

    def test_dict_wird_json(self):
        a = self.frage("POST", "tschuess", k=schluessel())
        self.assertEqual((a.status, a.inhalt), (200, '{"ok": true}'))


# ---- Gesprächsfäden: Aktionen von der Seite

class FadenAktionenTest(unittest.TestCase):
    def test_ablauf(self):
        w = frische_akte("faeden")
        aktion = lambda **e: gespraech_aktion(w, e)
        self.assertEqual(aktion(aktion="neu", text="Warum?"), (True, ""))
        faden = lambda: faeden_von(akte_lesen(w))[0] if faeden_von(akte_lesen(w)) else None
        fid, nid = faden()["id"], faden()["nachrichten"][0]["id"]
        self.assertEqual(aktion(aktion="erledigt", id=fid)[0], True)
        self.assertEqual(faden()["erledigt"]["von"], "ich")
        self.assertTrue(aktion(aktion="antworten", id=fid, text="Doch noch was")[0])
        self.assertIsNone(faden()["erledigt"])  # Antwort öffnet wieder
        self.assertEqual(aktion(aktion="aendern", id=fid, nid=nid, text=""), (False, "leere Nachricht"))
        self.assertEqual(faden()["nachrichten"][0]["text"], "Warum?")
        with akte_bearbeiten(w) as akte:  # Antwort des Agenten: gesendet, nicht vom Nutzer
            faeden_von(akte)[0]["nachrichten"].append({"id": "c1", "von": "claude", "text": "Darum", "gesendet": "x"})
        self.assertFalse(aktion(aktion="aendern", id=fid, nid="c1", text="anders")[0])
        self.assertFalse(aktion(aktion="gibtsnicht", id=fid)[0])
        aktion(aktion="loeschen", id=fid)  # ohne Nachricht: ganzer Faden
        self.assertIsNone(faden())


class FadenBranchTest(unittest.TestCase):
    """Fäden gehören zum Branch, auf dem sie entstanden; andere Branches sehen sie nur (lesend)."""
    def test_lokal(self):
        from unittest import mock
        from merge_train.quellen import BRANCH
        w = frische_akte("branches")
        with mock.patch.object(BRANCH, "branch", lambda waggon: "feature/a"):
            self.assertTrue(gespraech_aktion(w, {"aktion": "neu", "text": "auf a"})[0])
        k = faeden_von(akte_lesen(w))[0]
        self.assertEqual(k["branch"], "feature/a")
        self.assertEqual([x["id"] for x in faeden_von(akte_lesen(w), "feature/a")], [k["id"]])
        self.assertEqual(faeden_von(akte_lesen(w), "feature/b"), [])
        with mock.patch.object(BRANCH, "branch", lambda waggon: "feature/b"):
            ok, text = gespraech_aktion(w, {"aktion": "erledigt", "id": k["id"]})
        self.assertFalse(ok)
        self.assertIn("feature/a", text)
        self.assertIsNone(faeden_von(akte_lesen(w))[0]["erledigt"])


class DiskussionenTest(unittest.TestCase):
    """„MR-Daten“: Antworten und Erledigt-Status veröffentlichter Kommentare aus den GitLab-Diskussionen."""
    @staticmethod
    def note(i, wer, text, system=False, resolved=None, von=None):
        n = {"id": i, "author": {"id": wer, "name": f"N{wer}"}, "body": text, "system": system, "created_at": "2026-11-11T08:00:00Z"}
        if resolved is not None:
            n.update(resolvable=True, resolved=resolved, resolved_by={"name": von} if von else None, resolved_at="2026-11-11T09:00:00Z")
        return n

    def test_abgleich(self):
        n = self.note
        akte = {"mr": {}, "kommentare": [
            {"id": "a", "text": "Erster", "gitlab_text": "Erster", "gitlab_id": 1, "gitlab_weg": True},
            {"id": "b", "text": "Zweiter", "gitlab_text": "Zweiter", "gitlab_id": 2, "gitlab_weg": True},
            {"id": "c", "text": "Entwurf", "gitlab_id": 3}]}  # noch nicht veröffentlicht: bleibt ohne
        disk = [{"id": "d0", "notes": [n(9, 5, "Erster", resolved=False)]},  # gleicher Text, aber nicht von mir
                {"id": "d1", "notes": [n(10, 1, "Erster", resolved=True), n(11, 5, "changed this line", system=True),
                                       n(12, 5, "Done", resolved=True, von="Necmettin")]},
                {"id": "d2", "notes": [n(20, 1, "Zweiter", resolved=False), n(21, 5, "Agreed", resolved=False)]}]
        self.assertEqual(review_gitlab.diskussionen_abgleichen(akte, disk, 1), (2, 1))
        a, b, c = akte["kommentare"]
        self.assertEqual((a["gitlab_diskussion"]["id"], a["gitlab_diskussion"]["note_id"]), ("d1", 10))
        self.assertEqual(a["gitlab_diskussion"]["erledigt"]["wer"], "Necmettin")
        self.assertEqual([x["text"] for x in a["gitlab_diskussion"]["antworten"]], ["Done"])
        self.assertIsNone(b["gitlab_diskussion"]["erledigt"])
        self.assertNotIn("gitlab_diskussion", c)
        a["text"] = a["gitlab_text"] = "in GitLab umformuliert"  # gemerkte id gilt weiter, auch ohne passenden Text
        self.assertEqual(review_gitlab.diskussionen_abgleichen(akte, disk, 1), (0, 0))
        self.assertEqual(a["gitlab_diskussion"]["id"], "d1")

    def test_stand_und_neue_antworten(self):
        from merge_train.akte import diskussionen_stand
        n = self.note
        akte = {"mr": {}, "kommentare": []}
        disk = [{"id": "x", "notes": [n(30, 5, "Frage vom Reviewer", resolved=False)]},
                {"id": "s", "notes": [n(31, 5, "added 1 commit", system=True)]}]  # Systemnotiz: keine Diskussion
        review_gitlab.diskussionen_abgleichen(akte, disk, 1)
        self.assertEqual([d["id"] for d in akte["diskussionen"]], ["x"])
        self.assertEqual(diskussionen_stand(akte), self.zahl(dran=1))
        disk[0]["notes"] = [n(30, 5, "Frage vom Reviewer", resolved=True, von="R"), n(32, 1, "meine Antwort", resolved=True),
                            n(33, 5, "danke", resolved=True)]
        self.assertEqual(review_gitlab.diskussionen_abgleichen(akte, disk, 1), (1, 1))  # nur Beiträge anderer zählen
        self.assertEqual(diskussionen_stand(akte), self.zahl(erledigt=1))

    @staticmethod
    def zahl(**k):
        return dict(dict.fromkeys(("entwurf", "dran", "gitlab_entwurf", "wartet", "erledigt"), 0), **k)

    def test_staende(self):
        """(stand, wer) je Eintragsart – das Konzept „Stände der Listen“ (docs/funktionen.md)."""
        from merge_train.akte import diskussion_stand, faden_stand, hinweis_stand, kommentar_stand
        n = self.note
        akte = {"mr": {}, "kommentare": []}
        disk = [{"id": "x", "notes": [n(60, 5, "Frage", resolved=False)]},
                {"id": "m", "notes": [n(61, 1, "meine Frage", resolved=False)]},
                {"id": "z", "notes": [n(62, 5, "zu", resolved=True, von="R")]},
                {"id": "i", "notes": [n(63, 5, "von mir zu", resolved=True, von="ich")]}]
        review_gitlab.diskussionen_abgleichen(akte, disk, 1)
        akte["diskussionen"][3]["erledigt"]["wer_id"] = 1
        st = {d["id"]: diskussion_stand(akte, d) for d in akte["diskussionen"]}
        self.assertEqual(st, {"x": ("dran", "extern"), "m": ("wartet", "du"), "z": ("erledigt", "extern"),
                              "i": ("erledigt", "du")})
        akte["kommentare"].append({"id": "a", "text": "Antwort", "antwort_auf": "x"})
        self.assertEqual(diskussion_stand(akte, akte["diskussionen"][0]), ("entwurf", "du"))
        akte["kommentare"][0].update(gitlab_id=7, gitlab_text="Antwort")
        self.assertEqual(diskussion_stand(akte, akte["diskussionen"][0]), ("gitlab_entwurf", "du"))
        self.assertEqual([kommentar_stand(k) for k in ({"text": "t"}, {"text": "t", "gitlab_id": 1, "gitlab_text": "t"},
                                                       {"text": "t2", "gitlab_id": 1, "gitlab_text": "t"},
                                                       {"text": "t", "gitlab_id": 1, "gitlab_weg": True})],
                         [("entwurf", "du"), ("gitlab_entwurf", "du"), ("entwurf", "du"), ("wartet", "du")])
        self.assertEqual((hinweis_stand({"status": "offen"}), hinweis_stand({"status": "verworfen"})),
                         (("dran", "agent"), ("erledigt", "du")))
        m = lambda von, gesendet=True: {"von": von, "text": "t", "gesendet": "z" if gesendet else None}
        self.assertEqual([faden_stand(k) for k in ({"nachrichten": [m("ich", False)]}, {"nachrichten": [m("ich")]},
                                                   {"nachrichten": [m("ich"), m("claude")]},
                                                   {"nachrichten": [m("ich")], "erledigt": {"von": "claude"}},
                                                   {"nachrichten": [m("ich")], "erledigt": {"von": "ich"}})],
                         [("entwurf", "du"), ("wartet", "du"), ("dran", "agent"), ("erledigt", "agent"), ("erledigt", "du")])

    def test_abwarten(self):
        from merge_train.akte import diskussion_abgehakt, diskussionen_stand
        n = self.note
        akte = {"mr": {}, "kommentare": []}
        disk = [{"id": "x", "notes": [n(40, 5, "Frage", resolved=False)]}]
        review_gitlab.diskussionen_abgleichen(akte, disk, 1)
        d = akte["diskussionen"][0]
        self.assertEqual(review.diskussion_abhaken(akte, {"aktion": "abhaken", "diskussion": "x"}), (True, ""))
        self.assertTrue(diskussion_abgehakt(akte, d))
        self.assertEqual(diskussionen_stand(akte)["wartet"], 1)  # abwarten: Ball abgegeben, die anderen sind dran
        self.assertFalse(d.get("erledigt"))  # in GitLab bleibt sie offen
        akte["diskussionen_abgehakt"]["x"] = "2026-11-11T08:30:00+00:00"
        disk[0]["notes"].append(dict(n(41, 1, "meine Antwort", resolved=False), created_at="2026-11-11T09:00:00Z"))
        review_gitlab.diskussionen_abgleichen(akte, disk, 1)
        self.assertTrue(diskussion_abgehakt(akte, akte["diskussionen"][0]))  # eigene Antwort: wartet weiter
        disk[0]["notes"].append(dict(n(42, 5, "doch noch was", resolved=False), created_at="2026-11-11T09:10:00Z"))
        review_gitlab.diskussionen_abgleichen(akte, disk, 1)
        self.assertIsNone(diskussion_abgehakt(akte, akte["diskussionen"][0]))  # anderer schreibt danach: wieder dran
        self.assertEqual(diskussionen_stand(akte)["dran"], 1)
        review.diskussion_abhaken(akte, {"aktion": "aufhaken", "diskussion": "x"})
        self.assertEqual(akte["diskussionen_abgehakt"], {})

    def test_waggon_fertig(self):
        """Waggon fertig (grüner Rahmen), sobald in keiner Diskussion mehr du dran bist; vorher „● n dran“."""
        from merge_train.quellen import mr_wagen_fuer
        n = self.note
        mr = mr_akte("g/fertig", 3)
        wagen = lambda: mr_wagen_fuer(mr, akte_lesen(mr), "")
        with akte_bearbeiten(mr) as akte:
            review_gitlab.diskussionen_abgleichen(akte, [{"id": "x", "notes": [n(50, 5, "Frage", resolved=False)]},
                                                  {"id": "y", "notes": [n(51, 5, "Noch eine", resolved=False)]}], 1)
        self.assertEqual((wagen()["status"], wagen()["marke"]), ("offen", "● 2 dran"))
        with akte_bearbeiten(mr) as akte:
            review.diskussion_abhaken(akte, {"aktion": "abhaken", "diskussion": "x"})
        self.assertEqual((wagen()["status"], wagen()["marke"]), ("offen", "● 1 dran"))
        self.assertIn("1 wartet auf andere", wagen()["titel"])
        with akte_bearbeiten(mr) as akte:
            review.diskussion_abhaken(akte, {"aktion": "abhaken", "diskussion": "y"})
        self.assertEqual((wagen()["status"], wagen()["marke"]), ("fertig", "✓ erledigt"))

    def test_waggon_mr_beendet(self):
        """Gemergter oder geschlossener MR: Wagen bleibt, ist fertig und sagt es; ohne state ist er unbekannt, nicht offen."""
        from merge_train.quellen import mr_offen, mr_wagen_fuer
        mr = mr_akte("g/ende", 4)
        wagen = lambda: mr_wagen_fuer(mr, akte_lesen(mr), "")
        with akte_bearbeiten(mr) as akte:
            akte["meta"] = {"target_branch": "main"}
        self.assertEqual(wagen()["status"], "offen")
        self.assertIn("MR-Stand unbekannt", wagen()["titel"])
        self.assertFalse(mr_offen(akte_lesen(mr)))
        for state, marke, text in (("merged", "✓ gemergt", "MR gemergt – auf main wechseln?"),
                                   ("closed", "✗ geschlossen", "MR geschlossen")):
            with akte_bearbeiten(mr) as akte:
                akte["meta"]["state"] = state
            self.assertEqual((wagen()["status"], wagen()["marke"]), ("fertig", marke))
            self.assertIn(text, wagen()["titel"])
        with akte_bearbeiten(mr) as akte:
            akte["meta"]["state"] = "opened"
        self.assertTrue(mr_offen(akte_lesen(mr)))
        self.assertNotIn("MR-Stand", wagen()["titel"])

    def test_abstellgleis(self):
        """Abgestellt bleibt der Wagen, solange sich von außen nichts ändert – auch wenn der Nutzer abhakt oder eigene
        Kommentare schreibt; ein Beitrag eines anderen in GitLab oder eine Antwort des Agenten kuppelt ihn an."""
        from merge_train.quellen import abstell_stand, abstellen, ankuppeln, branch_fingerabdruck
        mr = mr_akte("g/abstellen", 5)
        with akte_bearbeiten(mr) as akte:
            akte.update(meta={"state": "opened", "sha": "abc"}, ich_id=1, diskussionen=[{"id": "d", "wer_id": 2, "antworten": []}])

        def wagen():
            akte = akte_lesen(mr)
            w = {"p": mr.id, "fingerabdruck": branch_fingerabdruck(akte, {"sha": "abc"}, True)}
            abstell_stand(w, akte, mr)
            return w
        zeit = abstellen(mr, wagen()["fingerabdruck"])
        self.assertTrue(wagen().get("abgestellt"))
        self.assertEqual(wagen()["abgestellt"], zeit)  # die Zeit des Abstellens (Sortierung der Leiste am Auge)
        self.assertEqual((wagen()["repo"], wagen()["branch"]), (mr.repo.rsplit("/", 1)[-1], mr.branch))
        with akte_bearbeiten(mr) as akte:  # eigenes: abhaken, eigene Antwort in GitLab
            akte["fuellung"] = {"anteil": 0.5}
            akte["diskussionen"][0]["antworten"].append({"id": 7, "wer_id": 1})
        self.assertTrue(wagen().get("abgestellt"))
        with akte_bearbeiten(mr) as akte:  # von außen: ein anderer antwortet
            akte["diskussionen"][0]["antworten"].append({"id": 8, "wer_id": 3})
        w = wagen()
        self.assertFalse(w.get("abgestellt"))
        self.assertTrue(w.get("angekuppelt"))
        self.assertNotIn("abgestellt", akte_lesen(mr))
        abstellen(mr, w["fingerabdruck"])
        self.assertNotIn("angekuppelt", wagen())
        with akte_bearbeiten(mr) as akte:  # Antwort des Agenten in einem Faden
            akte["kommentare"].append({"id": "f", "nachrichten": [{"von": "ich"}, {"von": "claude"}]})
        self.assertTrue(wagen().get("angekuppelt"))
        abstellen(mr, wagen()["fingerabdruck"])
        ankuppeln(mr)
        self.assertFalse(wagen().get("abgestellt"))
        with self.assertRaises(Fehler):
            abstellen(mr, "<script>")

    def test_abstellgleis_ohne_mr_daten(self):
        """Ein MR, den nur die MR-Liste kennt, stellt sich in der Akte seines Quell-Branches ab; kommen die MR-Daten mit
        demselben Push, bleibt er abgestellt (voller Fingerabdruck), ein neuer Push kuppelt an."""
        from merge_train.gitlab import liste_waggon
        from merge_train.quellen import (abstell_stand, abstellen, akten_waggon, branch_fingerabdruck, liste_fingerabdruck,
                                         wagen_akte)
        url = "https://gitlab.example/g/vorab/-/merge_requests/9"
        w = liste_waggon({"web_url": url, "source_branch": "neu", "sha": "abc"})
        self.assertEqual(w, Waggon(repo="g/vorab", branch="neu"))
        self.assertIsNone(liste_waggon({"web_url": url}))
        if os.path.exists(akte_datei(w)):
            os.remove(akte_datei(w))
        ohne = lambda: {"p": url, "ohne_daten": True, "quell_branch": w.id, "fingerabdruck": liste_fingerabdruck("abc")}
        self.assertEqual(wagen_akte({"p": url, "ohne_daten": True}), ({}, None))
        self.assertEqual(akten_waggon(ohne()), w)
        x = ohne()
        self.assertEqual(wagen_akte(x)[1], w)
        abstellen(w, x["fingerabdruck"])
        x = ohne()
        self.assertTrue(wagen_akte(x)[0].get("abgestellt"))
        self.assertTrue(x.get("abgestellt"))
        with akte_bearbeiten(w) as akte:  # „MR-Daten holen“: dieselbe sha
            akte.update(gitlab={"host": "gitlab.example", "projekt": "g/vorab", "iid": 9},
                        meta={"state": "opened", "sha": "abc"})

        def voll(sha):
            akte = akte_lesen(w)
            v = {"p": w.id, "fingerabdruck": branch_fingerabdruck(akte, {"sha": sha}, True)}
            abstell_stand(v, akte, w)
            return v
        v = voll("abc")
        self.assertTrue(v.get("abgestellt"))
        self.assertEqual(akte_lesen(w)["abgestellt"]["fingerabdruck"], v["fingerabdruck"])
        with akte_bearbeiten(w) as akte:  # neuer Push
            akte["meta"]["sha"] = "def"
        self.assertTrue(voll("def").get("angekuppelt"))


# ---- Review abschließen als Ganzes, gegen ein GitLab-Fake

class GitLabFake:
    """Ersatz für review_gitlab.glab: zählt Aufrufe, vergibt ids, „kaputt“ im Text → Fehler; bremse hält POSTs an."""
    def __init__(self):
        self.aufrufe, self.naechste, self.bremse, self.beim_anlegen, self.entwuerfe = [], 100, None, None, {}

    def __call__(self, host, pfad, methode="GET", daten=None, roh=False):
        self.aufrufe.append((methode, pfad, (daten or {}).get("note")))
        if self.bremse:
            self.bremse.wait(5)
        if "kaputt" in ((daten or {}).get("note") or ""):
            raise Fehler("glab api POST draft_notes: 500 kaputt")
        if pfad.endswith("/bulk_publish"):  # wie GitLab: alle Entwürfe weg, auch die, deren DiffNote scheitert
            self.entwuerfe.clear()
            return {}
        if methode == "POST":
            if self.beim_anlegen:
                self.beim_anlegen(daten)
            self.naechste += 1
            self.entwuerfe[self.naechste] = {"id": self.naechste, "note": daten["note"]}
            return {"id": self.naechste}
        if methode == "DELETE":
            self.entwuerfe.pop(int(pfad.rsplit("/", 1)[1]), None)
        return {}


class AbschlussLaufTest(unittest.TestCase):
    def setUp(self):
        self.vorher = review_gitlab.glab, review_gitlab.meta_und_entwuerfe
        self.fake = review_gitlab.glab = GitLabFake()
        review_gitlab.meta_und_entwuerfe = lambda mr: ({}, dict(self.fake.entwuerfe))
        self.mr = mr_akte("g/" + self._testMethodName.replace("_", "-"), 1)

    def tearDown(self):
        review_gitlab.glab, review_gitlab.meta_und_entwuerfe = self.vorher

    def kommentare(self, *texte):
        with akte_bearbeiten(self.mr) as akte:
            for t in texte:
                kommentar_anhaengen(akte, {"id": t, "text": t, "path": None, "a": None, "b": None})

    def test_fehler_mitten_drin(self):
        self.kommentare("erster", "kaputt", "dritter")
        ok, text, _ = review_gitlab.abschliessen(self.mr)
        self.assertFalse(ok)
        self.assertTrue(text.startswith("Fehler: allgemein: glab api POST draft_notes: 500 kaputt – Rest: Entwürfe in GitLab: 2 neu"), text)
        status = {k["id"]: kommentar_status(k) for k in akte_lesen(self.mr)["kommentare"]}
        self.assertEqual(status, {"erster": "uebertragen", "kaputt": "neu", "dritter": "uebertragen"})
        self.assertNotIn("abgeschlossen", akte_lesen(self.mr))

    def test_waehrenddessen_geloescht_wird_in_gitlab_wieder_entfernt(self):
        self.kommentare("bleibt", "geht")
        def nutzer_loescht(daten):
            if daten["note"] == "geht":
                with akte_bearbeiten(self.mr) as akte:
                    akte["kommentare"] = [k for k in akte["kommentare"] if k["id"] != "geht"]
        self.fake.beim_anlegen = nutzer_loescht
        ok, text, _ = review_gitlab.abschliessen(self.mr)
        self.assertTrue(ok)
        self.assertIn(("DELETE", "projects/g%2Ftest-waehrenddessen-geloescht-wird-in-gitlab-wieder-entfernt/merge_requests/1/draft_notes/102", None),
                      self.fake.aufrufe)
        self.assertIn("1 neu", text)

    def test_nur_ein_lauf_je_mr(self):
        self.kommentare("langsam")
        self.fake.bremse = threading.Event()
        erster = threading.Thread(target=review_gitlab.abschliessen, args=(self.mr,))
        erster.start()
        while not self.fake.aufrufe:
            erster.join(0.01)
        self.assertEqual(review_gitlab.abschliessen(self.mr)[:2], (False, review_gitlab.LAEUFT_SCHON))
        self.fake.bremse.set()
        erster.join()
        self.assertEqual(len([a for a in self.fake.aufrufe if a[0] == "POST"]), 1)
        self.assertEqual(review_gitlab.abschliessen(self.mr)[0], True)  # danach wieder frei

    def test_beim_veroeffentlichen_verworfen(self):
        """GitLab löscht beim bulk_publish eine Draft-Note, deren DiffNote scheitert (Datei nicht im MR-Diff), still mit:
        kein Erfolg melden, Ort nennen, wieder staged, beim nächsten Mal als allgemeiner Kommentar mit Link."""
        with akte_bearbeiten(self.mr) as akte:
            kommentar_anhaengen(akte, {"id": "zeile", "text": "Fehlt ein Test", "path": "t.txt", "a": 3, "b": 3,
                                       "refs": {"head_sha": "abc"}})
            kommentar_anhaengen(akte, {"id": "allg", "text": "Allgemein", "path": None, "a": None, "b": None})
        vorher = review_gitlab.eigene_kommentartexte, review_gitlab.alle, review_gitlab.ich
        review_gitlab.eigene_kommentartexte = lambda mr: ["Allgemein"]  # nur der allgemeine kam an
        review_gitlab.alle, review_gitlab.ich = (lambda host, pfad: []), (lambda host: 1)
        try:
            ok, text, _ = review_gitlab.abschliessen(self.mr, direkt=True)
            self.assertFalse(ok, text)
            self.assertIn("1 Kommentar(e) hat GitLab beim Veröffentlichen verworfen, wieder lokal: t.txt:3", text)
            akte = akte_lesen(self.mr)
            status = {k["id"]: kommentar_status(k) for k in akte["kommentare"]}
            self.assertEqual(status, {"zeile": "neu", "allg": "weg"})
            self.assertNotIn("abgeschlossen", akte)
            self.fake.aufrufe.clear()
            review_gitlab.eigene_kommentartexte = lambda mr: ["Allgemein", "**[`t.txt:3`](link)**\n\nFehlt ein Test"]
            ok, text, _ = review_gitlab.abschliessen(self.mr, direkt=True)
            self.assertTrue(ok, text)
            self.assertIn("1 als allgemeiner Kommentar mit Link", text)
            self.assertTrue(self.fake.aufrufe[0][2].startswith("**[`t.txt:3`]("), self.fake.aufrufe[0][2])
            self.assertTrue(self.fake.aufrufe[0][2].endswith("/-/blob/abc/t.txt#L3)**\n\nFehlt ein Test"), self.fake.aufrufe[0][2])
        finally:
            review_gitlab.eigene_kommentartexte, review_gitlab.alle, review_gitlab.ich = vorher

    def test_entwurf_ausserhalb_des_diffs_allgemein(self):
        k = {"text": "Hier", "path": "b.txt", "a": 5, "b": 5, "refs": {"head_sha": "abc"}}
        struktur = {"dateien": [{"alt": "a.txt", "neu": "a.txt", "status": "geändert"}]}
        antwort, art = review_gitlab.entwurf_anlegen(self.mr, k, "abc", "https://gitlab.example/g/p", struktur)
        self.assertEqual(art, "allgemein")
        self.assertEqual([a[0] for a in self.fake.aufrufe], ["POST"])  # gar nicht erst mit Position versucht

    def test_entwurf_rueckfall_auf_allgemein(self):
        k = {"text": "Hier", "path": "a.txt", "old_path": "a.txt", "a": None, "b": 5, "refs": {"head_sha": "abc"}}
        def position_abgelehnt(host, pfad, methode="GET", daten=None, roh=False):
            if "position" in daten:
                raise Fehler("glab api POST draft_notes: 400 line_code ungültig")
            return {"id": 1, "note": daten["note"]}
        review_gitlab.glab = position_abgelehnt
        antwort, art = review_gitlab.entwurf_anlegen(self.mr, k, "abc", "https://gitlab.example/g/p")
        self.assertEqual(art, "allgemein")
        self.assertEqual(antwort["note"], "**[`a.txt:5`](https://gitlab.example/g/p/-/blob/abc/a.txt#L5)**\n\nHier")
        def verboten(host, pfad, methode="GET", daten=None, roh=False):
            raise Fehler("glab api POST draft_notes: 403 Forbidden")
        review_gitlab.glab = verboten
        with self.assertRaises(Fehler):  # Rechte fehlen: nicht still als allgemeinen Kommentar senden
            review_gitlab.entwurf_anlegen(self.mr, k, "abc", "https://gitlab.example/g/p")


def schreiben(pfad, text):
    with open(pfad, "w") as f:
        f.write(text)


def lesen(pfad):
    with open(pfad) as f:
        return f.read()


class AgentArgsTest(unittest.TestCase):
    def test_optionen_hinten(self):
        """Vorfall 2026-11-13: antworten <id> --erledigt "Text" – Optionen auch hinter den Positionsargumenten."""
        from merge_train.agent_cli import agent_args
        _, o = agent_args(["antworten", "abc", "--erledigt", "Text"])
        self.assertEqual((o.befehl, o.id, o.erledigt, o.text), ("antworten", "abc", True, "Text"))


    def test_vorfall(self):
        """agent vorfall: Bericht im Eingang, Name aus dem Titel, nie überschreiben."""
        from unittest import mock
        from merge_train.agent_cli import vorfall_ablegen
        ordner = tempfile.mkdtemp(dir=T)
        with mock.patch.dict(os.environ, {"MERGE_TRAIN_VORFAELLE": ordner}):
            a = vorfall_ablegen("Prüfen: falsches Projekt!", "Text", "Claude", "~/x")
            b = vorfall_ablegen("Prüfen: falsches Projekt!", "Text", "Claude", "~/x")
        self.assertTrue(os.path.basename(a).endswith("-prüfen-falsches-projekt.md"))
        self.assertTrue(b.endswith("-2.md"))
        self.assertIn("Agent: Claude · Repo: ~/x", lesen(a))

    def test_vorfall_issue(self):
        """agent vorfall: Issue über gh api nur mit vorfall_github, ohne Repo-Pfad; scheitert gh oder fehlt die Einstellung →
        Datei mit Grund und dem Befehl zum Einreichen."""
        import json
        from unittest import mock
        from merge_train import agent_cli
        from merge_train.einstellungen import KONF
        ordner, bin_ = tempfile.mkdtemp(dir=T), tempfile.mkdtemp(dir=T)
        gh = os.path.join(bin_, "gh")
        with open(gh, "w") as f:
            f.write(f'#!/bin/sh\necho "$@" > {bin_}/args\ncat > {bin_}/ein\n'
                    f'[ -e {bin_}/kaputt ] && {{ echo "HTTP 403: Resource not accessible" >&2; exit 1; }}\n'
                    'echo https://github.com/o/r/issues/7\n')
        os.chmod(gh, 0o755)
        _, o = agent_cli.agent_args(["vorfall", "Titel", "Bericht", "--als", "Claude", "--art", "wunsch"])
        def lauf():
            aus = io.StringIO()
            with contextlib.redirect_stdout(aus):
                agent_cli.befehl_vorfall(o)
            return aus.getvalue()
        with mock.patch.dict(os.environ, {"MERGE_TRAIN_VORFAELLE": ordner}), \
             mock.patch.dict(KONF, {"vorfall_github": "o/r", "gh": gh}):
            self.assertIn("als GitHub-Issue angelegt: https://github.com/o/r/issues/7", lauf())
            self.assertIn("repos/o/r/issues", lesen(os.path.join(bin_, "args")))
            daten = json.loads(lesen(os.path.join(bin_, "ein")))
            self.assertEqual(daten["title"], "Titel")
            self.assertIn("Agent: Claude", daten["body"])
            self.assertNotIn("Repo:", daten["body"])
            self.assertEqual(daten["labels"], ["enhancement"])
            self.assertEqual(os.listdir(ordner), [])
            open(os.path.join(bin_, "kaputt"), "w").close()
            aus = lauf()
            self.assertIn("kein Issue: HTTP 403", aus)
            self.assertEqual(len(os.listdir(ordner)), 1)
            self.assertIn("· Art: Wunsch", lesen(os.path.join(ordner, os.listdir(ordner)[0])))
            self.assertIn("gh issue create -R Myricaulus/merge-train --title Titel --body-file ", aus)
            self.assertIn("nicht selbst einreichen", aus)
            for wert in ("aus", ""):  # leer: nie das origin des Klons (Issue #9)
                KONF["vorfall_github"] = wert
                self.assertIsNone(agent_cli.vorfall_github())
                self.assertIn("kein Issue: vorfall_github nicht gesetzt", lauf())

    def test_faden_damals(self):
        """Ort nicht mehr zu finden: „damals“ nennt den ganzen Bereich mit seiner ersten Zeile, nicht nur die letzte (Issue #6)."""
        from merge_train.akte import faden_damals, faden_geaendert
        from merge_train.gespraech import damals_text
        bereich = {"ab": 61, "b": 86, "ab_text": "  function los() {", "zeile_text": "});"}
        self.assertEqual(faden_damals(bereich), ("Zeilen 61–86", "  function los() {"))
        self.assertEqual(damals_text(bereich), "Zeilen 61–86: function los() {")
        self.assertEqual(faden_geaendert(bereich), "Zeilen 61–86 haben sich seit dem Kommentar geändert")
        zeile = {"b": 86, "zeile_text": "});"}
        self.assertEqual(damals_text(zeile), "Zeile 86: });")
        self.assertEqual(faden_geaendert(zeile), "Zeile 86 hat sich seit dem Kommentar geändert")
        self.assertIsNone(damals_text({"b": 3, "zeile_text": "   "}))
        self.assertEqual(damals_text({"ab": 1, "b": 2, "zeile_text": "x"}), "Zeilen 1–2: x")  # alter Faden ohne ab_text

    def test_server_wecken(self):
        """agent thread/feedback/horchen starten den Server nach dem Leerlauf wieder (Issue #7), ohne an ihm zu scheitern."""
        from unittest import mock
        from merge_train import agent_cli, prozess
        with mock.patch.object(prozess, "server_sicherstellen") as start:
            agent_cli.server_wecken()
        start.assert_called_once_with()
        with mock.patch.object(prozess, "server_sicherstellen", side_effect=OSError("kein Python")):
            agent_cli.server_wecken()  # kein Fehler: der Befehl arbeitet auch ohne Server

    def test_faeden_teile(self):
        """status: Hinweise oben, Liste unten (Agenten kürzen mit head, Issue #8); ab LANGE_LISTE der Weg zu allen."""
        from merge_train.agent_cli import LANGE_LISTE, faeden_teile
        ks = [{"id": f"f{i}", "path": None, "erledigt": None,
               "nachrichten": [{"von": "claude", "wer": "Claude", "text": "x", "gesendet": "2026"}]} for i in range(LANGE_LISTE + 1)]
        hinweise, liste = faeden_teile(ks, "merge-train agent feedback")
        self.assertEqual(hinweise, [f"{LANGE_LISTE + 1} offene Fäden, Liste ganz unten – alle mit Text und Code: "
                                    "merge-train agent feedback --alle"])
        self.assertEqual(liste[1], f"Offene Fäden ({LANGE_LISTE + 1}):")
        self.assertEqual(len(liste), LANGE_LISTE + 3)  # nicht gekürzt
        self.assertEqual(faeden_teile(ks[:LANGE_LISTE], "x")[0], [])
        self.assertEqual(faeden_teile([], "x"), ([], []))

    def test_vorfall_todo(self):
        """agent vorfall: gibt es todo, wird es ein Eintrag im merge-train-Klon (vor GitHub und Datei)."""
        from unittest import mock
        from merge_train import agent_cli
        bin_, klon = tempfile.mkdtemp(dir=T), tempfile.mkdtemp(dir=T)
        with open(f"{bin_}/todo", "w") as f:
            f.write(f'#!/bin/sh\nprintf "%s\\n" "$@" > {bin_}/args\necho t9\n')
        os.chmod(f"{bin_}/todo", 0o755)
        _, o = agent_cli.agent_args(["vorfall", "Titel", "Bericht", "--als", "Claude", "--art", "bug"])
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"PATH": f"{bin_}:" + os.environ["PATH"]}), \
             mock.patch.object(agent_cli, "eigener_klon", return_value=klon), \
             mock.patch.object(agent_cli, "vorfall_issue", side_effect=AssertionError("kein Issue, wenn todo klappt")), \
             contextlib.redirect_stdout(aus):
            agent_cli.befehl_vorfall(o)
        self.assertIn("als todo-Eintrag im Projekt merge-train angelegt: t9", aus.getvalue())
        args = lesen(f"{bin_}/args").splitlines()
        self.assertEqual(args[:6], ["neu", "merge-train Bug: Titel", "-p", klon, "--prio", "3"])
        self.assertEqual(args[args.index("-n") + 1], "Bericht")
        with mock.patch.object(agent_cli, "eigener_klon", return_value=None):  # gebaut außerhalb eines Klons
            self.assertEqual(agent_cli.vorfall_todo("T", "B", "Claude"), (None, "kein merge-train-Klon"))
        self.assertIsNone(agent_cli.vorfall_todo("T", "B", "Claude")[0])  # Ersatz-todo der Tests scheitert → GitHub


class EinrichtungTest(unittest.TestCase):
    """merge-train status meldet eine fehlerhafte Einrichtung: Einstellung, fehlende Branches, Git-Hooks des Klons."""
    def test_konfig_maengel(self):
        from unittest import mock
        from merge_train.einstellungen import KONF, konfig_maengel
        with mock.patch.dict(KONF, {"lokall": True, "port": "8771", "lokal": 1, "kontext_schwellen": [1, 2, 3, 4]}):
            m = konfig_maengel()
        self.assertTrue(any("„lokall“" in x and "unbekannt" in x for x in m), m)
        self.assertTrue(any("„port“" in x for x in m) and any("„lokal“" in x for x in m), m)
        self.assertFalse(any("kontext_schwellen" in x for x in m), m)
        with mock.patch.dict(KONF, {"log_tage": True}):  # bool ist in Python ein int – trotzdem falsch
            self.assertTrue(any("„log_tage“" in x for x in konfig_maengel()))
        for gut in ("nebeneinander", "inline"):
            with mock.patch.dict(KONF, {"darstellung": gut}):
                self.assertFalse(any("„darstellung“" in x for x in konfig_maengel()))
        with mock.patch.dict(KONF, {"darstellung": "quatsch"}):
            self.assertTrue(any("„darstellung“" in x for x in konfig_maengel()))

    def test_hooks_und_zweige(self):
        from unittest import mock
        from merge_train import agent_cli
        w = tempfile.mkdtemp(dir=T)
        subprocess.run(["git", "init", "-q", "-b", "claude", w], check=True)
        subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "a"], check=True)
        for name in agent_cli.HOOKS:
            if name != "pre-push":
                schreiben(f"{w}/.git/hooks/{name}", f"#!/bin/sh\n# {agent_cli.HOOKS[name]} (von install.idem.sh)\n")
        self.assertEqual(agent_cli.fehlende_hooks(w), ["pre-push"])
        with mock.patch.object(agent_cli, "konfig_maengel", return_value=[]):
            with mock.patch.object(agent_cli, "eigener_klon", return_value=w):
                teile = "\n".join(agent_cli.einrichtung_teile(w))
                self.assertIn("Git-Hooks fehlen: pre-push – Commits und Pushes laufen ungetestet", teile)
                self.assertIn("Branch reviewed fehlt im Klon", teile)
                self.assertNotIn("Branch claude", teile)
                self.assertNotIn("Branch", "\n".join(agent_cli.einrichtung_teile(w, zweige=False)))
            with mock.patch.object(agent_cli, "eigener_klon", return_value=None):  # anderes Repo: Hooks gehen es nichts an
                self.assertNotIn("Hooks", "\n".join(agent_cli.einrichtung_teile(w)))
            schreiben(f"{w}/.git/hooks/pre-push", "#!/bin/sh\n# merge-train: testen\n")
            subprocess.run(["git", "-C", w, "branch", "reviewed"], check=True)
            with mock.patch.object(agent_cli, "eigener_klon", return_value=w):
                self.assertEqual(agent_cli.einrichtung_teile(w), [])


class AktualisierenTest(unittest.TestCase):
    """branch_aktualisieren: vorspulen, nach Force-Push neu setzen, eigene Commits und Änderungen schützen."""
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=T)
        self.g("init", "-q", "--bare", "-b", "mr", "origin.git", ort=self.d)
        self.g("clone", "-q", "origin.git", "oben", ort=self.d)  # der Autor, der pusht
        self.oben = f"{self.d}/oben"
        self.commit(self.oben, "a")
        self.g("push", "-q", "origin", "HEAD:mr", ort=self.oben)
        self.g("clone", "-q", "-b", "mr", "origin.git", "klon", ort=self.d)
        self.klon = f"{self.d}/klon"

    def g(self, *a, ort=None):
        return subprocess.run(["git", "-C", ort, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, ort, text):
        schreiben(f"{ort}/f", text + "\n")
        self.g("add", "f", ort=ort); self.g("commit", "-qm", text, ort=ort)
        return self.g("rev-parse", "HEAD", ort=ort)

    def test_vorspulen_ausgecheckt(self):
        neu = self.commit(self.oben, "b"); self.g("push", "-q", "origin", "HEAD:mr", ort=self.oben)
        self.assertTrue(origin_voraus(self.klon, self.g("rev-parse", "HEAD", ort=self.klon), neu))  # noch nicht geholt
        branch_aktualisieren(self.klon, "mr")
        self.assertEqual(self.g("rev-parse", "HEAD", ort=self.klon), neu)
        self.assertEqual(lesen(f"{self.klon}/f"), "b\n")
        self.assertFalse(origin_voraus(self.klon, neu, self.g("rev-parse", "HEAD~1", ort=self.klon)))

    def test_nicht_ausgecheckt(self):
        self.g("switch", "-q", "-c", "anders", ort=self.klon)
        neu = self.commit(self.oben, "b"); self.g("push", "-q", "origin", "HEAD:mr", ort=self.oben)
        branch_aktualisieren(self.klon, "mr")
        self.assertEqual(self.g("rev-parse", "mr", ort=self.klon), neu)
        self.assertEqual(lesen(f"{self.klon}/f"), "a\n")  # Arbeitsverzeichnis bleibt

    def test_force_push(self):
        self.g("reset", "-q", "--hard", "HEAD", ort=self.oben)
        schreiben(f"{self.oben}/f", "a2\n")
        self.g("commit", "-qam", "a2", "--amend", ort=self.oben)
        self.g("push", "-qf", "origin", "HEAD:mr", ort=self.oben)
        self.assertIn("umgeschrieben", branch_aktualisieren(self.klon, "mr"))
        self.assertEqual(lesen(f"{self.klon}/f"), "a2\n")

    def test_stand_und_pushen(self):
        """stand_zu_gitlab: lokal weiter → pushen; nach Rebase (reflog stand auf gl) → Force-Push mit Lease; danach
        gepusht, bis die MR-Daten neu geholt sind; ohne lokalen Stand auf gl: abweichend, kein Push."""
        gl = self.g("rev-parse", "HEAD", ort=self.klon)
        self.assertIsNone(stand_zu_gitlab(self.klon, "mr", gl, gl))
        neu = self.commit(self.klon, "b")
        self.assertEqual(stand_zu_gitlab(self.klon, "mr", neu, gl), "lokal_voraus")
        self.assertIn("gepusht", branch_pushen(self.klon, "mr", gl))
        self.assertEqual(stand_zu_gitlab(self.klon, "mr", neu, gl), "gepusht")
        self.g("commit", "-q", "--amend", "-m", "b2", ort=self.klon)  # „Rebase“: neu ersetzt
        neu2 = self.g("rev-parse", "HEAD", ort=self.klon)
        self.assertEqual(stand_zu_gitlab(self.klon, "mr", neu2, neu), "umgeschrieben")
        with self.assertRaises(Fehler):  # Lease: origin steht nicht auf dem angegebenen Stand
            branch_pushen(self.klon, "mr", gl)
        self.assertIn("force-with-lease", branch_pushen(self.klon, "mr", neu))
        self.assertEqual(self.g("--git-dir=origin.git", "rev-parse", "mr", ort=self.d), neu2)
        anders = self.commit(self.oben, "x"); self.g("push", "-qf", "origin", "HEAD:mr", ort=self.oben)
        self.g("fetch", "-q", ort=self.klon)
        self.assertEqual(stand_zu_gitlab(self.klon, "mr", neu2, anders), "abweichend")
        with self.assertRaises(Fehler):
            branch_pushen(self.klon, "mr", anders)

    def test_mr_fuer_hinweise(self):
        """Vorfall 2026-11-16: JSON im tasks/ eines anderen Repos – das Projekt kommt aus dem cwd, gesucht wird in
        beiden Repos; haben beide einen MR zum Branch, ist das ein Fehler statt des falschen MR."""
        from unittest import mock
        from merge_train import agent_cli
        self.g("remote", "set-url", "origin", "git@gitlab.example:gruppe/kern/server.git", ort=self.klon)
        self.g("init", "-q", f"{self.d}/projekt", ort=self.d)
        self.g("remote", "add", "origin", "git@gitlab.example:gruppe/projekt/quelle.git", ort=f"{self.d}/projekt")
        os.makedirs(f"{self.d}/projekt/tasks"); pfad = f"{self.d}/projekt/tasks/K-1-review-markers.json"
        mrs = {"gruppe/kern/server": 17}
        def glab(host, weg):
            projekt = urllib.parse.unquote(weg.split("/")[1])
            return [{"web_url": f"https://{host}/{projekt}/-/merge_requests/{mrs[projekt]}"}] if projekt in mrs else []
        with mock.patch.object(agent_cli, "glab", glab):
            mr, ordner = agent_cli.mr_fuer_hinweise(pfad, {"branch": "K-1"}, cwd=self.klon)
            self.assertEqual((mr.projekt, mr.iid, os.path.realpath(ordner)), ("gruppe/kern/server", 17, os.path.realpath(self.klon)))
            mr, _ = agent_cli.mr_fuer_hinweise(pfad, {"mr": "!3"}, cwd=self.klon)
            self.assertEqual((mr.projekt, mr.iid), ("gruppe/kern/server", 3))  # „!3“ im Projekt des cwd
            mrs["gruppe/projekt/quelle"] = 165
            with self.assertRaisesRegex(Fehler, "mehrere offene MRs.*server!17.*quelle!165"):
                agent_cli.mr_fuer_hinweise(pfad, {"branch": "K-1"}, cwd=self.klon)
            mr, ordner = agent_cli.mr_fuer_hinweise(pfad, {"branch": "K-1"}, cwd=f"{self.d}/projekt")
            self.assertEqual((mr.iid, os.path.realpath(ordner)), (165, os.path.realpath(f"{self.d}/projekt")))  # nur ein Repo

    def test_aktion(self):
        neu = self.commit(self.oben, "b"); self.g("push", "-q", "origin", "HEAD:mr", ort=self.oben)
        from merge_train.git import repo_kennung
        mr = mr_akte("g/akt", 7, branch="mr", repo=repo_kennung(self.klon), klon=self.klon,
                     meta={"source_branch": "mr", "target_branch": "mr"})
        from merge_train.server import aktualisieren_aktion
        d = aktualisieren_aktion(Anfrage("POST", "api/gitlab", "", {"mr": mr.id}, None))
        self.assertTrue(d["ok"] and d["neu_laden"]); self.assertIn(neu[:8], d["text"])
        self.assertIn("MR-Daten", d["text"])  # danach geholt (hier ohne GitLab: gescheitert, aber gemeldet)

    def test_auschecken(self):
        """branch_auschecken: neuer Branch aus origin, schützt offene Änderungen; mr_auschecken nur einmal je MR."""
        from merge_train.git import branch_auschecken
        from merge_train.review_gitlab import mr_auschecken
        self.g("switch", "-q", "-c", "feature", ort=self.oben); self.commit(self.oben, "f1")
        self.g("push", "-q", "origin", "feature", ort=self.oben); self.g("fetch", "-q", ort=self.klon)
        schreiben(f"{self.klon}/f", "lokal\n")
        ok, text = branch_auschecken(self.klon, "feature")
        self.assertFalse(ok); self.assertIn("nicht committete", text)
        self.g("checkout", "-q", "f", ort=self.klon)
        from merge_train.git import repo_kennung
        mr = mr_akte("g/aus", 8, branch="feature", repo=repo_kennung(self.klon), klon=self.klon,
                     meta={"source_branch": "feature", "target_branch": "mr"})
        self.assertIn("mr → feature ausgecheckt", mr_auschecken(mr))
        self.assertEqual(self.g("rev-parse", "--abbrev-ref", "HEAD", ort=self.klon), "feature")
        self.assertEqual(self.g("rev-parse", "--abbrev-ref", "feature@{u}", ort=self.klon), "origin/feature")
        self.g("switch", "-q", "mr", ort=self.klon)  # selbst zurück: bleibt so
        self.assertEqual(mr_auschecken(mr), "")
        self.assertEqual(self.g("rev-parse", "--abbrev-ref", "HEAD", ort=self.klon), "mr")
        self.assertEqual(branch_auschecken(self.klon, "mr"), (True, ""))  # schon ausgecheckt

    def test_fehlender_branch_holt(self):
        """branch_refs: Quell-Branch noch nicht geholt → einmal git fetch, dann geht es."""
        from merge_train.git import repo_kennung
        from merge_train.zweig import branch_refs
        self.g("switch", "-q", "-c", "spaet", ort=self.oben); neu = self.commit(self.oben, "s")
        self.g("push", "-q", "origin", "spaet", ort=self.oben)
        mr = mr_akte("g/spaet", 9, branch="spaet", repo=repo_kennung(self.klon), klon=self.klon,
                     meta={"source_branch": "spaet", "target_branch": "mr"})
        _, refs = branch_refs(mr)
        self.assertEqual(refs["head_sha"], neu)

    def test_schuetzt_eigenes(self):
        self.commit(self.oben, "b"); self.g("push", "-q", "origin", "HEAD:mr", ort=self.oben)
        schreiben(f"{self.klon}/f", "lokal\n")
        with self.assertRaisesRegex(Fehler, "nicht committete"):
            branch_aktualisieren(self.klon, "mr")
        self.g("commit", "-qam", "eigen", ort=self.klon)
        with self.assertRaisesRegex(Fehler, "lokale Commits"):
            branch_aktualisieren(self.klon, "mr")


class ZweigeTest(unittest.TestCase):
    """von/bis je lokalem Projekt: Einstellung [zweige], auf der Seite gewählt (Akte), Waggon „fehlt“."""
    def test_wagen_mit_faden_ohne_diff(self):
        from unittest.mock import patch
        from merge_train import quellen as q
        from merge_train.waggon import Waggon
        w = Waggon(repo="demo", branch="main")
        refs = {"base_sha": "basis", "head_sha": "kopf", "commit_sha": "kopf"}
        zahlen = {"plus": 0, "minus": 0, "dateien": 0, "commits": 0, "todos": [], "sha": "kopf"}
        with patch.object(q, "branch_refs", return_value=("demo", refs)), \
                patch.object(q, "diff_statistik", return_value=zahlen), \
                patch.object(q, "faeden_zaehlen", return_value=(7, 2)):
            wagen = q.branch_wagen_fuer(w, {}, "/tmp/demo", {}, ("", 0, ()))
        self.assertEqual((wagen["projekt"], wagen["status"], wagen["dateien"], wagen["gs"], wagen["gs_neu"]),
                         ("demo", "offen", 0, 7, 2))

    def test_von_bis(self):
        from merge_train import git as g, einstellungen as e, quellen as q
        from merge_train.waggon import von_bis, zweige_standard
        w = f"{tempfile.mkdtemp(dir=T)}/demo"
        sh = lambda *a: subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                       capture_output=True, text=True, check=True).stdout
        os.makedirs(w); sh("init", "-q", "-b", "main"); schreiben(f"{w}/a", "1\n"); sh("add", "a"); sh("commit", "-qm", "a")
        sh("switch", "-qc", "x"); schreiben(f"{w}/a", "2\n"); sh("commit", "-qam", "b")
        alt = (g.PROJEKTE_LISTE[:], dict(e.KONF))
        try:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = [w]
            e.KONF.update(lokal=True, gitlab=False, von="reviewed", bis="claude", zweige={})
            self.assertEqual(von_bis("demo"), ("reviewed", "claude"))
            self.assertEqual(g.finde_repos(), [])  # Branches fehlen
            self.assertEqual(g.finde_repos(alle=True), [w])  # direkt genannt: zum Einstellen im Zug
            self.assertEqual(q.branch_wagen()[0]["status"], "fehlt")
            self.assertFalse(q.projekt_einstellen("demo", "gibtsnicht", "x")[0])
            self.assertTrue(q.projekt_einstellen("demo", "main", "x")[0])
            self.assertEqual(von_bis("demo"), ("main", "x"))
            self.assertEqual(g.finde_repos(), [w])
            self.assertEqual(q.branch_wagen()[0]["commits"], 1)
            sh("switch", "-q", "--orphan", "neu"); schreiben(f"{w}/a", "3\n"); sh("add", "a"); sh("commit", "-qm", "c")
            self.assertTrue(q.projekt_einstellen("demo", "main", "neu")[0])  # ohne gemeinsamen Vorgänger (Rebase)
            self.assertEqual(q.branch_wagen()[0]["marke"], "⚠ keine Basis")
            self.assertTrue(q.projekt_einstellung("demo")["ohne_basis"])
            self.assertTrue(q.projekt_einstellen("demo", "main", "x")[0]); sh("switch", "-q", "x"); sh("branch", "-qD", "neu")
            self.assertTrue(Waggon(repo="demo", branch="x").kann["fertig"])
            d = q.projekt_einstellung("demo")
            self.assertEqual((d["von"], d["bis"], d["gewaehlt"], sorted(d["lokal"])), ("main", "x", True, ["main", "x"]))
            self.assertTrue(q.projekt_einstellen("demo", "main", "arbeitsstand")[0])
            self.assertFalse(Waggon(repo="demo", branch="x").kann["fertig"])  # arbeitsstand: kein „fertig“
            e.KONF["zweige"] = {"demo": {"von": "main", "bis": "x"}}
            self.assertEqual(zweige_standard("demo"), ("main", "x"))
            self.assertTrue(q.projekt_einstellen("demo", "", "")[0])  # zurück zum Standard
            self.assertEqual(q.projekt_einstellung("demo")["gewaehlt"], False)
        finally:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = alt[0]
            e.KONF.clear(); e.KONF.update(alt[1])

    def test_abhaken(self):
        """Datei abhaken: Haken je Stand der Datei, Füllung nach Zeilen (mindestens MINDEST je Datei)."""
        from merge_train.abhaken import MINDEST, abhaken
        w = f"{tempfile.mkdtemp(dir=T)}/haken"
        sh = lambda *a: subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                       capture_output=True, text=True, check=True).stdout
        os.makedirs(w); sh("init", "-q"); schreiben(f"{w}/a", "1\n"); sh("add", "a"); sh("commit", "-qm", "a")
        kopf = lambda: sh("rev-parse", "HEAD").strip()
        st = lambda: {"ordner": w, "refs": {"head_sha": kopf()}, "dateien": [
            {"alt": "a", "neu": "a", "status": "geändert", "paare": [[1, None]] * (3 * MINDEST)},
            {"alt": "b", "neu": "b", "status": "gelöscht", "paare": [[1, None]]}]}
        wg = frische_akte("haken-demo")
        self.assertEqual(abhaken(wg, st(), "a", True)["fuellung"], {"anteil": 0.75, "fertig": 1, "dateien": 2})
        self.assertEqual(abhaken(wg, st(), "b", True)["abgehakt"], ["a", "b"])
        with self.assertRaises(Fehler):
            abhaken(wg, st(), "gibtsnicht", True)
        schreiben(f"{w}/a", "2\n"); sh("commit", "-qam", "b")  # neuer Stand von a: Haken fällt weg
        r = abhaken(wg, st())
        self.assertEqual((r["abgehakt"], r["fuellung"]["anteil"]), (["b"], 0.25))
        self.assertEqual(abhaken(wg, st(), "b", False)["fuellung"]["anteil"], 0)
        self.assertEqual(akte_lesen(wg)["fuellung"]["fertig"], 0)

    def test_teilabgabe(self):
        """„abgeben“: abgehakte Dateien auf <von>-wip (Index und Arbeitsverzeichnis bleiben), Diff danach ab dem Teilstand;
        ist alles abgegeben, wird von auf bis gesetzt und der Teilstand gelöscht."""
        from merge_train import git as g, einstellungen as e, quellen as q
        from merge_train.abhaken import abhaken
        w = f"{tempfile.mkdtemp(dir=T)}/wipdemo"
        sh = lambda *a: subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                       capture_output=True, text=True, check=True).stdout
        os.makedirs(w); sh("init", "-q", "-b", "reviewed")
        for n in "abc":
            schreiben(f"{w}/{n}", "1\n")
        sh("add", "."); sh("commit", "-qm", "basis"); sh("switch", "-qc", "claude")
        schreiben(f"{w}/a", "2\n"); sh("rm", "-q", "b"); schreiben(f"{w}/d", "neu\n"); sh("add", "."); sh("commit", "-qm", "x")
        schreiben(f"{w}/c", "ungesichert\n")  # Arbeitsverzeichnis: bleibt, wie es ist
        alt = (g.PROJEKTE_LISTE[:], dict(e.KONF))
        try:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = [w]
            e.KONF.update(lokal=True, gitlab=False, von="reviewed", bis="claude", zweige={})
            wg = frische_akte("wipdemo", "claude")
            kopf = sh("rev-parse", "claude").strip()
            st = q.BRANCH.seite(wg)[1]
            self.assertEqual(sorted(f["neu"] for f in st["dateien"]), ["a", "b", "d"])
            self.assertFalse(q.abgeben("wipdemo", kopf, st)[0])  # nichts abgehakt
            abhaken(wg, st, "a"); abhaken(wg, st, "b")
            ok, text = q.abgeben("wipdemo", kopf, st)
            self.assertTrue(ok, text)
            self.assertEqual(sh("rev-parse", "reviewed"), sh("rev-parse", "claude~1"))  # von unverändert
            self.assertEqual(sh("show", "reviewed-wip:a"), "2\n")
            self.assertNotIn("b", sh("ls-tree", "--name-only", "reviewed-wip").split())
            self.assertEqual(sh("status", "--porcelain"), " M c\n")
            self.assertEqual(g.statistik(w)["dateien"], 1)
            wagen = q.branch_wagen()
            self.assertTrue(wagen[0]["abgegeben"])
            # kein anderer offener Wagen: der Zug ist abgefahren, der abgegebene fährt aufs Abstellgleis (einmal am Tag)
            zug = lambda: next(x for x in q.alle_wagen() if x["p"] == wg.id)
            x = zug()
            self.assertTrue(x.get("abgestellt") and x.get("abgegeben"))
            self.assertEqual(akte_lesen(wg)["abgestellt"]["grund"], "abgegeben")
            q.ankuppeln(wg)
            self.assertFalse(zug().get("abgestellt"))  # wieder angekuppelt: bleibt heute im Zug
            q.ankuppeln(wg)
            self.assertNotIn("abgehakt", akte_lesen(wg))
            st = q.BRANCH.seite(wg)[1]
            self.assertEqual([f["neu"] for f in st["dateien"]], ["d"])
            abhaken(wg, st, "d")
            ok, text = q.abgeben("wipdemo", kopf, st)  # alles abgegeben: wie fertig
            self.assertTrue(ok, text)
            self.assertEqual(sh("rev-parse", "reviewed"), sh("rev-parse", "claude"))
            self.assertEqual(sh("branch", "--list", "reviewed-wip"), "")
            self.assertEqual(q.branch_wagen()[0]["status"], "fertig")
            # fertig und kein offener Wagen: nach der Abfahrt fährt auch er aufs Abstellgleis (heute schon einmal
            # abgefahren: bleibt; an einem neuen Tag: Grund „fertig“)
            self.assertFalse(zug().get("abgestellt"))
            with akte_bearbeiten(wg) as a:
                a.pop("abgefahren", None)
            x = zug()
            self.assertTrue(x.get("abgestellt") and x["status"] == "fertig" and not x.get("abgegeben"))
            self.assertEqual(akte_lesen(wg)["abgestellt"]["grund"], "fertig")
        finally:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = alt[0]
            e.KONF.clear(); e.KONF.update(alt[1])

    def test_leerer_wagen(self):
        """Ein Projekt ohne Änderungen steht als leerer Wagen da (nur auf dem Abstellgleis), mit repo und branch für die
        Leiste; ein früheres Abstellen in seiner Akte bleibt, bis er wieder Änderungen hat."""
        from merge_train import git as g, einstellungen as e, quellen as q
        w = f"{tempfile.mkdtemp(dir=T)}/leerdemo"
        sh = lambda *a: subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                       capture_output=True, text=True, check=True).stdout
        os.makedirs(w); sh("init", "-q", "-b", "reviewed")
        schreiben(f"{w}/a", "1\n"); sh("add", "."); sh("commit", "-qm", "basis"); sh("branch", "claude")
        alt = (g.PROJEKTE_LISTE[:], dict(e.KONF))
        try:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = [w]
            e.KONF.update(lokal=True, gitlab=False, von="reviewed", bis="claude", zweige={})
            wg = frische_akte("leerdemo", "claude")
            with akte_bearbeiten(wg) as akte:
                akte["abgestellt"] = {"fingerabdruck": "0" * 12, "zeit": "2026-01-01T00:00:00"}
            x = next(x for x in q.alle_wagen() if x["p"] == wg.id)
            self.assertEqual((x["status"], x["zeile2"], x["repo"], x["branch"]), ("leer", "ohne Änderungen", "leerdemo", "claude"))
            self.assertNotIn("abgestellt", x)
            self.assertIn("abgestellt", akte_lesen(wg))
            self.assertNotIn(x, q.offene_wagen())
        finally:
            g.PROJEKTE_LISTE[:] = e.PROJEKTE_LISTE[:] = alt[0]
            e.KONF.clear(); e.KONF.update(alt[1])

    def test_mr_wagen_zaehlt_diff_der_seite(self):
        """Lokales „von“ und MR-Ziel weichen ab: ein Wagen und dieselben Änderungen wie auf der Seite."""
        from unittest.mock import patch
        from merge_train import git as g, einstellungen as e, quellen as q
        w = f"{tempfile.mkdtemp(dir=T)}/zugdemo"
        def sh(*a):
            return subprocess.run(["git", "-C", w, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                  capture_output=True, text=True, check=True).stdout
        os.makedirs(w)
        sh("init", "-q", "-b", "main")
        sh("remote", "add", "origin", "https://gitlab.example/g/zugdemo.git")
        sh("commit", "-qm", "Basis", "--allow-empty")
        sh("switch", "-qc", "reviewed")
        schreiben(f"{w}/reviewed.txt", "schon lokal abgenommen\n")
        sh("add", "."); sh("commit", "-qm", "lokal abgenommen")
        sh("switch", "-qc", "claude")
        schreiben(f"{w}/feature.txt", "neu\n")
        sh("add", "."); sh("commit", "-qm", "neue Änderung")
        mr = mr_akte("g/zugdemo", 1, branch="claude")
        with patch.object(g, "PROJEKTE_LISTE", [w]), patch.dict(e.KONF, lokal=True, gitlab=True, von="reviewed", bis="claude",
                                                              zweige={}), patch.object(q, "mr_liste", return_value=([], None)):
            self.assertEqual(g.statistik(w)["dateien"], 1)
            pfad, struktur = q.BRANCH.seite(mr)
            with open(pfad, encoding="utf-8") as f:
                self.assertIn("2 Commit(s) · 2 Datei(en)", f.read())
            wagen, = q.branch_wagen()
            self.assertEqual((wagen["p"], wagen["quelle"], wagen["dateien"], wagen["plus"], wagen["minus"], wagen["commits"]),
                             (mr.id, "gitlab", len(struktur["dateien"]), 2, 0, 2))
            self.assertEqual(wagen["sha"], struktur["refs"]["head_sha"])
            akte = akte_lesen(mr)
            self.assertEqual(set(akte["gitlab"]), {"host", "projekt", "iid"})
            self.assertNotIn("source_branch", akte["meta"])
            self.assertTrue(akte["meta"]["web_url"].endswith("/merge_requests/1"))

    def test_mr_mit_bericht_faehrt_ohne_mr_liste(self):
        """Ein MR, für den eine Review-JSON angemeldet ist, steht im Zug, auch wenn ich dort nicht Reviewer bin (nicht in
        der MR-Liste); „↻ MRs“ holt ihn mit. Ohne Bericht, mit verschwundener JSON oder gemergt nicht."""
        from unittest.mock import patch
        from merge_train import einstellungen as e, quellen as q
        bericht = f"{tempfile.mkdtemp(dir=T)}/KEY-review-markers.json"
        schreiben(bericht, "{}")
        self.addCleanup(os.remove, bericht)  # sonst führen die Akten in anderen Tests des Zugs mit
        mit = mr_akte("g/bericht", 7, hinweis_dateien=[bericht])
        ohne = mr_akte("g/bericht", 8, branch="anderer")
        weg = mr_akte("g/bericht", 9, branch="weg", hinweis_dateien=[bericht + ".weg"])
        gemergt = mr_akte("g/bericht", 10, branch="gemergt", hinweis_dateien=[bericht], meta={"state": "merged"})
        index = {("g/bericht", i): ("gitlab.example", w) for i, w in ((7, mit), (8, ohne), (9, weg), (10, gemergt))}
        with patch.dict(e.KONF, lokal=False, gitlab=True), patch.object(q, "mr_liste", return_value=([], None)), \
                patch.object(q, "mr_index", return_value=index), patch.object(q, "haupt_klon", return_value=None), \
                patch.object(q, "branch_wagen_fuer", side_effect=lambda w, akte, wurzel, runde, liste: {"p": w.id, "rollen": liste[2]}):
            self.assertEqual(q.branch_wagen(), [{"p": mit.id, "rollen": ("bericht",)}])
            self.assertEqual([mr.iid for mr in q.mrs_nachholen()], [7])

    def test_mr_liste_von_selbst_und_unveraendert(self):
        """MR-Liste von selbst: fällig, wenn älter als mr_liste_minuten (0 = nie, ohne Liste gleich). „↻ MRs“ holt einen
        MR nur neu, wenn updated_at der Liste nicht dem der gemerkten MR-Daten gleicht."""
        from unittest.mock import patch
        from merge_train import einstellungen as e, gitlab as g
        with patch.dict(e.KONF, mr_liste_minuten=5), patch.object(g, "MR_LISTE", f"{T}/gibts-nicht.json"):
            self.assertTrue(g.mr_liste_faellig())
        schreiben(f"{T}/liste.json", "{}")
        jetzt = os.path.getmtime(f"{T}/liste.json")
        with patch.object(g, "MR_LISTE", f"{T}/liste.json"):
            with patch.dict(e.KONF, mr_liste_minuten=5):
                self.assertFalse(g.mr_liste_faellig(jetzt + 299))
                self.assertTrue(g.mr_liste_faellig(jetzt + 300))
            with patch.dict(e.KONF, mr_liste_minuten=0):
                self.assertFalse(g.mr_liste_faellig(jetzt + 9999))
        u = "2026-12-10T10:00:00.000Z"
        self.assertTrue(g.liste_unveraendert({"updated_at": u}, {"details_stand": u}))
        self.assertFalse(g.liste_unveraendert({"updated_at": u}, {"details_stand": "2026-12-09T10:00:00.000Z"}))
        self.assertFalse(g.liste_unveraendert({"updated_at": u}, {"meta": {"updated_at": u}}))  # nur MR-Daten, keine Diskussionen
        self.assertFalse(g.liste_unveraendert({}, {"details_stand": None}))  # alte Liste ohne updated_at

    def test_toml_ohne_tomllib(self):
        from merge_train.einstellungen import _toml_einfach
        d = _toml_einfach('lokal = true\n[zweige.merge-train]\nvon = "reviewed"\n[zweige."a/b"]\nbis = "x"\n[repos]\n"g/p" = "~/k"\n')
        self.assertEqual(d, {"lokal": True, "zweige": {"merge-train": {"von": "reviewed"}, "a/b": {"bis": "x"}}, "repos": {"g/p": "~/k"}})


class BranchZerlegenTest(unittest.TestCase):
    def z(self, name):
        from merge_train.waggon import branch_zerlegen
        r = branch_zerlegen(name)
        return r["art"], r["ticket"], r["kern"]

    def test_gegenproben(self):
        self.assertEqual(self.z("claude"), (None, None, "claude"))
        self.assertEqual(self.z("feature/"), ("feature", None, "feature/"))
        self.assertEqual(self.z("wip_test-stuff"), (None, None, "wip_test-stuff"))
        self.assertEqual(self.z("fix/123-crash"), ("bugfix", "123", "crash"))
        self.assertEqual(self.z("Feature/JIRA-1-x"), ("feature", "JIRA-1", "x"))
        self.assertEqual(self.z("release/1.2"), ("release", None, "1.2"))
        self.assertEqual(self.z("feature/JIRA-1234-fix-login-timeout"), ("feature", "JIRA-1234", "fix-login-timeout"))
        self.assertEqual(self.z("feature/JIRA-7"), ("feature", "JIRA-7", "feature/JIRA-7"))
        self.assertEqual(self.z(""), (None, None, ""))

    def test_laengster_praefix_und_ungueltiges_muster(self):
        from merge_train.einstellungen import KONF, konfig_maengel
        alt = KONF["branch_arten"], KONF["ticket_muster"]
        try:
            KONF["branch_arten"] = {"a": ["x/"], "b": ["x/y/"]}
            KONF["ticket_muster"] = ["[", r"[A-Z]+-\d+"]
            self.assertEqual(self.z("X/y/AB-5_z"), ("b", "AB-5", "z"))
            self.assertEqual(len([m for m in konfig_maengel() if "ticket_muster" in m]), 1)
            KONF["branch_arten"], KONF["ticket_muster"] = "kaputt", 5
            self.assertEqual(self.z("feature/a"), (None, None, "feature/a"))
        finally:
            KONF["branch_arten"], KONF["ticket_muster"] = alt


class TicketSystemTest(unittest.TestCase):
    def test_raten_und_gegenproben(self):
        from merge_train.waggon import ticket_felder, ticket_system_raten
        self.assertEqual(ticket_system_raten("JIRA-1", "github"), "jira")
        self.assertEqual(ticket_system_raten("123", "gitea"), "gitea")
        self.assertEqual(ticket_system_raten("123", None), None)
        self.assertEqual(ticket_system_raten("123", "fremd"), None)
        self.assertEqual(ticket_system_raten("abc", "github"), None)
        w = ticket_felder({"ticket": "123", "remote_art": "gitlab"})
        self.assertEqual((w["ticket_system"], w["ticket_zustand"], w["ticket_url"], w["ticket_titel"]), ("gitlab", None, None, None))
        w = ticket_felder({"ticket": "123", "remote_art": "gitlab", "ticket_system": "git-bug", "ticket_zustand": "zu", "ticket_url": "https://x"})
        self.assertEqual((w["ticket_system"], w["ticket_zustand"], w["ticket_url"]), ("git-bug", "zu", "https://x"))
        self.assertEqual(ticket_felder({"remote_art": "gitlab"}), {"remote_art": "gitlab"})


class WagenOrtTest(unittest.TestCase):
    """ort, ort_pfad, geaendert, neu eines Wagens (zweig.wagen_ort) in einem Temp-Repo mit Worktree."""

    def test_orte_und_arbeitsstand(self):
        from unittest.mock import patch
        from merge_train import git as g, einstellungen as e
        from merge_train.zweig import wagen_ort
        w = os.path.realpath(f"{tempfile.mkdtemp(dir=T)}/ortdemo")
        wt = f"{w}-wt"
        def sh(*a, ordner=w):
            return subprocess.run(["git", "-C", ordner, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                  capture_output=True, text=True, check=True).stdout
        os.makedirs(w)
        sh("init", "-q", "-b", "main")
        sh("commit", "-qm", "Basis", "--allow-empty")
        sh("branch", "nur-lokal")
        sh("branch", "im-worktree")
        sh("worktree", "add", "-q", wt, "im-worktree")
        akte = {}
        g._KLONE.clear()
        with patch.object(g, "PROJEKTE_LISTE", [w]), patch.dict(e.KONF, lokal=True, zweige={}):
            def ort(branch, zwischen=None):
                return wagen_ort(Waggon("ortdemo", branch), akte, {} if zwischen is None else zwischen)
            self.assertEqual(ort("main"), {"ort": "ausgecheckt", "ort_pfad": w, "geaendert": 0, "neu": 0})
            self.assertEqual(ort("nur-lokal"), {"ort": "lokal", "ort_pfad": None, "geaendert": 0, "neu": 0})
            self.assertEqual(ort("gibt-es-nicht")["ort"], "fern")
            self.assertEqual(ort("im-worktree"), {"ort": "ausgecheckt", "ort_pfad": os.path.realpath(wt), "geaendert": 0, "neu": 0})
            schreiben(f"{w}/neu.txt", "x\n")
            schreiben(f"{w}/a.txt", "x\n")
            sh("add", "a.txt")
            schreiben(f"{wt}/b.txt", "x\n")
            zwischen = {}
            self.assertEqual((ort("main", zwischen)["geaendert"], ort("main", zwischen)["neu"]), (1, 1))
            self.assertEqual((ort("im-worktree")["geaendert"], ort("im-worktree")["neu"]), (0, 1))
            self.assertEqual(ort("nur-lokal")["neu"], 0)  # Arbeitsstand nur beim ausgecheckten
            self.assertEqual(list(zwischen["status"]), [w])  # je Klon einmal gelesen
            # der Arbeitsstand zählt nicht in den Fingerabdruck
            from merge_train.quellen import branch_fingerabdruck
            zahlen = {"sha": "abc", "plus": 1, "minus": 2, "dateien": 3}
            self.assertEqual(branch_fingerabdruck({}, zahlen, False), branch_fingerabdruck({}, dict(zahlen), False))
        # kein Klon: fern, kein Absturz
        g._KLONE.clear()
        with patch.object(g, "PROJEKTE_LISTE", []), patch.dict(e.KONF, lokal=True, zweige={}):
            self.assertEqual(wagen_ort(Waggon("kein/klon", "x"), {}, {})["ort"], "fern")


class RemoteZerlegenTest(unittest.TestCase):
    def r(self, url, branch="feature/x", gitlab=False):
        from merge_train.waggon import remote_zerlegen
        return remote_zerlegen(url, branch, gitlab)

    def test_gegenproben(self):
        r = self.r("git@gitlab.firma.de:team/backend.git")
        self.assertEqual((r["remote_art"], r["remote_url"], r["remote_name"]),
                         ("gitlab", "https://gitlab.firma.de/team/backend/-/tree/feature/x", "gitlab.firma.de/team/backend"))
        r = self.r("https://github.com/myricaulus/merge-train.git", "a b")
        self.assertEqual((r["remote_art"], r["remote_url"]), ("github", "https://github.com/myricaulus/merge-train/tree/a%20b"))
        r = self.r("ssh://git@git.myrspace.de:2222/m/x.git")
        self.assertEqual((r["remote_art"], r["remote_url"]), ("fremd", "https://git.myrspace.de/m/x"))
        self.assertEqual(self.r("", "x"), {"remote_art": None, "remote_url": None, "remote_name": None})
        self.assertEqual(self.r("kaputt")["remote_art"], None)
        self.assertEqual(self.r("http://gitea.lan:3000/a/b")["remote_url"], "http://gitea.lan:3000/a/b/src/branch/feature/x")
        self.assertEqual(self.r("git@irgendwo.de:a/b.git", gitlab=True)["remote_art"], "gitlab")
        self.assertEqual(self.r("https://h.de/a/../b")["remote_art"], None)

    def test_zugangsdaten_und_einstellung(self):
        from merge_train.einstellungen import KONF, konfig_maengel
        for url in ("https://u:geheim@github.com/a/b", "https://u:ge@heim@github.com/a/b.git"):
            self.assertNotIn("geheim", str(self.r(url)))
            self.assertEqual(self.r(url)["remote_art"], "github")
        alt = KONF["remote_arten"]
        try:
            KONF["remote_arten"] = {"gitea": ["git.myrspace.de"], "github": "kaputt"}
            self.assertEqual(self.r("ssh://git@git.myrspace.de:2222/m/x.git")["remote_art"], "gitea")
            self.assertEqual(len([m for m in konfig_maengel() if "remote_arten" in m]), 1)
            KONF["remote_arten"] = 5
            self.assertEqual(self.r("git@gitlab.x:a/b")["remote_art"], "fremd")
        finally:
            KONF["remote_arten"] = alt


class KlonSuchenTest(unittest.TestCase):
    """klon_ordner: <ordner>/<projekt> zählt nur, wenn origin auf genau dieses Repo zeigt."""
    def test_finden(self):
        from merge_train import git
        from merge_train.einstellungen import KONF
        d = tempfile.mkdtemp(dir=T)
        for name, url in (("metrics-client", "git@gitlab.example:Gruppe/Metrics-Client.git"),
                          ("fremd", "git@gitlab.example:andere/fremd.git")):
            subprocess.run(["git", "init", "-q", f"{d}/{name}"], check=True)
            subprocess.run(["git", "-C", f"{d}/{name}", "remote", "add", "origin", url], check=True)
        alt = KONF["klon_ordner"]
        try:
            KONF["klon_ordner"] = d  # ein Eintrag statt Liste geht auch
            self.assertEqual(git.klon_ordner_suchen("gruppe/metrics-client"), [f"{d}/metrics-client"])
            self.assertEqual(git.klon_ordner_suchen("gruppe/fremd"), [])  # gleicher Name, anderes Projekt
            self.assertEqual(git.klon_ordner_suchen("gruppe/gibts-nicht"), [])
            self.assertIn(os.path.realpath(f"{d}/metrics-client"), git.repo_klone("gruppe/metrics-client"))
        finally:
            KONF["klon_ordner"] = alt


class TestMdDiff(unittest.TestCase):
    """Rich-Diff für Markdown (RD1): md_diff_html vergleicht erst den Quelltext (Blöcke, dann Wörter) und rendert
    erst danach – gelöschter Text rot durchgestrichen, neuer Text grün unterlegt. A1–A10 der Abnahmetests; die
    Vergleiche sind auf Teilstrings/Struktur, nicht auf das ganze HTML."""

    @staticmethod
    def privatbereich(h):
        return any("\ue000" <= c <= "\ue003" for c in h)

    def test_a1_wort_geaendert(self):
        h = md_diff_html("Der Hund schläft.\n", "Der Kater schläft.\n")
        self.assertEqual(h.count("<p"), 1)
        self.assertIn('<del class="md">Hund</del>', h)
        self.assertIn('<ins class="md">Kater</ins>', h)
        self.assertIn("Der ", h.split("<del")[0])  # „Der“ steht außerhalb von del/ins …
        self.assertIn(" schläft.", h.split("</ins>")[1])  # … und „schläft.“ auch

    def test_a2_absatz_neu(self):
        h = md_diff_html("# T\n\nA\n", "# T\n\nA\n\nB\n")
        self.assertIn('<div class="md-dazu"', h)
        self.assertIn("<p>B</p>", h)
        self.assertIn("<h1", h)
        self.assertNotIn("<del", h)  # Überschrift und A ohne Markierung
        self.assertNotIn("<ins", h)

    def test_a3_absatz_geloescht(self):
        h = md_diff_html("# T\n\nA\n\nB\n", "# T\n\nA\n")
        self.assertIn('<div class="md-weg"', h)
        self.assertIn("<p>B</p>", h)
        self.assertNotIn("md-dazu", h)

    def test_a4_formatierung_im_geaenderten_satz_bleibt(self):
        # Die Illustration des AC (<strong> umschließt <ins>sehr</ins> und wichtig) wäre nur mit Worttokenisierung
        # über Interpunktion erreichbar – die bricht A5 (das href würde „ab.md“). Gemischt wird über \S+|\s+,
        # darum trägt hier del/ins das gerenderte <strong> je Fassung: die Invarianten gelten trotzdem.
        h = md_diff_html("Das ist **wichtig** hier.\n", "Das ist **sehr wichtig** hier.\n")
        self.assertNotIn("**", h)  # keine rohen Marker
        self.assertFalse(self.privatbereich(h))  # keine Privatbereich-Zeichen
        self.assertIn("<strong>", h)  # die Formatierung bleibt
        self.assertIn("<del", h)
        self.assertIn("<ins", h)

    def test_a5_link_ziel_geaendert(self):
        h = md_diff_html("[Doku](a.md)\n", "[Doku](b.md)\n")
        self.assertIn('href="b.md"', h)
        self.assertNotIn("%EE%80", h)  # keine Marker in Attributen (auch nicht prozentkodiert)
        self.assertFalse(self.privatbereich(h))
        self.assertTrue("<del" in h or "md-weg" in h)  # die Änderung ist sichtbar

    def test_a6_rohes_html_bleibt_text(self):
        h = md_diff_html("x\n", "x\n\n<script>alert(1)</script>\n<img src=x onerror=alert(1)>\n")
        self.assertNotIn("<script", h)
        self.assertNotIn("<img", h)
        self.assertIn("&lt;script&gt;", h)

    def test_a7_gefaehrlicher_link(self):
        h = md_diff_html("x\n", "[x](javascript:alert(1))\n")
        self.assertNotIn('href="javascript:', h)

    def test_a8_bild_wird_als_link_gezeigt(self):
        h = md_diff_html("x\n", "![Logo](https://example.org/a.png)\n")
        self.assertNotIn("<img", h)  # weder extern (Tracking) noch relativ geladen
        self.assertIn("🖼 Logo", h)

    def test_a9_codeblock_mit_sprache(self):
        h = md_diff_html("```python\nx = 1\n```\n", "```python\nx = 2\n```\n")
        self.assertIn("<pre", h)
        self.assertFalse(self.privatbereich(h))  # im Code zeilenweise markiert, nie über die Zeichen
        ins, weg = re.search(r"<ins>(.*?)</ins>", h, re.S), re.search(r"<del>(.*?)</del>", h, re.S)
        self.assertTrue(ins and "2" in re.sub(r"<[^>]+>", "", ins.group(1)))
        self.assertTrue(weg and "1" in re.sub(r"<[^>]+>", "", weg.group(1)))
        if PYGMENTS:
            self.assertRegex(h, r'<span class="[a-z]+">')  # Syntaxklassen aus syntax.py

    def test_a10_tabelle_und_liste(self):
        h = md_diff_html("T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", "T\n\n| a | b |\n|---|---|\n| 1 | 3 |\n")
        self.assertEqual(h.count("<table"), 1)  # nicht verdoppelt
        self.assertIn("<del", h)
        self.assertIn("<ins", h)
        h = md_diff_html("- a\n- b\n", "- a\n- c\n")
        self.assertEqual(h.count("<ul"), 1)
        self.assertIn("<del", h)
        self.assertIn("<ins", h)
        # data-a/data-b: erste Zeile des Blocks (hier Zeile 5), 1-basiert
        h = md_diff_html("a\nb\nc\nd\n# Ü\n", "a\nb\nc\nd\n# Ü ergänzt\n")
        self.assertIn('data-a="5"', h)
        self.assertIn('data-b="5"', h)

    def test_replace_mit_einzelnem_block(self):
        """Ein Replace-Lauf mit ungleicher Länge (hier: zwei alte Blöcke gegen einen neuen): der einzelne Block
        trägt seinen eigenen Rahmen – gelöschter rot (md-weg), neuer grün (md-dazu), nicht umgekehrt."""
        h = md_diff_html("Eins\n\nZwo\n", "Eins ergänzt\n")
        self.assertIn('<div class="md-weg"', h)
        self.assertIn("<p>Zwo</p>", h)
        self.assertNotIn("md-dazu", h)
        h = md_diff_html("Eins\n", "Eins ergänzt\n\nZwo\n")
        self.assertIn('<div class="md-dazu"', h)
        self.assertIn("<p>Zwo</p>", h)
        self.assertNotIn("md-weg", h)

    def test_md_rendern(self):
        self.assertIn("<h1", md_rendern("# x\n"))
        self.assertEqual(md_rendern(""), "")

    def test_vorschau_von_neu_geloescht_zu_gross(self):
        """diff_html.md_vorschau: neue Datei ganz ohne Markierung (grüner Rand kommt aus dem CSS), gelöschte ganz
        alte Fassung, Datei über ZU_GROSS nur mit Hinweis (der Quelltext ist dann vorgewählt)."""
        d = {"binaer": False, "hunks": [{"z": []}], "status": "neu", "alt": "", "neu": "doku.md"}
        h = md_vorschau(d, "", "# Hey\n")
        self.assertIn("md-vorschau md-neu", h)
        self.assertIn("<h1", h)
        self.assertNotIn("md-dazu", h)
        d = {"binaer": False, "hunks": [{"z": []}], "status": "gelöscht", "alt": "doku.md", "neu": "doku.md"}
        h = md_vorschau(d, "# Hey\n", "")
        self.assertIn("md-geloescht", h)
        self.assertIn("<h1", h)
        d = {"binaer": False, "hunks": [{"z": []}], "status": "geändert", "alt": "doku.md", "neu": "doku.md"}
        h = md_vorschau(d, "x" * (ZU_GROSS + 1), "x" * (ZU_GROSS + 1))
        self.assertIn("md-zu-gross", h)
        self.assertIn("zu groß für die Vorschau", h)


class Zugeklappt(unittest.TestCase):
    """Die Regel „zugeklappt“ (spaeter_grund): großer oder generierter Diff – und jeder Globs aus
    „spaeter_globs“ – steht in der Liste, der Inhalt wartet auf „Diff laden“. dateien_html rendert nur so viele
    Dateien, wie seite_bauen vorbereitet hat (ERSTE_DATEIEN), den Rest liefert rest_daten nach."""
    def setUp(self):
        from merge_train.einstellungen import KONF
        self.konf = KONF
        self.globs = KONF["spaeter_globs"]
        KONF["spaeter_globs"] = ["*.gen.cs"]
    def tearDown(self):
        self.konf["spaeter_globs"] = self.globs
    @staticmethod
    def datei(neu, zeilen=2):
        return {"alt": neu, "neu": neu, "status": "geändert", "plus": zeilen, "minus": 0, "binaer": False,
                "hunks": [{"a": 1, "b": 1, "z": [(" ", "zeile")] * zeilen}]}
    def test_glob(self):
        self.assertIn("*.gen.cs", spaeter_grund(self.datei("src/x.gen.cs")) or "")
        self.assertIsNone(spaeter_grund(self.datei("src/x.cs")))
        umbenannt = self.datei("src/y.cs")  # Umbenennung: auch der alte Pfad zählt
        umbenannt["alt"] = "src/y.gen.cs"
        self.assertIn("*.gen.cs", spaeter_grund(umbenannt) or "")
    def test_gross_und_generiert(self):
        self.assertIn("großer Diff", spaeter_grund(self.datei("g.txt", zeilen=3001)) or "")
        self.assertIsNone(spaeter_grund(self.datei("g.txt")))
        self.assertEqual(spaeter_grund(self.datei("M.x.Designer.cs")), "generierte Datei")
        leer = self.datei("leer.txt")
        leer["hunks"] = []
        self.assertIsNone(spaeter_grund(leer))
    def test_dateien_html_stutzt_auf_texte(self):
        dateien = []
        for i in range(5):
            d = self.datei(f"d{i}.txt")
            d["hunks"] = []
            dateien.append(d)
        for n in (2, 5):
            h = dateien_html(dateien, [("a", "b")] * n)
            self.assertEqual(h.count('<details open class="datei'), n)


class TotFindenTest(unittest.TestCase):
    """QR8: Toter Code finden – künstlich Totes wird gefunden, Einstiegspunkte nicht; --diff meldet nur Berührtes."""

    def baum(self, ort):
        """Kleiner Baum: a.js stellt App.toter bereit (niemand liest es) und hat eine tote und eine lebende JS-Funktion;
        modul.py eine tote und eine lebende Python-Funktion (tests/benutzer.py nutzt die lebende); plugins/eig einen
        toten Helfer und einen @route-Einstiegspunkt (Routen-Tabelle); plugins/eig/tests/test_einheiten.py eine
        Testklasse mit test_-Methode (unittest-Einstiegspunkte) und eine tote Helferfunktion."""
        def schreib(rel, text):
            os.makedirs(os.path.dirname(os.path.join(ort, rel)), exist_ok=True)
            open(os.path.join(ort, rel), "w", encoding="utf-8").write(text)
        schreib("src/merge_train/web.py", 'JS_DATEIEN = ["a.js"]\nJS_START_DATEIEN = []\n')
        schreib("src/merge_train/web/a.js",
                "// Braucht von App: –\n// Stellt bereit: toter\nApp.toter = 42;\n"
                "function toteJsFunktion() {}\n"
                "function lebendeJsFunktion() { return 1; }\n"
                "lebendeJsFunktion();\n")
        schreib("src/merge_train/modul.py",
                "def tote_python_funktion():\n    pass\n\n\ndef lebende_python_funktion():\n    pass\n")
        schreib("src/merge_train/plugins/eig/__init__.py",
                "def toter_plugin_helfer():\n    pass\n\n\n"
                '@route("GET", "/eig")\ndef eigene_route(anfrage):\n    return None\n')
        schreib("src/merge_train/plugins/eig/tests/test_einheiten.py",
                "import unittest\n\n\nclass BeispielTests(unittest.TestCase):\n"
                "    def test_einen(self):\n        pass\n\n\ndef toter_helfer():\n    pass\n")
        schreib("tests/benutzer.py", "from merge_train.modul import lebende_python_funktion\n")

    def test_tote_definitionen_und_einstiegspunkte(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            gefunden = {(rel, name) for rel, _z, name, _m in tot_finden.finden(tmp)}
            self.assertIn(("src/merge_train/modul.py", "tote_python_funktion"), gefunden)
            self.assertIn(("src/merge_train/plugins/eig/__init__.py", "toter_plugin_helfer"), gefunden)
            self.assertNotIn(("src/merge_train/modul.py", "lebende_python_funktion"), gefunden)
            self.assertNotIn(("src/merge_train/plugins/eig/__init__.py", "eigene_route"), gefunden)  # @route: Tabelle
            # Testdatei: unittest findet Klasse und test_-Methode beim Namen; ein toter Helfer bleibt tot
            test_datei = "src/merge_train/plugins/eig/tests/test_einheiten.py"
            self.assertNotIn((test_datei, "BeispielTests"), gefunden)
            self.assertNotIn((test_datei, "test_einen"), gefunden)
            self.assertIn((test_datei, "toter_helfer"), gefunden)

    def test_ignoriertes_zaehlt_nicht(self):
        """Ein Ordner, den git ausschließt (.git/info/exclude, etwa ein lokaler Plugin-Rest), ist kein Code: seine
        Definitionen werden nicht gemeldet."""
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            with open(f"{tmp}/.git/info/exclude", "a", encoding="utf-8") as f:
                f.write("/src/merge_train/plugins/eig/\n")
            gefunden = {(rel, name) for rel, _z, name, _m in tot_finden.finden(tmp)}
            self.assertNotIn(("src/merge_train/plugins/eig/__init__.py", "toter_plugin_helfer"), gefunden)
            self.assertIn(("src/merge_train/modul.py", "tote_python_funktion"), gefunden)

    def test_toter_app_name_und_js_funktion(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            befunde, hinweise, _zahlen = app_pruefen.pruefe(tmp)
            self.assertEqual(befunde, [])
            texte = " ".join(m for _d, _n, m in hinweise)
            self.assertIn("App.toter", texte)
            self.assertIn("toteJsFunktion", texte)
            self.assertNotIn("lebendeJsFunktion", texte)

    def test_diff_nur_was_beruehrt(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            g = lambda *a: subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                          capture_output=True, text=True, check=True)
            g("init", "-q", "-b", "main"); g("add", "-A"); g("commit", "-qm", "A")
            with open(f"{tmp}/src/merge_train/modul.py", "a", encoding="utf-8") as f:
                f.write("\n\ndef neu_dazu():\n    pass\n")
            g("add", "-A"); g("commit", "-qm", "B")
            # B berührt nur modul.py: die tote Funktion darin wird gemeldet, die im unberührten Plugin-Ordner nicht;
            # die JS-Funde gehören zu app_pruefen: a.js ist unberührt → kein Hinweis.
            gefunden = {(rel, name) for rel, _z, name, _m in tot_finden.finden(tmp, diff="HEAD")}
            self.assertIn(("src/merge_train/modul.py", "tote_python_funktion"), gefunden)
            self.assertNotIn(("src/merge_train/plugins/eig/__init__.py", "toter_plugin_helfer"), gefunden)
            self.assertEqual(app_pruefen.pruefe(tmp, diff="HEAD")[1], [])
            # C berührt nur docs (nicht im Korpus): der Helfer ist weiter tot, aber sein Name steht in einer
            # geänderten Zeile → über den Namen-Pfad gemeldet; modul.py ist in C unberührt → nicht gemeldet.
            os.makedirs(f"{tmp}/docs")
            open(f"{tmp}/docs/notiz.md", "w", encoding="utf-8").write("Vielleicht löschen: toter_plugin_helfer?\n")
            g("add", "-A"); g("commit", "-qm", "C")
            gefunden = {(rel, name) for rel, _z, name, _m in tot_finden.finden(tmp, diff="HEAD")}
            self.assertIn(("src/merge_train/plugins/eig/__init__.py", "toter_plugin_helfer"), gefunden)
            self.assertNotIn(("src/merge_train/modul.py", "tote_python_funktion"), gefunden)


class DublettenTest(unittest.TestCase):
    """QR9: Dubletten finden – eine kopierte Funktion (andere Variablennamen) wird gefunden, eine andere nicht;
    --diff meldet nur Paare, deren eine Seite in den Commit-Zeilen liegt."""

    KOPIE = """\
def kopiert_{name}(erpis, balg):
    erpis = erpis + balg * 2
    balg = balg - erpis
    if erpis > balg:
        for i in range(erpis):
            balg = balg + i * 3
        erpis = erpis - 1
    else:
        while balg > 0:
            balg = balg // 2
            erpis = erpis + balg
    return erpis, balg
"""
    ANDERS = """\
def anders(zorn, grombeut):
    ergebnis = []
    for schritt in range(zorn):
        if schritt % 2 == 0:
            ergebnis.append(schritt * grombeut)
        else:
            ergebnis = ergebnis + [schritt]
    try:
        return sum(ergebnis)
    except TypeError:
        return 0
"""

    def baum(self, ort):
        """a.py: kopiert_eins und anders; b.py: kopiert_zwei – dieselbe Funktion mit anderen Variablen."""
        os.makedirs(f"{ort}/src/merge_train", exist_ok=True)
        open(f"{ort}/src/merge_train/a.py", "w", encoding="utf-8").write(
            self.KOPIE.format(name="eins") + "\n\n" + self.ANDERS)
        open(f"{ort}/src/merge_train/b.py", "w", encoding="utf-8").write(
            self.KOPIE.format(name="zwei").replace("erpis", "zorn").replace("balg", "grombeut"))

    def test_kopiert_und_anders(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            paar = dubletten.finden(tmp)
            self.assertEqual(len(paar), 1)  # nur eins ↔ zwei; anders passt in keiner Richtung
            rel_a, z_a, e_a, rel_b, z_b, e_b, n = paar[0]
            self.assertEqual((rel_a, rel_b), ("src/merge_train/a.py", "src/merge_train/b.py"))
            self.assertGreaterEqual(n, 40)  # die ganze Funktion, nicht nur ein Fenster
            self.assertEqual((z_a, e_a), (1, 12))  # die Zeilen der Funktion in a.py
            self.assertEqual((z_b, e_b), (1, 12))

    def test_diff_nur_commit_zeilen(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.baum(tmp)
            g = lambda *a: subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                          capture_output=True, text=True, check=True)
            g("init", "-q", "-b", "main"); g("add", "-A"); g("commit", "-qm", "A")
            # B: Kommentarzeile mitten in kopiert_zwei → das Paar hat eine Seite in den Commit-Zeilen
            pfad = f"{tmp}/src/merge_train/b.py"
            text = open(pfad, encoding="utf-8").read()
            open(pfad, "w", encoding="utf-8").write(
                text.replace("    if zorn > grombeut:", "    # geaendert\n    if zorn > grombeut:"))
            g("add", "-A"); g("commit", "-qm", "B")
            self.assertEqual(len(dubletten.finden(tmp, diff="HEAD")), 1)
            # C: Änderung weit draussen in anders → keine Seite des Paares liegt in den Commit-Zeilen
            pfad_a = f"{tmp}/src/merge_train/a.py"
            text = open(pfad_a, encoding="utf-8").read()
            open(pfad_a, "w", encoding="utf-8").write(text.replace("    try:", "    meldung = 1\n    try:"))
            g("add", "-A"); g("commit", "-qm", "C")
            self.assertEqual(dubletten.finden(tmp, diff="HEAD"), [])
            self.assertEqual(len(dubletten.finden(tmp)), 1)  # ohne --diff bleibt das Paar bestehen


class StandBauenTest(unittest.TestCase):
    """QR11: einen Ordner als Stand bauen – src/ und bauen werden in den Temp-Ordner kopiert und dort
    gebaut; der Ordner selbst bleibt unverändert (perf/vergleich.py HEAD . darf den Arbeitsstand nicht anfassen)."""

    def test_quelle_bleibt_unverandert(self):
        wurzel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with tempfile.TemporaryDirectory() as tmp:
            quelle = os.path.join(tmp, "quelle")
            os.makedirs(os.path.join(quelle, "src"))
            open(os.path.join(quelle, "src", "hallo.py"), "w", encoding="utf-8").write("x = 1\n")
            shutil.copy(os.path.join(wurzel, "bauen"), quelle)
            snapshot = lambda: sorted((p, os.path.getmtime(os.path.join(quelle, p)), os.path.getsize(os.path.join(quelle, p)))
                                      for p in ("src/hallo.py", "bauen"))
            vor = snapshot()
            ziel = seiten_vergleich.bauen(os.path.join(tmp, "temp"), None, "neu", quelle=quelle)
            self.assertTrue(os.path.isfile(os.path.join(ziel, "merge-train")))  # gebaut wurde im Temp-Ordner
            self.assertEqual(snapshot(), vor)  # die Quelle hat nichts verändert
            self.assertEqual(sorted(os.listdir(quelle)), ["bauen", "src"])  # dort wurde nichts geschrieben


class MrListeFehlerTest(unittest.TestCase):
    """Der Takt der MR-Liste läuft alle paar Minuten: derselbe Fehler (etwa „glab nicht gefunden“) wird nur einmal
    geloggt, ein anderer Fehler oder einer nach Erfolg sofort wieder."""

    def test_gleicher_fehler_nur_einmal(self):
        import merge_train.server as server
        server._MR_FEHLER[0] = None
        try:
            with contextlib.redirect_stderr(io.StringIO()) as fout:
                self.assertTrue(server.mr_fehler_zeigen(RuntimeError("glab nicht gefunden (glab)")))
                self.assertFalse(server.mr_fehler_zeigen(RuntimeError("glab nicht gefunden (glab)")))
                self.assertTrue(server.mr_fehler_zeigen(RuntimeError("Zeitüberschreitung")))
            self.assertEqual(len(fout.getvalue().strip().splitlines()), 2)  # der erste und der andere, nicht der gleiche
        finally:
            server._MR_FEHLER[0] = None


class LogPruefenTest(unittest.TestCase):
    """LS1: der Checker für die Server-Logs der Tests (werkzeug/log_pruefen.py): erkennt Wiederholung trotz
    unterschiedlicher Zeitstempel, erkennt Tracebacks, lässt Erwartetes durch."""

    def test_wiederholung_trotz_unterschiedlicher_zeitstempel(self):
        zeile = "merge-train: MR-Liste nicht geholt: glab nicht gefunden (glab)"
        zwei = f"12:00:01 {zeile}\n12:00:31 {zeile}\n"
        self.assertEqual(log_pruefen.log_pruefen(zwei), [])  # höchstens zweimal ist erlaubt
        funde = log_pruefen.log_pruefen(zwei + f"12:01:01 {zeile}\n")
        self.assertEqual(len(funde), 1)
        self.assertIn("3× dieselbe Zeile", funde[0])

    def test_traceback(self):
        text = 'Traceback (most recent call last):\n  File "x.py", line 1, in y\nBrokenPipeError: kaputt\n'
        funde = log_pruefen.log_pruefen(text)
        self.assertEqual(len(funde), 1)
        self.assertIn("Traceback", funde[0])
        self.assertEqual(log_pruefen.log_pruefen(text, erwartet=(r"Traceback",)), [])  # ausdrücklich erwartet

    def test_erwartetes_geht_durch(self):
        text = "\n".join(f"13:{i:02}:00 merge-train: horcht" for i in (0, 30, 61))
        self.assertTrue(log_pruefen.log_pruefen(text))  # dreimal dieselbe Zeile
        self.assertEqual(log_pruefen.log_pruefen(text, erwartet=(r"horcht",)), [])

    def test_obergrenze(self):
        alt = log_pruefen.OBERGRENZE_ZEILEN
        try:
            log_pruefen.OBERGRENZE_ZEILEN = 3
            self.assertTrue(log_pruefen.log_pruefen("erste\nzweite\ndritte\ndritte\n"))  # 4 Zeilen > 3
            self.assertEqual(log_pruefen.log_pruefen("erste\nzweite\ndritte\n"), [])
        finally:
            log_pruefen.OBERGRENZE_ZEILEN = alt


class SchalterTest(unittest.TestCase):
    """GitLab braucht seinen Befehl (glab): ohne ihn ist jeder Abruf ein Fehlschlag – der Takt der MR-Liste würde
    jeden Lauf denselben Fehler ins Log schreiben. LOKAL (Schalter) braucht keinen Befehl."""

    def test_gitlab_an_nur_mit_glab(self):
        from merge_train.einstellungen import KONF
        from merge_train.quellen import LOKAL
        from merge_train.schicht_gitlab import GITLAB  # GL2: GitLab ist eine Kern-Schicht, kein Schalter mehr
        pfad = os.environ.get("PATH", "")
        mit = tempfile.mkdtemp(prefix="schalter-")
        ohne = tempfile.mkdtemp(prefix="schalter-ohne-")  # leer: kein glab darin
        alt_glab, alt_lokal = KONF["gitlab"], KONF["lokal"]
        try:
            KONF["gitlab"] = True
            os.environ["PATH"] = ohne
            self.assertFalse(GITLAB.an())  # Einstellung an, Befehl fehlt
            open(f"{mit}/glab", "w").write("#!/bin/sh\n")
            os.chmod(f"{mit}/glab", 0o755)
            os.environ["PATH"] = mit
            self.assertTrue(GITLAB.an())  # Befehl da
            KONF["gitlab"] = False
            self.assertFalse(GITLAB.an())  # Einstellung aus reicht, auch mit Befehl
            KONF["lokal"] = True
            os.environ["PATH"] = ohne
            self.assertTrue(LOKAL.an())  # ohne befehl: nur die Einstellung zählt
        finally:
            os.environ["PATH"] = pfad
            KONF["gitlab"], KONF["lokal"] = alt_glab, alt_lokal
            shutil.rmtree(mit)
            shutil.rmtree(ohne)


if __name__ == "__main__":
    unittest.main(verbosity=1)
