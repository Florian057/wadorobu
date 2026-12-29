"""Shop-Bilder: Claude zeichnet ein Teil oder Outfit als SVG nach.

Claude kann keine Fotos erzeugen, aber Zeichnungen als SVG-Code schreiben. Das läuft über das Programm Claude Code
auf diesem Rechner und dessen Anmeldung, also über das Abo. Ein API-Key wird hier absichtlich nie benutzt.
"""

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

MODEL = "claude-opus-5-6"
TIMEOUT = 420
SVG = "http://www.w3.org/2000/svg"
ALLOWED = {"svg", "g", "defs", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "use", "symbol", "clipPath", "mask",
           "pattern", "linearGradient", "radialGradient", "stop", "filter", "title"}      # dazu alle Filter-Bausteine fe…
SYSTEM = "Du zeichnest Kleidung als SVG für den digitalen Kleiderschrank des Nutzers. Du antwortest nur mit SVG-Code, ohne Erklärung."
RULES = """
So soll es aussehen:
- Wie ein Produktbild in einem guten Online-Shop: frontal, symmetrisch ausgelegt, glatt, ohne Person, ohne Bügel, ohne Hintergrund aus dem Foto.
- Schnitt, Proportionen, Farben, Kragen, Bündchen, Nähte, Knöpfe, Taschen, Muster, Logos und Schrift genau wie im Foto. Nichts erfinden.
- Aufdrucke und Logos als Pfade nachzeichnen, Schrift mit <text> in möglichst ähnlicher Schriftart.
- Plastisch statt flach: Verläufe für Licht und Schatten, weiche Falten mit unscharfen halbtransparenten Flächen, feine Nähte, leichte Stoffstruktur mit feTurbulence. Keine Comic-Umrisse.
- Weißer Hintergrund, ein weicher Schatten unter dem Teil, rundum etwa 6 % Rand.

Technik: ein <svg> mit viewBox="0 0 800 1000". Kein <image>, kein <style>, kein <script>, kein foreignObject, keine Links nach außen. Höchstens etwa 25 KB."""
PROMPTS = {
    "items": "Zeichne das wichtigste Kleidungsstück aus diesem Foto nach." + RULES,
    "outfits": "Zeichne das Outfit aus diesen Fotos nach: alle Teile ordentlich zusammengelegt in einem Bild, von oben nach unten wie getragen." + RULES,
}
_one = threading.Lock()      # eine Zeichnung zur Zeit, das schont das Limit


class ShopError(Exception):
    """Der Text erscheint so in der App."""


# Stand der laufenden Zeichnung. Es gibt höchstens eine, siehe `_one`.
_now = {"step": "", "since": 0.0, "text": []}


def progress() -> dict:
    """Was gerade passiert: `step` ist leer, "send", "look", "wait" oder "draw", dazu Sekunden und die Zahl gezeichneter Formen."""
    if not _now["step"]:
        return {"step": "", "seconds": 0, "shapes": 0}
    shapes = len(re.findall(r"<(?:path|rect|circle|ellipse|line|polyline|polygon|text|use)\b", "".join(_now["text"])))
    return {"step": _now["step"], "seconds": round(time.monotonic() - _now["since"]), "shapes": shapes}


def _follow(line: str) -> bool:
    """Eine Zeile von Claude Code auswerten. True, wenn sie nur den Zwischenstand meldet."""
    try:
        row = json.loads(line)
    except ValueError:
        return False
    if not isinstance(row, dict):
        return False
    if row.get("type") == "system" and "retry" in str(row.get("subtype")):
        _now["step"] = "wait"
    if row.get("type") != "stream_event":
        return False
    event = row.get("event") or {}
    if event.get("type") == "message_start":
        _now.update(step="look", text=[])
    text = (event.get("delta") or {}).get("text")
    if text:
        _now["text"].append(text)
        _now["step"] = "draw"
    return True


def program() -> str | None:
    """Als Dienst gestartet kennt der Server den Suchpfad des Nutzers oft nicht. Deshalb auch an den üblichen Orten suchen."""
    home = Path.home()
    places = [home / ".local/bin", home / ".npm-global/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / "AppData/Roaming/npm"]
    return shutil.which("claude") or shutil.which("claude", path=os.pathsep.join(map(str, places)))


def enabled() -> bool:
    return program() is not None


def _ask(prompt: str, photos: list[bytes]) -> str:
    # Ohne diese Variablen bleibt nur die Anmeldung mit dem Abo. Sonst liefe es womöglich über einen bezahlten API-Key.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(p).decode()}} for p in photos[:8]]
    message = {"type": "user", "message": {"role": "user", "content": [*content, {"type": "text", "text": prompt}]}}
    # Keine Werkzeuge, keine eigenen Einstellungen, kein gespeicherter Verlauf: nur Fotos hinein und Text heraus
    command = [program(), "-p", "--model", MODEL, "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", "--system-prompt", SYSTEM]
    lines, late = [], threading.Event()
    with tempfile.TemporaryDirectory(prefix="wado-") as folder, tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors:
        try:
            run = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8", errors="replace",
                                   cwd=folder, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            raise ShopError("Das Programm Claude Code ließ sich nicht starten.") from e
        stop = threading.Timer(TIMEOUT, lambda: (late.set(), run.kill()))
        stop.start()
        try:
            try:
                run.stdin.write(json.dumps(message) + "\n")
                run.stdin.close()
            except OSError:         # Claude Code ist schon beendet. Warum, steht in seiner Ausgabe.
                pass
            for line in run.stdout:
                if not _follow(line):
                    lines.append(line)
            run.wait()
        finally:
            stop.cancel()
            if run.poll() is None:
                run.kill()
                run.wait()
            run.stdout.close()
        errors.seek(0)
        trouble = errors.read()[-300:]
    if late.is_set():
        raise ShopError("Claude hat zu lange gebraucht. Versuch es noch mal.")
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("type") == "result":
            text = str(row.get("result") or "")
            if not row.get("is_error"):
                return text
            print(f"  Claude Code meldet: {text[:300]}", flush=True)
            if re.search(r"log ?in|authenticat|oauth", text, re.I):
                raise ShopError("Claude Code ist auf dem Rechner nicht angemeldet. Öffne dort ein Terminal, starte „claude“ und melde dich an.")
            if "limit" in text.lower():
                raise ShopError("Das Limit deines Claude-Abos ist gerade erreicht. Versuch es später noch mal.")
            raise ShopError("Claude konnte das Bild nicht zeichnen.")
    print(f"  Claude Code ohne Antwort: {trouble}", flush=True)
    raise ShopError("Claude hat nicht geantwortet. Ist Claude Code auf dem Rechner aktuell?")


def clean(text: str) -> str:
    """Nur das SVG, nur Zeichen-Elemente, keine Verweise nach außen, feste Größe."""
    found = re.search(r"<svg\b.*</svg>", text, re.S)
    if not found or "<!" in re.sub(r"<!--.*?-->", "", found[0], flags=re.S):
        raise ShopError("Claude hat keine Zeichnung geliefert. Versuch es noch mal.")
    source = found[0] if "xmlns=" in found[0][:600] else found[0].replace("<svg", f'<svg xmlns="{SVG}"', 1)
    try:
        root = ET.fromstring(source)
    except ET.ParseError as e:
        raise ShopError("Die Zeichnung ist unvollständig. Versuch es noch mal.") from e
    for parent in list(root.iter()):
        for child in list(parent):
            name = str(child.tag).removeprefix(f"{{{SVG}}}")
            if name not in ALLOWED and not re.fullmatch(r"fe(?!Image)[A-Z]\w+", name):
                parent.remove(child)
        for key, value in list(parent.attrib.items()):
            outside = re.search(r"url\(\s*['\"]?(?!#|['\"])", value) or (key.endswith("href") and not value.startswith("#"))
            if key.lower().startswith("on") or outside:
                del parent.attrib[key]
    root.attrib.setdefault("viewBox", "0 0 800 1000")
    root.set("width", "960")
    root.set("height", "1200")
    ET.register_namespace("", SVG)
    return ET.tostring(root, encoding="unicode")


def create(kind: str, photos: list[bytes]) -> str:
    """kind: "items" oder "outfits". photos: JPEGs, bei einem Outfit ohne eigenes Foto die Fotos seiner Teile. Liefert ein SVG."""
    if not _one.acquire(blocking=False):
        raise ShopError("Claude zeichnet gerade schon ein Bild. Warte, bis es fertig ist.")
    _now.update(step="send", since=time.monotonic(), text=[])
    try:
        return clean(_ask(PROMPTS[kind], photos))
    finally:
        _now.update(step="", text=[])
        _one.release()
