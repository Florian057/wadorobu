import io
import os
import time

from PIL import Image

from server.db import Store
from server.main import create_app
from server.vault import MARK, Vault
from tests.test_server import client, commit, op


def jpeg(color="red", size=(400, 500)):
    img = Image.effect_noise(size, 40).convert("RGB")
    img.paste(color, (50, 50, 300, 400))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def put(store, coll, id, **data):
    store.commit([op("set", coll, id, data)])


def test_photos_are_small_shared_and_portable(tmp_path):
    c, photo = client(tmp_path), jpeg()
    head = {"content-type": "image/jpeg"}
    a = c.post("/api/photos", content=photo, headers=head).json()["id"]
    assert c.post("/api/photos", content=photo, headers=head).json()["id"] == a
    [file] = (tmp_path / "photos").iterdir()
    assert file.suffix == ".webp" and file.stat().st_size < len(photo)
    assert c.get(f"/api/photos/{a}").headers["content-type"] == "image/webp"
    assert c.get(f"/api/photos/{a}?format=jpeg").content.startswith(b"\xff\xd8\xff")
    commit(c, op("set", "items", "x", {"photoId": a}))
    c.delete(f"/api/photos/{a}")        # noch in Gebrauch
    assert file.exists()
    commit(c, op("delete", "items", "x"))
    c.delete(f"/api/photos/{a}")
    assert not file.exists()


def test_compact(tmp_path):
    c, photos = client(tmp_path), tmp_path / "photos"
    old, orphan, fresh = "a" * 32, "b" * 32, "c" * 32
    for name in (old, orphan, fresh):
        (photos / f"{name}.jpg").write_bytes(jpeg())
    os.utime(photos / f"{orphan}.jpg", (time.time() - 7200,) * 2)
    (photos / "fremd.txt").write_text("bleibt")
    commit(c, op("set", "items", "x", {"photoId": old}))
    before = c.get("/api/storage").json()["photoBytes"]
    after = c.post("/api/storage/compact").json()
    assert after["photoBytes"] < before
    assert {p.name for p in photos.iterdir()} == {f"{old}.webp", f"{fresh}.jpg", "fremd.txt"}
    assert Image.open(io.BytesIO(c.get(f"/api/photos/{old}").content)).size == (400, 500)


def test_vault_follows_the_wardrobe(tmp_path):
    out = tmp_path / "vault"
    from fastapi.testclient import TestClient
    c = TestClient(create_app(tmp_path / "data", None, out), base_url="http://localhost")
    pid = c.post("/api/photos", content=jpeg(), headers={"content-type": "image/jpeg"}).json()["id"]
    commit(c, op("set", "locations", "l1", {"name": "KA", "lat": 49.123, "lng": 8.456}), op("set", "locations", "l2", {"name": "Bei: Mama/Papa"}),
           op("set", "items", "a", {"name": "Boxer | blau", "category": "Unterhose", "styles": ["Alltag", "Casual"], "locationId": "l1", "stock": {"l1": 3, "l2": 2}, "photoId": pid}),
           op("set", "items", "b", {"name": "Boxer / blau", "locationId": "l1", "photoId": None}),
           op("set", "outfits", "o", {"date": "2026-10-08", "style": "Casual", "itemIds": ["a", "weg"], "photoId": "f" * 32}))
    note = (out / "Teile/Boxer blau.md").read_text()
    assert 'style: ["Casual"]' in note and "Unterwäsche" in note and "Unterhose" not in note       # alter Name wird übersetzt
    assert "anzahl: 5" in note and f"![[Fotos/{pid}.webp|300]]" in note and 'zuletzt: "2026-10-08"' in note
    assert "[[Standorte/KA|KA]]: 3, [[Standorte/Bei Mama Papa|Bei Mama Papa]]: 2" in note
    assert (out / "Teile/Boxer blau 2.md").exists()     # gleicher Dateiname, anderes Teil
    assert "× 3" in (out / "Standorte/KA.md").read_text()
    assert "[[Teile/Boxer blau|Boxer blau]]" in (out / "Outfits/2026-10-08.md").read_text()
    # Das Foto belegt keinen zweiten Platz
    assert os.path.samefile(out / f"Fotos/{pid}.webp", tmp_path / f"data/photos/{pid}.webp")
    everything = "".join(p.read_text() for p in out.rglob("*.md"))
    assert "49.1" not in everything and "f" * 32 not in everything      # keine Position, kein Outfit-Foto
    row = next(x for x in (out / "Kleiderschrank.md").read_text().splitlines() if "Boxer blau\\|" in x)
    assert row.replace("\\|", "").count("|") == 10


def test_vault_keeps_what_is_not_ours(tmp_path):
    store, out = Store(tmp_path / "data"), tmp_path / "vault"
    (out / "Teile").mkdir(parents=True)
    (out / "CLAUDE.md").write_text("meins")
    (out / "Teile/Hemd.md").write_text("---\ntags: x\n---\nwadorobu: \"teil/a\"\n")
    vault = Vault(out)
    put(store, "items", "a", name="Hemd")
    put(store, "items", "b", name="hose")
    vault.sync(store)
    assert vault.error == ""
    assert (out / "CLAUDE.md").read_text() == "meins"
    assert (out / "Teile/Hemd.md").read_text().startswith("---\ntags")

    # Eigener Text überlebt Umbenennen, auch bei nur geänderter Großschreibung und beim Namenstausch
    for name in ("Hemd 2", "hose"):
        path = out / f"Teile/{name}.md"
        path.write_text(path.read_text() + f"Notiz zu {name}\n")
    put(store, "items", "b", name="Hose")
    vault.sync(store)
    assert "Hose.md" in os.listdir(out / "Teile") and "hose.md" not in os.listdir(out / "Teile")
    put(store, "items", "a", name="Hose")
    put(store, "items", "b", name="Rock")
    vault.sync(store)
    assert "Notiz zu Hemd 2" in (out / "Teile/Hose.md").read_text()
    assert "Notiz zu hose" in (out / "Teile/Rock.md").read_text()
    assert sorted(os.listdir(out / "Teile")) == ["Hemd.md", "Hose.md", "Rock.md"]

    # Unverändert heißt: keine Datei wird angefasst
    stamp = (out / "Teile/Rock.md").stat().st_mtime_ns
    vault.sync(store)
    assert (out / "Teile/Rock.md").stat().st_mtime_ns == stamp

    # Gelöschtes Teil mit Notiz wandert ins Archiv
    store.commit([op("delete", "items", "b")])
    vault.sync(store)
    assert not (out / "Teile/Rock.md").exists()
    [kept] = (out / "Archiv").iterdir()
    assert "Notiz zu hose" in kept.read_text() and "wadorobu:" not in kept.read_text()
    assert MARK in (out / "Teile/Hose.md").read_text()


def test_vault_problems_do_not_stop_the_app(tmp_path):
    (tmp_path / "datei").write_text("kein Ordner")
    from fastapi.testclient import TestClient
    c = TestClient(create_app(tmp_path / "data", None, tmp_path / "datei"), base_url="http://localhost")
    assert commit(c, op("set", "items", "a", {"name": "Hemd", "hockey": "kaputt"})).status_code == 200
    assert c.get("/api/storage").json()["vaultError"]
