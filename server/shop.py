"""Shop-Bilder: ein Bildmodell zeichnet ein Teil oder Outfit als Produktfoto neu.

Fertig sind Knopf, Endpunkt (`POST /api/shop` in main.py), Ablage und Anzeige. Es fehlt nur der Aufruf in `create()`.
"""

import os

MODEL = "gemini-nano-banana-3"
PROMPTS = {
    "items": "Mach aus diesem Foto ein Produktbild wie in einem Online-Shop: nur das Kleidungsstück, frontal, gerade und glatt, "
             "auf rein weißem Hintergrund mit weichem Licht. Farbe, Stoff, Logos, Schrift und Muster müssen genau wie im "
             "Original bleiben. Nichts hinzufügen.",
    "outfits": "Mach aus diesen Fotos ein Produktbild wie in einem Online-Shop: das ganze Outfit ordentlich zusammengelegt, ohne "
               "Person, von vorn, auf rein weißem Hintergrund mit weichem Licht. Farbe, Stoff, Logos, Schrift und Muster müssen "
               "genau wie im Original bleiben. Nichts hinzufügen.",
}


class ShopError(Exception):
    """Der Text erscheint so in der App."""


def enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def create(kind: str, photos: list[bytes]) -> bytes:
    """kind: "items" oder "outfits". photos: JPEGs, bei einem Outfit ohne eigenes Foto die Fotos seiner Teile.

    Liefert das fertige Bild als JPEG, PNG oder WebP. Bei Problemen ShopError mit einem Satz für die App.
    """
    # TODO: MODEL mit PROMPTS[kind] und photos aufrufen. Jeder Aufruf kostet, also nicht von selbst wiederholen.
    raise ShopError("Die Verbindung zu Nano Banana ist vorbereitet, aber noch nicht eingebaut.")
