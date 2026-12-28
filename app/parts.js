// Was das YOLO-Modell im Foto findet: Kästen einzeichnen, Teile ausschneiden, mit dem Schrank vergleichen.
"use strict";

const sure = p => `${Math.round(p.confidence * 100)} %`;

// Zeichnet die Kästen ins Foto. Das aktive Teil ist kräftig, der Rest zurückgenommen.
async function markParts(blob, parts, active = null) {
  const img = await createImageBitmap(blob), canvas = document.createElement("canvas");
  canvas.width = img.width; canvas.height = img.height;
  const ctx = canvas.getContext("2d"), unit = Math.max(img.width, img.height) / 400;
  ctx.drawImage(img, 0, 0);
  img.close();
  ctx.font = `700 ${11 * unit}px "Helvetica Neue", Arial, sans-serif`;
  ctx.textBaseline = "top";
  for (const p of [...parts].sort((a, b) => (a === active) - (b === active))) {
    const [x1, y1, x2, y2] = p.box.map((v, i) => v * (i % 2 ? canvas.height : canvas.width));
    const strong = !active || p === active, color = strong ? "#5ce1e6" : "rgba(255,255,255,.8)";
    ctx.strokeStyle = color;
    ctx.lineWidth = (strong ? 2 : 1) * unit;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    if (!strong) continue;
    const label = `${p.name}  ${sure(p)}`, w = ctx.measureText(label).width + 8 * unit;
    const x = Math.max(0, Math.min(x1, canvas.width - w)), y = Math.max(0, y1 - 17 * unit);
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, 17 * unit);
    ctx.fillStyle = "#fff";
    ctx.fillText(label, x + 4 * unit, y + 3 * unit);
  }
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Erkannt: " + parts.map(p => p.name).join(", "));
  return canvas;
}

async function cropPart(blob, { box: [x1, y1, x2, y2] }) {
  const pad = .04, l = Math.max(0, x1 - pad), t = Math.max(0, y1 - pad);
  const img = await createImageBitmap(blob), canvas = document.createElement("canvas");
  const w = (Math.min(1, x2 + pad) - l) * img.width, h = (Math.min(1, y2 + pad) - t) * img.height;
  canvas.width = Math.max(1, Math.round(w)); canvas.height = Math.max(1, Math.round(h));
  canvas.getContext("2d").drawImage(img, l * img.width, t * img.height, w, h, 0, 0, canvas.width, canvas.height);
  img.close();
  const out = await new Promise(r => canvas.toBlob(r, "image/jpeg", .88));
  if (!out) throw new Error("Ausschnitt fehlgeschlagen");
  return out;
}

const CLOSE_COLORS = ["Blau Hellblau", "Schwarz Grau", "Grau Weiß", "Weiß Beige", "Beige Braun", "Rot Rosa", "Rot Orange", "Orange Gelb", "Lila Rosa", "Lila Blau", "Schwarz Blau"];
const closeColor = (a, b) => !a || !b || a === "Bunt" || b === "Bunt" || CLOSE_COLORS.some(p => p.includes(a + " " + b) || p.includes(b + " " + a));

// Ähnlichkeit laut Fingerabdruck (`scores`, nur mit Vergleichsmodell): dasselbe Teil liegt meist über .7, ein anderes unter .5.
const SURE = .6, LEAD = .08, MAYBE = .35;
const partSlot = p => slotOf({ ...p, hockey: p.hockeyType ? { type: p.hockeyType } : null });
const kinSlot = (a, b) => a === b || (["top", "layer"].includes(a) && ["top", "layer"].includes(b));

// Sicher ist ein Treffer, wenn ein Teil deutlich am ähnlichsten ist oder als einziges nach Art und Farbe passt. Sonst wird gefragt.
function matchParts(parts, wardrobe) {
  const items = new Set(), unsure = new Set(), unknown = [];
  for (const p of parts) {
    const slot = partSlot(p), score = i => p.scores?.[i.id];
    const kin = wardrobe.filter(i => kinSlot(slotOf(i), slot) && !items.has(i));
    const ranked = kin.filter(i => score(i) !== undefined).sort((a, b) => score(b) - score(a));
    const [first, second] = ranked;
    if (first && score(first) >= SURE && score(first) - (second ? score(second) : 0) >= LEAD && (first.color === p.color || closeColor(first.color, p.color))) {
      items.add(first);
      continue;
    }
    const same = kin.filter(i => slotOf(i) === slot && i.color === p.color);
    // Sieht das einzige farblich passende Teil ganz anders aus, ist es wohl ein anderes
    if (same.length === 1 && (score(same[0]) ?? 1) >= MAYBE && (!first || first === same[0] || score(first) < SURE)) { items.add(same[0]); continue; }
    const alike = ranked.filter(i => score(i) >= MAYBE).slice(0, 4);
    const maybe = alike.length ? [...new Set([...alike, ...same.filter(i => score(i) === undefined)])]
      : same.length ? same : kin.filter(i => i.color === p.color || closeColor(i.color, p.color));
    if (maybe.length) maybe.forEach(i => unsure.add(i)); else unknown.push(p.name);
  }
  items.forEach(i => unsure.delete(i));
  return { items: [...items], unsure: [...unsure], unknown };
}

// Nach der Bestätigung: Welcher Fund war welches Teil? Nur eindeutige Paare, sonst lernt die App Falsches.
function pairParts(parts, worn) {
  const pairs = {}, used = new Set();
  parts.forEach((p, n) => {
    const score = i => p.scores?.[i.id] ?? 0;
    const [a, b] = worn.filter(i => !used.has(i) && kinSlot(slotOf(i), partSlot(p))).sort((x, y) => score(y) - score(x));
    if (!a || (b && score(a) - score(b) < LEAD)) return;
    // Ein zweiter Fund derselben Art, der dem Teil ähnlicher sieht, hat Vorrang
    if (parts.some((q, m) => m !== n && !(m in pairs) && kinSlot(partSlot(q), partSlot(p)) && (q.scores?.[a.id] ?? 0) > score(a))) return;
    used.add(a);
    pairs[n] = a.id;
  });
  return pairs;
}
