"""HTTP-Schnittstelle. Liefert auch die Oberfläche aus app/ aus."""

import base64
import hashlib
import hmac
import io
import threading
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import analyze as claude
from . import detect as yolo
from . import match as matcher
from . import shop, skin
from .db import MissingDocument, Store
from .vault import Vault

APP_DIR = Path(__file__).parent.parent / "app"
COOKIE = "wado_session"
MAX_PHOTO = 15 * 1024 * 1024
ID = r"^[A-Za-z0-9_-]{1,64}$"


class Op(BaseModel):
    type: Literal["set", "patch", "delete"]
    collection: Literal["locations", "items", "moves", "outfits", "settings"]
    id: str = Field(pattern=ID)
    data: dict[str, Any] | None = None


class Batch(BaseModel):
    ops: list[Op] = Field(max_length=2000)


class Login(BaseModel):
    password: str


class Photo(BaseModel):
    photo: str = Field(max_length=MAX_PHOTO)
    wardrobe: str = Field(default="", max_length=60000)


class Learn(BaseModel):
    token: str = Field(max_length=32)
    outfit: str = Field(pattern=ID)
    pairs: dict[int, str] = Field(max_length=50)     # Nummer des Funds -> Teil-ID


class ShopPhoto(BaseModel):
    kind: Literal["items", "outfits"]
    id: str = Field(pattern=ID)


def as_jpeg(path: Path) -> bytes:
    if path.suffix != ".webp":
        return path.read_bytes()
    out = io.BytesIO()
    with Image.open(path) as img:
        img.convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue()


async def read_jpeg(request: Request) -> bytes:
    # Der eigene Content-Type verhindert, dass fremde Webseiten hierher posten können.
    if request.headers.get("content-type") != "image/jpeg":
        raise HTTPException(415, "Nur JPEG-Fotos sind erlaubt.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_PHOTO:
            raise HTTPException(413, "Das Foto ist zu groß.")
    if not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "Die Datei ist kein JPEG-Foto.")
    return bytes(data)


def decode_jpeg(text: str) -> bytes:
    try:
        photo = base64.b64decode(text, validate=True)
    except ValueError:
        raise HTTPException(422, "Das Foto ist beschädigt.")
    if not photo.startswith(b"\xff\xd8\xff"):
        raise HTTPException(415, "Die Datei ist kein JPEG-Foto.")
    return photo


def create_app(data_dir: Path, password: str | None = None, vault_dir: Path | None = None) -> FastAPI:
    """password=None: nur für diesen Rechner. Sonst WLAN-Modus mit Anmeldung."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = Store(data_dir)
    vault = Vault(vault_dir) if vault_dir else None
    if vault:
        vault.sync(store)
    # Fingerabdrücke nachholen, ohne den Start aufzuhalten
    if matcher.enabled():
        threading.Thread(target=matcher.prepare, args=(store,), daemon=True).start()
    failures: list[float] = []
    tag = hashlib.sha256((password or "").encode()).hexdigest()

    if password is None:
        # Schützt den Betrieb ohne Passwort vor DNS-Rebinding.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    def signed_in(request: Request) -> bool:
        return password is None or store.has_session(request.cookies.get(COOKIE, ""), tag)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path not in ("/api/session", "/api/login"):
            if not await run_in_threadpool(signed_in, request):
                return JSONResponse({"detail": "Bitte melde dich an."}, 401)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/api/session")
    def session(request: Request):
        return {"signedIn": signed_in(request), "analyze": claude.enabled(), "detect": yolo.enabled(), "match": matcher.enabled(), "skin": skin.enabled(), "cut": skin.VERSION, "shop": shop.enabled()}

    @app.post("/api/login")
    def login(body: Login, request: Request):
        now = time.monotonic()
        failures[:] = [t for t in failures if now - t < 60]
        if len(failures) >= 10:
            raise HTTPException(429, "Zu viele Versuche. Warte eine Minute.")
        if password is None or not hmac.compare_digest(body.password.encode(), password.encode()):
            failures.append(now)
            raise HTTPException(401, "Das Passwort stimmt nicht.")
        response = JSONResponse({"ok": True})
        response.set_cookie(
            COOKIE, store.add_session(tag), max_age=60 * 60 * 24 * 365, httponly=True, samesite="strict",
            secure=request.url.scheme == "https",     # hinter Tailscale
        )
        return response

    @app.get("/api/data")
    def data():
        return store.all()

    @app.post("/api/commit")
    def commit(batch: Batch, later: BackgroundTasks):
        ops = [op.model_dump() for op in batch.ops]
        if any(op["type"] != "delete" and op["data"] is None for op in ops):
            raise HTTPException(422, "Daten fehlen.")
        try:
            store.commit(ops)
        except MissingDocument:
            raise HTTPException(409, "Ein Eintrag wurde inzwischen gelöscht. Lade die Seite neu.")
        if vault:
            later.add_task(vault.sync, store)
        if any(op["collection"] == "items" for op in ops):
            later.add_task(matcher.prepare, store)
        return {"ok": True}

    @app.post("/api/photos")
    async def add_photo(request: Request):
        photo = await read_jpeg(request)
        return {"id": await run_in_threadpool(store.add_photo, photo)}

    @app.get("/api/photos/{photo_id}")
    def get_photo(photo_id: str, format: Literal["jpeg"] | None = None):
        path = store.photo_path(photo_id)
        if path is None or not path.exists():
            raise HTTPException(404, "Foto nicht gefunden.")
        forever = {"Cache-Control": "private, max-age=31536000, immutable"}
        if format and path.suffix == ".webp":   # für den Export, den auch das Artifact lesen kann
            return Response(as_jpeg(path), media_type="image/jpeg", headers=forever)
        return FileResponse(path, media_type="image/webp" if path.suffix == ".webp" else "image/jpeg", headers=forever)

    @app.get("/api/shop/progress")
    def shop_progress():
        return shop.progress()

    # Liefert nur die Zeichnung. Die App macht daraus ein Foto und trägt es als `shopId` beim Teil oder Outfit ein.
    @app.post("/api/shop")
    def shop_photo(body: ShopPhoto):
        if not shop.enabled():
            raise HTTPException(503, "Zum Zeichnen fehlt auf dem Rechner das Programm Claude Code.")
        docs = store.all()
        doc = docs[body.kind].get(body.id)
        if doc is None:
            raise HTTPException(404, "Den Eintrag gibt es nicht mehr.")
        sources = [doc.get("photoId")]
        if body.kind == "outfits" and not sources[0]:
            sources = [docs["items"].get(i, {}).get("photoId") for i in doc.get("itemIds") or []]
        paths = [p for s in sources if s and (p := store.photo_path(s)) and p.exists()]
        if not paths:
            raise HTTPException(422, "Dafür braucht es zuerst ein Foto.")
        try:
            svg = shop.create(body.kind, [as_jpeg(p) for p in paths])
        except shop.ShopError as e:
            raise HTTPException(502, str(e))
        return {"svg": svg}

    # Schnitt für den Avatar: Farben, Ärmel, Muster und Aufdruck als Zahlen und Pfade
    @app.get("/api/photos/{photo_id}/pattern/{slot}")
    def get_pattern(photo_id: str, slot: Literal["top", "layer", "bottom", "cap"]):
        path = store.photo_path(photo_id)
        if path is None or not path.exists() or not skin.enabled():
            raise HTTPException(404, "Foto nicht gefunden.")
        try:
            data = skin.pattern(path, slot)
        except Exception as e:      # Zierde: Ohne Schnitt zeichnet der Avatar nach Name und Farbe
            print(f"  Schnitt aus Foto {photo_id} ließ sich nicht lesen: {e}", flush=True)
            data = {}
        return JSONResponse(data, headers={"Cache-Control": "private, max-age=31536000, immutable"})

    # Das Teil freigestellt auf durchsichtigem Grund
    @app.get("/api/photos/{photo_id}/shop/{slot}")
    def get_cut(photo_id: str, slot: Literal["top", "layer", "bottom", "cap", "shoes", "dress", "free"]):
        path = store.photo_path(photo_id)
        if path is None or not path.exists() or not skin.enabled():
            raise HTTPException(404, "Foto nicht gefunden.")
        try:
            data = skin.shop(path, slot)
        except Exception as e:      # Zierde: Ohne Ausschnitt zeigt die App das Foto oder die eingetragene Farbe
            print(f"  Foto {photo_id} ließ sich nicht freistellen: {e}", flush=True)
            data = None
        return Response(data or skin.EMPTY, media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.delete("/api/photos/{photo_id}")
    def delete_photo(photo_id: str):
        store.delete_photo(photo_id)
        return {"ok": True}

    @app.get("/api/storage")
    def storage():
        return {**store.sizes(), "learned": store.learned(), "vault": str(vault.path) if vault else "", "vaultError": vault.error if vault else ""}

    @app.post("/api/storage/compact")
    def compact():
        store.compact()
        if vault:
            vault.sync(store)
        return storage()

    @app.post("/api/analyze/{kind}")
    def analyze(kind: Literal["item", "outfit", "pack"], body: Photo):
        if not claude.enabled():
            raise HTTPException(503, "Die Kleidungserkennung ist nicht eingerichtet.")
        photo = decode_jpeg(body.photo)
        try:
            return claude.analyze(kind, photo, body.wardrobe)
        except claude.AnalyzeError as e:
            raise HTTPException(502, str(e))

    @app.post("/api/detect")
    def detect(body: Photo):
        if not yolo.enabled():
            raise HTTPException(503, "Die YOLO-Erkennung ist nicht eingerichtet.")
        photo = decode_jpeg(body.photo)
        try:
            return {"parts": yolo.detect(photo)}
        except yolo.DetectError as e:
            raise HTTPException(502, str(e))

    @app.post("/api/match")
    def match(body: Photo):
        if not matcher.enabled():
            raise HTTPException(503, "Das Wiedererkennen ist nicht eingerichtet.")
        photo = decode_jpeg(body.photo)
        try:
            return matcher.match(store, photo)
        except yolo.DetectError as e:
            raise HTTPException(502, str(e))

    @app.post("/api/learn")
    def learn(body: Learn):
        return {"learned": matcher.learn(store, body.token, body.outfit, body.pairs)}

    app.mount("/", StaticFiles(directory=APP_DIR, html=True))
    return app
