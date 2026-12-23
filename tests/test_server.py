import base64
import io
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from server import analyze, detect, match
from server.db import Store
from server.main import create_app

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 50


def client(tmp_path, password=None):
    return TestClient(create_app(tmp_path, password), base_url="http://localhost")


def commit(c, *ops):
    return c.post("/api/commit", json={"ops": list(ops)})


def op(kind, coll, id, data=None):
    return {"type": kind, "collection": coll, "id": id, "data": data}


@pytest.fixture(autouse=True)
def no_claude(monkeypatch):
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "WADOROBU_CLAUDE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("WADOROBU_YOLO", "/gibt/es/nicht.pt")     # nie das echte Modell


def test_data_survives_restart(tmp_path):
    c = client(tmp_path)
    assert commit(c, op("set", "items", "a", {"name": "Hemd", "locationId": "x"}),
                  op("patch", "items", "a", {"locationId": "y"})).status_code == 200
    assert client(tmp_path).get("/api/data").json()["items"] == {"a": {"name": "Hemd", "locationId": "y"}}
    commit(c, op("delete", "items", "a"))
    assert c.get("/api/data").json()["items"] == {}


def test_commit_is_all_or_nothing(tmp_path):
    c = client(tmp_path)
    r = commit(c, op("set", "moves", "m", {"at": "1"}), op("patch", "items", "weg", {"locationId": "y"}))
    assert r.status_code == 409
    assert c.get("/api/data").json()["moves"] == {}


def test_rejects_bad_input(tmp_path):
    c = client(tmp_path)
    assert commit(c, op("set", "fremd", "a", {})).status_code == 422
    assert commit(c, op("set", "items", "../a", {})).status_code == 422
    assert commit(c, op("set", "items", "a")).status_code == 422


def test_photos(tmp_path):
    c = client(tmp_path)
    head = {"content-type": "image/jpeg"}
    pid = c.post("/api/photos", content=JPEG, headers=head).json()["id"]
    assert c.get(f"/api/photos/{pid}").content == JPEG
    assert c.post("/api/photos", content=b"<svg>", headers=head).status_code == 415
    assert c.post("/api/photos", content=JPEG, headers={"content-type": "text/plain"}).status_code == 415
    assert c.post("/api/photos", content=JPEG + b"x" * (15 * 1024 * 1024), headers=head).status_code == 413
    c.delete(f"/api/photos/{pid}")
    assert c.get(f"/api/photos/{pid}").status_code == 404
    assert c.get("/api/photos/..%2Fwadorobu.db").status_code == 404


def test_password_mode(tmp_path):
    c = client(tmp_path, "geheim")
    assert c.get("/api/data").status_code == 401
    assert commit(c, op("set", "items", "a", {})).status_code == 401
    assert c.get("/api/photos/" + "0" * 32).status_code == 401
    assert c.get("/").status_code == 200  # die Anmeldeseite selbst
    assert c.post("/api/login", json={"password": "falsch"}).status_code == 401
    assert c.post("/api/login", json={"password": "geheim"}).status_code == 200
    assert c.get("/api/data").status_code == 200


def test_new_password_ends_old_sessions(tmp_path):
    old = client(tmp_path, "alt")
    old.post("/api/login", json={"password": "alt"})
    cookies = {"wadorobu_session": old.cookies["wadorobu_session"]}
    assert client(tmp_path, "alt").get("/api/data", cookies=cookies).status_code == 200
    assert client(tmp_path, "neu").get("/api/data", cookies=cookies).status_code == 401


def test_login_is_throttled(tmp_path):
    c = client(tmp_path, "geheim")
    codes = [c.post("/api/login", json={"password": "x"}).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_foreign_host_rejected_without_password(tmp_path):
    assert client(tmp_path).get("/api/data", headers={"host": "boese.example"}).status_code == 400


def test_analyze(tmp_path, monkeypatch):
    c = client(tmp_path)
    body = {"photo": base64.b64encode(JPEG).decode()}
    assert c.post("/api/analyze/item", json=body).status_code == 503
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(analyze, "analyze", lambda kind, photo, w: {"kind": kind, "ok": photo == JPEG})
    assert c.post("/api/analyze/item", json=body).json() == {"kind": "item", "ok": True}
    assert c.post("/api/analyze/item", json={"photo": "!!"}).status_code == 422


def test_detect_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("WADOROBU_YOLO", str(tmp_path / "fehlt.pt"))
    c, body = client(tmp_path), {"photo": base64.b64encode(JPEG).decode()}
    assert c.get("/api/session").json()["detect"] is False
    assert c.post("/api/detect", json=body).status_code == 503
    monkeypatch.setattr(detect, "enabled", lambda: True)
    monkeypatch.setattr(detect, "detect", lambda photo: [{"name": "Rotes Hemd"}])
    assert c.post("/api/detect", json=body).json() == {"parts": [{"name": "Rotes Hemd"}]}
    assert c.post("/api/detect", json={"photo": "!!"}).status_code == 422


def test_detect_translates_results(monkeypatch):
    """Ersatzmodell statt YOLO: prüft Umriss, Farbe, Paare und deutsche Namen."""
    image = Image.new("RGB", (400, 400), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([100, 40, 300, 180], fill="#2f7d43")
    draw.rectangle([100, 340, 160, 380], fill="#1c1c1c")
    draw.rectangle([220, 340, 280, 380], fill="#1c1c1c")
    out = io.BytesIO()
    image.save(out, "JPEG")
    n = np.array
    boxes = n([[.25, .85, .4, .95], [.2, .05, .8, .5], [.55, .85, .7, .95], [0, 0, 1, 1]])
    outlines = [n([[100, 340], [160, 340], [160, 380], [100, 380]]), n([[100, 40], [300, 40], [300, 180], [100, 180]]),
                n([[220, 340], [280, 340], [280, 380], [220, 380]]), n([[0, 0], [9, 0], [9, 9]])]
    result = SimpleNamespace(names={0: "shoe", 1: "top, t-shirt, sweatshirt", 2: "zipper"}, masks=SimpleNamespace(xy=outlines),
                             boxes=SimpleNamespace(xyxyn=boxes, conf=n([.7, .9, .6, .99]), cls=n([0, 1, 0, 2])))
    monkeypatch.setattr(detect, "_model", lambda: SimpleNamespace(predict=lambda *a, **k: [result]))
    shirt, shoes = detect.detect(out.getvalue())
    assert (shirt["name"], shirt["category"], shirt["color"], shirt["styles"]) == ("Grünes T-Shirt", "Oberteil", "Grün", ["Casual"])
    assert (shoes["name"], shoes["box"]) == ("Schwarze Schuhe", [.25, .85, .7, .95])
    with pytest.raises(detect.DetectError):
        detect.detect(JPEG)


def test_model_download_checks_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(detect, "FOLDER", tmp_path)
    monkeypatch.setattr(detect, "MODEL", tmp_path / "kleidung.pt")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, content=b"falsch", request=httpx.Request("GET", "http://x")))
    with pytest.raises(detect.DetectError):
        detect.download()
    assert list(tmp_path.iterdir()) == []


def test_match_learns_and_forgets(tmp_path, monkeypatch):
    """Ersatz für beide Modelle: Der Fingerabdruck ist hier die mittlere Farbe des Ausschnitts."""
    def photo(color):
        out = io.BytesIO()
        Image.new("RGB", (200, 200), color).save(out, "JPEG")
        return out.getvalue()

    def embed(images):
        v = np.stack([np.asarray(i, np.float32).mean((0, 1)) - 100 for i in images])
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    find = lambda image: [{"label": "sweater", "box": [0, 0, 1, 1], "confidence": .9, "color": "Rot", "outlined": False, "mask": None}]
    for mod, name, value in [(match, "enabled", lambda: True), (match, "_embed", embed), (detect, "find", find)]:
        monkeypatch.setattr(mod, name, value)
    c, store = client(tmp_path), Store(tmp_path)
    head = {"content-type": "image/jpeg"}
    ids = {k: c.post("/api/photos", content=photo(k), headers=head).json()["id"] for k in ("red", "blue")}
    commit(c, *[op("set", "items", k, {"name": k, "category": "Pullover", "photoId": p}) for k, p in ids.items()], op("set", "items", "ohne", {"name": "x"}))
    assert store.missing_prints() == []     # gleich nach dem Speichern berechnet

    seen = lambda color: c.post("/api/match", json={"photo": base64.b64encode(photo(color)).decode()}).json()
    r = seen("red")
    assert r["parts"][0]["name"] == "Roter Pullover" and set(r["parts"][0]["scores"]) == {"red", "blue"}
    assert r["parts"][0]["scores"]["red"] > .99 > r["parts"][0]["scores"]["blue"]

    # Grün war bisher keinem ähnlich. Nach der Bestätigung gehört es zu "blue".
    r = seen("green")
    assert max(r["parts"][0]["scores"].values()) < .8
    learn = lambda token, pairs: c.post("/api/learn", json={"token": token, "outfit": "o", "pairs": pairs}).json()["learned"]
    commit(c, op("set", "outfits", "o", {"date": "2026-10-08", "itemIds": ["blue"]}))
    assert learn(r["token"], {"0": "blue", "7": "red"}) == 1
    assert learn(r["token"], {"0": "blue"}) == 0        # jeder Fund zählt nur einmal
    assert learn(seen("red")["token"], {"0": "red"}) == 0       # nicht im Outfit
    assert seen("green")["parts"][0]["scores"]["blue"] > .99
    assert c.get("/api/storage").json()["learned"] == 1
    commit(c, op("patch", "outfits", "o", {"itemIds": []}))
    assert store.learned() == 0
    commit(c, op("delete", "items", "red"))
    assert set(seen("red")["parts"][0]["scores"]) == {"blue"}
