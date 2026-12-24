"""Teile aus dem Schrankfoto lesen: freigestellt wie im Online-Shop (`shop`) und als Schnitt für den Avatar (`pattern`).

Gespeichert wird davon nichts. Das Ergebnis entsteht bei Bedarf in Bruchteilen einer Sekunde aus dem Foto,
der Browser merkt es sich danach. Braucht die Pakete der YOLO-Erkennung.
"""

import io
import threading
from functools import lru_cache
from pathlib import Path

from . import detect

# Platz am Körper -> passende Kategorien der Erkennung
SLOTS = {
    "top": {"Oberteil", "Pullover", "Jacke", "Sportkleidung"},
    "layer": {"Oberteil", "Pullover", "Jacke", "Sportkleidung"},
    "bottom": {"Hose", "Sportkleidung"},
    "cap": set(),
    # Nur zum Freistellen
    "shoes": {"Schuhe"},
    "dress": {"Kleid & Rock"},
    "free": set(),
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
    found = [p for p in detect.find(image) if p["outlined"] and detect.CLASSES[p["label"]][2] in SLOTS[slot]] if SLOTS[slot] else []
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


# ---------- Schnitt für den Avatar ----------

def _hex(lab) -> str:
    """Farbe wie im Zeichentrick: etwas heller und satter als im Zimmerlicht."""
    import cv2
    import numpy as np

    light, a, b = (float(v) for v in lab)
    grey = np.hypot(a, b) < 5       # Grau und Schwarz sollen nicht farbstichig werden
    light = 100 * (light / 100) ** .74
    lab = np.float32([[[light, a * (.4 if grey else 1.35), b * (.4 if grey else 1.35)]]])
    r, g, b = (cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)[0, 0] * 255).clip(0, 255).round().astype(int)
    return f"#{r:02x}{g:02x}{b:02x}"


def _far(a, b):
    """Farbabstand. Helligkeit zählt halb, sonst gälten Falten als eigene Farbe."""
    import numpy as np

    d = np.asarray(a, np.float32) - np.asarray(b, np.float32)
    return np.sqrt((d[..., 0] * .5) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)


def _palette(points, k: int):
    import cv2
    import numpy as np

    cv2.setRNGSeed(1)
    stop = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 15, .5)
    _, label, centre = cv2.kmeans(points.astype(np.float32), k, None, stop, 2, cv2.KMEANS_PP_CENTERS)
    return label.ravel(), centre


def _bands(body) -> list[dict]:
    """Quer laufende Muster als Streifen von oben nach unten: Grundfarbe, zweite Farbe, Motiv, Anteil an der Höhe."""
    import cv2
    import numpy as np

    h, w = 380, 220
    body = cv2.resize(body, (w, h), interpolation=cv2.INTER_AREA)
    # Muster liegen selten ganz gerade: den Winkel suchen, bei dem sich die Zeilen am stärksten unterscheiden
    def ripple(field):
        line = field.mean(1)
        return float(np.sqrt(((line - cv2.blur(line, (1, 75))) ** 2).sum(1).mean()))

    best = None
    for angle in np.arange(-12, 12.1, 1.5):
        turn = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
        rows = cv2.warpAffine(body, turn, (w, h), borderMode=cv2.BORDER_REPLICATE)[22:-22, 28:-28]
        # Auch links und rechts außen muss es wechseln, sonst ist es ein Aufdruck
        wide = rows.shape[1]
        power = min(ripple(rows), ripple(rows[:, :wide // 6]), ripple(rows[:, -(wide // 6):]))
        if best is None or power > best[0]:
            best = (power, rows)
    power, rows = best
    if power < 5:
        return []
    label, centre = _palette(rows.reshape(-1, 3), 5)
    share = np.eye(5)[label.reshape(rows.shape[:2])].mean(1)
    # Benachbarte Zeilen zusammenlegen, bis nur noch deutlich verschiedene Streifen übrig sind
    parts = [(n, n + 1) for n in range(len(share))]
    mean = lambda p: share[p[0]:p[1]].mean(0)
    while len(parts) > 2:
        cost = [np.linalg.norm((mean(a) - mean(b)) @ centre) * np.sqrt((a[1] - a[0]) * (b[1] - b[0]) / (b[1] - a[0]))
                for a, b in zip(parts, parts[1:])]
        n = int(np.argmin(cost))
        if len(parts) <= 18 and cost[n] > 14:
            break
        parts[n:n + 2] = [(parts[n][0], parts[n + 1][1])]
    # Unscharfe Kanten zwischen zwei Streifen sind kein eigener Streifen
    while len(parts) > 2 and min(b - a for a, b in parts) < len(share) * .018:
        n = min(range(len(parts)), key=lambda n: parts[n][1] - parts[n][0])
        near = [m for m in (n - 1, n + 1) if 0 <= m < len(parts)]
        m = min(near, key=lambda m: np.linalg.norm((mean(parts[n]) - mean(parts[m])) @ centre))
        a, b = min(n, m), max(n, m)
        parts[a:b + 1] = [(parts[a][0], parts[b][1])]
    out = []
    for a, b in parts:
        rim = round((b - a) * .2)       # das Motiv steht in der Mitte des Streifens
        own = share[a + rim:b - rim].mean(0)
        first = int(own.argmax())
        # Zweite Farbe ist die auffälligste mit genug Fläche, nicht die nächstähnliche
        second = int((_far(centre, centre[first]) * (own > .14)).argmax())
        mixed = own[second] > .14 and _far(centre[first], centre[second]) > 12
        size = (b - a) / len(share)
        out.append({"c": _hex(centre[first]), "h": round(size, 3),
                    **({"c2": _hex(centre[second]), "m": "raute" if size > .075 else "zacke" if size > .045 else "strich"} if mixed else {})})
    return out if len(out) > 2 else []


def _art(area, inside, main, limit: float) -> dict | None:
    """Aufdruck, Logo oder Stickerei als flache Farbflächen nachgezeichnet. Koordinaten von 0 bis 1000 im Ausschnitt `area`."""
    import cv2
    import numpy as np

    h, w = area.shape[:2]
    other = ((_far(area, main) > 17) & (inside > 0)).astype(np.uint8)
    k = max(3, w // 22) | 1
    near = cv2.morphologyEx(other, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, label, stats, middle = cv2.connectedComponentsWithStats(near)
    # Was den Rand berührt, ist Naht, Kragen oder Untergrund
    good = [i for i in range(1, n) if stats[i][0] > 1 and stats[i][1] > 1 and stats[i][0] + stats[i][2] < w - 1 and stats[i][1] + stats[i][3] < h - 1
            and stats[i][4] > w * h * .0012 and stats[i][2] > w * .035]
    if not good:
        return None
    big = max(good, key=lambda i: stats[i][4])
    x, y, bw, bh, size = stats[big]
    if size > w * h * limit:
        return None
    x0, y0, x1, y1 = max(0, x - 2), max(0, y - 2), min(w, x + bw + 2), min(h, y + bh + 2)
    zoom = max(1, min(6, 260 / max(bw, bh)))
    spot = cv2.resize(area[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    spot = cv2.bilateralFilter(spot, 7, 18, 5)
    mask = cv2.resize((label[y0:y1, x0:x1] == big).astype(np.uint8), (spot.shape[1], spot.shape[0]), interpolation=cv2.INTER_NEAREST)
    # Grundfarbe und höchstens drei weitere
    points = spot[mask > 0]
    ids, centre = _palette(points, 4)
    full = np.full(mask.shape, -1)
    full[mask > 0] = ids
    shapes = []
    for c in sorted(range(4), key=lambda c: -(ids == c).sum()):
        if _far(centre[c], main) < 11:
            continue
        flat = cv2.morphologyEx((full == c).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        edges, _ = cv2.findContours(flat, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        path = ""
        for e in sorted(edges, key=cv2.contourArea, reverse=True)[:24]:
            if cv2.contourArea(e) < mask.size * .0012:
                break
            e = cv2.approxPolyDP(e, 1.3, True)[:, 0]
            if len(e) > 2:
                path += "M" + "L".join(f"{round((x0 + px / zoom) / w * 1000)} {round((y0 + py / zoom) / h * 1000)}" for px, py in e) + "Z"
        if path:
            shapes.append({"c": _hex(centre[c]), "d": path})
    return {"box": [round(v) for v in (x0 / w * 1000, y0 / h * 1000, x1 / w * 1000, y1 / h * 1000)], "shapes": shapes} if shapes else None


@lru_cache(maxsize=300)
def pattern(path: Path, slot: str) -> dict:
    """Woraus das Teil besteht, damit der Avatar es zeichnen kann: Farben, Ärmel, Verschluss, Streifen, Aufdruck, Weite.

    Leer, wenn sich kein Teil finden lässt. Dann zeichnet der Avatar nach Name und eingetragener Farbe.
    """
    import cv2
    import numpy as np

    image = detect.open_image(path.read_bytes())
    image.thumbnail((640, 640))
    with _busy:
        pixels, mask = _outline(image, slot)
    if mask is None or not .02 < mask.mean() < .92:
        return {}
    if angle := _tilt(mask):
        h, w = mask.shape
        turn = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
        pixels = cv2.warpAffine(pixels, turn, (w, h), borderMode=cv2.BORDER_REPLICATE)
        mask = cv2.warpAffine(mask, turn, (w, h), flags=cv2.INTER_NEAREST)
    ys, xs = np.nonzero(mask)
    top, bottom = np.quantile(ys, [.004, .996]).astype(int)
    left, right = np.quantile(xs, [.004, .996]).astype(int)
    high, wide = bottom - top, right - left
    if high < 40 or wide < 40:
        return {}
    lab = cv2.cvtColor(pixels.astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
    lab = cv2.medianBlur(lab, 3)
    core = cv2.erode(mask, np.ones((7, 7), np.uint8))

    def color(y0, y1, x0, x1):
        """Mittlere Farbe eines Felds, None bei zu wenig Stoff."""
        y0, y1, x0, x1 = (max(0, int(v)) for v in (y0, y1, x0, x1))
        found = lab[y0:y1, x0:x1][core[y0:y1, x0:x1] > 0]
        return np.median(found, 0) if len(found) > 25 else None

    def main_color(y0, y1, x0, x1):
        """Die häufigste Farbe, nicht der Mittelwert: Der wäre bei zwei Farben keine von beiden."""
        found = lab[int(y0):int(y1), int(x0):int(x1)][core[int(y0):int(y1), int(x0):int(x1)] > 0]
        if len(found) < 100:
            return None
        ids, centre = _palette(found, 3)
        return centre[np.bincount(ids).argmax()]

    if slot == "cap":
        cx = (left + right) / 2
        main = main_color(top, top + high * .6, left, right)
        if main is None:
            return {}
        out = {"main": _hex(main)}
        brim = color(bottom - high * .22, bottom - high * .06, cx - wide * .25, cx + wide * .25)
        if brim is not None and _far(brim, main) > 16:
            out["brim"] = _hex(brim)
        y0, y1, x0, x1 = int(top + high * .1), int(top + high * .68), int(left + wide * .06), int(right - wide * .02)
        if art := _art(lab[y0:y1, x0:x1], mask[y0:y1, x0:x1], main, .6):
            out["art"] = {**art, "size": [x1 - x0, y1 - y0]}
        return out

    if slot == "bottom":
        main = main_color(top + high * .15, bottom, left, right)
        if main is None:
            return {}
        out = {"main": _hex(main), "short": bool(high < wide * 1.25)}
        low = mask[int(top + high * .72):int(top + high * .9), left:right].sum(1)
        out["fit"] = "weit" if np.median(low) / 2 > high * .2 else "eng" if np.median(low) / 2 < high * .13 else "normal"
        waist = color(top, top + high * .07, left + wide * .25, right - wide * .25)
        if waist is not None and _far(waist, main) > 18:
            out["waist"] = _hex(waist)
        # Jeans: blau, und deutlich ungleichmäßig gewaschen
        _, a, b = main
        out["denim"] = bool(b < -7 and lab[core > 0][:, 0].std() > 6)
        return out

    # Oberteile: den Rumpf suchen, vom Zentrum aus bis zur Kante. Die Ärmel liegen links und rechts davon.
    cx, edges = int(np.median(xs)), []
    for y in range(int(top + high * .5), int(top + high * .9), 4):
        gaps = np.nonzero(mask[y] == 0)[0]
        l, r = gaps[gaps < cx], gaps[gaps > cx]
        edges.append((l[-1] if len(l) else left, r[0] if len(r) else right))
    l, r = np.median(edges, axis=0) if edges else (left, right)
    half = float(np.clip((r - l) / 2, wide * .2, wide * .36))
    cx = (l + r) / 2 if r - l < wide * .8 else cx
    l, r = max(left, cx - half), min(right, cx + half)
    main = main_color(top + high * .25, top + high * .85, cx - half * .6, cx + half * .6)
    if main is None:
        return {}
    out = {"main": _hex(main)}
    # Wie weit reichen die Ärmel nach unten?
    reach = []
    for side in (mask[:, left:int(max(left + 1, l - wide * .02))], mask[:, int(min(right - 1, r + wide * .02)):right]):
        rows = np.nonzero(side.sum(1) > 2)[0]
        reach.append((rows.max() - top) / high if len(rows) else 0)
    out["sleeve"] = "lang" if max(reach) > .6 else "kurz" if max(reach) > .15 else "ohne"
    y0, y1 = int(top + high * .1), int(top + high * .94)
    if bands := _bands(lab[y0:y1, int(cx - half * .8):int(cx + half * .8)]):
        out["bands"] = bands
    else:
        sides = [color(top + high * .5, top + high * .85, l, l + half * .22), color(top + high * .5, top + high * .85, r - half * .22, r)]
        if all(s is not None and _far(s, main) > 15 for s in sides):
            out["side"] = _hex(np.mean(sides, 0))
        y0, y1, x0, x1 = int(top + high * .16), int(top + high * .85), int(cx - half * .72), int(cx + half * .72)
        if art := _art(lab[y0:y1, x0:x1], mask[y0:y1, x0:x1], main, .7):
            out["art"] = {**art, "size": [x1 - x0, y1 - y0]}
        # Reißverschluss oder Knopfleiste: ein schmaler andersfarbiger Strich in der Mitte
        def line(a, b):
            strip = lab[int(top + high * a):int(top + high * b), int(cx - half * .3):int(cx + half * .3)]
            return float((_far(strip, main) > 13).mean(0).max()) if strip.size else 0
        if line(.08, .2) > .6:
            out["close"] = "ganz" if line(.3, .8) > .6 else "halb"
    # Kragen: der schmale Streifen direkt unter der Kante des Halsausschnitts
    cols = [c for c in range(int(cx - half * .4), int(cx + half * .4)) if mask[:, c].any()]
    edge = [lab[mask[:, c].argmax() + 3:mask[:, c].argmax() + 3 + max(3, int(high * .025)), c] for c in cols]
    if edge and _far(collar := np.median(np.concatenate(edge), 0), main) > 14:
        out["collar"] = _hex(collar)
    return out
