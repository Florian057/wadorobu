// Speicherschicht. Die Oberfläche kennt nur `openStore()` und das Objekt, das es liefert.
// Zwei Umsetzungen: `serverStore` (eigener Server) und `claudeStore` (Claude-Artifact).
//
// Gemeinsame Schnittstelle:
//   subscribe(onData, onError)  onData({locations, items, moves, outfits, settings}), je {id: Datensatz}
//   commit(ops)                 ops: {type: "set"|"patch"|"delete", collection, id, data}
//   addPhoto(blob) -> id, photoUrl(id, asJpeg), removePhoto(id)
//   storage(tidy) -> {photos, photoBytes, dbBytes, vault, vaultError}, nur eigener Server
//   canAnalyze() -> bool, analyze(kind, blob, wardrobe) -> Objekt laut prompts.json
//   canDetect() -> bool, detect(blob) -> [{name, category, color, styles, hockeyType, confidence, box}], nur eigener Server
//   match(blob) -> {token, parts}, learn(token, outfit, pairs): Teile wiedererkennen, nur eigener Server
//   cut(id, slot) -> Schnitt eines Teils aus dem Foto für den Avatar, null ohne YOLO
//   shopProgress() -> {step, seconds, shapes}, Stand der laufenden Zeichnung
//   canShop() -> bool, shop(kind, id) -> Foto-ID: Shop-Bild für kind "items"|"outfits" erstellen, nur eigener Server
//   saveFile(name, blob)
//   needsLogin, login(password)
"use strict";

const COLLECTIONS = ["locations", "items", "moves", "outfits", "settings"];

class StoreError extends Error {
  constructor(message, code) { super(message); this.code = code; }
}

const emptyData = () => Object.fromEntries(COLLECTIONS.map(c => [c, {}]));

async function openStore() {
  return window.claude?.use ? claudeStore() : serverStore();
}

// ---------- Eigener Server ----------

async function serverStore() {
  let data = emptyData(), listener = null, version = 0;

  async function call(path, options = {}) {
    let res;
    try { res = await fetch("/api/" + path, options); }
    catch { throw new StoreError("Der Wado-Server ist nicht erreichbar. Läuft start.py noch?", "offline"); }
    if (res.ok) return res.json();
    const detail = (await res.json().catch(() => ({}))).detail;
    throw new StoreError(typeof detail === "string" ? detail : `Fehler ${res.status}`, res.status);
  }
  const json = body => ({
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });

  async function refresh() {
    const started = version;
    const fresh = await call("data");
    if (started !== version) return;        // inzwischen selbst geändert
    data = fresh;
    listener?.(data);
  }

  const session = await call("session");
  return {
    kind: "server",
    needsLogin: !session.signedIn,
    async login(password) { await call("login", json({ password })); this.needsLogin = false; },
    subscribe(onData, onError) {
      listener = onData;
      refresh().catch(onError);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) refresh().catch(onError);
      });
    },
    async commit(ops) {
      await call("commit", json({ ops }));
      version++;
      data = applyOps(data, ops);
      listener?.(data);
    },
    async addPhoto(blob) {
      const r = await call("photos", { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob });
      return r.id;
    },
    photoUrl: (id, asJpeg) => "/api/photos/" + encodeURIComponent(id) + (asJpeg ? "?format=jpeg" : ""),
    // Schnitt eines Teils für den Avatar, siehe pattern() in server/skin.py. Der Browser behält das Ergebnis.
    // Die Version nennt der Server, damit sich nach einer Änderung nichts Altes hält. Ohne YOLO gibt es keinen.
    cut: session.skin ? (id, slot) => call(`photos/${encodeURIComponent(id)}/pattern/${slot}?v=${Number(session.cut) || 0}`) : null,
    storage: tidy => tidy ? call("storage/compact", { method: "POST" }) : call("storage"),
    removePhoto: id => call("photos/" + encodeURIComponent(id), { method: "DELETE" }),
    canAnalyze: async () => session.analyze,
    analyze: async (kind, blob, wardrobe = "") =>
      call("analyze/" + kind, json({ photo: await toBase64(blob), wardrobe })),
    canDetect: () => Boolean(session.detect),
    detect: async blob => (await call("detect", json({ photo: await toBase64(blob) }))).parts,
    // Ohne Vergleichsmodell bleibt der grobe Vergleich nach Art und Farbe
    match: async blob => session.match ? call("match", json({ photo: await toBase64(blob) }))
      : { token: "", parts: (await call("detect", json({ photo: await toBase64(blob) }))).parts },
    canShop: () => Boolean(session.shop),
    shopProgress: () => call("shop/progress"),
    async shop(kind, id) { return this.addPhoto(await svgToJpeg((await call("shop", json({ kind, id }))).svg)); },
    learn: (token, outfit, pairs) => call("learn", json({ token, outfit, pairs })),
    async saveFile(name, blob) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    },
  };
}

function applyOps(data, ops) {
  const next = { ...data };
  for (const { type, collection, id, data: body } of ops) {
    next[collection] = { ...next[collection] };
    if (type === "delete") delete next[collection][id];
    else next[collection][id] = type === "patch" ? { ...next[collection][id], ...body } : body;
  }
  return next;
}

// ---------- Claude-Artifact ----------

async function claudeStore() {
  const [db, assets, sample, downloads] = await Promise.all(
    ["db", "assets", "sample", "downloads"].map(n => window.claude.use(n).catch(() => null)));
  if (!db) throw new StoreError("Der Speicher ist hier nicht verfügbar. Öffne die Seite angemeldet auf claude.ai.", "no_db");

  const TEXT = {
    quota_exceeded: "Der Speicher ist voll.",
    quota_or_state: "Der Fotospeicher ist voll.",
    resource_exhausted: "Das waren zu viele Änderungen auf einmal. Warte kurz und versuch es noch mal.",
    revoked: "Die Verbindung zum Speicher ist weg. Lade die Seite neu.",
    rate_limited: "Das Limit ist erreicht. Versuch es später noch mal.",
    too_large: "Die Datei ist zu groß.",
    declined: "Das Speichern wurde abgebrochen.",
    host_unavailable: "Diese App kann keine Dateien speichern. Öffne die Seite im Browser.",
    refused: "Claude konnte das Foto nicht auswerten.",
    invalid_json: "Claude konnte das Foto nicht auswerten.",
  };
  const wrap = e => e instanceof StoreError ? e
    : new StoreError(TEXT[e?.code] || "Das hat nicht geklappt. Versuch es noch mal.", e?.code);
  const wait = ms => new Promise(r => setTimeout(r, ms));

  async function write({ type, collection, id, data }) {
    const ref = db.doc(`${collection}/${id}`);
    const run = () => type === "delete" ? ref.delete() : type === "patch" ? ref.update(data) : ref.set(data);
    try { await run(); }
    catch (e) {
      if (e?.code !== "unavailable") throw e;
      await wait(500 + Math.random() * 500);
      await run();
    }
  }

  let analyzeOff = false;
  return {
    kind: "claude",
    canDetect: () => false,
    canShop: () => false,
    needsLogin: false,
    subscribe(onData, onError) {
      const data = emptyData(), waiting = new Set(COLLECTIONS);
      const timer = setTimeout(() => waiting.size &&
        onError(new StoreError("Deine Daten sind noch nicht erreichbar. Ich versuche es weiter.", "slow")), 10000);
      for (const c of COLLECTIONS) {
        db.collection(c).onSnapshot(snap => {
          data[c] = Object.fromEntries(snap.docs.map(d => [d.id, d.data()]));
          // Erst bestätigte Daten zählen, sonst wirkt ein voller Schrank kurz leer.
          if (!snap.metadata.fromCache) waiting.delete(c);
          if (!waiting.size) { clearTimeout(timer); onData({ ...data }); }
        }, e => { clearTimeout(timer); onError(wrap(e)); });
      }
    },
    // Hier gibt es keine Transaktion. Bricht es ab, nennt der Fehler die offenen Änderungen.
    async commit(ops) {
      for (let i = 0; i < ops.length; i++) {
        try { await write(ops[i]); }
        catch (e) {
          const err = wrap(e);
          err.done = i;
          err.remaining = ops.slice(i);
          throw err;
        }
      }
    },
    async addPhoto(blob) {
      if (!assets) throw new StoreError("Fotos lassen sich hier nicht hochladen.", "no_assets");
      try { return (await assets.upload(blob, { type: "image/jpeg" })).id; } catch (e) { throw wrap(e); }
    },
    photoUrl: id => "/_blob/" + encodeURIComponent(id),
    async removePhoto(id) { try { await assets?.delete(id); } catch (e) { throw wrap(e); } },
    async canAnalyze() {
      if (!sample || analyzeOff) return false;
      return Boolean((await sample.limits().catch(() => null))?.images);
    },
    async analyze(kind, blob, wardrobe = "") {
      const spec = (await loadPrompts())[kind];
      try {
        return await sample.json(spec.prompt.replace("{{wardrobe}}", () => wardrobe),
          { images: blob, modelTier: kind === "item" ? "quick" : "default" });
      } catch (e) {
        if (["not_granted", "sampling_disabled", "not_declared", "capability_disabled",
             "capability_removed", "images_unavailable"].includes(e?.code)) {
          analyzeOff = true;
          throw new StoreError("Die Erkennung ist aus. Trag die Angaben von Hand ein.", e.code);
        }
        throw wrap(e);
      }
    },
    async saveFile(name, blob) {
      if (!downloads) throw new StoreError("Dateien lassen sich hier nicht speichern.", "no_downloads");
      try { await downloads.save({ filename: name, data: blob }); } catch (e) { throw wrap(e); }
    },
  };
}

let promptsPromise;
const loadPrompts = () => promptsPromise ??= fetch("prompts.json").then(r => r.json())
  .catch(e => { promptsPromise = null; throw e; });

// ---------- Gemeinsame Helfer ----------

// crypto.randomUUID fehlt auf http-Seiten im WLAN, getRandomValues nicht.
const newId = () => [...crypto.getRandomValues(new Uint8Array(10))].map(b => b.toString(16).padStart(2, "0")).join("");

function toBase64(blob) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result.slice(r.result.indexOf(",") + 1));
    r.onerror = () => reject(new StoreError("Das Foto lässt sich nicht lesen."));
    r.readAsDataURL(blob);
  });
}
function fromBase64(text) {
  const raw = atob(text), bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Blob([bytes], { type: "image/jpeg" });
}

// Verkleinert auf 1200 px und speichert als JPEG. Dreht nach Kamera-Angabe und entfernt Metadaten wie den Ort.
async function shrinkPhoto(file, max = 1200) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode().catch(() => {
      throw new StoreError("Dieses Bildformat kann der Browser nicht lesen. Nimm ein JPEG oder PNG.", "format");
    });
    const scale = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(r => canvas.toBlob(r, "image/jpeg", 0.85));
    if (!blob) throw new StoreError("Das Foto lässt sich nicht verarbeiten.");
    return blob;
  } finally { URL.revokeObjectURL(url); }
}

// Claude liefert eine Zeichnung als SVG. Als <img> geladen, führt der Browser darin nichts aus und lädt nichts nach.
async function svgToJpeg(svg) {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    const img = new Image();
    img.src = url;
    await img.decode().catch(() => { throw new StoreError("Die Zeichnung ist nichts geworden. Versuch es noch mal."); });
    const canvas = document.createElement("canvas");
    canvas.width = 960; canvas.height = 1200;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(r => canvas.toBlob(r, "image/jpeg", 0.9));
    if (!blob) throw new StoreError("Die Zeichnung lässt sich nicht speichern.");
    return blob;
  } finally { URL.revokeObjectURL(url); }
}

// Export: ein JSON-Array mit einem Eintrag pro Zeile, damit der Import nie alles auf einmal lesen muss.
async function exportAll(store, data, onProgress) {
  const ids = photoIds(data), parts = [], missing = [];
  parts.push("[\n" + JSON.stringify({ wado: 1, exportedAt: new Date().toISOString(), data }));
  for (const [i, id] of ids.entries()) {
    onProgress(i, ids.length);
    const res = await fetch(store.photoUrl(id, true)).catch(() => null);
    if (!res?.ok) { missing.push(id); continue; }
    // Als Blob ablegen: Der Browser darf große Blobs aus dem Arbeitsspeicher auslagern.
    parts.push(new Blob([",\n" + JSON.stringify({ photo: id, jpeg: await toBase64(await res.blob()) })]));
  }
  parts.push("\n]\n");
  return { blob: new Blob(parts, { type: "application/json" }), missing: missing.length, photos: ids.length };
}

const photoIds = data => [...new Set([...Object.values(data.items), ...Object.values(data.outfits)]
  .flatMap(d => [d.photoId, d.shopId]).filter(Boolean))];

async function* linesOf(file) {
  const reader = file.stream().pipeThrough(new TextDecoderStream()).getReader();
  let rest = [];
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    const pieces = value.split("\n");
    if (pieces.length === 1) { rest.push(value); continue; }
    yield rest.join("") + pieces[0];
    for (const p of pieces.slice(1, -1)) yield p;
    rest = [pieces.at(-1)];
  }
  if (rest.length) yield rest.join("");
}

async function importAll(store, current, file, onProgress) {
  const bad = () => new StoreError("Das ist keine vollständige Wado-Exportdatei.", "format");
  let head = null, closed = false, count = 0;
  const map = new Map();
  try {
    for await (const raw of linesOf(file)) {
      const line = raw.trim().replace(/,$/, "");
      if (line === "]") closed = true;
      if (!line || line === "[" || line === "]") continue;
      let row;
      try { row = JSON.parse(line); } catch { throw bad(); }
      if (!head) {
        if ((row.wado ?? row.wadorobu) !== 1 || typeof row.data !== "object") throw bad();
        head = row.data;
        continue;
      }
      if (typeof row.photo !== "string" || typeof row.jpeg !== "string") throw bad();
      map.set(row.photo, await store.addPhoto(fromBase64(row.jpeg)));
      onProgress(++count);
    }
    if (!head || !closed) throw bad();
  } catch (e) {
    for (const id of map.values()) await store.removePhoto(id).catch(() => {});
    throw e instanceof StoreError ? e : bad();
  }

  const ops = [], replaced = [];
  for (const collection of COLLECTIONS) {
    for (const [id, doc] of Object.entries(head[collection] || {})) {
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(id) || !doc || typeof doc !== "object") continue;
      const data = { ...doc };
      for (const key of ["photoId", "shopId"]) {
        const old = current[collection]?.[id]?.[key];
        // Fehlt das Foto in der Datei, bleibt ein vorhandenes stehen.
        if (key in data) data[key] = map.get(data[key]) || old || null;
        if (old && old !== data[key]) replaced.push(old);
      }
      ops.push({ type: "set", collection, id, data });
    }
  }
  for (let i = 0; i < ops.length; i += 500) await store.commit(ops.slice(i, i + 500));
  for (const id of replaced) await store.removePhoto(id).catch(() => {});
  return { records: ops.length, photos: map.size };
}
