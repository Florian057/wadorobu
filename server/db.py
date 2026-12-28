"""Datenablage: JSON-Dokumente in SQLite, Fotos als WebP-Dateien."""

import hashlib
import io
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image

COLLECTIONS = ("locations", "items", "moves", "outfits", "settings")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PHOTO_RE = re.compile(r"^[0-9a-f]{32}$")


class MissingDocument(Exception):
    pass


def to_webp(jpeg: bytes) -> bytes | None:
    """Rechenzeit gegen Speicherplatz: gut halb so groß wie JPEG. None, wenn es nichts bringt."""
    out = io.BytesIO()
    try:
        with Image.open(io.BytesIO(jpeg)) as img:
            img.convert("RGB").save(out, "WEBP", quality=75, method=6)
    except Exception:   # Pillow wirft bei kaputten Bildern vieles. Dann bleibt das Original.
        return None
    return out.getvalue() if out.tell() < len(jpeg) else None


class Store:
    def __init__(self, data_dir: Path):
        self.photos = data_dir / "photos"
        self.photos.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "wado.db"
        old = data_dir / "wadorobu.db"      # früherer Name der App
        if old.exists() and not self.path.exists():
            old.rename(self.path)
        with self._connect() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS docs ("
                "collection TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY (collection, id))"
            )
            # Fingerabdrücke zum Wiedererkennen: `ref` gehört zu einem Schrankfoto, `worn` zu Teil und Outfit
            con.execute("CREATE TABLE IF NOT EXISTS ref_prints (photo_id TEXT PRIMARY KEY, vec BLOB)")
            con.execute("CREATE TABLE IF NOT EXISTS worn_prints (item_id TEXT, outfit_id TEXT, vec BLOB, PRIMARY KEY (item_id, outfit_id))")
            con.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, tag TEXT)")

    @contextmanager
    def _connect(self):
        """Eine Verbindung, eine Transaktion: alles oder nichts."""
        con = sqlite3.connect(self.path, timeout=10)
        try:
            with con:
                yield con
        finally:
            con.close()

    def all(self) -> dict:
        out = {c: {} for c in COLLECTIONS}
        with self._connect() as con:
            for coll, doc_id, body in con.execute("SELECT collection, id, body FROM docs"):
                if coll in out:
                    out[coll][doc_id] = json.loads(body)
        return out

    def commit(self, ops: list[dict]) -> None:
        with self._connect() as con:
            for op in ops:
                key = (op["collection"], op["id"])
                if op["type"] == "delete":
                    con.execute("DELETE FROM docs WHERE collection=? AND id=?", key)
                    continue
                data = op["data"]
                if op["type"] == "patch":
                    row = con.execute(
                        "SELECT body FROM docs WHERE collection=? AND id=?", key
                    ).fetchone()
                    if row is None:
                        raise MissingDocument("/".join(key))
                    data = {**json.loads(row[0]), **data}
                con.execute(
                    "INSERT OR REPLACE INTO docs VALUES (?,?,?)",
                    (*key, json.dumps(data, ensure_ascii=False)),
                )
            # Gelernt bleibt nur, was noch stimmt: Outfit gelöscht oder Teil herausgenommen heißt vergessen
            con.execute(
                "DELETE FROM worn_prints WHERE NOT EXISTS (SELECT 1 FROM docs i WHERE i.collection='items' AND i.id=item_id)"
                " OR NOT EXISTS (SELECT 1 FROM docs o, json_each(o.body, '$.itemIds') e"
                " WHERE o.collection='outfits' AND o.id=outfit_id AND e.value=item_id)")
            con.execute(
                "DELETE FROM ref_prints WHERE photo_id NOT IN (SELECT json_extract(body, '$.photoId') FROM docs"
                " WHERE collection='items' AND json_extract(body, '$.photoId') IS NOT NULL)")

    # Fingerabdrücke
    def missing_prints(self) -> list[tuple[str, str]]:
        """(Foto-ID, Kategorie) aller Schrankfotos ohne Fingerabdruck."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT json_extract(body, '$.photoId') p, json_extract(body, '$.category') FROM docs"
                " WHERE collection='items' AND p IS NOT NULL AND p NOT IN (SELECT photo_id FROM ref_prints) GROUP BY p").fetchall()
        return [(p, c or "") for p, c in rows if isinstance(p, str) and self.photo_path(p)]

    def add_ref_print(self, photo_id: str, vec: bytes) -> None:
        with self._connect() as con:
            con.execute("INSERT OR REPLACE INTO ref_prints VALUES (?,?)", (photo_id, vec))

    def add_worn_prints(self, outfit_id: str, prints: dict[str, bytes]) -> int:
        """Höchstens zehn Beispiele pro Teil, das älteste fliegt raus."""
        with self._connect() as con:
            row = con.execute("SELECT body FROM docs WHERE collection='outfits' AND id=?", (outfit_id,)).fetchone()
            worn = set(json.loads(row[0]).get("itemIds") or []) if row else set()
            prints = {i: v for i, v in prints.items() if i in worn}
            for item_id, vec in prints.items():
                con.execute("INSERT OR REPLACE INTO worn_prints VALUES (?,?,?)", (item_id, outfit_id, vec))
                con.execute("DELETE FROM worn_prints WHERE item_id=? AND rowid NOT IN"
                            " (SELECT rowid FROM worn_prints WHERE item_id=? ORDER BY rowid DESC LIMIT 10)", (item_id, item_id))
        return len(prints)

    def prints(self) -> list[tuple[str, bytes]]:
        """(Teil-ID, Fingerabdruck), Schrankfotos und getragene zusammen."""
        with self._connect() as con:
            return con.execute(
                "SELECT d.id, r.vec FROM docs d JOIN ref_prints r ON r.photo_id=json_extract(d.body, '$.photoId')"
                " WHERE d.collection='items' AND length(r.vec)>0 UNION ALL SELECT item_id, vec FROM worn_prints").fetchall()

    def learned(self) -> int:
        with self._connect() as con:
            return con.execute("SELECT count(*) FROM worn_prints").fetchone()[0]

    # Fotos. Die ID ist die Prüfsumme des Bildes: Dasselbe Foto liegt nur einmal auf der Platte.
    def photo_path(self, photo_id: str) -> Path | None:
        if not PHOTO_RE.match(photo_id):
            return None
        webp = self.photos / f"{photo_id}.webp"
        return webp if webp.exists() else self.photos / f"{photo_id}.jpg"

    def _write_photo(self, path: Path, data: bytes) -> None:
        tmp = path.with_name(f"{path.stem}.{secrets.token_hex(4)}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def add_photo(self, data: bytes) -> str:
        photo_id = hashlib.sha256(data).hexdigest()[:32]
        if not self.photo_path(photo_id).exists():
            webp = to_webp(data)
            self._write_photo(self.photos / f"{photo_id}{'.webp' if webp else '.jpg'}", webp or data)
        return photo_id

    def used_photos(self) -> set[str]:
        with self._connect() as con:
            return {photo for row in con.execute(
                "SELECT json_extract(body, '$.photoId'), json_extract(body, '$.shopId') FROM docs"
                " WHERE collection IN ('items', 'outfits')") for photo in row if photo}

    def delete_photo(self, photo_id: str) -> None:
        path = self.photo_path(photo_id)
        if path and photo_id not in self.used_photos():
            path.unlink(missing_ok=True)

    def sizes(self) -> dict:
        files = [p.stat().st_size for p in self.photos.iterdir() if p.suffix in (".webp", ".jpg")]
        return {"photos": len(files), "photoBytes": sum(files), "dbBytes": self.path.stat().st_size}

    def compact(self) -> None:
        """Alte JPEGs umwandeln, Fotos ohne Eintrag löschen, Datenbank zusammenschieben."""
        used = self.used_photos()
        for path in list(self.photos.iterdir()):
            if path.suffix not in (".webp", ".jpg", ".tmp"):
                continue
            if path.stem not in used:
                # Frische Dateien gehören vielleicht zu einem Teil, das gerade gespeichert wird.
                if time.time() - path.stat().st_mtime > 3600:
                    path.unlink(missing_ok=True)
            elif path.suffix == ".jpg" and (webp := to_webp(path.read_bytes())):
                self._write_photo(path.with_suffix(".webp"), webp)
                path.unlink()
        con = sqlite3.connect(self.path, timeout=10)
        try:
            con.execute("VACUUM")
        finally:
            con.close()

    # Anmeldungen im WLAN-Modus
    # `tag` hängt am Passwort: Ein neues Passwort macht alte Anmeldungen ungültig.
    def add_session(self, tag: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._connect() as con:
            con.execute("DELETE FROM sessions WHERE tag<>?", (tag,))
            con.execute("INSERT INTO sessions VALUES (?,?)", (token, tag))
        return token

    def has_session(self, token: str, tag: str) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM sessions WHERE token=? AND tag=?", (token, tag)).fetchone()
        return row is not None
