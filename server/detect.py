"""Kleidungsstücke im Foto finden, mit einem YOLO-Modell auf diesem Rechner. Kein Foto verlässt den Server."""

import hashlib
import importlib.util
import io
import os
import threading
from pathlib import Path

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "models"
MODEL = FOLDER / "kleidung.pt"
# YOLOv8s-seg, trainiert auf DeepFashion2 und Fashionpedia. Feste Version, damit sich die Datei nie unbemerkt ändert.
SOURCE = ("https://huggingface.co/Samuel77/YOLOv8s-seg-fashionpedia/resolve/"
          "5e8198f5c082bcca11250df560386e87274e3130/weights/fp13_from_df2/best.pt")
SHA256 = "fa1c45f82dd5fe5b1cccc6349191a5211445c7599077000bdee4f29737995c3e"
MIN_CONFIDENCE = 0.35

# Klasse des Modells -> (Name, Geschlecht für die Endung, Kategorie der App, Style oder "")
CLASSES = {
    "shirt, blouse": ("Hemd", "n", "Oberteil", "Business"),
    "top, t-shirt, sweatshirt": ("T-Shirt", "n", "Oberteil", "Casual"),
    "sweater": ("Pullover", "m", "Pullover", "Casual"),
    "cardigan": ("Cardigan", "m", "Pullover", "Casual"),
    "jacket": ("Jacke", "f", "Jacke", ""),
    "vest": ("Weste", "f", "Jacke", ""),
    "coat": ("Mantel", "m", "Jacke", ""),
    "pants": ("Hose", "f", "Hose", ""),
    "shorts": ("Shorts", "p", "Hose", "Casual"),
    "skirt": ("Rock", "m", "Kleid & Rock", ""),
    "dress": ("Kleid", "n", "Kleid & Rock", ""),
    "jumpsuit": ("Jumpsuit", "m", "Kleid & Rock", ""),
    "shoe": ("Schuhe", "p", "Schuhe", ""),
    "sock": ("Socken", "p", "Socken", ""),
    "bag, wallet": ("Tasche", "f", "Accessoire", ""),
    "hat": ("Mütze", "f", "Accessoire", ""),
    "scarf": ("Schal", "m", "Accessoire", ""),
    "belt": ("Gürtel", "m", "Accessoire", ""),
    "tie": ("Krawatte", "f", "Accessoire", "Business"),
    "glasses": ("Brille", "f", "Accessoire", ""),
    "watch": ("Uhr", "f", "Accessoire", ""),
    # Für ein eigenes, auf Hockey nachtrainiertes Modell
    "trikot": ("Trikot", "n", "Sportkleidung", "Sport"),
    "stutzen": ("Stutzen", "p", "Socken", "Sport"),
    "hockeyhose": ("Hockeyhose", "f", "Sportkleidung", "Sport"),
}
HOCKEY = {"trikot": "Trikot", "stutzen": "Stutzen", "hockeyhose": "Hose"}
PAIRS = {"shoe", "sock", "stutzen"}
ENDING = {"m": "er", "f": "e", "n": "es", "p": "e"}
FIXED = {"Beige", "Orange", "Lila", "Rosa"}     # werden nicht gebeugt


class DetectError(Exception):
    pass


def model_path() -> Path:
    own = os.environ.get("WADO_YOLO")
    return Path(own).expanduser() if own else MODEL


def enabled() -> bool:
    return model_path().is_file() and importlib.util.find_spec("ultralytics") is not None


def fetch(url: str, sha256: str, target: Path) -> None:
    """Lädt eine Modelldatei einmalig. Gespeichert wird sie nur, wenn die Prüfsumme stimmt."""
    import httpx

    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha256:
        return
    response = httpx.get(url, follow_redirects=True, timeout=120)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != sha256:
        raise DetectError("Die geladene Modelldatei ist nicht die erwartete.")
    target.parent.mkdir(exist_ok=True)
    part = target.with_suffix(".part")
    part.write_bytes(response.content)
    part.replace(target)


def download() -> None:
    fetch(SOURCE, SHA256, MODEL)


_lock = threading.Lock()
_loaded: tuple[Path, object] | None = None


def _model():
    global _loaded
    path = model_path()
    if _loaded is None or _loaded[0] != path:
        # Muss vor dem Import stehen: kein Netz, keine Nutzungsdaten, keine Nachinstallation,
        # und aus der Modelldatei werden nur bekannte Bausteine geladen, kein fremder Code.
        os.environ["YOLO_OFFLINE"] = "true"
        os.environ["YOLO_AUTOINSTALL"] = "false"
        os.environ["ULTRALYTICS_SAFE_LOAD"] = "true"
        FOLDER.mkdir(exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(FOLDER))
        from ultralytics import YOLO, settings

        settings.update({"sync": False})
        _loaded = (path, YOLO(str(path)))
    return _loaded[1]


def open_image(photo: bytes):
    from PIL import Image

    try:
        return Image.open(io.BytesIO(photo)).convert("RGB")
    except (OSError, Image.DecompressionBombError) as e:
        raise DetectError("Das Foto ist beschädigt.") from e


def detect(photo: bytes) -> list[dict]:
    """Teile im Foto, das sicherste zuerst. `box` ist [links, oben, rechts, unten] von 0 bis 1."""
    return [describe(p) for p in find(open_image(photo))]


def find(image) -> list[dict]:
    """Wie `detect`, aber mit `mask` (Umriss als Bildpunkte) statt deutscher Angaben."""
    import numpy as np
    from PIL import Image, ImageDraw

    try:
        with _lock:     # Das Modell verträgt nur eine Anfrage auf einmal
            result = _model().predict(image, conf=MIN_CONFIDENCE, imgsz=640, agnostic_nms=True, verbose=False)[0]
    except Exception as e:
        raise DetectError("Das YOLO-Modell konnte das Foto nicht auswerten.") from e

    # Im Zimmerlicht ist auch Weiß nur grau. Die hellsten Stellen im Foto sagen, wie viel Licht fehlt.
    pixels = np.asarray(image)
    light = min(1.3, max(1, 240 / max(1, float(np.quantile(pixels.max(2), .95)))))
    pixels = np.clip(pixels * light, 0, 255)
    found = []
    for n, (box, score, cls) in enumerate(zip(result.boxes.xyxyn.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist())):
        label = str(result.names[int(cls)]).lower()
        if label not in CLASSES:
            continue
        mask = Image.new("1", image.size)
        draw = ImageDraw.Draw(mask)
        outline = result.masks.xy[n] if result.masks is not None else []
        if len(outline) >= 3:
            draw.polygon([(float(x), float(y)) for x, y in outline], fill=1)
        else:       # ohne Umriss: die Mitte des Kastens, dort ist am wenigsten Hintergrund
            w, h = image.size
            x1, y1, x2, y2 = box
            draw.rectangle([(x1 * .75 + x2 * .25) * w, (y1 * .75 + y2 * .25) * h, (x1 * .25 + x2 * .75) * w, (y1 * .25 + y2 * .75) * h], fill=1)
        inside = np.asarray(mask)
        found.append({"label": label, "box": box, "confidence": score, "color": color_name(pixels[inside]),
                      "mask": inside, "outlined": len(outline) >= 3})
    found.sort(key=lambda p: -p["confidence"])
    return merge_pairs(found)


def describe(part: dict) -> dict:
    noun, gender, category, style = CLASSES[part["label"]]
    color = part["color"]
    word = color if color in FIXED else color + ENDING[gender]
    return {
        "name": f"{word} {noun}" if color else noun, "category": category, "color": color,
        "styles": [style] if style else [], "hockeyType": HOCKEY.get(part["label"], ""), "number": "",
        "confidence": round(part["confidence"], 2), "box": [round(min(1, max(0, v)), 4) for v in part["box"]],
    }


def merge_pairs(found: list[dict]) -> list[dict]:
    """Zwei Schuhe nebeneinander sind ein Paar, also ein Teil."""
    out, single = [], []
    for p in found:
        mate = p["label"] in PAIRS and next((q for q in single if q["label"] == p["label"] and _near(p["box"], q["box"])), None)
        if mate:
            a, b = mate["box"], p["box"]
            mate["box"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            mate["mask"] = mate["mask"] | p["mask"]
            single.remove(mate)
        else:
            p = dict(p)
            out.append(p)
            single.append(p)
    return out


def _near(a, b) -> bool:
    size = max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1])
    return max(abs(a[0] + a[2] - b[0] - b[2]), abs(a[1] + a[3] - b[1] - b[3])) / 2 < 2 * size


NAMES = ["Schwarz", "Weiß", "Grau", "Beige", "Braun", "Rot", "Orange", "Gelb", "Grün", "Blau", "Hellblau", "Lila", "Rosa"]
FAMILY = {"Hellblau": "Blau", "Weiß": "Grau", "Schwarz": "Grau", "Braun": "Beige", "Rosa": "Rot"}


def color_name(pixels) -> str:
    """Hauptfarbe aus RGB-Bildpunkten (n, 3). Leer, wenn es zu wenige sind."""
    import numpy as np

    if len(pixels) < 50:
        return ""
    rgb = np.asarray(pixels, dtype=np.float32) / 255
    v = rgb.max(1)
    keep = v >= np.quantile(v, .45)         # Falten und Schatten zählen nicht
    rgb, v = rgb[keep], v[keep]
    span = v - rgb.min(1)
    s = span / np.maximum(v, 1e-6)
    r, g, b = rgb.T
    d = np.maximum(span, 1e-6)
    hue = 60 * np.where(v == r, ((g - b) / d) % 6, np.where(v == g, (b - r) / d + 2, (r - g) / d + 4))
    warm = (hue >= 15) & (hue < 68)
    pick = np.select(
        [(v < .22) | ((v < .3) & (s < .3)), warm & (s >= .08) & (s < .13) & (v > .5), (s < .13) & (v > .7), s < .13,
         warm & (s < .45) & (v > .55), (hue >= 15) & (hue < 45) & (v < .6), (hue >= 15) & (hue < 40), warm & (v > .5),
         (hue >= 45) & (hue < 165),
         (hue >= 165) & (hue < 255) & (v > .62) & (s < .6), (hue >= 165) & (hue < 255),
         (hue >= 255) & (hue < 290), (hue >= 290) & (hue < 345) & (v > .6), (hue >= 290) & (hue < 345),
         (s < .5) & (v > .65)],
        [0, 3, 1, 2, 3, 4, 6, 7, 8, 10, 9, 11, 12, 11, 12], default=5)
    share = np.bincount(pick, minlength=len(NAMES)) / len(pick)
    families: dict[str, float] = {}
    for name, part in zip(NAMES, share):
        key = FAMILY.get(name, name)
        families[key] = families.get(key, 0) + float(part)
    # Bunt: mindestens drei Farbwelten mit deutlichem Anteil, keine davon beherrscht das Teil
    if max(families.values()) < .6 and sum(f > .15 for f in families.values()) >= 3:
        return "Bunt"
    main = max(families, key=families.get)
    return max((n for n in NAMES if FAMILY.get(n, n) == main), key=lambda n: share[NAMES.index(n)])
