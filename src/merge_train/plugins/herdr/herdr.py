"""herdr-core (hc): die offenen Terminals dieser herdr-App (hc ls --json: Adresse, Ordner, Agent, Zustand) und was
aus ihrem Arbeitsverzeichnis wird (Stand, Zahlen, Fingerabdruck). Puffer: der Zug nimmt die zuletzt geholte Liste
(vorher_holen holt im Hintergrund neu); Stand, Zahlen und Branch sind je Repo gecacht und werden nur neu gerechnet,
wenn sich Head oder Arbeitsverzeichnis geändert haben."""
import hashlib, json, os, shutil, subprocess, threading, time
from ...git import arbeitsstand, git
from ...waggon import Fehler

BEFEHL = "hc"
PUFFER_S = 3.0

_sperre = threading.Lock()
_zeit, _terminals, _nr, _laeuft = 0.0, None, 0, False
_repos = {}    # cwd -> (zeit, wurzel|None)
_zahlen = {}   # wurzel -> (fingerabdruck von head+status, (plus, minus, dateien))
_zweige = {}   # wurzel -> (head, branch)


def befehl_da():
    """Ist hc zu haben?"""
    return shutil.which(BEFEHL) is not None


def liste_holen():
    """hc ls --json blockierend: die Liste der Terminals, sonst Fehler."""
    if not shutil.which(BEFEHL):
        raise Fehler(f"{BEFEHL} nicht gefunden – ist herdr-core installiert?")
    try:
        r = subprocess.run([BEFEHL, "ls", "--json"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fehler(f"{BEFEHL} ls --json scheitert: {e}")
    if r.returncode != 0:
        raise Fehler(f"{BEFEHL} ls --json endete mit {r.returncode}: {(r.stderr or r.stdout).strip()[:200]}")
    try:
        return (json.loads(r.stdout or "{}") or {}).get("terminals") or []
    except ValueError as e:
        raise Fehler(f"{BEFEHL} ls --json gab kein JSON: {e}")


def merken(liste):
    """Die Liste als Puffer merken; _nr wächst, wenn sie sich geändert hat (zug_nr)."""
    global _zeit, _terminals, _nr
    with _sperre:
        if liste != _terminals:
            _nr += 1
        _terminals, _zeit = liste, time.time()


def gepuffert():
    """(Liste, frisch?): die gemerkte Liste, solange sie jünger als PUFFER_S ist."""
    with _sperre:
        if _terminals is not None and time.time() - _zeit < PUFFER_S:
            return _terminals, True
    return None, False


def jetzt():
    """Die Liste der Terminals: die gemerkte, wenn frisch, sonst holen."""
    liste, frisch = gepuffert()
    if frisch:
        return liste
    liste = liste_holen()
    merken(liste)
    return liste


def vorholen():
    """Die Liste im Hintergrund neu holen (vorher_holen vor dem Zugbau); einen Fehler zeigt der nächste Aufruf."""
    global _laeuft
    with _sperre:
        if _laeuft:
            return
        _laeuft = True

    def arbeiten():
        global _laeuft
        try:
            merken(liste_holen())
        except Fehler:
            pass
        finally:
            with _sperre:
                _laeuft = False

    threading.Thread(target=arbeiten, daemon=True).start()


def liste_nr():
    """Wächst mit jeder neuen Liste: kommt ein Terminal dazu oder fährt eines ab, ändert sich die Zahl."""
    with _sperre:
        return _nr


def terminal_von(adresse):
    """Das Terminal mit dieser Adresse aus der (gepufferten) Liste, sonst None."""
    try:
        return next(t for t in jetzt() if t.get("address") == adresse)
    except (Fehler, StopIteration):
        return None


def repo_wurzel(cwd, ttl=60.0):
    """Das Repo zu einem Ordner (seine Wurzel), 60 s gecacht; None ohne Git-Repo."""
    if not cwd:
        return None
    jet = time.time()
    eintrag = _repos.get(cwd)
    if eintrag is not None and jet - eintrag[0] < ttl:
        return eintrag[1]
    wurzel = (git(cwd, "rev-parse", "--show-toplevel", check=False) or "").strip() or None
    _repos[cwd] = (jet, wurzel)
    return wurzel


def stand(wurzel):
    """(head, status): HEAD und das Arbeitsverzeichnis (porcelain; GIT_OPTIONAL_LOCKS=0 fasst den Index nicht an,
    sonst meldete der Beobachter die eigene Prüfung)."""
    head = git(wurzel, "rev-parse", "HEAD").strip()
    status = git(wurzel, "status", "--porcelain=v1", "-z", "--untracked-files=all", check=False,
                 env=dict(os.environ, GIT_OPTIONAL_LOCKS="0")) or ""
    return head, status


def fingerabdruck(wurzel, t=None, head=None, status=None):
    """Kennzeichen des Stands eines Terminals (fassung des Wagens, merkmal der Akte): Head, das Arbeitsverzeichnis
    (das Commit-Objekt, das arbeitsstand daraus rechnet – es ändert sich auch bei Inhaltsänderung einer Datei,
    nicht nur bei der Menge der geänderten) und der Agent-Zustand. Ohne Wurzel (kein Repo) nur der Agent-Zustand."""
    if head is None or status is None:
        head, status = stand(wurzel) if wurzel else ("", "")
    arbeit = arbeitsstand(wurzel, status) if wurzel else ""
    zustand = json.dumps([t.get("agent"), t.get("state"), t.get("status"), t.get("turn")] if t else [], sort_keys=True)
    return hashlib.sha1(f"{head}\x00{arbeit}\x00{zustand}".encode()).hexdigest()[:16]


def zahlen(wurzel, head=None, status=None):
    """(plus, minus, dateien) des Arbeitsverzeichnis gegen HEAD; je Wurzel gecacht, solange sich Head und
    Arbeitsverzeichnis nicht geändert haben – der Schlüssel enthält den Arbeitsstands-Commit (arbeitsstand), der
    sich mit dem Inhalt einer Datei ändert, nicht nur mit der Menge: bei großen Repos rechnet es nur, wenn sich
    etwas bewegt hat."""
    if head is None or status is None:
        head, status = stand(wurzel)
    fp = hashlib.sha1((head + "\x00" + arbeitsstand(wurzel, status)).encode()).hexdigest()[:16]
    eintrag = _zahlen.get(wurzel)
    if eintrag is not None and eintrag[0] == fp:
        return eintrag[1]
    plus = minus = dateien = 0
    for zeile in git(wurzel, "-c", "core.quotepath=false", "diff", "--numstat", "HEAD", check=False).splitlines():
        teile = zeile.split("\t", 2)
        if len(teile) == 3:
            dateien += 1
            if teile[0] != "-":
                plus += int(teile[0])
                minus += int(teile[1])
    dateien += sum(1 for e in status.split("\0") if e.startswith("??"))
    _zahlen[wurzel] = (fp, (plus, minus, dateien))
    return plus, minus, dateien


def zweig_von(wurzel, head):
    """Der Branch von HEAD, je Wurzel und Head gecacht."""
    eintrag = _zweige.get(wurzel)
    if eintrag is not None and eintrag[0] == head:
        return eintrag[1]
    branch = (git(wurzel, "branch", "--show-current", check=False) or "").strip() or "(detached)"
    _zweige[wurzel] = (head, branch)
    return branch