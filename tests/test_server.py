import base64
import io
import json
import sys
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


def picture(color):
    out = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(out, "JPEG")
    return out.getvalue()


def client(tmp_path, password=None):
    return TestClient(create_app(tmp_path, password), base_url="http://localhost")


def commit(c, *ops):
    return c.post("/api/commit", json={"ops": list(ops)})


def op(kind, coll, id, data=None):
    return {"type": kind, "collection": coll, "id": id, "data": data}


@pytest.fixture(autouse=True)
def no_claude(monkeypatch):
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "WADO_CLAUDE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("server.shop.program", lambda: None)      # nie das echte Claude Code
    monkeypatch.setenv("WADO_YOLO", "/gibt/es/nicht.pt")     # nie das echte Modell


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
    assert c.get("/api/photos/..%2Fwado.db").status_code == 404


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
    cookies = {"wado_session": old.cookies["wado_session"]}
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
    monkeypatch.setenv("WADO_YOLO", str(tmp_path / "fehlt.pt"))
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


def test_pattern_reads_the_garment(tmp_path, monkeypatch):
    """Streifenpulli auf Holzboden: Der Schnitt kennt Streifen und Ärmel, aber nichts vom Boden."""
    pytest.importorskip("cv2")
    from server import skin
    image = Image.new("RGB", (400, 500), "#b07040")
    draw = ImageDraw.Draw(image)
    draw.rectangle([60, 100, 340, 200], fill="#1f4fa8")
    draw.rectangle([120, 100, 280, 420], fill="#1f4fa8")
    for y in range(130, 420, 60):
        draw.rectangle([120, y, 280, y + 20], fill="#ffffff")
    mask = np.zeros((500, 400), bool)
    mask[95:425, 110:290] = mask[95:205, 55:345] = True
    monkeypatch.setattr(skin.detect, "enabled", lambda: True)
    monkeypatch.setattr(skin.detect, "find", lambda im: [{"label": "sweater", "box": [.13, .19, .87, .85], "outlined": True, "mask": mask}])
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    c = client(tmp_path)
    pid = c.post("/api/photos", content=out.getvalue(), headers={"content-type": "image/jpeg"}).json()["id"]
    cut = c.get(f"/api/photos/{pid}/pattern/layer").json()
    rgb = lambda hex: [int(hex[n:n + 2], 16) for n in (1, 3, 5)]
    assert cut["sleeve"] == "kurz" and 8 <= len(cut["bands"]) <= 11 and not any("m" in b for b in cut["bands"]) and abs(sum(b["h"] for b in cut["bands"]) - 1) < .02
    white = [min(rgb(b["c"])) > 200 for b in cut["bands"]]
    assert all(a != b for a, b in zip(white, white[1:]))        # Weiß und Blau im Wechsel
    assert all(w or rgb(b["c"])[2] > rgb(b["c"])[0] + 60 for w, b in zip(white, cut["bands"]))      # kein Holz
    # Einfarbig mit Aufdruck
    draw.rectangle([120, 100, 280, 420], fill="#1f4fa8")
    draw.ellipse([165, 190, 235, 260], fill="#f6cf2f")
    out2 = io.BytesIO()
    image.save(out2, "JPEG", quality=92)
    plain = c.post("/api/photos", content=out2.getvalue(), headers={"content-type": "image/jpeg"}).json()["id"]
    cut = c.get(f"/api/photos/{plain}/pattern/top").json()
    assert "bands" not in cut and "side" not in cut and rgb(cut["main"])[2] > 150
    yellow = rgb(cut["art"]["shapes"][0]["c"])
    assert yellow[0] > 200 and yellow[2] < 120 and cut["art"]["shapes"][0]["d"].startswith("M")
    # Feine Streifen, quer und längs: Abstand und beide Farben statt einer Liste
    def read(paint):
        paint()
        data = io.BytesIO()
        image.save(data, "JPEG", quality=95)
        new = c.post("/api/photos", content=data.getvalue(), headers={"content-type": "image/jpeg"}).json()["id"]
        return c.get(f"/api/photos/{new}/pattern/top").json()
    def lines(down):
        draw.rectangle([120, 100, 280, 420], fill="#e8e8e8")
        for at in range(122, 280, 12) if down else range(104, 420, 12):
            draw.rectangle([at, 100, at + 3, 420] if down else [120, at, 280, at + 3], fill="#101830")
    for down, way in ((False, "quer"), (True, "längs")):
        cut = read(lambda: lines(down))
        s = cut["stripes"]
        assert "bands" not in cut and "art" not in cut and s["way"] == way and abs(s["gap"] - 12 / 160) < .02 and s["w"] < .5
        assert min(rgb(s["c"])) > 190 and max(rgb(s["c2"])) < 110 and cut["main"] == s["c"]
    # Mehrteiliger Aufdruck über fast die ganze Breite: kein Strickmuster, und kein Stück fehlt
    def print_():
        draw.rectangle([120, 100, 280, 420], fill="#e8e8e8")
        for y, fill in ((180, "#cf2027"), (230, "#101010"), (280, "#1f4fa8")):
            draw.rectangle([140, y, 260, y + 22], fill=fill)
    cut = read(print_)
    assert "bands" not in cut and "stripes" not in cut and len(cut["art"]["shapes"]) >= 3
    # Freigestellt: gerade gerückt, Ecken durchsichtig, Teil deckend
    r = c.get(f"/api/photos/{pid}/shop/top")
    cut = Image.open(io.BytesIO(r.content))
    alpha = np.asarray(cut.getchannel("A"))
    assert cut.mode == "RGBA" and alpha[-1, 0] == 0 and alpha[alpha.shape[0] // 2, alpha.shape[1] // 2] == 255
    turned = np.asarray(Image.fromarray(mask).rotate(-12))
    assert skin._tilt(mask.astype(np.uint8)) == 0 and abs(skin._tilt(turned.astype(np.uint8)) - 12) <= 2
    # Klappt es nicht, zeichnet der Avatar nach Name und Farbe
    def broken(path, slot):
        raise ValueError
    monkeypatch.setattr(skin, "pattern", broken)
    assert c.get(f"/api/photos/{pid}/pattern/cap").json() == {}
    assert c.get(f"/api/photos/{'0' * 32}/pattern/cap").status_code == 404
    assert c.get(f"/api/photos/{pid}/pattern/hut").status_code == 422


def test_shop_photo(tmp_path, monkeypatch):
    from server import shop
    c = client(tmp_path)
    pid = c.post("/api/photos", content=picture("red"), headers={"content-type": "image/jpeg"}).json()["id"]
    commit(c, op("set", "items", "a", {"name": "Hemd", "photoId": pid}), op("set", "items", "b", {"name": "Ohne Foto"}),
           op("set", "outfits", "o", {"date": "2026-01-01", "itemIds": ["a", "b", "weg"]}))
    ask = lambda kind, id: c.post("/api/shop", json={"kind": kind, "id": id})
    assert c.get("/api/session").json()["shop"] is False and ask("items", "a").status_code == 503
    # Programm da, startet aber nicht: verständliche Meldung statt Absturz
    monkeypatch.setattr(shop, "program", lambda: str(tmp_path / "gibt-es-nicht"))
    assert c.get("/api/session").json()["shop"] is True
    r = ask("items", "a")
    assert r.status_code == 502 and "ließ sich nicht starten" in r.json()["detail"]
    seen = []
    monkeypatch.setattr(shop, "create", lambda kind, photos: seen.append((kind, photos)) or "<svg/>")
    assert ask("items", "a").json() == ask("outfits", "o").json() == {"svg": "<svg/>"}      # Outfit ohne Foto: die Fotos seiner Teile
    made = c.post("/api/photos", content=picture("blue"), headers={"content-type": "image/jpeg"}).json()["id"]
    assert [(k, len(p), p[0][:3]) for k, p in seen] == [("items", 1, b"\xff\xd8\xff"), ("outfits", 1, b"\xff\xd8\xff")]
    assert ask("items", "b").status_code == 422 and ask("items", "weg").status_code == 404
    # Eine fremde Seite kann ohne JSON-Kopf keine Zeichnung auslösen
    assert c.post("/api/shop", content=b'{"kind":"items","id":"a"}', headers={"content-type": "text/plain"}).status_code == 422
    commit(c, op("patch", "items", "a", {"shopId": made}))
    c.delete(f"/api/photos/{made}")
    assert c.get(f"/api/photos/{made}").status_code == 200      # wird gebraucht
    commit(c, op("patch", "items", "a", {"shopId": None}))
    c.delete(f"/api/photos/{made}")
    assert c.get(f"/api/photos/{made}").status_code == 404 and c.get(f"/api/photos/{pid}").status_code == 200


def test_drawing_uses_the_subscription(tmp_path, monkeypatch):
    """Der Aufruf bekommt nie einen API-Key, und Fehler von Claude Code werden verständlich."""
    from server import shop
    fake, said, seen = tmp_path / "claude", tmp_path / "said", tmp_path / "seen"
    fake.write_text(f"""#!{sys.executable}
import json, os, sys, time
photo = sys.stdin.readline()
open({str(seen)!r}, "w").write(json.dumps([sys.argv, dict(os.environ), len(photo)]))
print("kein json")
for line in open({str(said)!r}): print(line, end="", flush=True)
if "HANG" in open({str(said)!r}).read(): time.sleep(30)
""")
    fake.chmod(0o755)
    event = lambda **e: json.dumps({"type": "stream_event", "event": e}) + "\n"
    result = lambda text, bad=False: json.dumps({"type": "result", "is_error": bad, "result": text}) + "\n"
    draw = event(type="message_start") + event(type="content_block_delta", delta={"type": "text_delta", "text": "<svg><path d='M0 0'/><re"}) \
        + event(type="content_block_delta", delta={"type": "text_delta", "text": "ct/></svg>"})
    states, follow = [], shop._follow
    monkeypatch.setattr(shop, "_follow", lambda line: (follow(line), states.append(shop.progress()))[0])
    monkeypatch.setattr(shop, "program", lambda: str(fake))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "geheim")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "geheim")
    said.write_text(draw + result("<svg viewBox='0 0 8 10'><path d='M0 0h8v10z'/></svg>"))
    assert "<path" in shop.create("items", [picture("red")])
    command, env, size = json.loads(seen.read_text())
    assert not any(name.startswith(("ANTHROPIC_", "CLAUDE")) for name in env) and "geheim" not in str(env.values()) and size > 500
    assert command[command.index("--tools") + 1] == "" and "--bare" not in command      # --bare würde einen API-Key verlangen
    # Zwischenstand für die App, danach ist er wieder leer
    assert [(x["step"], x["shapes"]) for x in states] == [("send", 0), ("look", 0), ("draw", 1), ("draw", 2), ("draw", 2)]
    assert shop.progress() == {"step": "", "seconds": 0, "shapes": 0}
    for text, hint in (("Not logged in · Please run /login", "nicht angemeldet"), ("You've hit your session limit", "Limit"), ("kaputt", "nicht zeichnen")):
        said.write_text(result(text, True))
        with pytest.raises(shop.ShopError, match=hint):
            shop.create("items", [picture("red")])
    said.write_text("")
    with pytest.raises(shop.ShopError, match="nicht geantwortet"):
        shop.create("items", [picture("red")])
    said.write_text("HANG\n")
    monkeypatch.setattr(shop, "TIMEOUT", 1)
    with pytest.raises(shop.ShopError, match="zu lange"):
        shop.create("items", [picture("red")])
    assert not shop._one.locked() and shop.progress()["step"] == ""


def test_drawing_is_cleaned():
    from server import shop
    svg = shop.clean("""```svg
<svg viewBox="0 0 800 1000" onload="alert(1)"><defs><filter id="f"><feTurbulence baseFrequency="1"/><feImage href="https://x.de/a"/></filter></defs>
<script>alert(1)</script><style>*{fill:url(https://x.de)}</style><foreignObject><b/></foreignObject><image href="https://x.de/a.png"/>
<g filter="url(#f)" fill="url(https://x.de/b)"><path d="M0 0"/><use href="#a"/><use href="https://x.de/c"/></g></svg>
```""")
    assert "x.de" not in svg and "alert" not in svg and "foreignObject" not in svg and "feImage" not in svg
    assert 'filter="url(#f)"' in svg and "feTurbulence" in svg and 'href="#a"' in svg and 'width="960"' in svg
    for bad in ("Das geht nicht.", "<svg><g></svg>", '<!DOCTYPE svg [<!ENTITY a "b">]><svg><!ENTITY x></svg>'):
        with pytest.raises(shop.ShopError):
            shop.clean(bad)


def test_old_name_is_migrated(tmp_path, monkeypatch):
    """Aus der Zeit als „Wadorobu“: Datenbank und Vault ziehen mit, eigene Notizen bleiben."""
    import start
    from server.vault import MARK, OLD_MARK, Vault
    store = Store(tmp_path)
    store.commit([op("set", "items", "a", {"name": "Hemd", "styles": ["Performative"]})])
    (tmp_path / "wado.db").rename(tmp_path / "wadorobu.db")
    Vault(tmp_path / "wadorobu-vault").sync(Store(tmp_path))
    note = tmp_path / "wadorobu-vault/Teile/Hemd.md"
    note.write_text(note.read_text("utf-8").replace("wado:", "wadorobu:").replace(MARK, OLD_MARK) + "Meine Notiz\n", "utf-8")
    monkeypatch.delenv("WADO_VAULT", raising=False)
    out = start.vault_dir(tmp_path)
    assert out.name == "wado-vault" and not (tmp_path / "wadorobu.db").exists() and not (tmp_path / "wadorobu-vault").exists()
    vault = Vault(out)
    vault.sync(Store(tmp_path))
    text = (out / "Teile/Hemd.md").read_text("utf-8")
    assert vault.error == "" and [p.name for p in (out / "Teile").iterdir()] == ["Hemd.md"]
    assert text.count("Meine Notiz") == 1 and text.count("# Hemd") == 1 and OLD_MARK not in text and "wadorobu" not in text
    assert "Stylisch" in text and "Performative" not in text


def test_app_is_installable(tmp_path):
    c = client(tmp_path)
    icons = c.get("/manifest.webmanifest").json()["icons"]
    assert all(c.get("/" + i["src"]).status_code == 200 for i in icons) and c.get("/icon-180.png").status_code == 200
    # Hinter Tailscale kommt https an, dann ist auch das Cookie nur für https
    c = TestClient(create_app(tmp_path, "pw"), base_url="https://pc.tail1.ts.net")
    assert "Secure" in c.post("/api/login", json={"password": "pw"}).headers["set-cookie"]
    assert c.get("/api/data").status_code == 200
