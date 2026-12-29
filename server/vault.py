"""Schreibt den Kleiderschrank als Obsidian-Vault: ein Ordner mit Markdown-Notizen und Fotos.

Der Vault ist eine Ansicht der Datenbank. Die App überschreibt ihre Notizen, liest sie aber nie zurück.
Eigener Text unter der Trennlinie `MARK` bleibt erhalten. Dateien, die nicht von hier stammen, bleiben unberührt.
Fotos sind Hardlinks: dieselbe Datei an zweiter Stelle, ohne zusätzlichen Platz.
"""

import json
import os
import re
import shutil
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

from .db import PHOTO_RE, Store

MARK = "%% Ab hier gehört die Notiz dir. Alles darüber schreibt Wado neu. %%"
OLD_MARK = MARK.replace("Wado", "Wadorobu")      # früherer Name der App
OWN = re.compile(r"\A---\n(?:(?!---\n).*\n)*?wado(?:robu)?: \"?([^\"\n]+)\"?\n")
# Frühere Style-Namen, wie in app/app.js
OLD_CATEGORIES = {"Unterhose": "Unterwäsche"}
OLD_STYLES = {"Alltag": "Casual", "Gemütlich": "Casual", "Streetwear": "Casual", "Schick": "Business", "Performative": "Stylisch", "Smart Casual": "Stylisch", "Statement": "Stylisch"}
GUIDE = """# Kleiderschrank

Dieser Ordner ist der Kleiderschrank des Nutzers, geschrieben von der App Wado.

- `Kleiderschrank.md`: alle Teile in einer Tabelle, mit Standort, Anzahl und wie oft getragen. Hier anfangen.
- `Teile/`: eine Notiz pro Kleidungsstück mit Foto. `anzahl` zählt gleiche Stücke, zum Beispiel fünf gleiche Unterhosen.
- `Standorte/`: was an welchem Ort liegt.
- `Outfits/`: was an welchem Tag getragen wurde, als Liste von Teilen.
- `Fotos/`: Bilder der Teile. Nicht ändern oder löschen, es sind die Originale der App.

Regeln:

- Für Outfits nur Teile vorschlagen, die am gefragten Standort liegen. Ist der Standort unklar, nachfragen.
- Styles sind Sport, Business, Stylisch (bewusst gestylt, auffällig) und Casual.
- Die App liest Änderungen hier nicht zurück. Umzüge, neue Teile und Korrekturen macht der Nutzer in der App.
- Eigene Notizen nur unter die Trennlinie einer Notiz schreiben oder in eine neue Datei. Alles darüber wird überschrieben.
"""


def _line(value) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _file_name(text: str) -> str:
    """Erlaubt in Dateisystemen, in Obsidian-Links und in Tabellen."""
    text = unicodedata.normalize("NFC", re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", text))
    return " ".join(text.split()).strip(". ")[:80].strip(". ") or "Ohne Namen"


def _category(value) -> str:
    return OLD_CATEGORIES.get(_line(value), _line(value))


def _style(value) -> str:
    return OLD_STYLES.get(_line(value), _line(value))


def _key(path: Path) -> str:
    return unicodedata.normalize("NFC", str(path)).casefold()


def _link(path: Path, table: bool = False) -> str:
    return f"[[{path.with_suffix('').as_posix()}{chr(92) if table else ''}|{path.stem}]]"


def _front(owner: str, **fields) -> str:
    lines = [f"wado: {json.dumps(owner)}"]
    lines += [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items() if v not in ("", None, [])]
    return "---\n" + "\n".join(lines) + "\n---\n"


def stock(item: dict) -> dict[str, int]:
    """Standort -> Anzahl. Ein einzelnes Teil hat nur `locationId`."""
    many = item.get("stock")
    if isinstance(many, dict):
        many = {k: v for k, v in many.items() if isinstance(v, int) and v > 0}
        if many:
            return many
    return {item.get("locationId") or "": 1}


class Vault:
    def __init__(self, path: Path):
        self.path = path
        self.error = ""
        self._lock = threading.Lock()

    def sync(self, store: Store) -> None:
        """Bringt den Ordner auf den Stand der Datenbank. Ein Fehler hier darf die App nie aufhalten."""
        with self._lock:
            try:
                self._write(store)
                self.error = ""
            except Exception as e:
                self.error = str(e)
                print(f"  Der Obsidian-Vault ließ sich nicht schreiben: {e}", flush=True)

    def _own_notes(self) -> dict[str, tuple[Path, str]]:
        found = {}
        for path in sorted([*self.path.glob("*.md"), *(p for d in ("Teile", "Standorte", "Outfits") for p in (self.path / d).glob("*.md"))]):
            try:
                text = path.read_text("utf-8")
            except UnicodeDecodeError:
                continue
            match = OWN.match(text)
            if match:
                found.setdefault(match[1], (path, text))
        return found

    def _write(self, store: Store) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        old = self._own_notes()
        ours = {_key(p) for p, _ in old.values()}
        taken: set[str] = set()

        def claim(owner: str, folder: str, name: str) -> Path:
            """Freier Dateiname. Gleiche Namen werden durchgezählt."""
            n = 1
            while True:
                rel = Path(folder) / f"{name}{f' {n}' if n > 1 else ''}.md"
                full = self.path / rel
                if _key(full) not in taken and (_key(full) in ours or not full.exists()):
                    taken.add(_key(full))
                    return rel
                n += 1

        data = store.all()
        by_age = lambda docs: sorted(docs.items(), key=lambda d: (str(d[1].get("createdAt", "")).zfill(20), d[0]))
        places = {i: claim(f"standort/{i}", "Standorte", _file_name(_line(d.get("name")))) for i, d in by_age(data["locations"])}
        parts = {i: claim(f"teil/{i}", "Teile", _file_name(_line(d.get("name")))) for i, d in by_age(data["items"])}
        outfits = {i: d for i, d in by_age(data["outfits"]) if re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("date")))}
        days = {i: claim(f"outfit/{i}", "Outfits", d["date"]) for i, d in outfits.items()}

        worn: dict[str, set[str]] = {}
        for d in outfits.values():
            for item_id in d.get("itemIds") or []:
                worn.setdefault(item_id, set()).add(d["date"])

        def where(item: dict, table: bool = False) -> str:
            at = stock(item)
            names = [(_link(places[k], table) if k in places else "ohne Standort", n) for k, n in at.items()]
            return ", ".join(f"{name}: {n}" if len(names) > 1 else name for name, n in names)

        notes: dict[str, tuple[Path, str]] = {}
        photos: set[str] = set()
        rows = []
        for i, d in data["items"].items():
            rel, at, dates = parts[i], stock(d), sorted(worn.get(i, ()))
            hockey, other = d.get("hockey") or {}, d.get("sport") or {}
            sport = "Hockey" if hockey else _line(other.get("name"))
            styles = list(dict.fromkeys(_style(s) for s in d.get("styles") or []))
            body = f"# {_line(d.get('name')) or 'Ohne Namen'}\n\n"
            photo = store.photo_path(d.get("photoId") or "")
            if photo and photo.exists():
                photos.add(photo.name)
                body += f"![[Fotos/{photo.name}|300]]\n\n"
            body += f"Liegt in {where(d)}\n"
            notes[f"teil/{i}"] = rel, _front(
                f"teil/{i}", art="Teil", kategorie=_category(d.get("category")), farbe=_line(d.get("color")), style=styles,
                standort=[_link(places[k]) for k in at if k in places], anzahl=sum(at.values()),
                sport=sport, sportteil=_line((hockey or other).get("type")), nummer=_line(hockey.get("number")), trikotsatz=_line(hockey.get("kit")),
                getragen=len(dates), zuletzt=dates[-1] if dates else "",
            ) + body
            rows.append((rel.stem.casefold(), "| " + " | ".join([
                _link(rel, True), _category(d.get("category")), _line(d.get("color")), ", ".join(styles),
                " ".join(filter(None, [sport, _line((hockey or other).get("type")), _line(hockey.get("number")), _line(hockey.get("kit"))])), where(d, True),
                str(sum(at.values())), str(len(dates)), dates[-1] if dates else ""]) + " |"))

        for i, d in data["locations"].items():
            here = sorted((parts[k].stem.casefold(), f"- {_link(parts[k])}{f' × {n}' if n > 1 else ''}")
                          for k, item in data["items"].items() if (n := stock(item).get(i)))
            total = sum(stock(item).get(i, 0) for item in data["items"].values())
            notes[f"standort/{i}"] = places[i], _front(f"standort/{i}", art="Standort", teile=total) \
                + f"# {_line(d.get('name')) or 'Ohne Namen'}\n\n" + ("\n".join(x for _, x in here) or "Hier liegt nichts.") + "\n"

        for i, d in outfits.items():
            links = [_link(parts[k]) for k in d.get("itemIds") or [] if k in parts]
            notes[f"outfit/{i}"] = days[i], _front(f"outfit/{i}", art="Outfit", datum=d["date"], style=_style(d.get("style"))) \
                + f"# {d['date']}\n\n" + ("\n".join("- " + x for x in links) or "Keine Teile zugeordnet.") + "\n"

        head = "| Teil | Kategorie | Farbe | Style | Sport | Standort | Anzahl | Getragen | Zuletzt |\n|---|---|---|---|---|---|---|---|---|\n"
        notes["schrank"] = claim("schrank", "", "Kleiderschrank"), _front("schrank", art="Übersicht") \
            + "# Kleiderschrank\n\n" + head + "\n".join(r for _, r in sorted(rows)) + "\n"
        # Eine fremde CLAUDE.md gehört schon jemandem. Dann keine zweite daneben legen.
        guide = self.path / "CLAUDE.md"
        if "anleitung" in old or not guide.exists():
            notes["anleitung"] = Path("CLAUDE.md"), _front("anleitung") + GUIDE

        self._photos(store, photos)
        for owner, (rel, text) in notes.items():
            path = self.path / rel
            before, was = old.get(owner, (None, ""))
            tail = self._tail(was)
            text += f"\n{MARK}\n{tail}"
            if before and before != path and _key(before) == _key(path):
                before.rename(path)     # nur Groß- und Kleinschreibung geändert
            if text != was or before != path:
                self._save(path, text)
        targets = {_key(self.path / rel) for rel, _ in notes.values()}
        for owner, (path, text) in old.items():
            if owner not in notes and self._tail(text).strip():
                self._archive(path, text)
            if _key(path) not in targets:
                path.unlink(missing_ok=True)

    @staticmethod
    def _tail(text: str) -> str:
        if not text:
            return ""
        for mark in (MARK, OLD_MARK):
            if mark in text:
                return text.split(mark, 1)[1].removeprefix("\n")
        # Trennlinie gelöscht: Was von wem ist, lässt sich nicht mehr sagen. Lieber alles behalten.
        return text.split("\n---\n", 1)[-1]

    @staticmethod
    def _save(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, "utf-8")
        tmp.replace(path)

    def _archive(self, path: Path, text: str) -> None:
        """Das Teil ist gelöscht, aber jemand hat etwas dazu notiert."""
        n, stamp = 1, datetime.now().strftime("%Y-%m-%d")
        while (target := self.path / "Archiv" / f"{path.stem} {stamp}{f' {n}' if n > 1 else ''}.md").exists():
            n += 1
        self._save(target, re.sub(r"(?m)^wado(?:robu)?: .*\n", "", text, count=1))

    def _photos(self, store: Store, wanted: set[str]) -> None:
        folder = self.path / "Fotos"
        folder.mkdir(exist_ok=True)
        for path in folder.iterdir():
            if path.name not in wanted and PHOTO_RE.match(path.stem) and path.suffix in (".webp", ".jpg"):
                path.unlink()
        for name in wanted:
            target = folder / name
            if target.exists():
                continue
            try:
                os.link(store.photos / name, target)
            except OSError:     # anderes Laufwerk
                shutil.copy2(store.photos / name, target)
