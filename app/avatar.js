// Avatar: Zeichnung, Zuordnung der Teile zum Körper und Outfit-Vorschläge. Rechnet nur, speichert nichts.
"use strict";

const SLOTS = { acc: "Accessoire", layer: "Drüber", top: "Oberteil", bottom: "Unten", socks: "Socken", shoes: "Schuhe" };
const FACE = {
  skin: { label: "Haut", values: { Hell: "#f6d7c3", Warm: "#ecbf9d", Oliv: "#d6a57c", Braun: "#a8734b", Dunkel: "#7a4c2f", Tief: "#4d2f20" } },
  hairColor: { label: "Haarfarbe", values: { Schwarz: "#1d1a19", Dunkelbraun: "#3d2a20", Braun: "#6d4a30", Blond: "#d3ac68", Rot: "#a94a26", Grau: "#a5a5a5" } },
  hair: { label: "Haare", values: { Kurz: 1, Locken: 1, Mittel: 1, Lang: 1, Dutt: 1, Raspel: 1, Glatze: 1 } },
  beard: { label: "Bart", values: { Ohne: 1, Dreitagebart: 1, Schnurrbart: 1, Vollbart: 1 } },
  glasses: { label: "Brille", values: { Visier: 1, Ohne: 1, Rund: 1, Eckig: 1 } },
};
const DEFAULT_FACE = { skin: "Warm", hairColor: "Dunkelbraun", hair: "Kurz", beard: "Ohne", glasses: "Visier" };

// null: Der Avatar zeigt es nicht, zum Beispiel Unterwäsche. Dann taucht es auch in keinem Vorschlag auf.
function slotOf(i) {
  const n = i.name.toLowerCase();
  if (i.hockey) return { Trikot: "top", Hose: "bottom", Stutzen: "socks", Schuhe: "shoes", Trainingsshirt: "top", Trainingshose: "bottom" }[i.hockey.type] || null;
  if (i.category === "Sportkleidung") {
    if (/hose|short|tight|leggin/.test(n)) return "bottom";
    if (/schuh/.test(n)) return "shoes";
    if (/jacke|hoodie|pulli|pullover/.test(n)) return "layer";
    return /socke|stutzen/.test(n) ? "socks" : "top";
  }
  return { Oberteil: "top", Pullover: "layer", Jacke: "layer", Hose: "bottom", "Kleid & Rock": "bottom", Schuhe: "shoes", Socken: "socks", Accessoire: "acc" }[i.category] || null;
}

// ---------- Zeichnung ----------
// Zeichentrick: flache Farben, kräftige Kontur, ein harter Schatten. `look` ist {slot: Teil}, `colors` die Farbtabelle der App.
// `cutOf(teil, slot)` liefert den Schnitt, den der Server aus dem Foto gelesen hat (server/skin.py, `pattern`), oder null.
// In die Zeichnung gelangen nur geprüfte Farben, Zahlen und Pfade.

const INK = "#262230";
const isColor = c => typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c);
const isPath = d => typeof d === "string" && d.length < 40000 && /^[MLZ\d .-]+$/.test(d);
const rgb = c => [1, 3, 5].map(n => parseInt(c.slice(n, n + 2), 16));
const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return "#" + x.map((v, n) => Math.round(v + (y[n] - v) * t).toString(16).padStart(2, "0")).join(""); };
const lightness = c => { const [r, g, b] = rgb(c); return (r * .3 + g * .59 + b * .11) / 255; };
// Nähte und Falten: auf dunklem Stoff heller, sonst dunkler
const seamOf = c => lightness(c) < .3 ? mix(c, "#ffffff", .3) : mix(c, INK, .45);
const BRIGHT = ["#f6cf2f", "#cf2027", "#ffffff", "#1f4fa8", "#2f7d43"].map((c, n) => ({ c, h: [.22, .2, .12, .24, .22][n] }));

// Die eingetragene Farbe gilt, das Foto bestimmt nur die Nuance: Marine und Jeansblau sind beide Blau, Hellgrau ist nicht Weiß.
// Pro Farbe: Farbton in Grad, Sättigung und Helligkeit, jeweils von bis. Ein Foto außerhalb davon wird an den Rand geholt.
const TONES = {
  Schwarz: [[0, 360], [0, .25], [.08, .16]], Weiß: [[0, 360], [0, .3], [.965, .985]], Grau: [[0, 360], [0, .1], [.42, .78]],
  Beige: [[30, 46], [.25, .6], [.68, .84]], Braun: [[15, 34], [.25, .6], [.2, .4]], Rot: [[350, 366], [.6, .9], [.36, .52]],
  Orange: [[20, 34], [.75, 1], [.48, .6]], Gelb: [[44, 56], [.7, 1], [.5, .66]], Grün: [[75, 165], [.25, .7], [.2, .48]],
  Blau: [[205, 238], [.3, .8], [.2, .5]], Hellblau: [[198, 222], [.4, .85], [.68, .84]], Lila: [[262, 290], [.25, .6], [.3, .6]],
  Rosa: [[322, 350], [.5, .95], [.72, .86]],
};
function toHsl(c) {
  const [r, g, b] = rgb(c).map(v => v / 255), hi = Math.max(r, g, b), lo = Math.min(r, g, b), d = hi - lo, l = (hi + lo) / 2;
  const hue = !d ? 0 : hi === r ? ((g - b) / d + 6) % 6 : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [hue * 60, d ? d / (1 - Math.abs(2 * l - 1)) : 0, l];
}
function fromHsl([hue, s, l]) {
  const at = n => { const k = (n + hue / 30) % 12; return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return "#" + [0, 8, 4].map(n => Math.round(at(n) * 255).toString(16).padStart(2, "0")).join("");
}
function tone(photo, name, colors) {
  const range = Object.hasOwn(TONES, name) && TONES[name];
  if (!range) return photo;       // Bunt oder keine Angabe: Das Foto entscheidet
  let [hue, s, l] = toHsl(photo);
  const [[from, to], sat, light] = range, clamp = (v, [a, b]) => Math.min(b, Math.max(a, v));
  // Fast graue Bildpunkte haben keinen brauchbaren Farbton
  if (s < .1 && to - from < 360) hue = toHsl(colors[name])[0];
  if (hue + 360 <= to) hue += 360;
  const away = (a, b) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));
  if (hue < from || hue > to) hue = away(hue, from) < away(hue, to) ? from : to;
  return fromHsl([hue % 360, clamp(s, sat), clamp(l, light)]);
}
const apart = (a, b) => { const x = rgb(a), y = rgb(b); return Math.hypot(...x.map((v, n) => v - y[n])); };

// Was für ein Teil ist das? Der Name zählt zuerst, denn den hast du geprüft, danach das Foto, zuletzt die Kategorie.
function tailor(i, slot, colors, photo) {
  const n = i.name.toLowerCase(), is = re => re.test(n), p = photo || {};
  const plain = isColor(colors[i.color]) ? colors[i.color] : "#b9b9b9";
  const seen = isColor(p.main), c = { main: seen ? tone(p.main, i.color, colors) : plain };
  // Ist ein weißes Teil im Foto grau, war das Licht zu dunkel. Dann sind es auch die anderen Farben.
  const dim = seen && i.color === "Weiß" ? rgb(p.main).map(v => Math.min(1.6, 250 / Math.max(v, 1))) : [1, 1, 1];
  const lit = v => "#" + rgb(v).map((x, n) => Math.min(255, Math.round(x * dim[n])).toString(16).padStart(2, "0")).join("");
  for (const k of ["side", "collar", "waist", "brim"]) if (isColor(p[k])) c[k] = lit(p[k]);
  const s = p.stripes;
  if (isColor(s?.c) && isColor(s.c2) && s.gap > 0 && s.gap < 1 && s.w > 0 && s.w < 1) {
    // Welche der beiden Farben hast du eingetragen? Die andere bleibt, wie das Foto sie zeigt.
    const own = isColor(colors[i.color]) && apart(s.c2, colors[i.color]) + 40 < apart(s.c, colors[i.color]);
    if (own) c.main = lightness(s.c) > .65 ? tone(s.c, "Weiß", colors) : s.c;
    c.lines = { c: own ? tone(s.c2, i.color, colors) : lit(s.c2), gap: s.gap, w: s.w, down: s.way === "längs" };
  }
  const bands = Array.isArray(p.bands) ? p.bands.filter(b => isColor(b?.c) && b.h > 0 && b.h <= 1).slice(0, 24) : [];
  c.bands = bands.length ? bands : i.color === "Bunt" && !seen ? BRIGHT : null;
  const box = p.art?.box, shapes = p.art?.shapes?.filter?.(s => isColor(s?.c) && isPath(s.d)).map(s => ({ d: s.d, c: lit(s.c) }));
  if (shapes?.length && box?.length === 4 && box.every(Number.isFinite) && p.art.size?.length === 2 && p.art.size.every(v => v > 0)) c.art = { box, shapes, size: p.art.size };
  if (slot === "bottom") {
    c.short = (Boolean(i.hockey) && !is(/lang/)) || is(/short|kurz|bermuda/) || (Boolean(p.short) && !is(/lang|jeans|baggy/));
    c.fit = is(/baggy|weit|wide|marlene|cargo/) ? "weit" : is(/skinny|slim|eng|leggin|tight/) ? "eng" : ["weit", "eng"].includes(p.fit) ? p.fit : "normal";
    c.denim = is(/jeans|denim|levi/) || Boolean(p.denim);
    c.cargo = is(/cargo/);
    c.sweat = is(/jogg|sweat|trainings/);
    return c;
  }
  const knit = is(/strick|woll|knit/) || (i.category === "Pullover" && !is(/hoodie|sweatshirt|fleece/));
  c.knit = knit;
  c.hood = is(/hoodie|kapuze/);
  c.shirt = is(/hemd|bluse|oxford|flanell/) && !is(/t-shirt|unterhemd/);
  c.polo = is(/polo/);
  c.blazer = is(/blazer|sakko/);
  c.long = is(/mantel|parka/);
  c.half = is(/half.?zip|troyer|quarter/) || (p.close === "halb" && !c.shirt && !c.polo);
  c.open = slot === "layer" && !c.half && (i.category === "Jacke" || c.blazer || is(/cardigan|strickjacke|jacke|weste|zip/));
  if (i.hockey?.type === "Trikot") c.half = false;
  c.zip = i.hockey?.type !== "Trikot" && !c.open && !c.half && p.close === "ganz" && !c.shirt;
  c.sleeve = is(/weste|tanktop|top\b|sleeveless|ärmellos|unterhemd/) ? "ohne" : is(/kurz|polo/) || (is(/t-shirt/) && p.sleeve !== "lang" && !is(/lang/)) ? "kurz"
    : slot === "layer" || c.shirt || is(/lang|sleeve|longsleeve|fleece/) ? "lang" : ["lang", "kurz", "ohne"].includes(p.sleeve) ? p.sleeve : "kurz";
  return c;
}

let avatarCount = 0;
function drawAvatar(face, look, colors, { bust = false, label = "Dein Avatar", cutOf = () => null } = {}) {
  const f = { ...DEFAULT_FACE };
  for (const k in FACE) if (Object.hasOwn(FACE[k].values, face?.[k] ?? "")) f[k] = face[k];
  const id = "av" + ++avatarCount;
  const skin = FACE.skin.values[f.skin], hair = FACE.hairColor.values[f.hairColor], skinLine = mix(skin, "#5a2020", .45);
  const has = (i, re) => re.test(i.name.toLowerCase());
  const flip = s => `<g transform="translate(200 0) scale(-1 1)">${s}</g>`;
  const line = (d, c, w = 1.6, more = "") => `<path d="${d}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${more}/>`;
  let defs = "", keys = 0;
  // Eine Fläche: Farbe, darin `inner` (Muster, Nähte), harter Schatten an der rechten unteren Kante, Kontur.
  const shape = (d, c, inner = "", { ink = INK, w = 2.6, shade = .17, dx = -6, dy = -3 } = {}) => {
    const k = `${id}s${keys++}`;
    defs += `<clipPath id="${k}"><path d="${d}"/></clipPath><mask id="${k}m" maskUnits="userSpaceOnUse" x="0" y="-10" width="200" height="440"><rect y="-10" width="200" height="440" fill="#fff"/><path d="${d}" transform="translate(${dx} ${dy})" fill="#000"/></mask>`;
    return `<g clip-path="url(#${k})"><path d="${d}" fill="${c}"/>${inner}${shade ? `<path d="${d}" fill="${INK}" opacity="${shade}" mask="url(#${k}m)"/>` : ""}</g><path d="${d}" fill="none" stroke="${ink}" stroke-width="${w}" stroke-linejoin="round"/>`;
  };

  // Streifen mit Strickmotiven, quer über x bis x + w
  const stripes = (bands, x, y, w, h) => {
    if (!bands) return "";
    const sum = bands.reduce((n, b) => n + b.h, 0);
    let at = y, out = "";
    for (const b of bands) {
      const s = b.h / sum * h, mid = at + s / 2, c2 = isColor(b.c2) ? b.c2 : null;
      out += `<rect x="${x}" y="${at.toFixed(1)}" width="${w}" height="${(s + .4).toFixed(1)}" fill="${b.c}"/>`;
      if (c2 && b.m === "raute") {
        const r = Math.min(s * .4, 5);
        for (let q = x + 100 % (r * 2.6); q < x + w; q += r * 2.6) out += `<path d="M${q.toFixed(1)} ${(mid - r).toFixed(1)}l${r} ${r}l${-r} ${r}l${-r} ${-r}Z" fill="${c2}"/>`;
      } else if (c2 && b.m === "zacke") {
        let d = `M${x} ${(mid + s * .22).toFixed(1)}`;
        for (let q = 0, up = 1; q < w; q += 4, up = !up) d += `l4 ${((up ? -1 : 1) * s * .44).toFixed(1)}`;
        out += line(d, c2, Math.max(1.2, s * .24));
      } else if (c2) out += `<path d="M${x} ${mid.toFixed(1)}h${w}" stroke="${c2}" stroke-width="${(s * .6).toFixed(1)}" stroke-dasharray="3.2 2.6"/>`;
      at += s;
    }
    return out;
  };
  // Gleichmäßige Streifen über den ganzen Körper, die Fläche darum schneidet zu. Sehr feine werden breiter, sonst flimmern sie.
  const lines = l => {
    if (!l) return "";
    const gap = Math.max(4.4, l.gap * 76), w = Math.max(1.1, gap * Math.min(.6, l.w));
    let d = "";
    if (l.down) for (let q = 100 - gap * Math.ceil(72 / gap); q < 172; q += gap) d += `M${q.toFixed(1)} 100V320`;
    else for (let q = 122; q < 320; q += gap) d += `M28 ${q.toFixed(1)}Q100 ${(q + 7).toFixed(1)} 172 ${q.toFixed(1)}`;
    return `<path d="${d}" fill="none" stroke="${l.c}" stroke-width="${w.toFixed(1)}"/>`;
  };
  // Aufdruck aus dem Foto: sitzt dort, wo er auch auf dem Teil sitzt. `min` macht winzige Logos noch erkennbar.
  const print = (art, x, y, w, h, min = 0) => {
    if (!art) return "";
    const [x0, y0, x1, y1] = art.box, ratio = ((y1 - y0) * art.size[1]) / Math.max(1, (x1 - x0) * art.size[0]);
    let pw = Math.max(min, (x1 - x0) / 1000 * w), ph = pw * ratio;
    if (ph > h) { pw *= h / ph; ph = h; }
    const cx = Math.min(x + w - pw / 2, Math.max(x + pw / 2, x + (x0 + x1) / 2000 * w)), cy = Math.min(y + h - ph / 2, Math.max(y + ph / 2, y + (y0 + y1) / 2000 * h));
    return `<g transform="translate(${(cx - pw / 2).toFixed(2)} ${(cy - ph / 2).toFixed(2)}) scale(${(pw / (x1 - x0)).toFixed(5)} ${(ph / (y1 - y0)).toFixed(5)}) translate(${-x0} ${-y0})">`
      + art.shapes.map(s => `<path d="${s.d}" fill="${s.c}" fill-rule="evenodd" stroke="${s.c}" stroke-width="3" stroke-linejoin="round"/>`).join("") + "</g>";
  };
  const ribs = (x, y, w, h, c) => { let d = ""; for (let q = x + 3; q < x + w; q += 4) d += `M${q} ${y}v${h}`; return line(d, c, 1, 'opacity=".7"'); };

  const { top, layer, bottom, socks, shoes, acc } = look;
  const cut = (i, slot) => tailor(i, slot, colors, i.photoId && ["top", "layer", "bottom", "cap"].includes(slot) ? cutOf(i, slot) : null);
  let out = "", back = "";

  // Haare hinter dem Kopf
  if (f.hair === "Lang") back += shape("M66 52 C58 96 60 126 66 142 Q100 150 134 142 C140 126 142 96 134 52 Z", hair);
  if (f.hair === "Mittel") back += shape("M66 52 C59 84 60 100 67 112 Q100 118 133 112 C140 100 141 84 134 52 Z", hair);
  if (f.hair === "Dutt") back += shape("M86 14 a14 13 0 1 1 28 0 a14 13 0 1 1 -28 0 Z", hair);

  // Beine, Füße
  const leg = shape("M72 226 H97 L94 384 H73 Z", skin, "", { ink: skinLine, w: 2 });
  out += leg + flip(leg);
  if (socks) {
    const c = cut(socks, "socks"), high = socks.hockey?.type === "Stutzen" ? 300 : 346;
    const s = shape(`M70 ${high} H97 L95 390 H71 Z`, c.main, `<rect x="66" y="${high}" width="36" height="7" fill="${high === 300 ? "#ffffff" : mix(c.main, INK, .18)}"/>` + (high === 300 ? "" : ribs(68, high, 32, 7, seamOf(c.main))));
    out += s + flip(s);
  }
  const foot = socks ? cut(socks, "socks").main : skin;
  if (shoes) {
    const c = cut(shoes, "shoes").main, smart = has(shoes, /loafer|leder|oxford|derby|budapester|pumps|anzug/), boot = has(shoes, /stiefel|boot/);
    const lace = lightness(c) > .75 ? "#8d8d96" : "#ffffff";
    const s = (boot ? shape("M68 344 H98 V392 H68 Z", c) : "")
      + shape("M72 377 Q84 372 96 377 L98 398 H58 Q57 386 72 377 Z", c, smart ? line("M66 388 Q80 380 97 387", seamOf(c)) : `<path d="M55 401 Q56 384 70 389 Q74 394 72 402 Z" fill="${mix(c, "#ffffff", .3)}"/>` + line("M76 381 L92 383 M74 386 L92 388 M74 391 L92 393", lace, 2))
      + shape(smart ? "M57 397 H98 V403 H57 Z" : "M56 396 H98.500 V405 Q76 408 57 405 Q54 400 56 396 Z", smart ? "#2a1d18" : "#ffffff", "", { shade: .1 });
    out += s + flip(s);
  } else {
    const s = shape("M74 378 H95 L97 398 Q97 404 90 404 H66 Q58 403 62 395 Q68 388 74 378 Z", foot, "", { ink: socks ? INK : skinLine, w: 2 }) + (socks ? "" : line("M66 397 v4 M71 397 v5", skinLine, 1.3));
    out += s + flip(s);
  }

  // Unten. Ohne Hose trägt der Avatar graue Shorts, damit er nie nackt ist.
  const b = bottom || { name: "shorts", category: "Hose", color: "Grau", styles: [] };
  const skirt = b.category === "Kleid & Rock", dress = skirt && has(b, /kleid|dress/), bc = cut(b, "bottom"), bs = seamOf(bc.main);
  if (skirt) out += shape(dress ? "M66 200 H134 L156 316 Q100 328 44 316 Z" : "M66 218 H134 L152 300 Q100 311 48 300 Z", bc.main, stripes(bc.bands, 40, 200, 120, 122) + line("M84 244 L74 306 M100 240 V312 M116 244 L126 306", bs));
  else {
    const d = bc.short ? { weit: "M63 217 H137 L147 300 Q126 306 104 301 L100 262 L96 301 Q74 306 53 300 Z", eng: "M65 217 H135 L136 290 Q120 294 103 290 L100 258 L97 290 Q80 294 64 290 Z" }[bc.fit] || "M64 217 H136 L142 296 Q124 301 104 297 L100 260 L96 297 Q76 301 58 296 Z"
      : { weit: "M63 217 H137 C143 262 147 326 149 391 Q127 398 104 392 L100 270 L96 392 Q73 398 51 391 C53 326 57 262 63 217 Z", eng: "M65 217 H135 C137 262 132 326 129 384 Q117 388 106 384 L100 262 L94 384 Q83 388 71 384 C68 326 63 262 65 217 Z" }[bc.fit]
        || "M64 217 H136 C139 262 137 326 137 389 Q121 394 105 389 L100 266 L95 389 Q79 394 63 389 C63 326 61 262 64 217 Z";
    const stitch = bc.denim ? "#d99a45" : bs, dash = bc.denim ? 'stroke-dasharray="3 2.200"' : "", wash = mix(bc.main, "#ffffff", lightness(bc.main) < .3 ? .14 : .38), end = bc.short ? 296 : bc.fit === "eng" ? 384 : 390;
    let inner = stripes(bc.bands, 50, 217, 100, 180);
    if (bc.denim && !bc.short) inner += `<path d="M72 256 Q84 250 88 268 Q90 312 82 338 Q70 340 69 306 Z M128 256 Q116 250 112 268 Q110 312 118 338 Q130 340 131 306 Z" fill="${wash}" opacity=".75"/>`;
    inner += line("M100 230 V268", bs, 1.8) + line("M107 230 V246 Q106 253 101 254", stitch, 1.3, dash) + line("M66 234 Q80 246 86 230 M134 234 Q120 246 114 230", bs, 1.7);
    if (bc.denim) inner += line("M67 238 Q82 250 89 231 M133 238 Q118 250 111 231", stitch, 1.2, dash);
    inner += line(`M50 ${end - 7} Q76 ${end - 1} 98 ${end - 6} M102 ${end - 6} Q124 ${end - 1} 150 ${end - 7}`, stitch, 1.4, dash);
    if (!bc.short && bc.fit !== "eng") inner += line("M66 356 q9 6 17 2 M72 369 q8 4 15 0 M134 356 q-9 6 -17 2 M128 369 q-8 4 -15 0", bs, 1.5) + line("M88 276 q-7 7 -14 7 M112 276 q7 7 14 7", bs, 1.5);
    if (bc.cargo) inner += line("M54 296 h22 v28 h-23 M54 304 h22 M146 296 h-22 v28 h23 M146 304 h-22", bs, 1.7);
    out += shape(d, bc.main, inner);
    const belt = bc.waist || mix(bc.main, INK, .12);
    out += shape("M63 216 Q100 222 137 216 L137.500 227 Q100 233 62.500 227 Z", belt, "", { w: 2.2, shade: 0 });
    if (bc.waist) out += `<rect x="93" y="219.500" width="14" height="10.500" rx="2" fill="none" stroke="#e2c063" stroke-width="2.200"/>`;
    else if (bc.sweat) out += line("M97 224 V244 M103 224 V240", "#ffffff", 1.8);
    else out += `<circle cx="100" cy="225" r="1.900" fill="${stitch}"/>`;
  }

  // Arme mit Hand. Der rechte ist gespiegelt.
  const arm = shape("M66 128 C54 140 48 172 45 208 Q40 220 42 231 Q46 241 54 237 Q61 231 60 212 C63 186 68 166 76 150 Z", skin, "", { ink: skinLine, w: 2 }) + line("M58 215 Q63 222 58 228", skinLine, 1.7);
  out += arm + flip(arm);

  // Oberteile. `big` ist die Lage drüber: etwas weiter und länger.
  const wear = (i, c, big) => {
    const seam = seamOf(c.main), g = big ? 2 : 0, hem = (c.long ? 300 : 230) + g * 2, dark = c.collar || mix(c.main, INK, .22);
    const cloth = (x, w) => c.lines ? lines(c.lines) : stripes(c.bands, x, 122, w, hem - 122);
    let s = "";
    if (c.sleeve !== "ohne") {
      const d = c.sleeve === "lang" ? `M${68 - g} 122 C${54 - g} 130 ${46 - g} 172 ${41 - g} 208 Q${51 - g} 214 ${63 + g} 210 C66 186 71 168 80 150 Z`
        : `M${68 - g} 122 C${55 - g} 129 ${48 - g} 150 ${44 - g} 172 Q${55 - g} 179 ${70 + g} 176 L80 148 Z`;
      const cuff = c.sleeve === "lang"
        ? c.knit || c.hood ? `<path d="M36 200 Q51 206 68 201 V216 H34 Z" fill="${dark}"/>` + ribs(36, 203, 32, 12, seamOf(dark)) : line("M38 202 Q51 208 68 203", seam)
        : line("M40 166 Q55 173 74 170", seam);
      const left = shape(d, c.main, cloth(30, 60) + cuff + (c.sleeve === "lang" ? line("M52 172 q6 3 11 0", seam, 1.4) : ""));
      s += left + flip(left);
      if (i.hockey?.type === "Trikot") { const white = `<path d="M${46 - g} 160 Q58 167 74 164" fill="none" stroke="#fff" stroke-width="5"/>`; s += white + flip(white); }
    }
    const body = c.sleeve === "ohne" ? `M78 118 Q100 134 122 118 L132 122 Q130 142 138 156 L137 ${hem} Q100 ${hem + 7} 63 ${hem} L62 156 Q70 142 68 122 Z`
      : `M80 117 Q100 132 120 117 L${140 + g} 126 Q${139 + g} 150 ${137 + g} 164 L${138 + g} ${hem} Q100 ${hem + 7} ${62 - g} ${hem} L${63 - g} 164 Q${61 - g} 150 ${60 - g} 126 Z`;
    let inner = cloth(50, 100);
    if (c.side) inner += [0, 1].map(m => { const p = `<path d="M56 146 Q74 160 75 ${hem - 40} L78 ${hem + 9} H50 Z" fill="${c.side}"/>` + line(`M60 148 Q75 160 75.500 ${hem - 40} L78 ${hem + 9}`, mix(c.side, c.main, .3), 1.3); return m ? flip(p) : p; }).join("");
    if (c.knit || c.hood) inner += `<path d="M50 ${hem - 9} Q100 ${hem - 2} 150 ${hem - 9} V${hem + 12} H50 Z" fill="${c.bands ? dark : mix(c.main, INK, .14)}"/>` + ribs(56, hem - 6, 90, 14, seam);
    else inner += line(`M56 ${hem - 6} Q100 ${hem + 1} 144 ${hem - 6}`, seam, 1.4);
    const number = /^\d{1,4}$/.test(i.hockey?.number || "") ? i.hockey.number : "";
    if (number) inner += `<text x="100" y="190" text-anchor="middle" font-family="Helvetica Neue,Arial,sans-serif" font-weight="800" font-size="${number.length > 2 ? 26 : 38}" fill="${lightness(c.main) > .6 ? INK : "#ffffff"}">${number}</text>`;
    else inner += print(c.art, 64, 134, 72, hem - 152, 9);
    inner += line(`M70 ${hem - 26} q8 5 15 2 M130 ${hem - 34} q-7 6 -14 4`, seam, 1.4);
    if (c.open) {
      // Offen getragen: zwei Hälften, dazwischen bleibt das Teil darunter sichtbar
      const half = shape(`M80 116 L${60 - g} 126 Q${61 - g} 150 ${63 - g} 164 L${61 - g} ${hem} Q78 ${hem + 5} 90 ${hem + 4} L92 168 Z`, c.main,
        cloth(50, 50) + (c.side ? `<path d="M56 146 Q72 160 73 ${hem} H50 Z" fill="${c.side}"/>` : "") + line(`M68 ${hem - 34} h14`, seam, 1.8) + (c.blazer ? "" : line(`M87 170 L85 ${hem + 4}`, seam, 1.3)));
      s += half + flip(half);
      const lapel = c.blazer || c.long ? shape("M80 116 L70 142 L78 146 L73 151 L92 180 Z", mix(c.main, "#ffffff", .08)) : c.hood ? "" : shape("M80 115 L73 124 L86 142 L90 131 Z", dark);
      return s + lapel + flip(lapel) + (c.hood ? shape("M72 122 Q78 106 100 108 Q122 106 128 122 Q118 132 108 124 Q100 120 92 124 Q82 132 72 122 Z", c.main) : "");
    }
    s += shape(body, c.main, inner);
    const pull = `<path d="M100 157 v7" stroke="#d8d8de" stroke-width="3" stroke-linecap="round"/>`;
    if (c.half || c.zip) {
      const end = c.half ? 158 : hem + 3, tape = c.collar || (c.side || mix(c.main, INK, .35));
      s += `<path d="M97 124 H103 V${end} H97 Z" fill="${tape}" stroke="${INK}" stroke-width="1.400"/>` + pull
        + shape("M79 119 Q80 108 88 105 L99 126 L96 134 Z", c.main, line("M81 110 L97 131", tape, 2.4)) + shape("M121 119 Q120 108 112 105 L101 126 L104 134 Z", c.main, line("M119 110 L103 131", tape, 2.4));
    } else if (c.shirt || c.polo) {
      const end = c.polo ? 156 : hem + 3;
      s += line(`M96 130 V${end} M104 130 V${end}`, seam, 1.4) + [142, 154, ...(c.polo ? [] : [174, 194, 214])].map(y => `<circle cx="100" cy="${y}" r="1.900" fill="#fff" stroke="${INK}" stroke-width=".9"/>`).join("")
        + shape("M80 116 L100 130 L89 143 L75 123 Z", mix(c.main, "#ffffff", .1)) + shape("M120 116 L100 130 L111 143 L125 123 Z", mix(c.main, "#ffffff", .1))
        + (c.shirt ? line("M112 158 h15 v14 q-7 5 -15 0 Z", seam, 1.5) : "");
    } else if (c.hood) {
      s += shape("M72 122 Q76 104 100 106 Q124 104 128 122 Q116 142 100 140 Q84 142 72 122 Z M84 119 Q100 134 116 119 Q100 112 84 119 Z", c.main, "", { shade: .1 })
        + line("M92 138 V160 M108 138 V157", "#ffffff", 2.4) + line(`M76 ${hem - 14} L84 ${hem - 38} H116 L124 ${hem - 14}`, seam, 1.8);
    } else s += shape("M80 116 Q100 131 120 116 L124 120 Q100 140 76 120 Z", dark, c.knit ? ribs(76, 114, 48, 24, seamOf(dark)) : "", { w: 2.2, shade: 0 });
    return s;
  };
  out += shape("M89 92 H111 V121 Q100 132 89 121 Z", skin, `<path d="M86 90 H114 V108 Q100 118 86 108 Z" fill="${INK}" opacity=".18"/>`, { ink: skinLine, w: 2, shade: 0 });
  const under = top || (dress ? { ...b, name: "kleid ärmellos", photoId: "" } : { name: "t-shirt", category: "Oberteil", color: layer ? "Weiß" : "Grau" });
  const topCut = cut(under, "top");
  if (dress && !top) Object.assign(topCut, { main: bc.main, bands: null });
  const layerCut = layer && cut(layer, "layer");
  // Unter einem geschlossenen Pullover ist vom Oberteil nichts zu sehen
  if (!layer || layerCut.open || layerCut.sleeve === "ohne") out += wear(under, topCut, false);
  if (layer) out += wear(layer, layerCut, true);

  // Ab hier der Kopf
  const body = out;
  out = "";
  const cap = acc && has(acc, /cap|kappe|hut/), beanie = acc && has(acc, /mütze|beanie/), hat = cap || beanie;
  const HEAD = "M67 54 C66 18 134 18 133 54 C133 80 124 95 111 104 Q100 110 89 104 C76 95 67 80 67 54 Z";
  const ear = shape("M69 58 Q58 54 60 66 Q62 77 71 75 Z", skin, "", { ink: skinLine, w: 2, shade: 0 });
  out += ear + flip(ear);
  let onSkin = `<circle cx="78" cy="83" r="6" fill="#e8615a" opacity=".22"/><circle cx="122" cy="83" r="6" fill="#e8615a" opacity=".22"/>`;
  if (f.beard === "Vollbart") onSkin += `<path d="M62 66 C64 104 84 114 100 114 C116 114 136 104 138 66 C130 80 118 82 111 82 Q100 78 89 82 C82 82 70 80 62 66 Z" fill="${hair}"/>`;
  if (f.beard === "Dreitagebart") onSkin += `<path d="M62 70 C64 104 84 114 100 114 C116 114 136 104 138 70 C126 84 116 82 100 82 C84 82 74 84 62 70 Z" fill="${hair}" opacity=".25"/>`;
  out += shape(HEAD, skin, onSkin, { ink: skinLine, w: 2.2, shade: .1, dx: -5, dy: -2 });
  const brow = f.hair === "Glatze" ? "#3d2a20" : mix(hair, INK, .25), dim = f.beard === "Vollbart" ? "#f3c9b8" : "#7d2f35";
  const eye = `<ellipse cx="86" cy="66" rx="5.600" ry="6.600" fill="#fff" stroke="${INK}" stroke-width="1.600"/><ellipse cx="86.800" cy="66.800" rx="3.300" ry="4.200" fill="#3b2a24"/><circle cx="85.600" cy="64.800" r="1.300" fill="#fff"/>` + line("M79.500 62.500 Q86 56.500 92 62", INK, 2);
  out += eye + `<g transform="translate(28 0)">${eye}</g>` + line("M78 53 Q86 48.500 93 52 M122 53 Q114 48.500 107 52", brow, 3.4)
    + line("M100 70 Q104 77 98.500 78", skinLine, 1.8);
  if (f.beard === "Schnurrbart") out += `<path d="M85 87 Q92 79 100 83 Q108 79 115 87 Q107 89 100 86.500 Q93 89 85 87 Z" fill="${hair}" stroke="${INK}" stroke-width="1.200"/>`;
  out += line("M91 90 Q101 97 110 88.500", dim, 2.2);

  const hairTop = {
    Kurz: "M66 58 C57 22 82 9 104 12 C134 11 145 34 134 58 C132 46 126 40 116 39 C100 43 86 38 77 41 C70 45 68 51 66 58 Z",
    Mittel: "M64 70 C54 22 82 9 100 11 C124 9 146 24 136 70 C133 52 122 40 104 32 C92 44 72 48 64 70 Z",
    Lang: "M64 76 C54 22 82 9 100 11 C124 9 146 24 136 76 C133 52 118 40 100 31 C84 40 67 52 64 76 Z",
    Dutt: "M66 56 C62 24 84 15 100 15 C116 15 138 24 134 56 C128 40 114 33 100 33 C86 33 72 40 66 56 Z",
    Raspel: "M67 53 C65 26 84 19 100 19 C116 19 135 26 133 53 C126 39 114 35 100 35 C86 35 74 39 67 53 Z",
  }[f.hair];
  let locks = "";
  if (hairTop) locks += shape(hairTop, f.hair === "Raspel" ? mix(hair, skin, .3) : hair, f.hair === "Raspel" || f.hair === "Locken" ? "" : line("M78 29 Q92 18 112 21 M84 35 Q96 28 116 31", mix(hair, "#ffffff", .28), 2));
  if (f.hair === "Locken") {
    // Erst alle Konturen, dann alle Flächen: So verschmelzen die Locken zu einer Form
    const curls = [[68, 54, 9], [66, 42, 10], [72, 29, 11], [84, 20, 11], [99, 16, 11], [114, 19, 11], [127, 28, 11], [134, 42, 10], [132, 54, 9], [80, 38, 9], [92, 34, 9], [106, 34, 9], [120, 38, 9]];
    const dots = (r, c) => curls.map(([x, y, s]) => `<circle cx="${x}" cy="${y}" r="${s + r}" fill="${c}"/>`).join("");
    locks = dots(2.4, INK) + dots(0, hair) + line("M70 34 q6 -6 11 0 M90 22 q6 -6 11 0 M112 26 q6 -5 10 1 M84 38 q5 -5 9 0 M106 36 q5 -5 9 0", mix(hair, "#ffffff", .25), 1.8);
  }
  // Unter Cap und Mütze schaut nur an den Seiten Haar heraus
  if (hat && locks) { defs += `<clipPath id="${id}h"><rect x="40" y="56" width="120" height="60"/></clipPath>`; locks = `<g clip-path="url(#${id}h)">${locks}</g>`; }
  out += locks;

  const shades = acc && has(acc, /brille/);
  if (f.glasses === "Visier" && !shades) {
    const visor = "M64 56 Q100 47 136 56 L134 72 Q118 82 105 73 Q100 70 95 73 Q82 82 66 72 Z";
    out += shape(visor, `url(#${id}g)`, `<path d="M76 50 L88 50 L78 82 L66 82 Z M94 50 h4 l-10 32 h-4 Z" fill="#fff" opacity=".45"/>`, { shade: 0 });
  } else if (f.glasses !== "Ohne" || shades) {
    const g = shades ? `fill="${acc.color && acc.color !== "Bunt" ? cut(acc, "acc").main : "#1b1b1b"}"` : 'fill="#fff" fill-opacity=".18"', s = `stroke="${INK}" stroke-width="2.800"`;
    out += (f.glasses === "Eckig" || shades ? `<rect x="73" y="56" width="25" height="20" rx="4" ${g} ${s}/><rect x="102" y="56" width="25" height="20" rx="4" ${g} ${s}/>`
      : `<circle cx="86" cy="66" r="12" ${g} ${s}/><circle cx="114" cy="66" r="12" ${g} ${s}/>`) + line("M98 64 Q100 62 102 64 M74 63 L67 61 M126 63 L133 61", INK, 2.8);
  }
  // Accessoire nach Namen. Was keinem Stichwort entspricht, zeichnet der Avatar nicht. Kopfbedeckungen gehören zum Kopf, alles andere zum Körper.
  let worn = "";
  if (acc && !shades) {
    const ac = cut(acc, cap ? "cap" : "acc"), c = ac.main, seam = seamOf(c);
    if (beanie) out += shape("M64 46 C60 8 84 2 100 2 C116 2 140 8 136 46 Z", c, stripes(ac.bands, 60, 0, 80, 46) + ribs(64, 6, 72, 32, seam)) + shape("M61 36 Q100 28 139 36 V51 Q100 43 61 51 Z", mix(c, "#ffffff", .1), ribs(60, 28, 82, 26, seam));
    else if (cap) {
      // Von vorn: Kuppel aus Stoffbahnen mit Knopf, darunter der Schirm
      const rim = ac.brim || c;
      out += shape("M64 50 C58 12 82 0 100 0 C118 0 142 12 136 50 Q100 38 64 50 Z", c, line("M100 2 V42 M82 4 Q71 22 72 48 M118 4 Q129 22 128 48", seam, 1.5) + `<circle cx="84" cy="14" r="1.500" fill="${seam}"/><circle cx="116" cy="14" r="1.500" fill="${seam}"/>` + print(ac.art, 67, 5, 66, 37, 15))
        + shape("M62 47 Q100 34 138 47 Q149 57 139 63 Q100 50 61 63 Q51 57 62 47 Z", rim, line("M59 57 Q100 44 141 57", seamOf(rim), 1.4) + line("M64 52 Q100 39 136 52", seamOf(rim), 1.1), { shade: .12 })
        + `<ellipse cx="100" cy="0" rx="4.500" ry="2.400" fill="${c}" stroke="${INK}" stroke-width="2"/>`;
    }
    else if (has(acc, /schal|tuch/)) worn += shape("M106 122 L122 120 L120 186 H102 Z", c, line("M102 178 H120", seam)) + shape("M74 108 Q100 124 126 108 L130 124 Q100 144 70 124 Z", c, line("M84 118 Q100 130 118 120", seam));
    else if (has(acc, /tasche|beutel|bag|rucksack/)) worn += line("M72 122 L134 236", INK, 7.5) + line("M72 122 L134 236", c, 4) + shape("M116 226 H160 L163 280 Q139 285 113 280 Z", c, line("M116 242 Q138 252 161 242", seam));
    else if (has(acc, /gürtel/)) worn += shape("M62 217 Q100 223 138 217 V228 Q100 234 62 228 Z", c) + `<rect x="93" y="219" width="14" height="11" rx="2" fill="none" stroke="#e2c063" stroke-width="2.400"/>`;
    else if (has(acc, /krawatte/)) worn += shape("M95 130 H105 L103 140 L110 192 L100 203 L90 192 L97 140 Z", c, stripes(ac.bands, 88, 130, 24, 74));
    else if (has(acc, /uhr/)) worn += shape("M137 204 L157 202 L158 210 L139 212 Z", c) + `<circle cx="148" cy="207" r="6.500" fill="#fff" stroke="${INK}" stroke-width="2.400"/>` + line("M148 204 V207 L150.500 208", INK, 1.4);
    else if (has(acc, /kette|anhänger/)) worn += line("M80 122 Q100 162 120 122", INK, 4.4) + line("M80 122 Q100 162 120 122", acc.color && acc.color !== "Bunt" ? c : "#e2b83e", 2.4);
  }

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", bust ? "48 2 104 104" : "34 0 132 412");
  svg.setAttribute("class", "avatar");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  const pose = 'transform="translate(100 108) scale(.94) translate(-100 -108)"';
  svg.innerHTML = `<defs>${defs}<linearGradient id="${id}g" x2="1" y2=".4"><stop offset="0" stop-color="#7c6bff"/><stop offset=".5" stop-color="#6fd3ff"/><stop offset="1" stop-color="#ff9ccf"/></linearGradient></defs><g ${pose}>${back}</g>${body}${worn}<g ${pose}>${out}</g>`;
  return svg;
}

// ---------- Vorschläge ----------
// Feste Regeln statt KI: Style, Farben und wie lange ein Teil nicht getragen wurde.

const NEUTRAL = ["Schwarz", "Weiß", "Grau", "Beige", "Braun", "Blau"];
function colorScore(a, b) {
  if (!a?.color || !b?.color) return 0;
  if (a.color === "Bunt" && b.color === "Bunt") return -3;
  if (a.color === "Bunt" || b.color === "Bunt") return NEUTRAL.includes(a.color) || NEUTRAL.includes(b.color) ? 1 : -2;
  if (a.color === b.color) return a.color === "Schwarz" ? 1 : 0;
  return NEUTRAL.includes(a.color) || NEUTRAL.includes(b.color) ? 1.5 : -2;
}
// Liefert Looks {slot: Teil}, der beste zuerst. `daysSince(id)` sind Tage seit dem letzten Tragen oder null.
function suggestLooks(all, style, daysSince, max = 6) {
  const bySlot = Object.fromEntries(Object.keys(SLOTS).map(s => [s, []]));
  for (const i of all) {
    const slot = slotOf(i), fits = i.styles.includes(style);
    if (!slot || (i.hockey && style !== "Sport") || (i.styles.length && !fits)) continue;   // passt sicher nicht
    const days = daysSince(i.id);
    bySlot[slot].push({ i, own: (fits ? 3 : 0) + (days === null ? .5 : days < 3 ? -2 : Math.min(days, 30) / 30), fits });
  }
  const best = s => bySlot[s].sort((a, b) => b.own - a.own).slice(0, 12);
  const tops = best("top"), bottoms = best("bottom"), looks = [];
  const extra = (slot, mates, need) => best(slot).map(x => ({ ...x, s: x.own + mates.reduce((n, m) => n + colorScore(x.i, m), 0) }))
    .filter(x => x.s > need).sort((a, b) => b.s - a.s)[0];
  for (const t of tops.length ? tops : [null]) for (const b of bottoms.length ? bottoms : [null]) {
    const parts = { top: t, bottom: b }, mates = [t?.i, b?.i].filter(Boolean);
    parts.layer = extra("layer", mates, t ? 2.5 : -9);
    parts.shoes = extra("shoes", mates, -9);
    parts.socks = extra("socks", mates, 0);
    parts.acc = extra("acc", mates, 2.5);
    const used = Object.entries(parts).filter(([, p]) => p);
    if (!used.some(([, p]) => p.fits)) continue;
    looks.push({ look: Object.fromEntries(used.map(([k, p]) => [k, p.i])),
      score: used.reduce((n, [, p]) => n + (p.s ?? p.own), 0) + colorScore(t?.i, b?.i) * 1.5 });
  }
  looks.sort((a, b) => b.score - a.score);
  // Abwechslung: Wer sich mit den bisherigen Vorschlägen Teile teilt, rutscht nach hinten.
  const out = [], seen = {};
  while (looks.length && out.length < max) {
    const pay = l => Object.values(l.look).reduce((n, i) => n + (seen[i.id] || 0) * 2, 0);
    looks.sort((a, b) => (b.score - pay(b)) - (a.score - pay(a)));
    const next = looks.shift();
    for (const i of Object.values(next.look)) seen[i.id] = (seen[i.id] || 0) + 1;
    out.push(next.look);
  }
  return out;
}
