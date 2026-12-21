#!/usr/bin/env python3
"""Einzeltests des Plugins herdr, ohne Server, gegen src/: Kennungen der Terminal-Waggons, der Wagenzug aus einer
hc-Liste (offen/leer/fehlt, fassung), die Seite (Arbeitsverzeichnis gegen HEAD) und veraltet.

Aufruf:  python3 src/merge_train/plugins/herdr/tests/test_einheiten.py [Klasse …]   (./testen ruft es selbst)"""
import os, sys, tempfile, unittest

T = tempfile.mkdtemp(prefix="merge-train-herdr-einheiten-")
open(f"{T}/config.toml", "w").write(f'projekte = "{T}/projekte"\nplugins = ["herdr"]\n')
os.makedirs(f"{T}/projekte")
os.environ.update(MERGE_TRAIN_CONFIG=f"{T}/config.toml", XDG_CACHE_HOME=f"{T}/cache", XDG_DATA_HOME=f"{T}/data",
                  XDG_CONFIG_HOME=f"{T}/config", TODO_DIR=f"{T}/todo")  # nie die Einstellung oder Daten des Nutzers
os.environ.pop("MERGE_TRAIN_INSTANZ", None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))

from merge_train import plugins  # noqa: E402,F401  (lädt herdr aus der Einstellung)
from merge_train.akte import akte_lesen  # noqa: E402
from merge_train.git import arbeitsstand, git  # noqa: E402
from merge_train.plugins.herdr import ART, QUELLE, wagen_liste  # noqa: E402
from merge_train.plugins.herdr import herdr  # noqa: E402
from merge_train.waggon import Fehler  # noqa: E402


def repo_anlegen(aendern=True, untracked=False):
    """Ein frisches Test-Repo mit einem Commit; aendern: eine geänderte Datei, untracked: eine neue Datei."""
    wurzel = tempfile.mkdtemp(prefix="repo-", dir=T)
    git(wurzel, "init", "-q")
    open(f"{wurzel}/datei.txt", "w").write("eins\n")
    git(wurzel, "add", "datei.txt")
    git(wurzel, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "erster")
    if aendern:
        open(f"{wurzel}/datei.txt", "a").write("zwei\n")
    if untracked:
        open(f"{wurzel}/neu.txt", "w").write("drei\n")
    return wurzel


class Listen(unittest.TestCase):
    """Die Liste der Terminals: merken/terminal_von gegen eine gepufferte hc-Liste."""

    def setUp(self):
        self.echt = herdr.jetzt
        herdr.jetzt = lambda: [{"address": "t9", "cwd": "/irgendwo", "agent": "claude", "state": "live",
                                "status": "working", "turn": 3}]

    def tearDown(self):
        herdr.jetzt = self.echt

    def test_terminal_von(self):
        self.assertEqual(herdr.terminal_von("t9")["agent"], "claude")
        self.assertIsNone(herdr.terminal_von("t42"))

    def test_merken_und_nr(self):
        nr = herdr.liste_nr()
        herdr.merken([{"address": "t9"}, {"address": "t3"}])
        self.assertEqual(herdr.liste_nr(), nr + 1)
        herdr.merken([{"address": "t9"}, {"address": "t3"}])  # dieselbe Liste: keine neue Nummer
        self.assertEqual(herdr.liste_nr(), nr + 1)


class Art(unittest.TestCase):
    """Die Kennung „herdr:<adresse>“: Waggon, URL, Muster."""

    def test_waggon(self):
        w = ART.waggon("t9")
        self.assertEqual(w.kennung, "herdr:t9")
        self.assertEqual(w.name, "t9")
        self.assertEqual(w.url, "/herdr/t9")

    def test_muster(self):
        for schlecht in ("t 9", "..", "a..b", ""):
            with self.assertRaises(Fehler, msg=repr(schlecht)):
                ART.waggon(schlecht)
        for gut in ("t3", "t1k", "t-2_x", "a.b"):
            ART.waggon(gut)  # darf durchgehen

    def test_faden_schluessel(self):
        """Fäden hängen am Terminal, nicht am Branch: der Schlüssel für Gespräch und „An Agent senden“ ist
        die Adresse – ohne diese Methode lief jeder Fäden-Aufruf auf einen AttributeError."""
        self.assertEqual(QUELLE.branch(ART.waggon("t9")), "t9")


class Wagen(unittest.TestCase):
    """Der Wagenzug aus einer hc-Liste: offen/leer/fehlt, Zahlen, fassung."""

    def setUp(self):
        self.echt = herdr.jetzt

    def tearDown(self):
        herdr.jetzt = self.echt

    def terminal(self, adresse, cwd, **mehr):
        herdr.jetzt = lambda: [dict({"address": adresse, "cwd": cwd, "agent": "", "state": "live",
                                     "status": None, "turn": None}, **mehr)]

    def test_offen(self):
        self.terminal("t9", repo_anlegen(aendern=True, untracked=True))
        w = wagen_liste()[0]
        self.assertEqual(w["p"], "herdr:t9")
        self.assertEqual(w["status"], "offen")
        self.assertGreaterEqual(w["plus"], 1)
        self.assertEqual(w["dateien"], 2)  # die geänderte und die neue Datei
        self.assertTrue(w["fassung"])

    def test_leer(self):
        self.terminal("t9", repo_anlegen(aendern=False))
        w = wagen_liste()[0]
        self.assertEqual(w["status"], "leer")
        self.assertEqual((w["plus"], w["minus"], w["dateien"]), (0, 0, 0))

    def test_nur_untracked_zaehlt_dateien(self):
        """Neue (nie committete) Datei: kein Zeilenunterschied, aber ein Dateifund – die Zeile 2 nennt die Dateien."""
        self.terminal("t9", repo_anlegen(aendern=False, untracked=True))
        w = wagen_liste()[0]
        self.assertEqual((w["plus"], w["minus"], w["dateien"]), (0, 0, 1))
        self.assertEqual(w["zeile2"], "1 Datei(en)")
        self.assertEqual(w["status"], "offen")

    def test_kein_repo(self):
        self.terminal("t9", T)  # kein Git-Repo
        w = wagen_liste()[0]
        self.assertEqual(w["status"], "fehlt")
        self.assertEqual(w["marke"], "⚠ kein Repo")

    def test_zustand_als_marke(self):
        self.terminal("t9", repo_anlegen(aendern=False), status="working", agent="claude")
        w = wagen_liste()[0]
        self.assertEqual(w["marke"], "⚙ arbeitet")
        self.assertIn("claude", w["titel"])

    def test_fassung_aendert_sich(self):
        wurzel = repo_anlegen(aendern=False)
        self.terminal("t9", wurzel)
        fp = wagen_liste()[0]["fassung"]
        open(f"{wurzel}/datei.txt", "a").write("drei\n")
        self.assertNotEqual(wagen_liste()[0]["fassung"], fp)

    def test_inhalt_aendert_fassung_auch(self):
        """Ändert sich der Inhalt einer bereits geänderten Datei, bleibt der Status gleich – die fassung muss
        trotzdem wachsen (der Arbeitsstands-Commit ändert sich): sonst bleibt eine offene Seite stehen."""
        wurzel = repo_anlegen(aendern=True)  # datei.txt ist schon geändert
        self.terminal("t9", wurzel)
        fp = wagen_liste()[0]["fassung"]
        open(f"{wurzel}/datei.txt", "a").write("drei\n")
        self.assertNotEqual(wagen_liste()[0]["fassung"], fp)

    def test_adresse_nicht_im_muster_weg(self):
        self.terminal("t 9", repo_anlegen(aendern=False))
        self.assertEqual(wagen_liste(), [])


class Seite(unittest.TestCase):
    """Die Seite eines Terminals: Arbeitsverzeichnis gegen HEAD, Akte mit merkmal, veraltet."""

    def setUp(self):
        self.echt = herdr.jetzt
        self.wurzel = repo_anlegen(aendern=True)
        self.terminal = {"address": "t9", "cwd": self.wurzel, "agent": "claude", "state": "live",
                         "status": "working", "turn": 1}
        herdr.jetzt = lambda: [self.terminal]
        self.waggon = ART.waggon("t9")

    def tearDown(self):
        herdr.jetzt = self.echt

    def test_seite_bauen(self):
        pfad, struktur = QUELLE.seite(self.waggon)
        self.assertTrue(os.path.exists(pfad))
        self.assertEqual(struktur["refs"]["head_sha"], arbeitsstand(self.wurzel))
        html = open(pfad, encoding="utf-8").read()
        self.assertIn("Arbeitsverzeichnis gegen HEAD", html)
        self.assertIn("herdr-spalte-knopf", html)
        akte = akte_lesen(self.waggon)
        self.assertEqual(akte["herdr"]["adresse"], "t9")
        self.assertEqual(akte["herdr"]["repo"], self.wurzel)
        self.assertTrue(akte["herdr"]["merkmal"])

    def test_veraltet(self):
        pfad, struktur = QUELLE.seite(self.waggon)
        akte = akte_lesen(self.waggon)
        self.assertFalse(QUELLE.veraltet(self.waggon, struktur, akte))  # unverändert: nicht veraltet
        open(f"{self.wurzel}/datei.txt", "a").write("drei\n")
        self.assertTrue(QUELLE.veraltet(self.waggon, struktur, akte))  # das Arbeitsverzeichnis hat sich bewegt
        herdr.jetzt = lambda: []  # das Terminal ist nicht mehr offen
        self.assertFalse(QUELLE.veraltet(self.waggon, struktur, akte))  # die Seite darf stehen

    def test_nicht_offen(self):
        herdr.jetzt = lambda: []
        with self.assertRaises(Fehler):
            QUELLE.seite(self.waggon)

    def test_kopf_nennt_repo(self):
        pfad, _ = QUELLE.seite(self.waggon)
        html = open(pfad, encoding="utf-8").read()
        self.assertIn(os.path.basename(self.wurzel), html)


if __name__ == "__main__":
    unittest.main()