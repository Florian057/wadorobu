"""Wiedererkennen: Welches Teil aus dem Schrank ist das auf dem Foto? Läuft ganz auf diesem Rechner.

YOLO findet die Teile (detect.py). DINOv2 macht aus jedem Ausschnitt einen Fingerabdruck aus 384 Zahlen, und
ähnliche Teile haben ähnliche Zahlen. Verglichen wird mit dem Schrankfoto (`ref`) und mit früheren, vom Nutzer
bestätigten Outfits (`worn`). Neue Teile sind dadurch sofort bekannt, ohne Training.
Gespeichert werden nur die Fingerabdrücke, 768 Byte pro Stück, nie der Ausschnitt.
"""

import importlib.util
import secrets
import threading
from collections import OrderedDict

from . import detect
from .db import Store

NAME = "vit_small_patch14_dinov2.lvd142m"
MODEL = detect.FOLDER / "vergleich.safetensors"
SOURCE = f"https://huggingface.co/timm/{NAME}/resolve/4610ca143709d58a633b6397a74412c2c3842454/model.safetensors"
SHA256 = "04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081"
SIZE = 224
GREY = (124, 116, 104)      # Mittelwert der Trainingsbilder, für das Modell also "nichts"


def enabled() -> bool:
    return detect.enabled() and MODEL.is_file() and importlib.util.find_spec("timm") is not None


def download() -> None:
    detect.fetch(SOURCE, SHA256, MODEL)


_lock = threading.Lock()
_loaded = None


def _embed(images: list):
    """Fingerabdrücke der Länge 1, eine Zeile pro Bild."""
    global _loaded
    import numpy as np
    import timm
    import torch

    x = np.stack([np.asarray(i, dtype=np.float32) for i in images]) / 255
    x = (x - np.array([.485, .456, .406], np.float32)) / np.array([.229, .224, .225], np.float32)
    with _lock, torch.inference_mode():
        if _loaded is None:
            _loaded = timm.create_model(NAME, pretrained=True, num_classes=0, img_size=SIZE,
                                        pretrained_cfg_overlay={"file": str(MODEL)}).eval()
        out = _loaded(torch.from_numpy(x).permute(0, 3, 1, 2)).numpy()
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def cutout(image, part: dict | None):
    """Das Teil allein auf grauem Quadrat, damit der Hintergrund nicht mitverglichen wird."""
    from PIL import Image, ImageFilter

    if part:
        w, h = image.size
        x1, y1, x2, y2 = part["box"]
        box = (int(max(0, x1 - .02) * w), int(max(0, y1 - .02) * h), int(min(1, x2 + .02) * w) + 1, int(min(1, y2 + .02) * h) + 1)
        crop = image.crop(box)
        if part["outlined"]:
            mask = Image.fromarray(part["mask"]).convert("L").crop(box)
            mask.thumbnail((SIZE, SIZE))
            mask = mask.filter(ImageFilter.MaxFilter(5)).resize(crop.size)      # etwas Rand, die Umrisse sind grob
            crop = Image.composite(crop, Image.new("RGB", crop.size, GREY), mask)
        image = crop
    side = max(image.size)
    square = Image.new("RGB", (side, side), GREY)
    square.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return square.resize((SIZE, SIZE), Image.Resampling.BICUBIC)


def _pack(vector) -> bytes:
    return vector.astype("<f2").tobytes()


_prepare_lock = threading.Lock()


def prepare(store: Store) -> None:
    """Fingerabdrücke für Schrankfotos, die noch keinen haben."""
    if not enabled():
        return
    with _prepare_lock:
        for photo_id, category in store.missing_prints():
            path, vector = store.photo_path(photo_id), b""
            try:
                image = detect.open_image(path.read_bytes())
                found = detect.find(image)
                # Zeigt das Foto mehreres, zählt das, was zur Kategorie passt, und davon das größte
                area = lambda p: (p["box"][2] - p["box"][0]) * (p["box"][3] - p["box"][1])
                part = max(found, key=lambda p: (detect.CLASSES[p["label"]][2] == category, area(p)), default=None)
                vector = _pack(_embed([cutout(image, part)])[0])
            except (OSError, detect.DetectError):
                pass        # kaputtes Foto: leer merken, sonst scheitert es bei jedem Mal neu
            store.add_ref_print(photo_id, vector)


# Die letzten Funde, bis der Nutzer das Outfit bestätigt. Nach einem Neustart sind sie weg, dann wird nur nichts gelernt.
_recent: OrderedDict[str, list[bytes]] = OrderedDict()


def match(store: Store, photo: bytes) -> dict:
    """Wie `detect`, dazu pro Teil `scores`: {Teil-ID: Ähnlichkeit bis 1}."""
    import numpy as np

    image = detect.open_image(photo)
    found = detect.find(image)
    if not found:
        return {"token": "", "parts": []}
    prepare(store)
    vectors = _embed([cutout(image, p) for p in found])
    owners, known = [], []
    for item_id, blob in store.prints():
        owners.append(item_id)
        known.append(np.frombuffer(blob, "<f2").astype(np.float32))
    close = vectors @ np.stack(known).T if known else np.zeros((len(found), 0))
    parts = []
    for part, row in zip(found, close):
        scores: dict[str, float] = {}
        for item_id, value in zip(owners, row):
            scores[item_id] = max(scores.get(item_id, -1), round(float(value), 3))
        parts.append({**detect.describe(part), "scores": scores})
    token = secrets.token_hex(8)
    _recent[token] = [_pack(v) for v in vectors]
    while len(_recent) > 50:
        _recent.popitem(last=False)
    return {"token": token, "parts": parts}


def learn(store: Store, token: str, outfit_id: str, pairs: dict[int, str]) -> int:
    """Merkt sich bestätigte Teile eines Outfits als weitere Beispiele. `pairs`: Nummer des Funds -> Teil-ID."""
    vectors = _recent.pop(token, [])
    return store.add_worn_prints(outfit_id, {item: vectors[n] for n, item in pairs.items() if 0 <= n < len(vectors)})

