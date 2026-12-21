"""GitLab als Kern-Schicht (GL2): Der Kern redet GitLab nur über die Schicht-Schnittstelle (docs/plugin-schnittstelle.md,
„Schicht“) – das Bildchen auf der Branch-Seite, die Daten auf der Seite, die Aktionen darauf. Der Code sitzt weiter im
Kern (gitlab.py, review.py, review_gitlab.py): diese Schicht umhüllt ihn; mit GL3 wandern die Dateien nach
plugins/gitlab/ und die Hülle fällt weg. Die Schicht ist Kern-Code: qwen/claude bauen, testen und deployen ohne Plugins."""
import shlex, shutil
from .einstellungen import KONF
from .schicht import SCHICHTEN, Schicht
from .akte import akte_lesen
from .mr_ref import mr_von
from .review import review_daten
from .review_gitlab import kommentar_aktion


class GitLabSchicht(Schicht):
    name, titel, logo = "gitlab", "GitLab", "gitlab.svg"

    def an(self):
        """Einstellung gitlab an und glab vorhanden (a003a88: ohne glab ist jeder Abruf ein Fehlschlag, und ein Takt,
        der ihn wiederholt, würde das Log zufüllen)."""
        if not KONF["gitlab"]:
            return False
        argv = shlex.split(str(KONF.get("glab", "")))
        return bool(argv) and shutil.which(argv[0]) is not None

    def extern(self, waggon):
        """Das Bildchen auf der Branch-Seite: nur wenn der Branch einen MR hat (Feld „gitlab“ der Akte). Wie vor der
        Zertrennung: nur die Einstellung, kein glab-Check – das Bildchen zeigt auch ohne glab (holen scheitert dann)."""
        if not (waggon.branch and KONF["gitlab"] and mr_von(akte_lesen(waggon))):
            return None
        return {"titel": self.titel, "logo": f"/logo/{self.name}.svg"}

    def daten(self, waggon, ansicht, seite):
        """Die Review-Daten der Seite (review.py): None, wenn der Waggon kein Review hat (kein MR)."""
        return review_daten(waggon, ansicht, seite) if waggon.kann["review"] else None

    def aktion(self, waggon, daten):
        """Kommentar-Aktionen der Seite (review_gitlab.py): None, wenn der Waggon kein Review hat."""
        return kommentar_aktion(waggon, daten) if waggon.kann["review"] else None


GITLAB = GitLabSchicht()
SCHICHTEN.append(GITLAB)  # Kern-Schicht: schicht.SCHICHTEN = Kern + geladene Plugins (plugins.laden hängt daran)
