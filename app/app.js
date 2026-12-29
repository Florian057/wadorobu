"use strict";
{
const CATEGORIES = ["Oberteil", "Pullover", "Jacke", "Hose", "Kleid & Rock", "Schuhe", "Socken", "Unterwäsche", "Accessoire", "Sportkleidung"];
const OLD_CATEGORIES = { Unterhose: "Unterwäsche" };      // früherer Name
const COLORS = { Schwarz: "#1c1c1c", Weiß: "#ffffff", Grau: "#8d9094", Beige: "#dcc7a1", Braun: "#6f4526", Rot: "#cf2027", Orange: "#f07d1a",
  Gelb: "#f6cf2f", Grün: "#2f7d43", Blau: "#1f4fa8", Hellblau: "#8cc4ea", Lila: "#74489d", Rosa: "#f09db5",
  Bunt: "conic-gradient(#cf2027,#f6cf2f,#2f7d43,#1f4fa8,#cf2027)" };
// Style -> woran man ihn erkennt. Dieselben Regeln stehen für Claude in prompts.json.
const STYLE_RULES = {
  Sport: "Funktionsstoff, Trikot, Trainingskleidung",
  Business: "Hemd, Blazer, Stoffhose, Lederschuhe",
  Stylisch: "bewusst gestylt, fällt auf: Grafik-Shirt, Muster, Baggy, besondere Cap oder Sneaker",
  Casual: "alles andere: Jeans, T-Shirt, Hoodie, Sneaker",
};
const REST = "Sonstiges";      // Ordner für Teile ohne Kategorie
const STYLES = Object.keys(STYLE_RULES);
const OLD_STYLES = { Alltag: "Casual", Gemütlich: "Casual", Streetwear: "Casual", Schick: "Business", Performative: "Stylisch", "Smart Casual": "Stylisch", Statement: "Stylisch" };
const styleOf = s => OLD_STYLES[s] || (STYLES.includes(s) ? s : "");
const HOCKEY = ["Trikot", "Hose", "Stutzen", "Schuhe", "Trainingsshirt", "Trainingshose", "Schützer", "Anderes"];
// Gespeichert bleibt der kurze Name, angezeigt wird der genaue.
const HOCKEY_NAMES = { Hose: "Spielhose", Schuhe: "Hallenschuhe" };
const typeName = (sport, type) => sport === "Hockey" && HOCKEY_NAMES[type] || type;

// Woraus ein Set besteht: [Name, passt dieses Teil?]. Sportteile ohne Zuordnung zählen über Kategorie und Style mit.
const isGear = (i, sport, ...types) => i.gear?.sport === sport && types.includes(i.gear.type);
const sporty = (i, slot) => !i.gear && i.category !== "Kleid & Rock" && (i.category === "Sportkleidung" || i.styles.includes("Sport")) && slotOf(i) === slot;
const sportTop = i => isGear(i, "Hockey", "Trainingsshirt") || isGear(i, "Laufen", "Shirt") || sporty(i, "top");
const sportPants = i => isGear(i, "Hockey", "Hose", "Trainingshose") || isGear(i, "Laufen", "Hose") || sporty(i, "bottom");
const inColor = (type, color) => i => isGear(i, "Hockey", type) && i.color === color;

// Eine Zeile pro Sportart im Reiter Sport.
// Hockey-Teile stehen im Feld `hockey` (mit Nummer und Heim/Auswärts), alle anderen in `sport` ({name, type}).
const SPORTS = {
  Hockey: { types: HOCKEY, category: "Sportkleidung", add: "Hockey-Teile fotografieren",
    empty: "Leg deine Trikots, Hosen und Stutzen an. Dann siehst du hier vor jedem Spiel, wo sie liegen.",
    sets: {
      Spielset: [["Trikot schwarz", inColor("Trikot", "Schwarz")], ["Trikot weiß", inColor("Trikot", "Weiß")],
        ["Stutzen schwarz", inColor("Stutzen", "Schwarz")], ["Stutzen weiß", inColor("Stutzen", "Weiß")],
        ["Spielhose", i => isGear(i, "Hockey", "Hose")], ["Hallenschuhe", i => isGear(i, "Hockey", "Schuhe")]],
      Trainingsset: [["Stutzen", i => isGear(i, "Hockey", "Stutzen")], ["Kurze Hose", i => sportPants(i) && !/lang|tight|leggin/i.test(i.name)], ["Sport-T-Shirt", sportTop]],
    } },
  Laufen: { types: ["Laufschuhe", "Shirt", "Hose", "Jacke", "Socken", "Anderes"], category: "Schuhe", add: "Laufsachen fotografieren",
    empty: "Leg deine Laufsachen an. Dann siehst du hier, wo sie liegen.",
    sets: { Laufset: [["Sportoberteil", sportTop], ["Sporthose", sportPants], ["Laufschuhe", i => isGear(i, "Laufen", "Laufschuhe")]] } },
};
const gearValue = (sport, type) => sport ? `${sport}: ${type}` : "";
// Laufschuhe erkennt die App am Namen, solange nichts anderes eingetragen ist
const guessSport = (name, category) => /laufschuh|running|jogging/i.test(name) && category === "Schuhe" ? { name: "Laufen", type: "Laufschuhe" } : null;
const KITS = ["Heim", "Auswärts"];
const DAY = 86400000;

let store, data = null, view = "", draw = () => {};
const $ = id => document.getElementById(id);

// ---------- Helfer ----------

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") el.style.cssText = v;
    else if (["value", "checked", "disabled", "multiple"].includes(k)) el[k] = v;
    else el.setAttribute(k === "cls" ? "class" : k, v === true ? "" : v);
  }
  el.append(...children.flat().filter(c => c !== null && c !== undefined && c !== false));
  return el;
}
const options = (list, selected, empty) => [
  empty !== undefined && h("option", { value: "" }, empty),
  ...list.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; const el = h("option", { value: v }, t); el.selected = v === selected; return el; }),
];
const field = (label, input) => h("label", { cls: "field" }, label, input);
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const pieces = n => count(n, "Teil", "Teile");
const text = v => typeof v === "string" ? v : "";
const pad = n => String(n).padStart(2, "0");
const today = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localDay = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const showDay = s => s === today() ? "Heute" : localDay(s).toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const showTime = ms => new Date(ms).toLocaleString("de-DE", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

let toastTimer;
function toast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("on");
  // Als Popover liegt die Meldung auch über einem offenen Dialog.
  if ($("toast").showPopover) { $("toast").hidePopover(); $("toast").showPopover(); }
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("on"), 3500);
}
function notice(message) { $("notice").textContent = message || ""; $("notice").hidden = !message; }

// Gemerkte Kleinigkeiten nur für dieses Gerät
const remember = {
  get(k) { try { return localStorage.getItem("wado." + k) ?? localStorage.getItem("wadorobu." + k); } catch { return null; } },      // früherer Name
  set(k, v) { try { localStorage.setItem("wado." + k, v); } catch { /* Gerät erlaubt keinen Speicher */ } },
};

// ---------- Daten lesen (fremde oder alte Datensätze dürfen nichts kaputtmachen) ----------

const byName = (a, b) => a.name.localeCompare(b.name, "de");
const locations = () => Object.entries(data.locations)
  .map(([id, l]) => ({ id, name: text(l.name) || "Ohne Namen", order: Number(l.order) || 0 }))
  .sort((a, b) => a.order - b.order || byName(a, b));
const locName = id => data.locations[id] ? text(data.locations[id].name) || "Ohne Namen" : "Kein Standort";
// Gleiche Teile sind ein Eintrag mit Anzahl: `at` ist {Standort-ID: Stückzahl}.
// Gespeichert wird bei einem einzelnen Teil nur `locationId`, sonst zusätzlich `stock`.
function stockOf(d) {
  const many = Object.entries(d.stock && typeof d.stock === "object" ? d.stock : {}).filter(([, n]) => Number.isInteger(n) && n > 0);
  return many.length ? Object.fromEntries(many) : { [text(d.locationId)]: 1 };
}
const total = at => Object.values(at).reduce((a, b) => a + b, 0);
function stockDoc(at) {
  const used = Object.entries(at).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  return { locationId: used[0]?.[0] || "", stock: total(at) > 1 ? Object.fromEntries(used) : null };
}
const units = list => list.reduce((n, i) => n + i.count, 0);
const whereText = i => { const p = Object.entries(i.at); return p.length > 1 ? p.map(([l, n]) => `${locName(l)} ${n}×`).join(", ") : locName(p[0][0]) + (i.count > 1 ? ` · ${i.count}×` : ""); };
function toItem([id, d]) {
  const at = stockOf(d);
  const sp = d.sport === undefined ? guessSport(text(d.name), d.category) : d.sport;
  const hk = d.hockey && HOCKEY.includes(d.hockey.type) ? d.hockey : null;
  return { id, name: text(d.name) || "Ohne Namen", category: OLD_CATEGORIES[d.category] || text(d.category), color: text(d.color),
    styles: Array.isArray(d.styles) ? [...new Set(d.styles.map(styleOf).filter(Boolean))] : [], at, count: total(at), photoId: text(d.photoId), shopId: text(d.shopId),
    createdAt: Number(d.createdAt) || 0, hockey: hk && { type: hk.type, number: text(hk.number), kit: text(hk.kit) },
    gear: hk ? { sport: "Hockey", type: hk.type } : SPORTS[sp?.name]?.types.includes(sp.type) ? { sport: sp.name, type: sp.type } : null };
}
const items = () => Object.entries(data.items).map(toItem).sort(byName);
const item = id => data.items[id] ? toItem([id, data.items[id]]) : null;
const moves = () => Object.entries(data.moves).map(([id, m]) => ({ id, itemIds: Array.isArray(m.itemIds) ? m.itemIds : [],
  names: m.names || {}, from: m.from || {}, taken: m.taken || {}, toId: text(m.toId), toName: text(m.toName), at: Number(m.at) || 0 })).sort((a, b) => b.at - a.at);
const outfits = () => Object.entries(data.outfits).filter(([, o]) => /^\d{4}-\d\d-\d\d$/.test(o.date))
  .map(([id, o]) => ({ id, date: o.date, photoId: text(o.photoId), shopId: text(o.shopId), style: styleOf(o.style), createdAt: Number(o.createdAt) || 0,
    itemIds: Array.isArray(o.itemIds) ? o.itemIds : [] }))
  .sort((a, b) => b.date.localeCompare(a.date) || b.createdAt - a.createdAt);
function wear() {                       // Teil-ID -> {n, last}, ein Tag zählt pro Teil einmal
  const days = {};
  for (const o of outfits()) for (const id of o.itemIds) (days[id] ??= new Set()).add(o.date);
  return id => ({ n: days[id]?.size || 0, last: days[id] ? [...days[id]].sort().at(-1) : null });
}
const hockeyLabel = i => [typeName("Hockey", i.hockey.type), i.hockey.number && "Nr. " + i.hockey.number, i.hockey.kit].filter(Boolean).join(", ");
const gearLabel = i => i.hockey ? hockeyLabel(i) : i.gear.type;
const matches = (i, q) => [i.name, i.category, i.color, ...i.styles, i.gear?.sport, i.gear && gearLabel(i), whereText(i)]
  .join(" ").toLocaleLowerCase("de").includes(q.trim().toLocaleLowerCase("de"));

// ---------- Schreiben ----------

async function commit(ops) {
  try { await store.commit(ops); }
  catch (e) {
    // Im Artifact kann ein Teil schon gespeichert sein. Dann nur den Rest erneut anbieten.
    if (!e.done) throw e;
    const again = await ask("Nicht alles wurde gespeichert", `${e.done} von ${ops.length} Änderungen sind gespeichert. ${e.message}`, "Rest noch mal versuchen");
    if (!again) throw e;
    return commit(e.remaining);
  }
}
// Wie viele Stück lassen sich nach `toId` bringen? `from` grenzt auf einen Standort ein, wenn dort welche liegen.
const sources = (i, toId, from) => Object.entries(i.at).filter(([l]) => l !== toId && (!i.at[from] || l === from));
const movable = (i, toId, from) => sources(i, toId, from).reduce((n, [, k]) => n + k, 0);
const wanted = (i, toId, from, n) => Math.min(movable(i, toId, from), Math.max(1, n?.[i.id] || Infinity));
// Umzug: `taken` hält pro Teil fest, wie viele Stück von wo kamen. Fehlt es, war es genau eins von `from`.
const takenOf = (m, id) => m.taken[id] || { [m.from[id]]: 1 };
const movedCount = m => m.itemIds.reduce((n, id) => n + total(takenOf(m, id)), 0);
function moveOps(ids, toId, { from, n } = {}) {
  const list = ids.map(item).filter(i => i && movable(i, toId, from)), taken = {}, patches = [];
  if (!list.length) return [];
  for (const i of list) {
    let left = wanted(i, toId, from, n);
    const at = { ...i.at };
    taken[i.id] = {};
    for (const [l, have] of sources(i, toId, from)) {
      const k = Math.min(have, left);
      if (!k) break;
      left -= k; at[l] -= k; at[toId] = (at[toId] || 0) + k;
      taken[i.id][l] = k;
    }
    patches.push({ type: "patch", collection: "items", id: i.id, data: stockDoc(at) });
  }
  const several = Object.fromEntries(Object.entries(taken).filter(([, t]) => total(t) > 1));
  return [
    { type: "set", collection: "moves", id: newId(), data: { at: Date.now(), toId, toName: locName(toId), itemIds: list.map(i => i.id),
      names: Object.fromEntries(list.map(i => [i.id, i.name])), from: Object.fromEntries(list.map(i => [i.id, Object.keys(taken[i.id])[0]])),
      ...(Object.keys(several).length ? { taken: several } : {}) } },
    ...patches,
  ];
}
async function move(ids, toId, opts) {
  const ops = moveOps(ids, toId, opts);
  if (!ops.length) { toast("Liegt schon dort."); return false; }
  const { itemIds, from, taken = {} } = ops[0].data;
  await commit(ops);
  toast(`${pieces(movedCount({ itemIds, from, taken }))} nach ${locName(toId)} verschoben`);
  return true;
}
async function undo(m) {
  // Nur zurücklegen, was noch am Ziel dieses Umzugs liegt und dessen alter Standort existiert.
  const known = m.itemIds.filter(item);
  const back = known.filter(id => { const t = takenOf(m, id); return (item(id).at[m.toId] || 0) >= total(t) && Object.keys(t).every(l => data.locations[l]); });
  const lost = known.filter(id => !back.includes(id)).reduce((n, id) => n + total(takenOf(m, id)), 0);
  if (lost && !await ask("Nur teilweise möglich", `${pieces(lost)} ${lost === 1 ? "bleibt" : "bleiben"} liegen, weil sie inzwischen woanders sind oder der alte Standort fehlt.`, "Trotzdem rückgängig machen")) return;
  await commit([...back.map(id => {
    const at = { ...item(id).at }, t = takenOf(m, id);
    at[m.toId] -= total(t);
    for (const [l, k] of Object.entries(t)) at[l] = (at[l] || 0) + k;
    return { type: "patch", collection: "items", id, data: stockDoc(at) };
  }), { type: "delete", collection: "moves", id: m.id }]);
  toast("Umzug rückgängig gemacht");
}
// Knopf-Aktion: sperrt den Knopf, zeigt Fehler, erlaubt einen neuen Versuch.
const act = fn => async e => {
  const b = e.currentTarget;
  b.disabled = true;
  try { await fn(e); } catch (err) { report(err); } finally { b.disabled = false; }
};
function report(e) {
  if (!(e instanceof StoreError)) console.error(e);
  if (e.code === 401) return login();
  toast(e instanceof StoreError ? e.message : "Das hat nicht geklappt. Versuch es noch mal.");
}

// ---------- Dialoge ----------

function sheet(title, build, onClose) {
  const box = h("div", { cls: "sheet" });
  const d = h("dialog", { "aria-label": title }, box);
  const close = () => d.close();
  d.addEventListener("close", () => { d.remove(); onClose?.(); });
  box.append(h("div", { cls: "head" }, h("h2", {}, title), h("button", { cls: "quiet", type: "button", onclick: close }, "Schließen")));
  build(box, close, d);
  document.body.append(d);
  d.showModal();
  return d;
}
const ask = (title, message, yes) => new Promise(resolve => {
  let answer = false;
  sheet(title, (box, close) => box.append(h("p", {}, message), h("div", { cls: "actions" },
    h("button", { onclick: close }, "Abbrechen"), h("button", { cls: "main", onclick: () => { answer = true; close(); } }, yes))),
    () => resolve(answer));
});
const askText = (title, label, value, yes) => new Promise(resolve => {
  let answer = null;
  sheet(title, (box, close) => {
    const input = h("input", { value, maxlength: 60, required: true });
    box.append(h("form", { cls: "sheet", style: "padding:0", onsubmit: e => { e.preventDefault(); if (input.value.trim()) { answer = input.value.trim(); close(); } } },
      field(label, input), h("div", { cls: "actions" }, h("button", { type: "button", onclick: close }, "Abbrechen"), h("button", { cls: "main" }, yes))));
  }, () => resolve(answer));
});

function login() {
  if (document.querySelector("dialog[data-login]")) return;
  const input = h("input", { type: "password", autocomplete: "current-password", required: true });
  const error = h("p", { cls: "error", role: "alert" });
  const d = h("dialog", { "data-login": true, "aria-label": "Anmelden" }, h("form", { cls: "sheet", onsubmit: async e => {
    e.preventDefault();
    try { await store.login(input.value); location.reload(); } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, "Anmelden"), h("p", { cls: "soft" }, "Das Passwort steht dort, wo du start.py gestartet hast."),
    field("Passwort", input), error, h("button", { cls: "main" }, "Anmelden")));
  d.addEventListener("cancel", e => e.preventDefault());
  document.body.append(d);
  d.showModal();
}

// ---------- Bausteine ----------

// Shop oder IRL, wie hell und dunkel: Shop zeigt das erstellte Shop-Bild. Wo es keins gibt, bleibt das eigene Foto.
const shopMode = () => remember.get("mode") !== "irl";
function paintMode() {
  for (const b of document.querySelectorAll("#mode button")) b.setAttribute("aria-pressed", String((b.value === "shop") === shopMode()));
}
function setMode(mode) {
  remember.set("mode", mode);
  paintMode();
  if (data) draw();
}
const hasPicture = rec => Boolean(rec.photoId || (shopMode() && rec.shopId));
function picture(rec, alt = "", cls = "pic") {
  const swatch = () => h("i", { style: "background:" + (COLORS[rec.color] || "var(--line)") });
  const box = h("span", { cls });
  if (!hasPicture(rec)) { box.append(swatch()); return box; }
  const made = shopMode() && rec.shopId;
  const img = h("img", { src: store.photoUrl(made || rec.photoId), alt, loading: "lazy" });
  box.classList.toggle("shop", Boolean(made));
  img.addEventListener("error", () => {
    if (!box.classList.contains("shop") || !rec.photoId) return img.replaceWith(swatch());
    box.classList.remove("shop");
    img.src = store.photoUrl(rec.photoId);
  });
  box.append(img);
  return box;
}
// Knopf unter „Bearbeiten“. `kind` ist "items" oder "outfits", `changed` zeichnet das große Bild neu.
// Die laufende Zeichnung: {key, el}. Schließt du das Teil und öffnest es wieder, steht der Stand noch da.
let drawing = null;
const shopViews = {}, shopErrors = {};      // je Teil die zuletzt geöffnete Ansicht und der letzte Fehler
const STEPS = { send: () => "Das Foto geht an Claude", look: () => "Claude sieht sich das Foto an", wait: () => "Claude ist gerade überlastet und versucht es gleich noch mal",
  draw: n => n ? `Claude zeichnet, bisher ${n} ${n === 1 ? "Form" : "Formen"}` : "Claude fängt an zu zeichnen" };
function drawingState(key) {
  const step = h("b", {}, STEPS.send()), time = h("span", { cls: "soft small" }, "0:00"), began = Date.now();
  const el = h("div", { cls: "drawing" }, h("div", { cls: "line-up" }, h("span", { role: "status" }, step), time), h("div", { cls: "sweep" }),
    h("p", { cls: "soft small" }, "Meist dauert es etwa drei Minuten. Du kannst das Teil schließen, lass nur die App offen."));
  const clock = setInterval(() => { const s = Math.round((Date.now() - began) / 1000); time.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, 1000);
  const ask = setInterval(async () => {
    const now = await store.shopProgress().catch(() => null);        // Nur Anzeige: Über Fehler entscheidet die Zeichnung selbst
    if (drawing?.el === el && Object.hasOwn(STEPS, now?.step)) step.textContent = STEPS[now.step](Number(now.shapes) || 0);
  }, 1500);
  drawing = { key, el, stop() { clearInterval(clock); clearInterval(ask); drawing = null; } };
  return drawing;
}
function shopTools(kind, id, changed) {
  const key = kind + id;
  const box = h("section", { cls: "shop-tools" });
  const put = async shopId => {
    const old = data[kind][id]?.shopId;
    await commit([{ type: "patch", collection: kind, id, data: { shopId } }]);
    if (old && old !== shopId) await store.removePhoto(old).catch(() => {});
  };
  const use = async (made, message) => {
    try { await put(made); } catch (e) { await store.removePhoto(made).catch(() => {}); throw e; }
    setMode("shop");
    toast(message);
    shopViews[key].paint(); shopViews[key].changed();
  };
  const paint = () => {
    const doc = data[kind][id];
    if (!doc) return;
    const source = doc.photoId || (kind === "outfits" && (doc.itemIds || []).some(i => data.items[i]?.photoId));
    const busy = drawing?.key === key, failed = shopErrors[key];
    const status = busy ? drawing.el : failed ? h("p", { cls: "error", role: "alert" }, failed) : h("p", { cls: "soft small", role: "status" }, store.kind !== "server" ? "Automatisch zeichnen geht nur in der App auf deinem eigenen Rechner. Ein fertiges Bild kannst du hier einsetzen."
      : !store.canShop() ? "Zum Zeichnen braucht der Rechner das Programm Claude Code. Es ist dort noch nicht eingerichtet. Ein fertiges Bild kannst du schon einsetzen." : !source ? "Dafür braucht es zuerst ein Foto."
      : "Claude zeichnet das Teil nach. Dafür geht das Foto an Claude und zählt zum Limit deines Abos. Dein Foto bleibt erhalten.");
    box.replaceChildren(h("h3", {}, "Shop-Bild"), status, h("div", { cls: "row" },
      h("button", { type: "button", disabled: !store.canShop() || !source || Boolean(drawing), onclick: async () => {
        const run = drawingState(key);
        delete shopErrors[key];
        paint();
        try { const made = await store.shop(kind, id); run.stop(); await use(made, "Shop-Bild erstellt"); }
        catch (e) {
          run.stop();
          shopErrors[key] = e instanceof StoreError ? e.message : "Das hat nicht geklappt. Versuch es noch mal.";
          report(e);
          shopViews[key].paint();
        }
      } }, busy ? "Wird gezeichnet …" : doc.shopId ? "Shop-Bild neu erstellen" : "Shop-Bild erstellen"),
      h("button", { type: "button", onclick: () => choosePhotos(false, async ([file]) => {
        try { await use(await store.addPhoto(await shrinkPhoto(file)), "Shop-Bild eingesetzt"); } catch (e) { report(e); }
      }) }, "Eigenes Shop-Bild"),
      doc.shopId && h("button", { type: "button", cls: "quiet danger", onclick: act(async () => { await put(null); paint(); changed(); }) }, "Shop-Bild entfernen")));
  };
  shopViews[key] = { paint, changed };
  paint();
  return box;
}
const number = (value, max, on) => h("input", { type: "number", inputmode: "numeric", min: 1, max, value, oninput: e => on?.(Math.max(1, Math.min(max, Math.round(Number(e.target.value)) || 1))) });
// Von mehrfach vorhandenen Teilen: Wie viele kommen mit? Schreibt in `n` ({Teil-ID: Stückzahl}).
const amounts = (list, toId, from, n, onChange) => list.map(i => [i, movable(i, toId, from)]).filter(([, max]) => max > 1).map(([i, max]) =>
  h("label", { cls: "amount" }, h("span", {}, i.name, h("span", { cls: "soft" }, ` von ${max}`)), number(wanted(i, toId, from, n), max, v => { n[i.id] = v; onChange(); })));
const tile = (i, l) => h("button", { cls: "tile", onclick: () => detail(i.id) }, picture(i),
  h("span", { cls: "swatch", style: "background:" + (COLORS[i.color] || "none;visibility:hidden") }),
  h("span", { cls: "where" }, (i.gear ? gearLabel(i) : i.category) || "Ohne Kategorie"),
  h("span", { cls: "name" }, i.name),
  h("span", { cls: "tag" }, l ? locName(l) + (i.at[l] > 1 ? ` · ${i.at[l]}×` : "") : whereText(i)));
const rules = () => h("details", {}, h("summary", {}, "Welcher Style ist was?"),
  h("dl", { cls: "rules" }, Object.entries(STYLE_RULES).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])));

// Kacheln zum Antippen. `selected` ist ein Set, das direkt geändert wird.
const picker = (list, selected, onChange, sub) => h("div", { cls: "pick" }, list.map(i =>
  h("button", { type: "button", "aria-pressed": String(selected.has(i.id)), onclick: e => {
    selected.has(i.id) ? selected.delete(i.id) : selected.add(i.id);
    e.currentTarget.setAttribute("aria-pressed", String(selected.has(i.id)));
    onChange();
  } }, picture(i), h("span", { cls: "name" }, i.name), h("span", { cls: "where" }, sub(i)))));

function chips(legend, list, selected, onChange = () => {}) {
  const set = new Set(selected);
  const el = h("fieldset", { cls: "chips" }, h("legend", {}, legend), list.map(s =>
    h("button", { type: "button", "aria-pressed": String(set.has(s)), "data-v": s, onclick: () => { set.has(s) ? set.delete(s) : set.add(s); paint(); onChange([...set]); } }, s)));
  const paint = () => el.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(set.has(b.dataset.v))));
  return { el, get: () => list.filter(s => set.has(s)), put(v) { set.clear(); v.forEach(s => set.add(s)); paint(); } };
}
function choosePhotos(multiple, then) {
  const input = h("input", { type: "file", accept: "image/*", multiple, hidden: true, onchange: () => {
    const files = [...input.files]; input.remove(); if (files.length) then(files);
  } });
  document.body.append(input);
  input.click();
}
const wantsAnalysis = async () => remember.get("analyze") !== "off" && await store.canAnalyze();
const wantsDetect = () => remember.get("detect") !== "off" && store.canDetect();

// ---------- Teil erfassen und bearbeiten ----------

function itemForm(start) {
  const touched = new Set();
  const mark = (k, el) => { el.addEventListener("input", () => touched.add(k)); return el; };
  const f = {
    name: mark("name", h("input", { value: start.name || "", maxlength: 80, placeholder: "Zum Beispiel Blaues Hemd" })),
    category: mark("category", h("select", {}, options(CATEGORIES, start.category, "Bitte wählen"))),
    color: mark("color", h("select", {}, options(Object.keys(COLORS), start.color, "Bitte wählen"))),
    locationId: h("select", {}, options(locations().map(l => [l.id, l.name]), start.at ? Object.keys(start.at)[0] : start.locationId)),
    count: h("input", { type: "number", inputmode: "numeric", min: 1, max: 999, value: start.count || 1 }),
    type: mark("hockeyType", h("select", {}, h("option", { value: "" }, "Kein Sportteil"), Object.entries(SPORTS).map(([sport, { types }]) =>
      h("optgroup", { label: sport }, options(types.map(t => [gearValue(sport, t), gearValue(sport, typeName(sport, t))]), start.sport || gearValue(start.gear?.sport, start.gear?.type)))))),
    number: mark("number", h("input", { value: start.hockey?.number || "", maxlength: 4, inputmode: "numeric" })),
    kit: h("select", {}, options(KITS, start.hockey?.kit, "Egal")),
  };
  const styles = chips("Style", STYLES, start.styles || [], () => touched.add("styles"));
  // Liegen gleiche Teile an mehreren Orten, bekommt jeder Ort seine eigene Stückzahl.
  const spread = Object.keys(start.at || {}).length > 1 && locations().map(l => [l.id, h("input", { type: "number", inputmode: "numeric", min: 0, max: 999, value: start.at[l.id] || 0 }), l.name]);
  const amount = el => Math.max(0, Math.min(999, Math.round(Number(el.value)) || 0));
  const extra = h("div", { cls: "two" }, field("Nummer", f.number), field("Heim oder Auswärts", f.kit));
  const sync = () => { extra.hidden = !f.type.value.startsWith("Hockey"); };
  f.type.addEventListener("input", sync);
  sync();
  return {
    el: h("div", { cls: "sheet", style: "padding:0" }, field("Name", f.name),
      h("div", { cls: "two" }, field("Kategorie", f.category), field("Farbe", f.color)),
      spread ? h("div", { cls: "two" }, spread.map(([, el, name]) => field("Anzahl in " + name, el)))
        : h("div", { cls: "two" }, field("Standort", f.locationId), field("Anzahl gleicher Teile", f.count)), styles.el, rules(), field("Sport", f.type), extra),
    // Vorschläge füllen nur Felder, die du noch nicht selbst geändert hast.
    suggest(s) {
      const put = (k, el, ok) => { if (!touched.has(k) && ok) el.value = String(s[k]); };
      put("name", f.name, text(s.name).trim() && s.name.length <= 80);
      put("category", f.category, CATEGORIES.includes(s.category));
      put("color", f.color, s.color in COLORS);
      if (!touched.has("hockeyType") && HOCKEY.includes(s.hockeyType)) f.type.value = gearValue("Hockey", s.hockeyType);
      put("number", f.number, /^\d{1,4}$/.test(s.number));
      if (!touched.has("styles") && Array.isArray(s.styles)) styles.put(s.styles.filter(x => STYLES.includes(x)));
      sync();
    },
    read() {
      const [sport, type] = f.type.value.split(": ");
      const guess = !sport && !touched.has("hockeyType") && !start.id ? guessSport(f.name.value, f.category.value) : null;
      const split = spread && Object.fromEntries(spread.map(([l, el]) => [l, amount(el)]).filter(([, n]) => n));
      const at = split ? (total(split) ? split : start.at) : { [f.locationId.value]: amount(f.count) || 1 };
      const fallback = [f.color.value, type || f.category.value].filter(Boolean).join(" · ");
      return { name: f.name.value.trim() || fallback || "Neues Teil", category: f.category.value, color: f.color.value,
        styles: styles.get(), at,
        sport: sport && sport !== "Hockey" ? { name: sport, type } : guess,
        hockey: sport === "Hockey" ? { type, number: f.number.value.trim(), kit: f.kit.value } : null };
    },
  };
}

function lastLocation() {
  const saved = remember.get("location");
  return data.locations[saved] ? saved : locations()[0]?.id;
}

function addItems(files, preset = {}) {
  let index = 0, saved = 0, current, closed = false;
  // Ein Eintrag pro Teil. Findet YOLO mehrere Teile in einem Foto, kommen die weiteren direkt dahinter in die Reihe.
  const queue = files.length ? files.map((file, n) => ({ file, n })) : [{}];
  const askClaude = async e => await wantsAnalysis() ? store.analyze("item", await e.photo) : null;
  // Foto verkleinern und erkennen. Das nächste Foto läuft schon mit, während du das erste prüfst.
  const prepare = e => {
    if (!e?.file || e.photo) return e;
    e.full = e.photo = shrinkPhoto(e.file);
    e.parts = e.full.then(blob => wantsDetect() ? store.detect(blob) : null).then(parts => {
      if (!parts?.length || queue.indexOf(e) < index) return parts;
      e.part = parts[0];
      if (parts.length > 1) {
        const cut = part => { const p = e.full.then(b => cropPart(b, part)); p.catch(() => {}); return p; };
        e.photo = cut(e.part);
        queue.splice(queue.indexOf(e) + 1, 0, ...parts.slice(1).map(part => {
          const more = { file: e.file, n: e.n, full: e.full, part, parts: e.parts, photo: cut(part) };
          return more;
        }));
      }
      return parts;
    });
    e.full.catch(() => {}); e.parts.catch(() => {});
    return e;
  };
  // Claude läuft nach YOLO, damit es nur den Ausschnitt des einen Teils sieht
  const hintFor = e => e.hint ??= (() => { const p = e.parts.catch(() => null).then(() => askClaude(e)); p.catch(() => {}); return p; })();
  sheet(files.length > 1 ? `${files.length} Teile hinzufügen` : "Teil hinzufügen", (box, close) => {
    const body = h("div", { cls: "sheet", style: "padding:0" });
    box.append(body);
    const next = () => { if (++index >= queue.length) close(); else step(); };
    async function step() {
      const mine = current = {}, job = prepare(queue[index]);
      const form = itemForm({ ...preset, locationId: preset.locationId || lastLocation() });
      const status = h("p", { cls: "soft small", role: "status" });
      const pic = h("span", { cls: "pic big" });
      const save = h("button", { cls: "main", onclick: act(async () => {
        const blob = await job.photo?.catch(() => null), { at, ...rec } = form.read();
        const photoId = blob ? await store.addPhoto(blob) : null;
        try { await commit([{ type: "set", collection: "items", id: newId(), data: { ...rec, ...stockDoc(at), photoId, createdAt: Date.now() } }]); }
        catch (e) { if (photoId) await store.removePhoto(photoId).catch(() => {}); throw e; }
        remember.set("location", stockDoc(at).locationId);
        saved++;
        next();
      }) }, "Speichern");
      const place = h("p", { cls: "soft" }), skip = h("button", { onclick: next }, "Abbrechen");
      const label = () => {
        const same = queue.filter(e => e.n === job.n), more = index + 1 < queue.length;
        place.textContent = [files.length > 1 && `Foto ${job.n + 1} von ${files.length}`, same.length > 1 && `Teil ${same.indexOf(job) + 1} von ${same.length}`].filter(Boolean).join(", ");
        place.hidden = !place.textContent;
        save.textContent = more ? "Speichern und weiter" : "Speichern";
        skip.textContent = queue.length > 1 ? "Überspringen" : "Abbrechen";
      };
      label();
      body.replaceChildren(...[place, files.length > 0 && pic, status, form.el, h("div", { cls: "actions" }, skip, save)].filter(Boolean));
      box.parentElement.scrollTop = 0;
      if (!files.length) return;
      try {
        const url = URL.createObjectURL(await job.full);
        if (current !== mine || closed) return URL.revokeObjectURL(url);
        pic.append(h("img", { src: url, alt: "Dein Foto", onload: () => URL.revokeObjectURL(url) }));
        let trouble = "";
        if (wantsDetect()) {
          status.textContent = "Suche Kleidung im Foto …";
          const parts = await job.parts.catch(e => { trouble = e instanceof StoreError ? e.message : "Die Erkennung hat nicht geklappt."; return null; });
          if (current !== mine) return;
          if (job.part) {
            form.suggest(job.part);
            const many = parts.length > 1;
            status.textContent = many ? `${parts.length} Teile erkannt. Jetzt: ${job.part.name}. Gespeichert wird nur der markierte Ausschnitt.`
              : `Erkannt: ${job.part.name}, zu ${sure(job.part)} sicher. Bitte kurz prüfen.`;
            label();
            const marked = await markParts(await job.full, parts, job.part);
            if (current !== mine) return;
            pic.replaceChildren(marked);
          } else status.textContent = trouble || "Kein Kleidungsstück erkannt. Trag die Angaben von Hand ein.";
        }
        prepare(queue[index + 1]);
        if (!await wantsAnalysis()) return;
        if (!job.part) status.textContent = "Claude schaut sich das Foto an …";
        const hint = await hintFor(job);
        if (current !== mine) return;
        if (hint) { form.suggest(hint); status.textContent = "Vorschlag von Claude. Bitte kurz prüfen."; }
        if (queue[index + 1]) hintFor(prepare(queue[index + 1]));
      } catch (e) {
        if (current === mine) status.textContent = e instanceof StoreError ? e.message : "Die Erkennung hat nicht geklappt. Trag die Angaben von Hand ein.";
      }
    }
    step();
  }, () => { closed = true; current = null; if (saved) toast(`${pieces(saved)} hinzugefügt`); });
}

function detail(id) {
  const i = item(id);
  if (!i) return;
  const w = wear()(id);
  sheet(i.name, (box, close) => {
    const others = locations().filter(l => i.at[l.id] !== i.count), spots = Object.keys(i.at);
    const n = {}, amount = h("div", { cls: "two" });
    const from = spots.length > 1 && h("select", { onchange: () => { delete n[id]; paintAmount(); } }, options(spots.map(l => [l, `${locName(l)} (${i.at[l]}×)`]), spots[0]));
    const paintAmount = () => {
      const max = from ? i.at[from.value] : i.count;
      amount.hidden = i.count < 2;
      amount.replaceChildren(...[from && field("Von wo?", from), field("Wie viele?", number(n[id] = max, max, v => { n[id] = v; }))].filter(Boolean));
    };
    paintAmount();
    const history = moves().filter(m => m.itemIds.includes(id));
    let pic = picture(i, i.name, "pic big");
    const form = itemForm(i);
    box.append(
      h("h3", {}, "Liegt in " + whereText(i)),
      pic,
      h("div", {},
        h("p", { cls: "soft" }, [i.category, i.color, i.gear && `${i.gear.sport}: ${gearLabel(i)}`, ...i.styles].filter(Boolean).join(" · ")),
        h("p", { cls: "soft" }, w.n ? `${w.n}-mal getragen, zuletzt: ${showDay(w.last)}` : "Noch in keinem Outfit")),
      others.length > 0 && amount,
      h("div", { cls: "row" }, others.map(l => h("button", { cls: "main", onclick: act(async () => { if (await move([id], l.id, { from: from?.value, n })) close(); }) }, "Nach " + l.name))),
      h("details", { cls: "edit" }, h("summary", {}, "Bearbeiten"), form.el, h("div", { cls: "actions" },
        h("button", { onclick: act(async () => {
          const { at, ...rec } = form.read(), now = item(id).at, [to] = Object.keys(at);
          // Nur der Ort ist anders: als Umzug festhalten. Geänderte Stückzahlen sind eine Korrektur.
          const moved = Object.keys(at).length === 1 && !now[to] && total(at) === total(now);
          await commit([{ type: "set", collection: "items", id, data: { ...data.items[id], ...rec, ...(moved ? {} : stockDoc(at)) } }, ...(moved ? moveOps([id], to) : [])]);
          toast("Gespeichert"); close();
        }) }, "Änderungen speichern")),
        shopTools("items", id, () => pic.replaceWith(pic = picture(item(id), i.name, "pic big")))),
      h("details", {}, h("summary", {}, `Umzüge (${history.length})`), history.length
        ? h("ul", { cls: "list" }, history.map(m => h("li", {}, h("span", {}, `${total(takenOf(m, id)) > 1 ? total(takenOf(m, id)) + "× " : ""}${Object.keys(takenOf(m, id)).map(locName).join(", ")} → ${data.locations[m.toId] ? locName(m.toId) : m.toName}`), h("span", { cls: "soft small" }, showTime(m.at)))))
        : h("p", { cls: "soft" }, "Noch nicht umgezogen.")),
      h("div", { cls: "row" },
        h("button", { onclick: () => choosePhotos(false, async ([file]) => {
          try {
            // Das Shop-Bild zeigt das alte Foto und geht deshalb mit
            const { photoId: old, shopId } = data.items[id] || {}, photoId = await store.addPhoto(await shrinkPhoto(file));
            try { await commit([{ type: "patch", collection: "items", id, data: { photoId, shopId: null } }]); }
            catch (e) { await store.removePhoto(photoId).catch(() => {}); throw e; }
            for (const p of [old, shopId]) if (p) await store.removePhoto(p).catch(() => {});
            toast("Foto ersetzt"); close();
          } catch (e) { report(e); }
        }) }, i.photoId ? "Foto ersetzen" : "Foto hinzufügen"),
        h("button", { cls: "quiet danger", onclick: act(async () => {
          if (!await ask("Teil löschen?", `„${i.name}“ und das Foto werden endgültig gelöscht.`, "Löschen")) return;
          const { photoId, shopId } = data.items[id] || {};
          await commit([{ type: "delete", collection: "items", id }]);
          for (const p of [photoId, shopId]) if (p) await store.removePhoto(p).catch(() => {});
          toast("Gelöscht"); close();
        }) }, "Teil löschen")));
  });
}

// ---------- Ansichten: build() einmal pro Wechsel, die zurückgegebene Funktion bei jeder Datenänderung ----------

const state = { q: "", loc: "", moveFrom: "", moveQ: "", moveTo: "", picked: new Set(), n: {} };
const top = (...c) => h("div", { cls: "top" }, h("div", { cls: "wrap" }, c));
const wrap = (...c) => h("div", { cls: "wrap" }, c);
const section = (title, ...c) => h("section", { cls: "section" }, h("h2", {}, title), c);
const search = (value, on) => h("input", { type: "search", placeholder: "Suchen", "aria-label": "Suchen", value, oninput: e => on(e.target.value) });

// ---------- Avatar und Look ----------
// Der Look wird sofort angezeigt und kurz danach gespeichert, damit schnelles Blättern nicht jedes Mal schreibt.

let pending = {}, saving = false, saveTimer;
const setting = key => pending[key] ?? data.settings[key] ?? null;
function saveSoon(key, value) {
  pending[key] = value;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(flush, 700);
  paintMini();
  draw();
}
async function flush() {
  if (saving) return;
  saving = true;
  const batch = { ...pending };
  try {
    await commit(Object.entries(batch).map(([id, d]) => ({ type: "set", collection: "settings", id, data: d })));
    for (const k in batch) if (pending[k] === batch[k]) delete pending[k];
  } catch (e) { report(e); return; } finally { saving = false; }
  if (Object.keys(pending).length) saveTimer = setTimeout(flush, 700);
}
const here = () => { const id = remember.get("here"); return id === "all" || data.locations[id] ? id : locations()[0]?.id; };
const nearby = () => items().filter(i => here() === "all" || i.at[here()]);
const daysSince = () => { const w = wear(); return id => { const last = w(id).last; return last ? Math.round((localDay(today()) - localDay(last)) / DAY) : null; }; };
const suggestions = style => suggestLooks(nearby(), style, daysSince());
// {slot: Teil}. Der gespeicherte Look gilt, solange alles davon hier liegt. Sonst zieht der Avatar an,
// was am Ort möglich ist, möglichst im selben Style. Der gespeicherte Look bleibt für die Rückkehr erhalten.
function currentLook() {
  const slots = setting("look")?.slots;
  const saved = slots && typeof slots === "object"
    ? Object.fromEntries(Object.keys(SLOTS).map(s => [s, item(slots[s])]).filter(([s, i]) => i && slotOf(i) === s)) : null;
  if (saved && (here() === "all" || Object.values(saved).every(i => i.at[here()]))) return saved;
  for (const s of [saved && lookStyle(saved), "Casual", "Stylisch", "Business", "Sport"].filter(Boolean)) {
    const [first] = suggestions(s);
    if (first) return first;
  }
  return Object.fromEntries(nearby().map(i => [slotOf(i), i]).filter(([s]) => s));
}
const wearLook = look => saveSoon("look", { slots: Object.fromEntries(Object.entries(look).map(([s, i]) => [s, i.id])) });
// Der Schnitt eines Teils kommt vom Server und wird einmal pro Besuch geladen: Schlüssel -> Schnitt oder laufende Anfrage
const cuts = new Map();
function figure(look, opts, face) {
  const waiting = [];
  const cutOf = (i, slot) => {
    if (!store.cut) return null;
    const key = `${i.photoId}/${slot}`;
    if (!cuts.has(key)) {
      const job = store.cut(i.photoId, slot).catch(() => null).then(c => { cuts.set(key, c); });      // Ohne Schnitt gilt Name und Farbe
      cuts.set(key, job);
    }
    const c = cuts.get(key);
    if (!(c instanceof Promise)) return c;
    waiting.push(c);
    return null;
  };
  const svg = drawAvatar(face || setting("avatar"), look, COLORS, { ...opts, cutOf });
  if (waiting.length) Promise.all(waiting).then(() => svg.replaceWith(figure(look, opts, face)));
  return svg;
}
function paintMini() { $("mini").replaceChildren(figure(currentLook(), { bust: true, label: "Dein Avatar, zur Startseite" })); }
// Ein Outfit ist nur eine Liste von Teilen. Das Bild dazu rechnet der Avatar bei jeder Anzeige neu aus.
const lookOf = ids => Object.fromEntries(ids.map(item).filter(Boolean).map(i => [slotOf(i), i]).filter(([s]) => s));
const lookKey = look => Object.values(look).map(i => i.id).sort().join();
const lookStyle = look => STYLES.map(s => [s, Object.values(look).filter(i => i.styles.includes(s)).length]).sort((a, b) => b[1] - a[1]).find(([, n]) => n)?.[0] || "";

// ---------- Wo bin ich? ----------
// Der Browser gibt die Position nur auf localhost oder https her, nicht im Artifact und nicht über http im WLAN.
// Positionen liegen nur in deiner Datenbank, auf etwa 100 m gerundet, und gehen nie an Claude.

const NEAR = 1000;      // Meter
const canLocate = () => store.kind === "server" && window.isSecureContext && "geolocation" in navigator;
const hasSpot = l => Number.isFinite(l?.lat) && Number.isFinite(l?.lng);
function meters(a, b) {
  const rad = d => d * Math.PI / 180, s = Math.sin(rad(b.lat - a.lat) / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(rad(b.lng - a.lng) / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(s));
}
const position = () => new Promise((ok, no) => navigator.geolocation.getCurrentPosition(
  p => ok({ lat: p.coords.latitude, lng: p.coords.longitude, off: p.coords.accuracy }),
  e => no(new StoreError(e.code === 1 ? "Der Browser darf deinen Standort nicht sehen. Erlaub es in den Browser-Einstellungen oder wähl den Ort selbst."
    : "Dein Standort lässt sich gerade nicht bestimmen. Wähl ihn selbst aus.", "geo")), { timeout: 15000, maximumAge: 60000 }));

function goTo(id) {
  if (here() !== id) { remember.set("here", id); toast("Du bist in " + locName(id)); }
  paintMini();
  draw();
}
// `asked`: vom Knopf ausgelöst. Sonst still im Hintergrund, ohne Nachfragen.
async function locate(asked) {
  if (!canLocate() || (!asked && remember.get("geo") !== "on")) return;
  let me;
  try { me = await position(); } catch (e) { if (asked) throw e; return; }
  remember.set("geo", "on");
  const [near] = Object.entries(data.locations).filter(([, l]) => hasSpot(l)).map(([id, l]) => ({ id, m: meters(me, l) }))
    .filter(x => x.m <= NEAR + Math.min(me.off || 0, 1000)).sort((a, b) => a.m - b.m);
  if (near) return goTo(near.id);
  if (!asked) return;
  sheet("Wo bist du gerade?", (box, close) => box.append(
    h("p", {}, "Diesen Ort kenne ich noch nicht. Wähl den passenden Standort, dann erkenne ich ihn beim nächsten Mal von selbst."),
    h("div", { cls: "row" }, locations().map(l => h("button", { cls: "main", onclick: act(async () => {
      const cut = n => Math.round(n * 1000) / 1000;
      await commit([{ type: "patch", collection: "locations", id: l.id, data: { lat: cut(me.lat), lng: cut(me.lng) } }]);
      close();
      goTo(l.id);
    }) }, l.name)), h("button", { onclick: close }, "Woanders"))));
}

async function wearToday(look, style) {
  const ids = Object.values(look).map(i => i.id);
  if (!ids.length) return toast("Zieh dem Avatar zuerst etwas an.");
  if (outfits().some(o => o.date === today() && [...o.itemIds].sort().join() === lookKey(look))) return toast("Steht für heute schon im Tagebuch.");
  await commit([{ type: "set", collection: "outfits", id: newId(), data: { date: today(), style: style || lookStyle(look), itemIds: ids, photoId: null, createdAt: Date.now() } }]);
  toast("Als heutiges Outfit eingetragen");
}
function avatarSheet() {
  let face = { ...DEFAULT_FACE, ...setting("avatar") };
  sheet("Dein Avatar", (box, close) => {
    const stage = h("div", { cls: "stage small" });
    const paint = () => stage.replaceChildren(figure(currentLook(), {}, face));
    paint();
    box.append(stage, ...Object.entries(FACE).map(([key, { label, values }]) => {
      const el = h("fieldset", { cls: "chips" }, h("legend", {}, label), Object.entries(values).map(([name, color]) =>
        h("button", { type: "button", "aria-pressed": String(face[key] === name), onclick: e => {
          face = { ...face, [key]: name };
          el.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
          paint();
          saveSoon("avatar", face);
        } }, typeof color === "string" && h("i", { cls: "dot", style: "background:" + color }), name)));
      return el;
    }), h("div", { cls: "actions" }, h("button", { cls: "main", onclick: close }, "Fertig")));
  });
}

// Das große Wort auf der Bühne. „Drip“ lässt sich nicht wörtlich übersetzen, also steht da, was man dort für „stylisch“ sagt.
const WORDS = [["Drip", "en"], ["Stylé", "fr"], ["Estiloso", "es"], ["Stiloso", "it"], ["Tarz", "tr"], ["おしゃれ", "ja"], ["멋", "ko"]];
// Schreibt ein Wort, löscht es wieder und nimmt das nächste. Hört von selbst auf, sobald die Seite wechselt.
function typedTitle() {
  const word = h("span", { cls: "word", lang: "en" }, "Drip"), title = h("h1", { "aria-label": "Drip" }, h("span", { cls: "typed", "aria-hidden": "true" }, word, h("i", { cls: "caret" })));
  const pen = document.createElement("canvas").getContext("2d");
  // Breite in em, damit auch lange Wörter zwischen die Scheinwerfer passen
  const fit = text => { pen.font = `800 100px ${getComputedStyle(title).fontFamily}`; title.style.setProperty("--em", (pen.measureText(text).width / 100 + .1).toFixed(2)); };
  let at = 0, length = 4, back = true;
  const tick = () => {
    if (!title.isConnected) return;
    if (document.hidden) return void setTimeout(tick, 1000);
    const [text, lang] = WORDS[at], letters = [...text];
    length += back ? -1 : 1;
    word.textContent = letters.slice(0, length).join("");
    if (back && !length) {
      at = (at + 1) % WORDS.length;
      back = false;
      word.lang = WORDS[at][1];
      fit(WORDS[at][0]);
      return void setTimeout(tick, 350);
    }
    if (!back && length === letters.length) { back = true; return void setTimeout(tick, 2200); }
    setTimeout(tick, back ? 70 : 130);
  };
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) setTimeout(tick, 2500);
  return title;
}

const VIEWS = {
  start(root) {
    const place = h("select", { onchange: () => { remember.set("here", place.value); paintMini(); draw(); } });
    const stage = h("div", { cls: "stage" }), gaps = h("div");
    const rows = Object.entries(SLOTS).map(([slot, label]) => {
      const name = h("span", { cls: "worn" });
      const flip = d => () => {
        const look = currentLook(), list = [null, ...nearby().filter(i => slotOf(i) === slot)];
        const now = list.findIndex(i => (i?.id || "") === (look[slot]?.id || ""));
        const next = list[(Math.max(0, now) + d + list.length) % list.length];
        const { [slot]: _, ...rest } = look;
        wearLook(next ? { ...rest, [slot]: next } : rest);
      };
      const prev = h("button", { "aria-label": `${label}: zurück`, onclick: flip(-1) }, "‹"), next = h("button", { "aria-label": `${label}: weiter`, onclick: flip(1) }, "›");
      return { slot, name, prev, next, el: h("div", { cls: "slot" }, prev, h("div", {}, h("span", { cls: "soft small" }, label), name), next) };
    });
    let key = "";
    const find = h("button", { cls: "quiet", hidden: !canLocate(), onclick: act(() => locate(true)) }, "Standort erkennen");
    const cast = h("div", { cls: "cast" }), hero = h("div", { cls: "slide" }, h("i", { cls: "light" }), h("i", { cls: "light right" }), typedTitle(), cast), hints = h("fieldset", { cls: "chips" });
    root.append(h("div", { cls: "wrap spot" }, h("label", {}, "Du bist in", place), find), hero,
      wrap(h("section", { cls: "section", id: "stylen" },
        h("div", { cls: "head" }, h("h2", {}, "Selbst stylen"), h("button", { cls: "quiet", onclick: avatarSheet }, "Avatar ändern")), hints,
        h("div", { cls: "dress" }, stage, h("div", { cls: "slots" }, rows.map(x => x.el))),
        h("div", { cls: "row" }, h("button", { cls: "main", onclick: act(() => wearToday(currentLook())) }, "Das trage ich heute"),
          h("button", { onclick: () => {
            const all = STYLES.flatMap(suggestions).filter(l => lookKey(l) !== lookKey(currentLook()));
            if (!all.length) return toast("Hier gibt es noch zu wenig Teile zum Mischen.");
            wearLook(all[Math.floor(Math.random() * all.length)]);
          } }, "Mischen"))), gaps));

    return () => {
      const look = currentLook(), locs = locations(), spot = here(), spotName = spot === "all" ? "allen Standorten" : locName(spot);
      place.replaceChildren(...options([...locs.map(l => [l.id, l.name]), ["all", "allen Standorten"]], spot).filter(Boolean));
      for (const x of rows) {
        const i = look[x.slot], choice = nearby().filter(n => slotOf(n) === x.slot);
        x.name.textContent = i?.name || (choice.length ? "nichts" : "nichts da");
        x.prev.disabled = x.next.disabled = !choice.length && !i;
      }
      const sets = STYLES.map(s => [s, suggestions(s)]);
      // Nur neu zeichnen, wenn sich etwas geändert hat, sonst flackert der Stoff
      const fresh = JSON.stringify([setting("avatar"), Object.values(look), sets]);
      if (fresh !== key) {
        key = fresh;
        const focus = root.contains(document.activeElement) && document.activeElement.dataset.f;
        stage.replaceChildren(figure(look));
        cast.replaceChildren(figure(look), h("div", { cls: "caption" },
          h("p", {}, Object.values(look).map(i => i.name).join(", ") || "Noch trägt dein Avatar nur Grau. Leg im Schrank Teile mit Kategorie und Farbe an."),
          h("div", { cls: "row" }, h("button", { cls: "main", "data-f": "own", onclick: act(() => wearToday(currentLook())) }, "Das trage ich heute"),
            h("button", { onclick: () => $("stylen").scrollIntoView({ behavior: "smooth" }) }, "Umstylen"))));
        // Vorschläge pro Style. Noch mal tippen zeigt den nächsten.
        hints.replaceChildren(h("legend", {}, "Vorschlag für"), ...["Casual", ...STYLES.filter(s => s !== "Casual")].map(style => {
          const list = sets.find(([s]) => s === style)[1], now = list.findIndex(l => lookKey(l) === lookKey(look));
          return h("button", { type: "button", "data-f": style, disabled: !list.length, "aria-pressed": String(now >= 0), onclick: () => wearLook(list[(now + 1) % list.length]) }, style);
        }));
        if (focus) root.querySelector(`[data-f="${focus}"]`)?.focus({ preventScroll: true });
      }
      // Was für einen Style am Standort fehlt
      const all = items();
      const lines = sets.map(([style, list]) => {
        const mine = all.filter(i => i.styles.includes(style) && slotOf(i)), away = mine.filter(i => spot !== "all" && !i.at[spot]);
        const missing = ["top", "bottom", "shoes"].filter(s => !list.some(l => l[s] || (s === "top" && l.layer) || (s === "top" && /kleid/i.test(l.bottom?.name || ""))));
        if (!missing.length) return null;
        const what = list.length ? `In ${spotName} fehlt dazu: ${missing.map(s => SLOTS[s] === "Unten" ? "Hose oder Rock" : SLOTS[s]).join(", ")}.` : `In ${spotName} hast du dafür noch nichts.`;
        return h("li", {}, h("div", {}, h("b", {}, style), h("p", { cls: "soft" }, what + (away.length ? ` Woanders ${away.length === 1 ? "liegt" : "liegen"} ${pieces(away.length)} dafür.` : ""))));
      }).filter(Boolean);
      gaps.replaceChildren(...(lines.length ? [section("Was dir hier fehlt", h("ul", { cls: "list" }, lines))] : []));
    };
  },

  schrank(root) {
    const line = h("p"), list = h("div", { cls: "wrap" });
    const loc = h("select", { "aria-label": "Standort", onchange: () => { state.loc = loc.value; draw(); } });
    root.append(top(h("h1", {}, "Kleiderschrank"), line,
      h("div", { cls: "row" }, h("button", { cls: "main", onclick: () => choosePhotos(true, f => addItems(f)) }, "Teile fotografieren"),
        h("button", { onclick: () => addItems([]) }, "Ohne Foto")),
      h("div", { cls: "filters" }, search(state.q, v => { state.q = v; draw(); }), loc)), list);
    let open = null;        // {name, paint} des aufgeklappten Ordners
    const shown = () => items().filter(i => (!state.loc || i.at[state.loc]) && matches(i, state.q));
    const amount = list => list.reduce((n, i) => n + (state.loc ? i.at[state.loc] : i.count), 0);
    const goods = list => h("div", { cls: "grid" }, list.map(i => tile(i, state.loc)));
    // Ordner entstehen von selbst aus den Kategorien, in fester Reihenfolge und ohne leere
    const folders = list => [...CATEGORIES, REST].map(name => [name, list.filter(i => (CATEGORIES.includes(i.category) ? i.category : REST) === name)]).filter(([, l]) => l.length);
    function openFolder(name, from) {
      const body = h("div", { cls: "inside" }), title = h("h2", {}, name), many = h("span", { cls: "soft" });
      const panel = h("div", { cls: "panel" }, h("div", { cls: "head" }, title, many, h("button", { cls: "quiet", onclick: () => close() }, "Schließen")), body);
      const d = h("dialog", { cls: "folder-open", "aria-label": name, onclick: e => { if (e.target === d) close(); } }, panel);
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      // Wie bei Apple: Das Feld wächst aus dem Ordner heraus und schrumpft wieder hinein
      const grow = back => {
        const icon = root.querySelector(`[data-folder="${name}"] .folder-icon`) || from;
        const a = icon.getBoundingClientRect(), b = panel.getBoundingClientRect();
        const small = { transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width}, ${a.height / b.height})`, opacity: .3 };
        return panel.animate([small, { transform: "none", opacity: 1 }], { duration: 320, easing: "cubic-bezier(.2, .85, .25, 1)", direction: back ? "reverse" : "normal", fill: "both" });
      };
      let closing = false;
      const close = async () => {
        if (closing) return;
        closing = true;
        if (!calm && root.isConnected) { d.classList.add("closing"); await grow(true).finished.catch(() => {}); }
        d.close();
      };
      d.addEventListener("cancel", e => { e.preventDefault(); close(); });
      d.addEventListener("close", () => { open = null; d.remove(); });
      open = { close, paint() {
        const mine = folders(shown()).find(([n]) => n === name)?.[1];
        if (!mine) return close();      // das letzte Teil ist weg
        many.textContent = pieces(amount(mine));
        body.replaceChildren(goods(mine));
      } };
      root.append(d);
      open.paint();
      d.showModal();
      if (!calm) grow(false);
    }
    return () => {
      const all = items(), locs = locations();
      if (!data.locations[state.loc]) state.loc = "";
      loc.replaceChildren(...options(locs.map(l => [l.id, l.name]), state.loc, "Alle Standorte").filter(Boolean));
      // Zählt nur Standorte, an denen gerade etwas liegt.
      const used = locs.filter(l => all.some(i => i.at[l.id])).length;
      line.textContent = pieces(units(all)) + (used ? ` an ${used === 1 ? "einem Standort" : `${used} Standorten`}` : "");
      if (!all.length) list.replaceChildren(h("div", { cls: "section" }, h("div", { cls: "empty" }, h("h2", {}, "Noch ist der Schrank leer"),
        h("p", {}, "Leg ein paar Teile flach hin und fotografier sie einzeln. Du kannst viele Fotos auf einmal auswählen."))));
      else {
        const found = shown();
        list.replaceChildren(!found.length ? h("p", { cls: "section soft" }, "Nichts gefunden. Ändere die Suche oder den Standort.")
          // Wer sucht, will Treffer sehen, keine Ordner
          : state.q.trim() ? h("div", { cls: "section" }, goods(found))
          : h("div", { cls: "folders" }, folders(found).map(([name, l]) => h("button", { cls: "folder", "data-folder": name, "aria-label": `${name}, ${pieces(amount(l))}`, onclick: e => openFolder(name, e.currentTarget) },
            h("span", { cls: "folder-icon" }, l.slice(0, 4).map(i => picture(i))), h("span", { cls: "name" }, name), h("span", { cls: "where" }, pieces(amount(l)))))));
      }
      open?.paint();
    };
  },

  umziehen(root) {
    const from = h("select", { "aria-label": "Von Standort", onchange: () => { state.moveFrom = from.value; draw(); } });
    const to = h("select", { onchange: () => { state.moveTo = to.value; bar(); } });
    const go = h("button", { cls: "main", onclick: act(async () => { if (await move([...state.picked], state.moveTo, { from: state.moveFrom, n: state.n })) { state.picked.clear(); state.n = {}; } draw(); }) });
    const many = h("div", { cls: "amounts" });
    const list = h("div"), rest = h("div", { cls: "cols" }), foot = h("div", { cls: "sticky" }, many, field("Wohin?", to), go);
    const all = h("button", { onclick: () => { const s = shown(); const on = s.every(i => state.picked.has(i.id));
      s.forEach(i => on ? state.picked.delete(i.id) : state.picked.add(i.id)); draw(); } });
    const shown = () => items().filter(i => (!state.moveFrom || i.at[state.moveFrom]) && matches(i, state.moveQ));
    const label = () => {
      const n = [...state.picked].map(item).filter(Boolean).reduce((sum, i) => sum + wanted(i, state.moveTo, state.moveFrom, state.n), 0);
      go.disabled = !n;
      go.textContent = n ? `${pieces(n)} verschieben` : "Liegt schon dort";
    };
    const bar = () => {
      foot.hidden = !state.picked.size;
      many.replaceChildren(...amounts([...state.picked].map(item).filter(Boolean), state.moveTo, state.moveFrom, state.n, label));
      many.hidden = !many.children.length;
      label();
    };
    root.append(top(h("h1", {}, "Was kommt mit?"), h("p", {}, "Mach ein Foto von allem, was du einpackst. Oder tipp die Teile unten an."),
      h("div", { cls: "row" }, h("button", { cls: "main", onclick: () => choosePhotos(true, packSheet) }, "Das nehme ich alles mit")),
      h("div", { cls: "filters" }, search(state.moveQ, v => { state.moveQ = v; draw(); }), from, all)),
      wrap(h("div", { cls: "section" }, list, foot), rest));
    return () => {
      for (const id of state.picked) if (!item(id)) state.picked.delete(id);
      const locs = locations(), s = shown(), sel = locs.map(l => [l.id, l.name]);
      if (!data.locations[state.moveFrom]) state.moveFrom = "";
      if (!data.locations[state.moveTo]) state.moveTo = (locs.find(l => l.id !== state.moveFrom) || locs[0])?.id || "";
      from.replaceChildren(...options(sel, state.moveFrom, "Von überall"));
      to.replaceChildren(...options(sel, state.moveTo).filter(Boolean));
      all.disabled = !s.length;
      all.textContent = s.length && s.every(i => state.picked.has(i.id)) ? "Alle abwählen" : "Alle auswählen";
      list.replaceChildren(s.length ? picker(s, state.picked, () => { bar(); all.textContent = shown().every(i => state.picked.has(i.id)) ? "Alle abwählen" : "Alle auswählen"; }, whereText)
        : h("p", { cls: "soft" }, items().length ? "Nichts gefunden." : "Leg zuerst im Schrank ein paar Teile an."));
      bar();
      const log = moves();
      rest.replaceChildren(
        section("Letzte Umzüge", log.length ? h("ul", { cls: "list" }, log.slice(0, 15).map((m, n) => h("li", {},
          h("div", {}, h("b", {}, `${pieces(movedCount(m))} nach ${data.locations[m.toId] ? locName(m.toId) : m.toName}`),
            h("p", { cls: "soft small" }, m.itemIds.map(id => item(id)?.name || text(m.names[id])).filter(Boolean).slice(0, 6).join(", ") + (m.itemIds.length > 6 ? " …" : "")),
            h("p", { cls: "soft small" }, showTime(m.at))),
          n === 0 && h("button", { onclick: act(() => undo(m)) }, "Rückgängig")))) : h("p", { cls: "soft" }, "Noch keine.")),
        section("Standorte", h("ul", { cls: "list" }, locs.map(l => {
          const n = items().reduce((sum, i) => sum + (i.at[l.id] || 0), 0);
          return h("li", {}, h("div", {}, h("b", {}, l.name), h("p", { cls: "soft small" }, pieces(n))),
            h("span", { cls: "row" }, h("button", { onclick: act(async () => {
              const name = await askText("Standort umbenennen", "Name", l.name, "Speichern");
              if (name) await commit([{ type: "patch", collection: "locations", id: l.id, data: { name } }]);
            }) }, "Umbenennen"), h("button", { cls: "quiet danger", onclick: act(async () => {
              if (n) return toast(`Dort ${n === 1 ? "liegt" : "liegen"} noch ${pieces(n)}. Verschieb sie zuerst.`);
              if (locs.length < 2) return toast("Mindestens ein Standort muss bleiben.");
              if (await ask("Standort löschen?", `„${l.name}“ ist leer und wird entfernt.`, "Löschen")) await commit([{ type: "delete", collection: "locations", id: l.id }]);
            }) }, "Löschen")));
        })), h("div", {}, h("button", { onclick: act(async () => {
          const name = await askText("Neuer Standort", "Name", "", "Anlegen");
          if (name) await commit([{ type: "set", collection: "locations", id: newId(), data: { name, order: Math.max(0, ...locations().map(l => l.order)) + 1 } }]);
        }) }, "Standort hinzufügen"))));
    };
  },

  sport(root) {
    const body = wrap();
    root.append(top(h("h1", {}, "Sport")), body);
    const list = words => words.join(", ").replace(/, ([^,]*)$/, " und $1");
    const small = i => h("button", { title: i.name, onclick: () => detail(i.id) }, picture(i), h("span", { cls: "name" }, i.name));
    const block = (sport, spec) => {
      const all = items(), gear = all.filter(i => i.gear?.sport === sport), locs = locations(), sets = Object.entries(spec.sets);
      // Ein Standort in einer Kachel: was fehlt als Satz, was da ist als kleine Bilder
      const spot = (name, parts, l) => {
        const here = all.filter(i => i.at[l.id] && parts.some(([, fits]) => fits(i)));
        const lack = parts.filter(([, fits]) => !here.some(fits)).map(([part, fits]) => {
          const other = [...new Set(all.filter(fits).flatMap(i => Object.keys(i.at)).map(locName))];
          return part + (other.length ? ` (in ${other.join(", ")})` : "");
        });
        return { have: here.length, lack: lack.length, el: h("div", { cls: "spot-set", role: "group", "aria-label": `${name} in ${l.name}` },
          h("div", { cls: "line-up" }, h("b", {}, l.name), h("span", { cls: "badge" + (lack.length ? "" : " full") }, lack.length ? `${parts.length - lack.length} von ${parts.length}` : "komplett")),
          lack.length > 0 && h("p", { cls: "lack" }, `${lack.length === 1 ? "Es fehlt" : "Es fehlen"} ${list(lack)}`),
          h("div", { cls: "minis" }, here.map(small)),
          locs.length > 1 && h("div", { cls: "send" }, h("span", { cls: "label" }, "Set nach"), locs.filter(o => o.id !== l.id).map(o =>
            h("button", { "aria-label": `${name} nach ${o.name}`, onclick: act(() => move(here.map(i => i.id), o.id, { from: l.id })) }, o.name)))) };
      };
      const card = (name, ...c) => h("article", { cls: "set", "aria-label": name }, h("h3", {}, name), ...c);
      // Der Ort, an dem am wenigsten fehlt, steht oben
      const cards = sets.map(([name, parts]) => {
        const spots = locs.map(l => spot(name, parts, l)).filter(s => s.have).sort((a, b) => a.lack - b.lack);
        return card(name, spots.length ? spots.map(s => s.el) : h("p", { cls: "soft small" }, "Noch nichts angelegt: " + list(parts.map(([part]) => part))));
      });
      const rest = gear.filter(i => !sets.some(([, parts]) => parts.some(([, fits]) => fits(i))));
      const preset = { category: spec.category, styles: ["Sport"], sport: gearValue(sport, spec.types[0]) };
      return h("section", { cls: "section sport", "aria-label": sport },
        h("div", { cls: "head" }, h("h2", {}, sport), h("div", { cls: "row" },
          h("button", { cls: "slim", "aria-label": spec.add, onclick: () => choosePhotos(true, f => addItems(f, preset)) }, "+ Foto"),
          h("button", { cls: "slim", onclick: () => addItems([], preset) }, "Ohne Foto"))),
        gear.length ? h("div", { cls: "sets" }, cards, rest.length > 0 && card("Weitere Teile", h("div", { cls: "minis" }, rest.map(small)))) : h("p", { cls: "soft" }, spec.empty));
    };
    return () => {
      // Seitlich gewischte Kacheln bleiben beim Neuzeichnen stehen
      const at = [...body.querySelectorAll(".sets")].map(s => s.scrollLeft);
      body.replaceChildren(...Object.entries(SPORTS).map(([sport, spec]) => block(sport, spec)));
      body.querySelectorAll(".sets").forEach((s, n) => { s.scrollLeft = at[n] || 0; });
    };
  },

  outfits(root) {
    const line = h("p"), body = wrap();
    root.append(top(h("h1", {}, "Was trägst du heute?"), line, h("div", { cls: "row" },
      h("button", { cls: "main", onclick: () => choosePhotos(false, ([f]) => outfitSheet(null, f)) }, "Outfit fotografieren"),
      h("button", { onclick: () => outfitSheet(null, null) }, "Ohne Foto"))), body);
    return () => {
      const all = outfits(), w = wear(), mine = items().filter(i => !i.hockey);
      const month = today().slice(0, 7);
      line.textContent = all.length ? `${count(all.length, "Outfit", "Outfits")} festgehalten, ${all.filter(o => o.date.startsWith(month)).length} in diesem Monat` : "Mach morgens ein Foto. Nach ein paar Tagen siehst du hier, was du wirklich trägst.";
      if (!all.length) return body.replaceChildren();
      const styles = STYLES.map(s => [s, all.filter(o => o.style === s).length]).filter(([, n]) => n).sort((a, b) => b[1] - a[1]);
      const styled = styles.reduce((sum, [, n]) => sum + n, 0);
      const most = mine.map(i => [i, w(i.id)]).filter(([, x]) => x.n).sort((a, b) => b[1].n - a[1].n).slice(0, 5);
      const cutoff = today(new Date(Date.now() - 30 * DAY));
      const idle = mine.filter(i => i.category !== "Unterwäsche").map(i => [i, w(i.id).last, today(new Date(i.createdAt))]).filter(([, last, made]) => (last || made) < cutoff)
        .sort((a, b) => (a[1] || "").localeCompare(b[1] || "")).slice(0, 5);
      const bars = (rows, max) => h("div", { cls: "bars" }, rows.map(([label, n]) => h("div", {}, h("span", {}, label), h("b", {}, `${n}×`), h("i", { style: `width:${n / max * 100}%` }))));
      body.replaceChildren(
        h("div", { cls: "cols three" },
          section("Deine Styles", styles.length ? bars(styles.map(([k, n]) => [`${k}, ${Math.round(n / styled * 100)} %`, n]), styles[0][1]) : h("p", { cls: "soft" }, "Noch kein Style eingetragen.")),
          section("Am meisten getragen", most.length ? bars(most.map(([i, x]) => [i.name, x.n]), most[0][1].n) : h("p", { cls: "soft" }, "Noch keine Teile zugeordnet.")),
          section("Lange nicht getragen", idle.length ? h("ul", { cls: "list" }, idle.map(([i, last]) => h("li", {}, h("span", {}, i.name), h("span", { cls: "soft small" }, last ? showDay(last) : "noch nie"))))
            : h("p", { cls: "soft" }, "Nichts liegt länger als 30 Tage."))),
        section("Tagebuch", h("div", { cls: "days" }, all.slice(0, state.days || 30).map(o => h("button", { cls: "day", onclick: () => outfitSheet(o) }, hasPicture(o) ? picture(o) : h("span", { cls: "pic" }, figure(lookOf(o.itemIds), { label: "Avatar in diesem Outfit" })),
          h("span", {}, h("b", {}, showDay(o.date)), h("span", { cls: "where" }, o.style || "Ohne Style"),
            h("span", { cls: "where" }, o.itemIds.map(id => item(id)?.name).filter(Boolean).join(", ") || "Keine Teile zugeordnet"))))),
          all.length > (state.days || 30) && h("div", {}, h("button", { onclick: () => { state.days = (state.days || 30) + 60; draw(); } }, "Mehr anzeigen"))));
    };
  },
};

// Claude bekommt den Schrank als nummerierte Liste und antwortet mit Nummern.
const wardrobeText = list => list.map((i, n) => `${n + 1}: ${[i.name, i.category, i.color, i.hockey && "Hockey " + hockeyLabel(i)]
  .filter(Boolean).join(", ").replace(/[\r\n<>]/g, " ")}`).join("\n");
const numbered = (list, numbers) => (Array.isArray(numbers) ? numbers : []).map(n => list[n - 1]).filter(Boolean);

// Wer sucht? Claude, wenn es eingeschaltet ist, denn es vergleicht genauer. Sonst YOLO auf dem eigenen Rechner.
const finder = async () => await wantsAnalysis() ? "Claude" : wantsDetect() ? "YOLO" : "";
async function findItems(who, kind, blob, order) {
  if (who === "YOLO") {
    const { token, parts } = await store.match(blob), r = matchParts(parts, order);
    return { ...r, parts, token, style: lookStyle(Object.fromEntries(r.items.entries())) };
  }
  const r = await store.analyze(kind, blob, wardrobeText(order));
  return { items: numbered(order, r?.items), unsure: numbered(order, r?.unsure), style: r?.style, parts: [],
    unknown: (Array.isArray(r?.unknown) ? r.unknown : []).map(text).filter(Boolean) };
}
const searching = who => who === "Claude" ? "Claude sucht deine Teile. Das kann eine Minute dauern." : "Suche deine Teile im Foto …";

function packSheet(files) {
  let alive = true;
  const n = {};
  sheet("Das nehme ich alles mit", (box, close) => {
    const order = items(), picked = new Set(), maybe = new Set(), unknown = [];
    let q = "";
    const strip = h("div", { cls: "strip" });
    const status = h("p", { cls: "soft", role: "status" });
    const extra = h("p", { cls: "error", hidden: true });
    const to = h("select", { onchange: () => { state.moveTo = to.value; label(); } }, options(locations().map(l => [l.id, l.name]), state.moveTo));
    const go = h("button", { cls: "main", onclick: act(async () => { if (await move([...picked], to.value, { n })) close(); }) });
    const many = h("div", { cls: "amounts" });
    const list = h("div");
    const label = () => {
      many.replaceChildren(...amounts([...picked].map(item).filter(Boolean), to.value, "", n, sum));
      many.hidden = !many.children.length;
      sum();
    };
    const sum = () => {
      const k = [...picked].map(item).filter(Boolean).reduce((s, i) => s + wanted(i, to.value, "", n), 0);
      go.disabled = !k;
      go.textContent = k ? `${pieces(k)} verschieben` : picked.size ? "Liegt schon dort" : "Nichts ausgewählt";
    };
    const rank = i => picked.has(i.id) ? 0 : maybe.has(i.id) ? 1 : 2;
    const paint = () => {
      const s = order.filter(i => matches(i, q)).sort((a, b) => rank(a) - rank(b));
      list.replaceChildren(s.length ? picker(s, picked, label, i => maybe.has(i.id) ? "Vielleicht dabei?" : whereText(i)) : h("p", { cls: "soft" }, "Nichts gefunden."));
      label();
    };
    box.append(strip, status, extra, search("", v => { q = v; paint(); }), list,
      h("div", { cls: "actions" }, many, field("Wohin?", to), go));
    paint();
    (async () => {
      const photos = [];
      for (const f of files) {
        const blob = await shrinkPhoto(f), url = URL.createObjectURL(blob);
        photos.push(blob);
        strip.append(h("img", { src: url, alt: "Was du mitnimmst", onload: () => URL.revokeObjectURL(url) }));
      }
      if (!order.length) { status.textContent = "Dein Schrank ist noch leer. Leg die Teile zuerst im Schrank an."; return; }
      const who = await finder();
      if (!who) { status.textContent = "Die Erkennung ist aus. Tipp die Teile vom Foto selbst an."; return; }
      for (const [n, blob] of photos.entries()) {
        status.textContent = (photos.length > 1 ? `Foto ${n + 1} von ${photos.length}: ` : "") + searching(who);
        const r = await findItems(who, "pack", blob, order);
        if (!alive) return;
        for (const i of r.items) picked.add(i.id);
        for (const i of r.unsure) maybe.add(i.id);
        unknown.push(...r.unknown);
        if (r.parts.length) strip.children[n].replaceWith(await markParts(blob, r.parts));
        paint();
      }
      status.textContent = picked.size ? `${pieces(picked.size)} erkannt. Prüf kurz, ob alles stimmt.` : maybe.size ? "Nichts ist eindeutig. Die möglichen Teile stehen oben." : "Keine Teile sicher erkannt. Tipp sie selbst an.";
      extra.hidden = !unknown.length;
      extra.textContent = "Nicht in deinem Schrank gefunden: " + unknown.slice(0, 12).join(", ");
    })().catch(e => { if (alive) status.textContent = (e instanceof StoreError ? e.message : "Die Erkennung hat nicht geklappt.") + " Du kannst die Teile selbst antippen."; });
  }, () => { alive = false; });
}

function outfitSheet(old, file) {
  let alive = true;
  sheet(old ? "Outfit bearbeiten" : "Outfit eintragen", (box, close) => {
    const picked = new Set((old?.itemIds || []).filter(item)), maybe = new Set();
    let touchedItems = false, touchedStyle = false, seen = null;
    const date = h("input", { type: "date", value: old?.date || today(), max: today(), required: true });
    const style = h("select", { oninput: () => { touchedStyle = true; } }, options(STYLES, old?.style, "Bitte wählen"));
    const status = h("p", { cls: "soft small", role: "status" });
    const show = o => o && hasPicture(o) ? picture(o, "Outfit", "pic big") : h("span", { cls: "pic big", hidden: !file });
    let pic = show(old);
    const list = h("div"), stage = h("div", { cls: "stage look-now" }), hasPhoto = Boolean(file || old?.photoId);
    const dress = () => stage.replaceChildren(figure(lookOf([...picked]), { label: "Avatar in diesem Outfit" }));
    const keep = h("input", { type: "checkbox", checked: old ? true : remember.get("outfitPhotos") !== "off", onchange: () => { if (!old) remember.set("outfitPhotos", keep.checked ? "on" : "off"); } });
    let q = "";
    const order = items();
    const rank = i => picked.has(i.id) ? 0 : maybe.has(i.id) ? 1 : 2;
    const paint = () => {
      const s = order.filter(i => matches(i, q)).sort((a, b) => rank(a) - rank(b));
      list.replaceChildren(s.length ? picker(s, picked, () => { touchedItems = true; dress(); }, i => maybe.has(i.id) && !picked.has(i.id) ? "Vielleicht dabei?" : whereText(i)) : h("p", { cls: "soft" }, "Nichts gefunden."));
      dress();
    };
    const photo = file ? shrinkPhoto(file) : Promise.resolve(null);
    photo.catch(() => {});
    box.append(pic, status, h("label", { cls: "check", hidden: !hasPhoto }, keep, "Foto behalten. Sonst merkt sich die App nur die Teile."),
      old && shopTools("outfits", old.id, () => pic.replaceWith(pic = show(outfits().find(o => o.id === old.id)))),
      stage, h("div", { cls: "two" }, field("Tag", date), field("Style", style)), h("h3", {}, "Welche Teile trägst du?"),
      search("", v => { q = v; paint(); }), list, h("div", { cls: "actions" },
        old ? h("button", { cls: "quiet danger", onclick: act(async () => {
          if (!await ask("Outfit löschen?", "Der Eintrag und das Foto werden endgültig gelöscht.", "Löschen")) return;
          const { photoId, shopId } = data.outfits[old.id] || {};
          await commit([{ type: "delete", collection: "outfits", id: old.id }]);
          for (const p of [photoId, shopId]) if (p) await store.removePhoto(p).catch(() => {});
          close();
        }) }, "Löschen") : h("button", { onclick: close }, "Abbrechen"),
        h("button", { cls: "main", onclick: act(async () => {
          if (!date.value) return toast("Wähl einen Tag.");
          const stays = hasPhoto && keep.checked;
          if (hasPhoto && !stays && !picked.size) return toast("Wähl mindestens ein Teil oder behalte das Foto.");
          const blob = stays ? await photo.catch(() => null) : null;
          const added = blob ? await store.addPhoto(blob) : null;
          const id = old?.id || newId();
          // Wer das Foto nicht behält, behält auch das daraus erstellte Shop-Bild nicht
          const made = data.outfits[id]?.shopId || null, drop = Boolean(old?.photoId) && !stays;
          try {
            await commit([{ type: "set", collection: "outfits", id, data: { date: date.value, style: style.value,
              itemIds: [...picked], photoId: added || (stays && old?.photoId) || null, shopId: drop ? null : made, createdAt: old?.createdAt || Date.now() } }]);
          } catch (e) { if (added) await store.removePhoto(added).catch(() => {}); throw e; }
          if (drop) for (const p of [old.photoId, made]) if (p) await store.removePhoto(p).catch(() => {});
          // Aus deiner Bestätigung lernen. Klappt das nicht, ist das Outfit trotzdem gespeichert.
          const pairs = seen ? pairParts(seen.parts, [...picked].map(item).filter(Boolean)) : {};
          if (Object.keys(pairs).length) await store.learn(seen.token, id, pairs).catch(() => {});
          toast("Outfit gespeichert"); close();
        }) }, "Speichern")));
    paint();
    if (file) (async () => {
      const url = URL.createObjectURL(await photo);
      pic.append(h("img", { src: url, alt: "Dein Outfit", onload: () => URL.revokeObjectURL(url) }));
      const who = await finder();
      if (!who || (!order.length && who === "Claude")) return;
      status.textContent = searching(who) + " Du kannst schon selbst wählen.";
      const r = await findItems(who, "outfit", await photo, order), found = r.items;
      if (!alive) return;
      if (r.token) seen = r;
      if (r.parts.length) pic.replaceChildren(await markParts(await photo, r.parts));
      r.unsure.forEach(i => maybe.add(i.id));
      if (!touchedItems) found.forEach(i => picked.add(i.id));
      paint();
      if (!touchedStyle && STYLES.includes(r.style)) style.value = r.style;
      status.textContent = (found.length ? `Vorschlag von ${who}. Bitte kurz prüfen.` : maybe.size ? "Nichts ist eindeutig. Die möglichen Teile stehen oben." : "Keine passenden Teile gefunden. Wähl sie selbst aus.")
        + (r.unknown.length ? " Nicht in deinem Schrank: " + r.unknown.join(", ") + "." : "");
    })().catch(e => { if (alive) status.textContent = e instanceof StoreError ? e.message : "Die Erkennung hat nicht geklappt. Wähl die Teile selbst aus."; });
  }, () => { alive = false; });
}

// ---------- Einstellungen und erster Start ----------

function settings() {
  if (!data) return;
  sheet("Einstellungen", async (box, close) => {
    const status = h("p", { role: "status" });
    const auto = h("input", { type: "checkbox", checked: remember.get("analyze") !== "off", onchange: e => remember.set("analyze", e.target.checked ? "on" : "off") });
    const local = h("input", { type: "checkbox", checked: remember.get("detect") !== "off", disabled: !store.canDetect(), onchange: e => remember.set("detect", e.target.checked ? "on" : "off") });
    const hint = h("p", { cls: "soft small" });
    let file = null;
    const save = h("button", { cls: "main", hidden: true, onclick: act(async () => { await store.saveFile(`wado-${today()}.json`, file); }) }, "Datei speichern");
    box.append(
      h("section", {}, h("h3", {}, "Kleidungserkennung"),
        store.kind === "server" && h("label", { cls: "check" }, local, "Teile im Foto mit YOLO erkennen, auf deinem eigenen Rechner"),
        store.kind === "server" && !store.canDetect() && h("p", { cls: "soft small" }, "Noch nicht eingerichtet. Starte die App einmal mit: python3 start.py --yolo"),
        h("label", { cls: "check" }, auto, "Neue Fotos an Claude schicken und Angaben vorschlagen lassen"), hint),
      h("section", {}, h("h3", {}, "Standort erkennen"),
        h("p", { cls: "soft" }, canLocate() ? "Auf der Startseite erkennt die App, an welchem deiner Orte du bist, und zeigt passende Outfits. Die Positionen bleiben in deiner Datenbank und stehen auch im Export."
          : "Hier gibt der Browser deinen Standort nicht frei. Wähl den Ort auf der Startseite selbst. Automatisch geht es, wenn die App über localhost oder https läuft."),
        Object.values(data.locations).some(hasSpot) && h("button", { onclick: act(async () => {
          // Ganze Datensätze schreiben, denn ein Teil-Update kann Felder nicht entfernen
          await commit(Object.entries(data.locations).filter(([, l]) => hasSpot(l)).map(([id, { lat, lng, ...rest }]) => ({ type: "set", collection: "locations", id, data: rest })));
          remember.set("geo", "off");
          toast("Positionen gelöscht");
        }) }, "Gespeicherte Positionen löschen")),
      h("section", {}, h("h3", {}, "Daten mitnehmen"),
        h("p", { cls: "soft" }, "Der Export enthält alles samt Fotos. Du kannst ihn im Artifact und auf deinem eigenen Server importieren. Automatisch abgeglichen wird nichts."),
        h("div", { cls: "row", style: "margin-top:10px" },
          h("button", { onclick: act(async () => {
            save.hidden = true;
            const r = await exportAll(store, data, (i, n) => { status.textContent = `Foto ${i + 1} von ${n} …`; });
            file = r.blob;
            save.hidden = false;
            status.textContent = `Export fertig: ${pieces(Object.keys(data.items).length)}, ${count(r.photos - r.missing, "Foto", "Fotos")}, ${(file.size / 1e6).toFixed(1).replace(".", ",")} MB.`
              + (r.missing ? ` Achtung: ${count(r.missing, "Foto fehlt", "Fotos fehlen")}, weil sie nicht ladbar waren.` : "");
          }) }, "Export erstellen"), save,
          h("button", { onclick: () => pickImport(status) }, "Importieren")), status));
    if (store.storage) {
      const size = n => n < 1e6 ? `${Math.round(n / 1000)} KB` : `${(n / 1e6).toFixed(1).replace(".", ",")} MB`;
      const used = h("p", { cls: "soft" }), vault = h("p", { cls: "soft" });
      const show = s => {
        used.textContent = `${count(s.photos, "Foto", "Fotos")}: ${size(s.photoBytes)}. Datenbank: ${size(s.dbBytes)}.` + (s.learned ? ` ${count(s.learned, "bestätigtes Teil", "bestätigte Teile")} zum Wiedererkennen gelernt.` : "");
        vault.textContent = s.vaultError ? "Der Vault ließ sich zuletzt nicht schreiben: " + s.vaultError
          : s.vault ? `Dein Schrank liegt auch als Obsidian-Vault in ${s.vault}. Öffne den Ordner in Obsidian oder füg ihn in Claude hinzu. Änderungen machst du weiter in der App.` : "Der Vault ist ausgeschaltet.";
        return s.photoBytes + s.dbBytes;
      };
      let before = 0;
      box.append(h("section", {}, h("h3", {}, "Obsidian und Claude"), vault),
        h("section", {}, h("h3", {}, "Speicherplatz"), used,
          h("p", { cls: "soft small" }, "Aufräumen verkleinert ältere Fotos dauerhaft und löscht Fotos, die zu keinem Eintrag mehr gehören."),
          h("button", { style: "margin-top:10px", onclick: act(async () => { const now = show(await store.storage(true)); toast(before - now > 500 ? `${size(before - now)} gespart` : "Schon alles schlank"); before = now; }) }, "Aufräumen")));
      store.storage().then(s => { before = show(s); }).catch(report);
    }
    hint.textContent = await store.canAnalyze() ? "Ist das aus, trägst du alles von Hand ein."
      : store.kind === "server" ? "Zurzeit nicht eingerichtet. Wie es geht, steht im README." : "Zurzeit nicht verfügbar.";
  });
}
function pickImport(status) {
  const input = h("input", { type: "file", accept: ".json,application/json", hidden: true, onchange: async () => {
    const f = input.files[0];
    input.remove();
    if (!f) return;
    try {
      if (Object.keys(data.items).length && !await ask("Importieren?", "Einträge, die es schon gibt, werden durch die aus der Datei ersetzt. Alles andere bleibt.", "Importieren")) return;
      const r = await importAll(store, data, f, n => { status.textContent = `Foto ${n} übernommen …`; });
      status.textContent = `Import fertig: ${count(r.records, "Eintrag", "Einträge")}, ${count(r.photos, "Foto", "Fotos")}.`;
    } catch (e) { report(e); status.textContent = e.message; }
  } });
  document.body.append(input);
  input.click();
}
function welcome(root) {
  const a = h("input", { maxlength: 60, required: true, placeholder: "Zum Beispiel Wohnung" });
  const b = h("input", { maxlength: 60, placeholder: "Zum Beispiel bei den Eltern" });
  const status = h("p", { role: "status" });
  root.append(top(h("h1", {}, "Wo liegen deine Klamotten?"), h("p", {}, "Gib deinen Standorten Namen. Weitere kannst du jederzeit hinzufügen.")),
    wrap(h("form", { cls: "section", style: "max-width:460px", onsubmit: async e => {
      e.preventDefault();
      const names = [a.value.trim(), b.value.trim()].filter(Boolean);
      if (!names.length) return;
      const go = e.target.querySelector("button");
      go.disabled = true;
      try { await commit(names.map((name, order) => ({ type: "set", collection: "locations", id: newId(), data: { name, order } }))); }
      catch (err) { report(err); go.disabled = false; }
    } }, field("Erster Standort", a), field("Zweiter Standort", b), h("button", { cls: "main" }, "Loslegen"),
      h("button", { type: "button", cls: "quiet", onclick: () => pickImport(status) }, "Export importieren"), status)));
  return () => {};
}

// ---------- Start ----------

function route() {
  if (!data) return;
  if (location.hash === "#hockey") location.replace("#sport");      // alter Name des Reiters
  const wanted = Object.keys(data.locations).length ? (location.hash.slice(1) in VIEWS ? location.hash.slice(1) : "start") : "willkommen";
  if (wanted !== view) {
    view = wanted;
    const root = $("main");
    root.replaceChildren();
    draw = wanted === "willkommen" ? welcome(root) : VIEWS[wanted](root);
    window.scrollTo(0, 0);
    for (const a of document.querySelectorAll("#tabs a")) a.hash === "#" + wanted ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
    $("tabs").hidden = $("mini").hidden = $("mode").hidden = wanted === "willkommen";
    document.body.classList.toggle("home", wanted === "start");
  }
  if (view !== "willkommen") paintMini();
  draw();
}

async function start() {
  $("settings").addEventListener("click", settings);
  $("mode").addEventListener("click", e => {
    if (!data || !e.target.value) return;
    setMode(e.target.value);
    if (shopMode() && ![...items(), ...outfits()].some(r => r.shopId)) toast("Noch keine Shop-Bilder. Du erstellst sie beim Teil unter „Bearbeiten“.");
  });
  paintMode();
  addEventListener("hashchange", route);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && data) locate(false); });
  try { store = await openStore(); }
  catch (e) { $("main").replaceChildren(h("p", { cls: "wrap loading" }, e.message)); return; }
  if (store.needsLogin) return login();
  let first = true;
  store.subscribe(d => {
    data = d; notice(""); route();
    if (first) { first = false; locate(false); }
  }, e => { if (e.code === 401) login(); else notice(e.message); });
}
start();
}
