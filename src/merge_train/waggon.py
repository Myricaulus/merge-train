"""Der Waggon: ein Branch eines Repos (docs/branch-waggon.md) – ein GitLab-MR ist nur eine Schicht darauf – oder ein
Waggon einer anderen Art (Kennung mit Präfix, Arten aus Plugins). Waggon ist sein Schlüssel; daraus ergeben
sich Kennung, Name, Dateiname und was er kann. von/bis eines lokalen Projekts (Ordners): von_bis."""
import glob
import os
import re
import urllib.parse
from .einstellungen import ARBEITSSTAND, BIS, DATEN, KONF, VON
from .akte import projekt_akte_lesen
from typing import NamedTuple, Optional


class Fehler(Exception):
    """Fehler mit einer Meldung für den Nutzer bzw. den Agenten (kein Programmfehler)."""


class Ungueltig(Fehler):
    """Ungültige Eingabe (Kennung, Parameter einer Anfrage): beim Server 400."""


def zweige_standard(projekt):
    """von/bis eines lokalen Projekts laut Einstellung: [zweige."<projekt>"] vor von/bis."""
    eigen = (KONF.get("zweige") or {}).get(projekt) or {}
    return eigen.get("von") or VON, eigen.get("bis") or BIS


def zweige_gewaehlt(projekt):
    """Auf der Seite (aufgeklappter Waggon) gewähltes {von, bis}, leer = Standard (in der Projekt-Akte des Ordners)."""
    return projekt_akte_lesen(projekt).get("zweige") or {}


def von_bis(projekt):
    """(von, bis) eines lokalen Projekts: auf der Seite gewählt vor der Einstellung (zweige_standard)."""
    von, bis = zweige_standard(projekt)
    g = zweige_gewaehlt(projekt)
    return g.get("von") or von, g.get("bis") or bis


def fertig_moeglich(projekt):
    """„fertig“ setzt den Branch von – nur bei lokalen Branches, nicht gegen origin/… oder den Arbeitsstand."""
    von, bis = von_bis(projekt)
    return bis != ARBEITSSTAND and not von.startswith(("origin/", "refs/remotes/"))


# ---- Arten von Waggons: was an der Art hängt und ohne Klon, Seite oder GitLab auskommt – Kennung, Seite, Dateiname,
# Akten-Ordner. Was ein Waggon kann, entscheidet seine Quelle (quellen.py). Ein Branch ist repo + branch, jede andere Art
# eine Kennung mit ihrem Präfix (KennungArt). Alte Kennungen (projekt:<name>, MR-Kennung host/gruppe/projekt/42) lösen
# die Abkürzungen in ABKUERZUNGEN auf einen Branch auf.

class Art:
    """Gemeinsames aller Arten."""
    praefix = titel = None
    ordner = None  # Akten-Ordner unter DATEN

    def erkennt(self, d):
        """Gehört der Waggon (als dict: Feld „mr“ einer Akte, Waggon._asdict()) zu dieser Art?"""
        raise NotImplementedError

    def akten(self):
        """Pfade aller Akten dieser Art (alle_gespraeche)."""
        return glob.glob(os.path.join(DATEN, self.ordner, "*.json"))

    def kann(self, w):
        from .quellen import quelle  # quellen braucht waggon
        return quelle(w).kann(w)

    def dateiname(self, w):
        """Name (ohne Endung) der Dateien des Waggons im Akten-Ordner der Art: die Kennung ohne Präfix, „/“ und alles
        außer Buchstaben, Ziffern und „_.-~“ escapet (quote), also nie ein Pfad."""
        return urllib.parse.quote(self.id(w)[len(self.praefix or ""):], safe="")


class BranchArt(Art):
    """Branch eines Repos: Kennung „<repo>@<branch>“ (repo = Projektpfad aus origin bzw. Projektname)."""
    titel, ordner = "Branch", "zweige"

    def erkennt(self, d):
        return bool(d.get("repo"))

    def erkennt_kennung(self, kennung):
        """repo@branch – ohne Präfix davor (Kennungen anderer Arten, Abkürzungen wie projekt:<name>)."""
        repo = kennung.partition("@")[0]
        return "@" in kennung and ":" not in repo

    def akten(self):
        return glob.glob(os.path.join(DATEN, self.ordner, "*", "*.json"))  # zweige/<repo>/<branch>.json

    def aus_kennung(self, kennung):
        repo, _, branch = kennung.partition("@")
        if not repo or not branch or any(t in ("", ".", "..") for t in repo.split("/")) or ".." in branch.split("/"):
            raise Ungueltig(f"ungültige Branch-Kennung: {kennung}")
        return Waggon(repo=repo, branch=branch)

    def aus_dict(self, d):
        return Waggon(repo=d["repo"], branch=d["branch"])

    def als_dict(self, w):
        return {"repo": w.repo, "branch": w.branch}

    def id(self, w):
        return f"{w.repo}@{w.branch}"

    def name(self, w):
        return f"{w.repo.rsplit('/', 1)[-1]}@{w.branch}"

    def url(self, w):
        return "/b/" + urllib.parse.quote(self.id(w), safe="/@")


class KennungArt(Art):
    """Art, deren Waggon nur seine Kennung ist: „<praefix><name>“, Feld Waggon.kennung. Eine Unterklasse (etwa aus
    einem Plugin) nennt praefix („<art>:“), titel, ordner und das MUSTER des Namens; Seite unter /<art>/<name>."""
    MUSTER = r"[\w][\w.+-]*"  # Name hinter dem Präfix; „..“ ist nie erlaubt

    def erkennt(self, d):
        return str(d.get("kennung") or "").startswith(self.praefix)

    def erkennt_kennung(self, kennung):
        return kennung.startswith(self.praefix)

    def waggon(self, name):
        """Waggon dieser Art zum Namen (ohne Präfix); Ungueltig, wenn der Name nicht zum MUSTER passt."""
        if not (re.fullmatch(self.MUSTER, name) and ".." not in name):
            raise Ungueltig(f"ungültige Kennung: {self.praefix}{name}")
        return Waggon(kennung=self.praefix + name)

    def aus_kennung(self, kennung):
        return self.waggon(kennung[len(self.praefix):])

    def aus_dict(self, d):
        return self.aus_kennung(d["kennung"])

    def als_dict(self, w):
        return {"kennung": w.kennung}

    def id(self, w):
        return w.kennung

    def name(self, w):
        return w.kennung[len(self.praefix):]

    def url(self, w):
        return f"/{self.praefix.rstrip(':')}/" + urllib.parse.quote(self.name(w), safe="/")


BRANCH_ART = BranchArt()
ARTEN = [BRANCH_ART]  # dazu die Arten der geladenen Plugins (plugins.laden)


# Abkürzungen: kennung → Waggon oder None (nicht meine). Tragen ein: quellen.py (projekt:<name>), gitlab.py (MR).
ABKUERZUNGEN = []


class Waggon(NamedTuple):
    repo: Optional[str] = None     # Repo-Kennung (git.repo_kennung) – mit branch: ein Branch
    branch: Optional[str] = None
    kennung: Optional[str] = None  # oder ein Waggon einer anderen Art: seine Kennung „<praefix><name>“ (KennungArt)

    @classmethod
    def aus_id(cls, kennung):
        """Kennung (wie sie die Seite und der Agent nennen) → Waggon: „repo@branch“, „<praefix><name>“ einer anderen
        Art oder eine Abkürzung (projekt:<name>, MR-Kennung bzw. -URL)."""
        kennung = str(kennung)
        art = next((a for a in ARTEN if a.erkennt_kennung(kennung)), None)
        if art:
            return art.aus_kennung(kennung)
        for f in ABKUERZUNGEN:
            w = f(kennung)
            if w:
                return w
        raise Ungueltig(f"unbekannte Kennung: {kennung}")

    @classmethod
    def aus_dict(cls, d):
        """Aus dem Feld „mr“ einer Akte."""
        return next(a for a in ARTEN if a.erkennt(d)).aus_dict(d)

    @property
    def art(self):
        return next(a for a in ARTEN if a.erkennt(self._asdict()))

    def als_dict(self):
        return self.art.als_dict(self)

    @property
    def id(self):
        return self.art.id(self)

    @property
    def name(self):
        """Kurzer Name: „<repo-ordner>@<branch>“, bei anderen Arten die Kennung ohne Präfix."""
        return self.art.name(self)

    @property
    def url(self):
        """Pfad der Seite auf dem Server."""
        return self.art.url(self)

    @property
    def dateiname(self):
        """Name (ohne Endung) für Dateien zu diesem Waggon."""
        return self.art.dateiname(self)

    @property
    def kann(self):
        """review    – hat eine Quellen-Schicht (MR): Review-Kommentare und Agent-Hinweise, „Review abschließen“
        fertig    – „fertig ✓“ setzt den Ziel-Branch auf den gesehenen Stand
        committen – der Agent darf Wünsche umsetzen und committen (sonst nur antworten)
        schicht   – kann eine Schicht tragen (ein Branch: GitLab-MR), „↻ MR-Daten“ holt sie"""
        return self.art.kann(self)


def muster_fehler(muster):
    """Fehlermeldung, wenn ein Eintrag von ticket_muster kein gültiger regulärer Ausdruck ist, sonst None."""
    try:
        re.compile(muster)
    except (re.error, TypeError) as e:
        return str(e)


def art_erkennen(text, arten, wie):
    """(Art, Länge des Stücks) aus einer Einstellung Art → Liste von Stücken: das längste passende Stück gewinnt, ohne
    Groß-/Kleinschreibung. wie: „praefix“ (text beginnt damit; Branch-Arten) oder „enthalten“ (text enthält es; Remote-Arten).
    (None, 0) ohne Treffer; falsche Form der Einstellung wird übersprungen (konfig_maengel meldet sie)."""
    art, laenge = None, 0
    for k, stuecke in (arten.items() if isinstance(arten, dict) else ()):
        for p in (stuecke if isinstance(stuecke, list) else [stuecke]):
            if isinstance(p, str) and p and len(p) > laenge and (
                    text.lower().startswith(p.lower()) if wie == "praefix" else p.lower() in text.lower()):
                art, laenge = k, len(p)
    return art, laenge


def branch_zerlegen(name):
    """Branch-Name → {"art", "ticket", "kern"} (docs/gueterbahnhof.md, „Branch-Name zerlegen“). Art: längster Präfix aus
    branch_arten (ohne Groß-/Kleinschreibung); Ticket: erster Treffer der Muster aus ticket_muster im Rest nach dem
    Präfix, samt folgendem „-“ oder „_“ aus dem Kern genommen. Passt nichts, bleibt art/ticket None; ist der Kern leer,
    ist er der volle Name. Ungültige Einstellung oder Muster werden übersprungen (konfig_maengel meldet sie)."""
    name = str(name or "")
    art, laenge = art_erkennen(name, KONF.get("branch_arten"), "praefix")
    rest = name[laenge:]
    ticket = None
    muster = KONF.get("ticket_muster")
    for m in (muster if isinstance(muster, list) else [muster]):
        if not isinstance(m, str) or muster_fehler(m):
            continue
        t = re.search(m, rest)
        if t and t.group():
            ticket = t.group()
            rest = rest[:t.start()] + rest[t.end():].lstrip("-_")
            break
    kern = rest.strip("-_ ") if (art or ticket) else name
    return {"art": art, "ticket": ticket, "kern": kern or name}


_HOST = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?$")
_PFAD = re.compile(r"^[\w.~-]+(/[\w.~-]+)+$")
_ORIGIN_FORMEN = (  # (Schema, Muster mit host und pfad): ssh-Formen werden zu https, Zugangsdaten fallen weg
    ("https", re.compile(r"^ssh://(?:[^@/]+@)?(?P<host>[^/:@]+)(?::\d+)?/(?P<pfad>.+)$")),
    ("https", re.compile(r"^[\w.-]+@(?P<host>[^:/@]+):(?P<pfad>.+)$")),
    ("https", re.compile(r"^git://(?P<host>[^/:@]+)(?::\d+)?/(?P<pfad>.+)$")),
    (None, re.compile(r"^(?P<schema>https?)://(?:[^/]*@)?(?P<host>[^/@]+)/(?P<pfad>.+)$")),
)
_BRANCH_PFAD = {"github": "/tree/", "gitlab": "/-/tree/", "gitea": "/src/branch/"}


_JIRA_SCHLUESSEL = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def ticket_system_raten(ticket, remote_art):
    """Ticket-Nummer (und Remote-Art des Wagens) → jira, gitlab, github, gitea oder None (docs/gueterbahnhof.md,
    „Ticket-Bildchen“): Jira-Schlüssel → jira, reine Nummer → Issue-System der Remote-Art, sonst None."""
    ticket = str(ticket or "")
    if _JIRA_SCHLUESSEL.match(ticket):
        return "jira"
    if ticket.isdigit() and remote_art in ("gitlab", "github", "gitea"):
        return remote_art
    return None


def ticket_felder(w):
    """Setzt an einen Wagen mit ticket die Felder ticket_system (geraten, wenn nicht gesetzt), ticket_zustand, ticket_url,
    ticket_titel (bleiben, was eine Quelle oder ein Ticket-Plugin gesetzt hat, sonst None); vorhandene Werte bleiben."""
    if not w.get("ticket"):
        return w
    if not w.get("ticket_system"):
        w["ticket_system"] = ticket_system_raten(w["ticket"], w.get("remote_art"))
    for k in ("ticket_zustand", "ticket_url", "ticket_titel"):
        w.setdefault(k, None)
    return w


def remote_zerlegen(url, branch, gitlab=False):
    """origin-URL (und Branch) → {"remote_art", "remote_url", "remote_name"} (docs/gueterbahnhof.md, „Remote erkennen“),
    ohne Netz. Art: remote_arten über den Host (gitlab, github, gitea, sonst „fremd“; gitlab=True erzwingt gitlab, für
    MR-Wagen). remote_url: https-Link (http nur, wenn origin http ist) auf den Branch bzw. bei „fremd“ die Startseite des
    Repos; remote_name: host/owner/repo. Zugangsdaten und .git fallen weg. Ohne (lesbare) URL alle None."""
    leer = {"remote_art": None, "remote_url": None, "remote_name": None}
    url = str(url or "").strip()
    for schema, rx in _ORIGIN_FORMEN:
        m = rx.match(url)
        if not m:
            continue
        host, pfad = m.group("host"), re.sub(r"(\.git)?/*$", "", m.group("pfad"))
        schema = schema or m.group("schema").lower()
        if not _HOST.match(host) or not _PFAD.match(pfad) or ".." in pfad.split("/"):
            return leer
        host = host.lower()
        art = "gitlab" if gitlab else art_erkennen(host, KONF.get("remote_arten"), "enthalten")[0] or "fremd"
        basis = f"{schema}://{host}/{pfad}"
        link = basis + _BRANCH_PFAD[art] + urllib.parse.quote(str(branch), safe="/") if art in _BRANCH_PFAD and branch else basis
        return {"remote_art": art, "remote_url": link, "remote_name": f"{host}/{pfad}"}
    return leer
