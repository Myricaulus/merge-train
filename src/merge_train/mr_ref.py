"""MR-Bezug: die Identität eines MR (MrRef), Erkennung und Auslesen von Verweisen (ist_mr_ref, mr_ref,
mr_aus_kennung), der MR aus der Akte (mr_von) und der Host vom origin-Remote eines Klons (remote_info).
Kein API-Aufruf – die GitLab-API sitzt in gitlab.py. GL3a aus gitlab.py hierher gezogen, damit der Kern
(hinweise.py, seite.py, zweig.py, quellen.py, server.py, cli.py) einen MR nennen kann, ohne das API-Modul
zu importieren; mit GL3 wandert gitlab.py nach plugins/gitlab/, dieser Bezug bleibt Kern."""
import os, re
from typing import NamedTuple, Optional
from .einstellungen import KONF
from .waggon import Fehler
from .git import origin_teile

URL_MR = re.compile(r"https?://([^/\s]+)/(.+?)/-/merge_requests/(\d+)")


class MrRef(NamedTuple):
    """Ein MR, wie GitLab ihn nennt (für die API). Der Waggon dazu ist sein Quell-Branch (mr_waggon)."""
    host: Optional[str]  # None = Standardhost von glab
    projekt: str         # gruppe/projekt
    iid: int

    @property
    def id(self):
        """Kennung „host/gruppe/projekt/42“ (alte Waggon-Kennung, Abkürzung für den Branch)."""
        return f"{self.host}/{self.projekt}/{self.iid}"

    @property
    def name(self):
        return f"{self.projekt}!{self.iid}"

    @property
    def url(self):
        """Seite: leitet auf den Branch weiter, fehlen die MR-Daten, bietet sie „MR-Daten holen“ an."""
        return "/mr/" + self.id


def mr_aus_kennung(kennung):
    """„host/gruppe/projekt/42“ → MrRef, sonst None."""
    teile = str(kennung).split("/")
    if len(teile) < 3 or not teile[-1].isdigit() or not re.fullmatch(r"[\w.:-]*", teile[0]) \
       or any(t in ("", ".", "..") for t in teile[1:-1]):
        return None
    return MrRef(teile[0] or None, "/".join(teile[1:-1]), int(teile[-1]))


def mr_von(akte):
    """MR der Schicht einer Akte (Feld „gitlab“), None ohne."""
    g = akte.get("gitlab") or {}
    return MrRef(g.get("host"), g["projekt"], int(g["iid"])) if g.get("projekt") and g.get("iid") else None


def remote_info(ordner):
    """(host, projektpfad) aus dem origin-Remote eines Klons (host: gitlab_host, wenn gesetzt)."""
    teile = origin_teile(ordner)
    if not teile:
        raise Fehler(f"kein GitLab-Remote „origin“ in {ordner}")
    return KONF["gitlab_host"] or teile[0], teile[1]


def ist_mr_ref(s):
    return bool(URL_MR.search(s) or re.fullmatch(r"!\d+", s) or re.fullmatch(r"[\w.\-/]+!\d+", s))


def mr_ref(s, ordner=None):
    """MR-URL, '!42' (Projekt aus git-Remote von ordner) oder 'gruppe/projekt!42' → MrRef."""
    s = str(s).strip()
    m = URL_MR.search(s)
    if m:
        return MrRef(m.group(1), m.group(2), int(m.group(3)))
    m = re.fullmatch(r"([\w.\-/]+)!(\d+)", s)
    if m:
        host = KONF["gitlab_host"]
        if not host and ordner:
            try:
                host = remote_info(ordner)[0]
            except Fehler:
                pass
        return MrRef(host or None, m.group(1), int(m.group(2)))
    m = re.fullmatch(r"!?(\d+)", s)
    if m:
        host, projekt = remote_info(ordner or os.getcwd())
        return MrRef(host, projekt, int(m.group(1)))
    raise Fehler(f"kein Merge-Request erkannt: {s}")
