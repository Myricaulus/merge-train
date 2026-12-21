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


SCHICHTEN = []  # Schichten der geladenen Plugins (plugins.laden)
