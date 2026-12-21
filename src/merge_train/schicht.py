"""Schicht: was ein Anbieter auf einen Branch legt (docs/plugins.md, „Plugin-Arten“) – das Bildchen auf der Branch-Seite,
Daten des Anbieters auf der Seite, Aktionen darauf. Ein Anbieter ist eine Unterklasse von Schicht; die Basis hat harmlose
Standard: zeigt nichts, holt nichts, tut nichts. Die Schnittstelle nennt keinen Anbieter (docs/plugin-schnittstelle.md,
„Schicht“, vorläufig – welche Hooks zu einem Anbieter passen, zeigt der zweite)."""


class Schicht:
    name = titel = None
    logo = None      # SVG-Datei im Plugin-Ordner (Dateiname); plugins.laden liest sie ein
    logo_svg = None  # Inhalt von logo (Text), gelesen vom Lader; die Route /logo/<name>.svg liefert ihn

    def an(self):
        return True

    def extern(self, waggon):
        """Das Bildchen auf der Branch-Seite („wer“ = extern in den Listen): None oder {titel, logo} (logo: URL).
        Läuft bei jedem Seitenbau: nur Gepuffertes lesen (holen ist Sache der Quelle)."""
        return None

    def daten(self, waggon, ansicht, seite):
        """Die Daten des Anbieters auf der Seite (Kommentare, Entwürfe, Diskussion …): None oder dict."""
        return None

    def aktion(self, waggon, daten):
        """Eine Aktion auf der Seite (kommentieren, abschließen, …): (ok, text) oder None, wenn sie nicht möglich ist."""
        return None


SCHICHTEN = []  # Kern-Schichten (schicht_gitlab meldet GITLAB an) + die geladenen Plugins (plugins.laden)


def extern_von(waggon):
    """Für die Seite: Titel und Logo-URL der Schicht („wer“ = extern in den Listen): die erste, die für diesen Waggon
    etwas hat; None, wenn keine hat (kein MR, kein Branch)."""
    for s in SCHICHTEN:
        extern = s.extern(waggon)
        if extern is not None:
            return extern
    return None


def daten_von(waggon, ansicht=None, seite=None):
    """Die Daten des Anbieters auf der Seite: die erste Schicht, die für diesen Waggon etwas hat; None ohne."""
    for s in SCHICHTEN:
        daten = s.daten(waggon, ansicht, seite)
        if daten is not None:
            return daten
    return None


def aktion_von(waggon, daten):
    """Eine Aktion auf der Seite: die erste Schicht, die sie kann; None, wenn keine sie kann."""
    for s in SCHICHTEN:
        r = s.aktion(waggon, daten)
        if r is not None:
            return r
    return None
