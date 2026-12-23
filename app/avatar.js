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

// null: Der Avatar zeigt es nicht, zum Beispiel Unterhosen. Dann taucht es auch in keinem Vorschlag auf.
function slotOf(i) {
  const n = i.name.toLowerCase();
  if (i.hockey) return { Trikot: "top", Hose: "bottom", Stutzen: "socks", Schuhe: "shoes" }[i.hockey.type] || null;
  if (i.category === "Sportkleidung") {
    if (/hose|short|tight|leggin/.test(n)) return "bottom";
    if (/schuh/.test(n)) return "shoes";
    if (/jacke|hoodie|pulli|pullover/.test(n)) return "layer";
    return /socke|stutzen/.test(n) ? "socks" : "top";
  }
  return { Oberteil: "top", Pullover: "layer", Jacke: "layer", Hose: "bottom", "Kleid & Rock": "bottom", Schuhe: "shoes", Socken: "socks", Accessoire: "acc" }[i.category] || null;
}

// ---------- Zeichnung ----------
// `look` ist {slot: Teil}, `colors` die Farbtabelle der App. In die Zeichnung gelangen nur feste Farben und geprüfte Ziffern.

let avatarCount = 0;
function drawAvatar(face, look, colors, { bust = false, label = "Dein Avatar", photoOf = () => null } = {}) {
  const f = { ...DEFAULT_FACE };
  for (const k in FACE) if (Object.hasOwn(FACE[k].values, face?.[k] ?? "")) f[k] = face[k];
  const id = "av" + ++avatarCount;
  const skin = FACE.skin.values[f.skin], hair = FACE.hairColor.values[f.hairColor];
  const col = i => i.color === "Bunt" ? `url(#${id})` : colors[i.color] || "#b9b9b9";
  const has = (i, re) => re.test(i.name.toLowerCase());
  const EDGE = "rgba(10,14,30,.35)", FOLD = 'fill="none" stroke="rgba(10,14,30,.28)" stroke-width="1.1" stroke-linecap="round"';
  // Jede Fläche bekommt Licht von links und Schatten rechts, dadurch wirkt sie plastisch statt gezeichnet.
  // `t` ist ein Stoff aus dem Foto. Er liegt über der Farbe, die bleibt sichtbar, bis er geladen ist.
  const shape = (d, c, t) => `<path d="${d}" fill="${c}" stroke="${EDGE}" stroke-width=".7" stroke-linejoin="round"/>${t ? `<path d="${d}" fill="${t}"/>` : ""}<path d="${d}" fill="url(#${id}v)"${t ? ' opacity=".6"' : ""}/>`;
  let defs = "";
  const skinOf = (i, slot) => i?.photoId ? photoOf(i, slot) : null;
  // Legt das Bild auf das Rechteck x, y, w, h. `tile` wiederholt nur einen Streifen aus der Mitte, für die Ärmel.
  const fabric = (url, x, y, w, h, tile = 0) => {
    if (!url) return "";
    const key = `${id}t${defs.length}`, wide = tile ? tile * 3 : w;
    defs += `<pattern id="${key}" patternUnits="userSpaceOnUse" x="${x}" y="${y}" width="${tile || w}" height="${h}"><image href="${url}" x="${tile ? -tile : 0}" width="${wide}" height="${h}" preserveAspectRatio="none"/></pattern>`;
    return `url(#${key})`;
  };
  const limb = (d, w, c, cap = "butt", t = "") => [[w + 1, "#5b6172", 1, 0], [w, c, 1, 0], ...(t ? [[w, t, 1, 0]] : []), [w * .3, "#0a0e1e", .16, w * .33], [w * .16, "#fff", .3, -w * .2]]
    .map(([width, color, alpha, x]) => `<path d="${d}" fill="none" stroke="${color}" stroke-opacity="${alpha}" stroke-width="${width}" stroke-linecap="${x ? "butt" : cap}"${x ? ` transform="translate(${x} 0)"` : ""}/>`).join("");
  // Arm mit schmalem Handgelenk und Hand. Der rechte ist gespiegelt.
  const arm = shape("M61 140 C54 166 49 196 49 230 L48 246 Q49 258 55 259 Q60 256 60 244 L61 230 C64 200 69 172 77 146 Z", skin)
    + `<path d="M49 226 H61" stroke="#2a3150" stroke-width="4"/><path d="M49 226 H61" stroke="#a9d4ff" stroke-width="1.6"/>`;
  const sleeves = (c, long, w, t) => long
    ? limb("M70 137 C58 168 54 194 56 226", w - 4, c, "butt", t) + limb("M130 137 C142 168 146 194 144 226", w - 4, c, "butt", t)
    : limb("M70 137 C65 150 61 162 59 175", w - 2, c, "butt", t) + limb("M130 137 C135 150 139 162 141 175", w - 2, c, "butt", t);
  const torso = (c, hem = 232, t) => shape(`M82 119 Q100 131 118 119 L143 129 L134 172 L134 ${hem} H66 L66 172 L57 129 Z`, c, t);
  const legs = "M86 232 L83 384", legsR = "M114 232 L117 384";
  let out = "", back = "";

  // Haare hinter dem Kopf
  if (f.hair === "Lang") back += shape("M64 58 C60 100 62 130 66 146 H134 C138 130 140 100 136 58 Z", hair);
  if (f.hair === "Mittel") back += shape("M65 58 C61 84 62 100 66 110 H134 C138 100 139 84 135 58 Z", hair);
  if (f.hair === "Dutt") back += `<circle cx="100" cy="17" r="13" fill="${hair}"/><circle cx="100" cy="17" r="13" fill="url(#${id}v)"/>`;

  // Körper
  out += limb(legs, 21, skin) + limb(legsR, 21, skin) + arm + `<g transform="translate(200 0) scale(-1 1)">${arm}</g>`;
  out += shape("M91 92 H109 V122 Q100 132 91 122 Z", skin) + `<path d="M92 108 Q100 114 108 108" fill="none" stroke="${EDGE}" stroke-width=".9"/>`;
  const { top, layer, bottom, socks, shoes, acc } = look;

  if (socks) {
    const high = socks.hockey?.type === "Stutzen" ? 304 : 344;
    out += limb(`M84.600 ${high} L83 386`, 25, col(socks)) + limb(`M115.400 ${high} L117 386`, 25, col(socks));
    if (high === 304) out += `<path d="M72 314h25M103 314h25" stroke="#fff" stroke-width="4" opacity=".8"/>`;
  }
  // Schuhe
  if (shoes) {
    const c = col(shoes), smart = has(shoes, /loafer|leder|oxford|derby|budapester|pumps|anzug/), boot = has(shoes, /stiefel|boot/);
    if (boot) out += limb("M83.500 350 L83 390", 28, c) + limb("M116.500 350 L117 390", 28, c);
    const s = "M71 380 H96 V400 H62 Q58 390 71 380 Z", r = "M129 380 H104 V400 H138 Q142 390 129 380 Z";
    out += shape(s, c) + shape(r, c);
    out += `<path d="M60 401 H97 M103 401 H140" stroke="${smart ? "#1a1311" : "#a9d4ff"}" stroke-width="5"/><path d="M60 404 H97 M103 404 H140" stroke="${EDGE}" stroke-width="1"/>`;
    if (!smart) out += `<path d="M75 385l12 3M74 390l12 3M125 385l-12 3M126 390l-12 3" stroke="#fff" stroke-width="1.800"/>`;
  } else out += shape("M72 380 H95 V402 H64 Q60 392 72 380 Z", skin) + shape("M128 380 H105 V402 H136 Q140 392 128 380 Z", skin);

  // Unten. Ohne Hose trägt der Avatar graue Shorts, damit er nie nackt ist.
  const b = bottom || { name: "short", category: "Hose", color: "Grau", none: true };
  const dress = b.category === "Kleid & Rock" && has(b, /kleid|dress/) ;
  const denim = dress || b.category === "Kleid & Rock" ? "" : fabric(skinOf(bottom, "bottom"), 50, 220, 100, has(b, /short|kurz|bermuda/) || b.hockey ? 76 : 172);
  if (b.category === "Kleid & Rock") out += shape(dress ? "M66 205 H134 L156 318 H44 Z" : "M66 218 H134 L150 302 H50 Z", col(b)) + `<path d="M84 240 L76 296 M116 240 L124 296" ${FOLD}/>`;
  else if (b.hockey || has(b, /short|kurz|bermuda/)) out += shape("M65 222 H135 L141 294 H104 L100 254 L96 294 H59 Z", col(b), denim) + `<path d="M100 226 V254" ${FOLD}/>`;
  else if (has(b, /weit|wide|baggy|marlene|cargo/)) out += shape("M65 222 H135 L148 392 H105 L100 258 L95 392 H52 Z", col(b), denim) + `<path d="M100 226 V258${denim ? "" : " M76 260 L72 380 M124 260 L128 380"}" ${FOLD}/>`;
  else out += shape("M65 222 H135 L133 388 H104 L100 258 L96 388 H67 Z", col(b), denim) + `<path d="M100 226 V258 M82 300 l8 4 M118 300 l-8 4" ${FOLD}/>`;

  // Oberteil
  const t = top || (dress ? { ...b, name: "" } : { name: "", color: layer ? "Weiß" : "Grau" });
  const shirt = has(t, /hemd|bluse|oxford|polo/) && !has(t, /t-shirt/);
  const topUrl = skinOf(top, "top"), topCloth = fabric(topUrl, 57, 118, 86, 116);
  out += sleeves(col(t), has(t, /hemd|bluse|oxford|lang|sleeve|fleece/) && !has(t, /kurz|t-shirt|unterhemd|sleeveless/), 25, fabric(topUrl, 45, 130, 0, 104, 40)) + torso(col(t), dress && !top ? 214 : 232, topCloth);
  if (shirt && !topCloth) out += `<path d="M100 128 V230" ${FOLD}/>` + shape("M84 118 L100 131 L90 141 L78 124 Z", col(t)) + shape("M116 118 L100 131 L110 141 L122 124 Z", col(t))
    + [150, 172, 194].map(y => `<circle cx="103" cy="${y}" r="1.600" fill="rgba(0,0,0,.45)"/>`).join("");
  const number = /^\d{1,4}$/.test(t.hockey?.number || "") ? t.hockey.number : "";
  if (t.hockey && !topCloth) out += `<path d="M61 134 L66 170 M139 134 L134 170" stroke="#fff" stroke-width="4" opacity=".85"/>`
    + (number ? `<text x="100" y="188" text-anchor="middle" font-family="Helvetica Neue,Arial,sans-serif" font-weight="700" font-size="36" fill="${["Weiß", "Gelb", "Beige", "Hellblau", "Rosa"].includes(t.color) ? "#1b1b1b" : "#fff"}">${number}</text>` : "");

  // Drüber
  if (layer) {
    const c = col(layer), blazer = has(layer, /blazer|sakko/), hood = has(layer, /hoodie|kapuze/);
    const layerUrl = skinOf(layer, "layer"), cloth = hem => fabric(layerUrl, 57, 118, 86, hem - 116);
    out += sleeves(c, !has(layer, /weste/), 29, fabric(layerUrl, 45, 130, 0, 100, 40));
    if (layer.category === "Jacke" || blazer || has(layer, /cardigan|strickjacke|jacke|weste|zip/)) {
      const hem = has(layer, /mantel|parka/) ? 306 : 240;
      out += shape(`M82 118 L59 130 L62 170 L60 ${hem} H91 L93 176 Z`, c, cloth(hem)) + shape(`M118 118 L141 130 L138 170 L140 ${hem} H109 L107 176 Z`, c, cloth(hem));
      if (blazer || hem > 240) out += shape("M82 118 L74 142 L82 146 L93 178 Z", c) + shape("M118 118 L126 142 L118 146 L107 178 Z", c);
      else out += [186, 204, 222].map(y => `<circle cx="87" cy="${y}" r="2" fill="rgba(0,0,0,.4)"/>`).join("");
    } else {
      out += shape("M80 118 Q100 134 120 118 L142 130 L137 170 L138 240 H62 L63 170 L58 130 Z", c, cloth(240)) + `<path d="M63 232 H137" ${FOLD}/>`;
      if (hood && !layerUrl) out += shape("M76 122 Q100 150 124 122 Q118 108 100 118 Q82 108 76 122 Z", c) + `<path d="M94 138 V160 M106 138 V160" stroke="#fff" stroke-width="2"/>` + `<path d="M80 224 L86 200 H114 L120 224 Z" ${FOLD}/>`;
    }
  }

  // Ab hier der Kopf. Er sitzt verkleinert auf dem gestreckten Körper, wie bei einer Modezeichnung.
  const body = out;
  out = "";
  const HEAD = "M68 54 C67 22 133 22 132 54 C132 76 126 92 111 104 Q100 111 89 104 C74 92 68 76 68 54 Z";
  out += `<path d="M69 58 q-6 -2 -4 9 q1 7 6 7 Z M131 58 q6 -2 4 9 q-1 7 -6 7 Z" fill="${skin}" stroke="${EDGE}" stroke-width=".7"/>` + shape(HEAD, skin)
    + `<path d="M72 74 Q80 88 91 96 M128 74 Q120 88 109 96" fill="none" stroke="rgba(255,255,255,.22)" stroke-width="1.4" stroke-linecap="round"/><g clip-path="url(#${id}k)">`;
  if (f.beard === "Vollbart") out += `<path d="M68 66 C70 98 84 109 100 109 C116 109 130 98 132 66 C126 80 116 80 100 80 C84 80 74 80 68 66 Z" fill="${hair}"/>`;
  if (f.beard === "Dreitagebart") out += `<path d="M69 70 C72 98 85 107 100 107 C115 107 128 98 131 70 C124 82 114 81 100 81 C86 81 76 82 69 70 Z" fill="${hair}" opacity=".28"/>`;
  if (f.beard === "Schnurrbart") out += `<path d="M86 85 Q93 78 100 82 Q107 78 114 85 Q107 87 100 85 Q93 87 86 85 Z" fill="${hair}"/>`;
  out += "</g>";
  const brow = f.hair === "Glatze" ? "#3d2a20" : hair;
  out += `<path d="M77 65 Q86 57 95 66 Q86 70 77 65 Z M123 65 Q114 57 105 66 Q114 70 123 65 Z" fill="#f4f7ff"/><g fill="#8fb4ff" stroke="#1b2140" stroke-width="1.6"><circle cx="86.500" cy="64" r="3.200"/><circle cx="113.500" cy="64" r="3.200"/></g>`
    + `<path d="M76 65 Q86 56 95.500 66 M124 65 Q114 56 104.500 66" fill="none" stroke="#1b1b26" stroke-width="1.500" stroke-linecap="round"/>`
    + `<path d="M76 55 Q86 50 95 55 M124 55 Q114 50 105 55" fill="none" stroke="${brow}" stroke-width="2.400" stroke-linecap="round"/>`
    + `<path d="M101 62 L103 79 Q100 82 96 80" fill="none" stroke="rgba(10,14,30,.3)" stroke-width="1.300" stroke-linecap="round"/>`
    + `<path d="M90 91 Q96 88.500 100 90 Q104 88.500 110 91 Q100 97 90 91 Z" fill="#8d4540" opacity=".8"/><path d="M90 91 Q100 92.500 110 91" fill="none" stroke="#5a2523" stroke-width="1"/>`;
  const hairTop = {
    Kurz: "M65 60 C58 22 84 12 106 15 C136 16 142 36 135 60 C132 46 126 40 116 40 C98 43 84 38 76 42 C69 46 68 52 65 60 Z",
    Mittel: "M64 66 C56 22 82 13 100 14 C124 13 144 24 136 66 C132 50 122 38 104 32 C90 44 72 46 64 66 Z",
    Lang: "M64 72 C56 22 82 13 100 14 C124 13 144 24 136 72 C132 50 118 38 100 31 C84 38 68 50 64 72 Z",
    Dutt: "M66 56 C64 26 84 20 100 20 C116 20 136 26 134 56 C128 40 114 34 100 34 C86 34 72 40 66 56 Z",
    Raspel: "M67 52 C66 28 84 22 100 22 C116 22 134 28 133 52 C126 38 114 34 100 34 C86 34 74 38 67 52 Z",
  }[f.hair];
  if (hairTop) out += `<path d="${hairTop}" fill="${hair}"${f.hair === "Raspel" ? ' opacity=".75"' : ""}/><path d="${hairTop}" fill="url(#${id}v)"/>`;
  if (hairTop && f.hair !== "Raspel") out += `<path d="M76 32 Q90 20 112 23 M80 37 Q94 27 118 30" fill="none" stroke="#fff" stroke-opacity=".22" stroke-width="1.600" stroke-linecap="round"/>`;
  if (f.hair === "Locken") out += [[68, 48], [72, 34], [84, 24], [99, 20], [114, 23], [127, 33], [132, 47], [84, 38], [100, 35], [116, 38]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="11" fill="${hair}"/>`).join("");
  const shades = acc && has(acc, /brille/);
  if (f.glasses === "Visier" && !shades) {
    const visor = "M65 55 Q100 47 135 55 L133 70 Q118 79 105 71 Q100 68 95 71 Q82 79 67 70 Z";
    out += `<path d="${visor}" fill="#0d1022"/><path d="${visor}" fill="url(#${id}m)" fill-opacity=".62" stroke="#0d1022" stroke-width="1.200"/><path d="M70 58.500 Q100 51.500 130 58.500" fill="none" stroke="#fff" stroke-width="1.800" stroke-linecap="round" opacity=".9"/><path d="M77 61 L85 60 L79 72 L73 71 Z" fill="#fff" opacity=".3"/>`;
  } else if (f.glasses !== "Ohne" || shades) {
    const g = shades ? `fill="${acc.color ? col(acc) : "#1b1b1b"}"` : 'fill="rgba(255,255,255,.25)"', s = 'stroke="#1b1b1b" stroke-width="2.400"';
    out += (f.glasses === "Eckig" || shades ? `<rect x="74" y="56" width="23" height="17" rx="3" ${g} ${s}/><rect x="103" y="56" width="23" height="17" rx="3" ${g} ${s}/>`
      : `<circle cx="86" cy="64" r="11" ${g} ${s}/><circle cx="114" cy="64" r="11" ${g} ${s}/>`) + `<path d="M97 63 H103 M74 62 L67 60 M126 62 L133 60" ${s}/>`;
  }
  // Accessoire nach Namen. Was keinem Stichwort entspricht, zeichnet der Avatar nicht. Kopfbedeckungen gehören zum Kopf, alles andere zum Körper.
  let worn = "";
  if (acc && !shades) {
    const c = col(acc);
    if (has(acc, /mütze|beanie/)) out += shape("M64 48 C62 14 84 8 100 8 C116 8 138 14 136 48 Z", c) + shape("M62 40 H138 V52 H62 Z", c);
    else if (has(acc, /cap|kappe|hut/)) {
      // Von vorn: Kuppel, Knopf und ein Schirm, der über die Stirn nach vorn zeigt. Das Foto passt genau darauf.
      const cloth = fabric(skinOf(acc, "cap"), 62, 5, 76, 58);
      out += shape("M66 45 C63 13 84 6 100 6 C116 6 137 13 134 45 Q100 38 66 45 Z", c, cloth) + shape("M66 42 Q100 34 134 42 Q143 51 133 58 Q100 68 67 58 Q57 51 66 42 Z", c, cloth)
        + `<path d="M66 43 Q100 35 134 43" fill="none" stroke="rgba(10,14,30,.45)" stroke-width="1.6"/><path d="M68 56 Q100 65 132 56" fill="none" stroke="rgba(255,255,255,.3)" stroke-width="1"/><ellipse cx="100" cy="6.500" rx="4" ry="1.800" fill="${cloth ? "#3a3c42" : c}" stroke="${EDGE}" stroke-width=".7"/>`
        + (cloth ? "" : `<path d="M100 8 V37 M82 10 Q76 24 76 39 M118 10 Q124 24 124 39" ${FOLD}/>`);
    }
    else if (has(acc, /schal|tuch/)) worn += shape("M108 118 L122 122 L118 184 H102 Z", c) + shape("M76 106 Q100 122 124 106 L128 122 Q100 142 72 122 Z", c);
    else if (has(acc, /tasche|beutel|bag|rucksack/)) worn += `<path d="M74 124 L140 236" fill="none" stroke="${c}" stroke-width="5"/>` + shape("M128 226 H172 L176 282 H124 Z", c);
    else if (has(acc, /gürtel/)) worn += shape("M64 222 H136 V231 H64 Z", c) + `<rect x="94" y="221" width="12" height="11" fill="none" stroke="#d9c27a" stroke-width="2.400"/>`;
    else if (has(acc, /krawatte/)) worn += shape("M95 130 H105 L103 140 L109 192 L100 202 L91 192 L97 140 Z", c);
    else if (has(acc, /uhr/)) worn += `<rect x="135" y="212" width="19" height="7" fill="${c}"/><circle cx="144.500" cy="215.500" r="6" fill="#fff" stroke="${EDGE}" stroke-width="2"/>`;
    else if (has(acc, /kette|anhänger/)) worn += `<path d="M82 122 Q100 160 118 122" fill="none" stroke="${acc.color ? c : "#d9b650"}" stroke-width="3"/>`;
  }

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", bust ? "58 37 84 84" : "30 32 150 408");
  svg.setAttribute("class", "avatar");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  const headPose = 'transform="translate(100 106) scale(.7) translate(-100 -106)"', bodyPose = 'transform="translate(100 104) scale(.94 1.1) translate(-100 -104)"';
  svg.innerHTML = `<defs>${defs}<pattern id="${id}" width="18" height="18" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="18" height="18" fill="#f6cf2f"/><rect width="6" height="18" fill="#cf2027"/><rect x="6" width="6" height="18" fill="#1f4fa8"/></pattern>`
    + `<linearGradient id="${id}v"><stop offset="0" stop-color="#fff" stop-opacity=".12"/><stop offset=".22" stop-color="#fff" stop-opacity=".34"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset=".78" stop-color="#0a0e1e" stop-opacity=".2"/><stop offset=".94" stop-color="#0a0e1e" stop-opacity=".34"/><stop offset="1" stop-color="#dfe8ff" stop-opacity=".3"/></linearGradient>`
    + `<linearGradient id="${id}m" gradientUnits="userSpaceOnUse" x1="55" y1="0" x2="145" y2="30"><stop offset="0" stop-color="#8f7bff"/><stop offset=".3" stop-color="#7fd6ff"/><stop offset=".55" stop-color="#f3f7ff"/><stop offset=".78" stop-color="#ffb3d9"/><stop offset="1" stop-color="#ff7d5c"/></linearGradient>`
    + `<clipPath id="${id}k"><path d="${HEAD}"/></clipPath></defs><g ${headPose}>${back}</g><g ${bodyPose}>${body}${worn}</g><g ${headPose}>${out}</g>`;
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
