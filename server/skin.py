"""Teile aus dem Schrankfoto schneiden: freigestellt wie im Online-Shop (`shop`) und als Stoff für den Avatar (`fabric`).

Gespeichert wird davon nichts. Das Ergebnis entsteht bei Bedarf in Bruchteilen einer Sekunde aus dem Foto,
der Browser merkt es sich danach. Braucht die Pakete der YOLO-Erkennung.
"""

import io
import threading
from functools import lru_cache
from pathlib import Path

from . import detect

# Platz am Körper -> passende Kategorien der Erkennung, Breite und Höhe des Stoffs
SLOTS = {
    "top": ({"Oberteil", "Pullover", "Jacke", "Sportkleidung"}, 180, 236),
    "layer": ({"Oberteil", "Pullover", "Jacke", "Sportkleidung"}, 180, 236),
    "bottom": ({"Hose", "Sportkleidung"}, 200, 340),
    "cap": (set(), 200, 190),
    # Nur zum Freistellen
    "shoes": ({"Schuhe"}, 0, 0),
    "dress": ({"Kleid & Rock"}, 0, 0),
    "free": (set(), 0, 0),
}

# Ein durchsichtiger Punkt, wenn sich kein Teil finden lässt
EMPTY = bytes.fromhex("524946461a000000574542505650384c0d0000002f00000010071011118888fe0700")

# Beim ersten Öffnen fragt der Browser viele Teile auf einmal an. Zwei gleichzeitig reichen.
_busy = threading.Semaphore(2)


def enabled() -> bool:
    return detect.enabled()


def _outline(image, slot: str):
    """Maske des Teils. YOLO sagt ungefähr wo, GrabCut zieht die Kante an den Farben nach."""
    import cv2
    import numpy as np

    pixels = np.asarray(image)[:, :, ::-1].copy()
    h, w = pixels.shape[:2]
    area = lambda p: (p["box"][2] - p["box"][0]) * (p["box"][3] - p["box"][1])
    found = [p for p in detect.find(image) if p["outlined"] and detect.CLASSES[p["label"]][2] in SLOTS[slot][0]] if SLOTS[slot][0] else []
    guess = np.full((h, w), cv2.GC_BGD, np.uint8)
    if found:
        rough = max(found, key=area)["mask"].astype(np.uint8)
        k = max(3, w // 40)
        around = cv2.dilate(rough, np.ones((k, k), np.uint8))
        core = cv2.erode(rough, np.ones((k * 3, k * 3), np.uint8))
        guess[around > 0] = cv2.GC_PR_BGD
        guess[rough > 0] = cv2.GC_PR_FGD
        guess[core > 0] = cv2.GC_PR_FGD
        ys, xs = np.nonzero(rough)
        cy, cx, ry, rx = int(np.median(ys)), int(np.median(xs)), int(np.ptp(ys) * .15), int(np.ptp(xs) * .12)
        if slot != "bottom":
            guess[cy - ry:cy + ry, cx - rx:cx + rx] = cv2.GC_FGD
    else:       # unbekannte Art: Das Teil liegt vermutlich in der Mitte
        guess[int(h * .08):int(h * .94), int(w * .08):int(w * .92)] = cv2.GC_PR_BGD
        cv2.ellipse(guess, (w // 2, h // 2), (int(w * .26), int(h * .28)), 0, 0, 360, cv2.GC_PR_FGD, -1)
        cv2.ellipse(guess, (w // 2, h // 2), (int(w * .1), int(h * .1)), 0, 0, 360, cv2.GC_FGD, -1)
    cv2.grabCut(pixels, guess, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
    mask = np.isin(guess, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    if found and mask.sum() < .5 * rough.sum():
        mask = rough
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        return pixels, None
    mask = (labels == 1 + stats[1:, cv2.CC_STAT_AREA].argmax()).astype(np.uint8)
    # Löcher füllen: Ein andersfarbiger Aufdruck gehört zum Teil
    edges, _ = cv2.findContours(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return pixels, cv2.drawContours(np.zeros_like(mask), edges, -1, 1, cv2.FILLED)


def _tilt(mask) -> float:
    """Winkel, bei dem das Teil am ehesten spiegelgleich ist. Kleidung ist es fast immer, also hängt sie dann gerade."""
    import cv2
    import numpy as np

    ys, xs = np.nonzero(mask)
    part = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    scale = 120 / max(part.shape)
    part = cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    pad = cv2.copyMakeBorder(part, 40, 40, 40, 40, cv2.BORDER_CONSTANT)
    h, w = pad.shape

    def symmetry(angle: float) -> float:
        turned = cv2.warpAffine(pad, cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1), (w, h))
        flipped, best = turned[:, ::-1], 0
        middle = int(round(2 * np.nonzero(turned)[1].mean() - (w - 1)))
        for shift in range(middle - 6, middle + 7, 2):
            moved = np.roll(flipped, shift, 1)
            best = max(best, (turned & moved).sum() / max(1, (turned | moved).sum()))
        return best

    straight = symmetry(0)
    angle, score = max(((a, symmetry(a)) for a in range(-16, 17, 2)), key=lambda x: x[1])
    # Nur drehen, wenn der Umriss danach wirklich spiegelgleich ist. Sonst ist er unsauber und der Winkel Zufall.
    return angle if score > straight + .015 and score > .88 else 0


@lru_cache(maxsize=300)
def shop(path: Path, slot: str) -> bytes | None:
    """Das Teil allein auf durchsichtigem Grund, mittig und etwas aufgehellt. None, wenn der Umriss nicht überzeugt."""
    import cv2
    import numpy as np
    from PIL import Image

    image = detect.open_image(path.read_bytes())
    image.thumbnail((900, 900))
    small = image.copy()
    small.thumbnail((480, 640))
    with _busy:
        _, mask = _outline(small, slot)
    if mask is None or not .03 < mask.mean() < .9:
        return None
    # Kante glätten und etwas nach innen ziehen, damit kein Saum vom Untergrund bleibt
    soft = cv2.GaussianBlur(cv2.erode(mask, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), 1.6)
    soft = cv2.resize(soft, image.size, interpolation=cv2.INTER_CUBIC)
    alpha = np.clip((soft - .35) / .3, 0, 1)
    rgb = np.asarray(image).astype(np.float32)
    # Belichtung wie im Studio: Die hellsten Stellen des Teils dürfen hell sein, dunkle Teile bleiben dunkel
    light = np.quantile(rgb[alpha > .9].max(1), .97) if (alpha > .9).any() else 255
    rgb = 255 * np.clip(rgb / 255 * min(1.25, max(1, 235 / max(light, 1))), 0, 1) ** .93
    out = Image.fromarray(np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8), "RGBA")
    if angle := _tilt(mask):
        out = out.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    out = out.crop(out.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox())
    data = io.BytesIO()
    out.save(data, "WEBP", quality=80, method=4)
    return data.getvalue()


@lru_cache(maxsize=200)
def fabric(path: Path, slot: str) -> bytes | None:
    import cv2
    import numpy as np
    from PIL import Image

    image = detect.open_image(path.read_bytes())
    image.thumbnail((480, 640))
    with _busy:
        pixels, mask = _outline(image, slot)
    if mask is None or mask.mean() < .02:
        return None
    ys, xs = np.nonzero(mask)
    top, bottom = np.quantile(ys, [.004, .996]).astype(int)
    left, right = np.quantile(xs, [.004, .996]).astype(int)
    if slot in ("top", "layer"):
        # Nur der Rumpf: in der unteren Hälfte vom Zentrum aus bis zur Kante, die Ärmel bleiben weg
        width, cx, edges = right - left, int(np.median(xs)), []
        for y in range(int(top + (bottom - top) * .5), int(top + (bottom - top) * .9), 4):
            gaps = np.nonzero(mask[y] == 0)[0]
            l, r = gaps[gaps < cx], gaps[gaps > cx]
            edges.append((l[-1] if len(l) else left, r[0] if len(r) else right))
        l, r = np.median(edges, axis=0) if edges else (left, right)
        half = float(np.clip(min(cx - l, r - cx), width * .22, width * .28))
        left, right = int(max(left, cx - half)), int(min(right, cx + half))
    # Was nicht zum Teil gehört, bekommt die Farbe des nächsten Stoffpunkts. So scheint nie das Bett durch.
    core = cv2.erode(mask, np.ones((9, 9), np.uint8))       # ohne den Rand, dort liegt oft Schatten
    _, near = cv2.distanceTransformWithLabels(1 - core, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    inside = core > 0
    lookup = np.zeros((near.max() + 1, 3), np.uint8)
    lookup[near[inside]] = pixels[inside]
    cloth = lookup[near][top:bottom + 1, left:right + 1]
    _, w, h = SLOTS[slot]
    cloth = cv2.resize(cloth, (w, h), interpolation=cv2.INTER_AREA)
    # Gezeichnet statt fotografiert: Rauschen glätten, Licht ausgleichen, wenige satte Farben
    cloth = cv2.bilateralFilter(cloth, 5, 35, 5)
    lab = cv2.cvtColor(cloth, cv2.COLOR_BGR2LAB).astype(np.float32)
    light = lab[:, :, 0]
    lab[:, :, 0] = np.clip(light - .7 * (cv2.GaussianBlur(light, (0, 0), w / 5) - light.mean()) + 6, 0, 255)
    points = lab.reshape(-1, 3)
    weight = np.float32([1, 2.5, 2.5])      # Farbtöne zählen mehr als Helligkeit, sonst gehen kleine Farbakzente unter
    cv2.setRNGSeed(1)
    _, label, centre = cv2.kmeans(points * weight, 12, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1), 1, cv2.KMEANS_PP_CENTERS)
    flat = (.75 * centre[label.ravel()] / weight + .25 * points).reshape(lab.shape)
    out = cv2.cvtColor(np.clip(flat, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    data = io.BytesIO()
    Image.fromarray(out).save(data, "WEBP", quality=70, method=4)
    return data.getvalue()
