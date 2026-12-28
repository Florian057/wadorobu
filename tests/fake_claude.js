// Nachbau der Claude-Artifact-Umgebung für Tests: Speicher im Fenster, Fotos über window.__blobs.
(() => {
  const docs = {}, listeners = [], blobs = window.__blobs = {};
  const snap = c => ({ metadata: { fromCache: false }, docs: Object.entries(docs[c] || {}).map(([id, d]) => ({ id, data: () => Object.freeze({ ...d }) })) });
  const fire = c => listeners.filter(l => l.c === c).forEach(l => l.cb(snap(c)));
  window.__docs = docs;
  window.__failAfter = Infinity;
  const guard = () => { if (window.__failAfter-- <= 0) { window.__failAfter = Infinity; throw { code: "resource_exhausted" }; } };
  const api = {
    db: {
      doc(path) {
        const [c, id] = path.split("/");
        return {
          async set(d) { guard(); (docs[c] ??= {})[id] = structuredClone(d); fire(c); },
          async update(d) { guard(); if (!docs[c]?.[id]) throw { code: "invalid_argument" }; Object.assign(docs[c][id], d); fire(c); },
          async delete() { guard(); delete docs[c]?.[id]; fire(c); },
        };
      },
      collection: c => ({ onSnapshot(cb) { listeners.push({ c, cb }); setTimeout(() => cb(snap(c)), 5); } }),
    },
    assets: {
      async upload(blob) { const id = Math.random().toString(16).slice(2).padEnd(32, "0"); blobs[id] = blob; return { id }; },
      async delete(id) { delete blobs[id]; return { deleted: true }; },
    },
    sample: Object.assign(async () => {}, {
      limits: async () => ({ images: { maxCount: 5 } }),
      json: async prompt => window.__answer(prompt),
    }),
    downloads: { async save(f) { window.__saved = await f.data.text(); return { status: "saved" }; } },
  };
  window.__answer = p => p.includes("mitnehmen") ? { items: [1, 99], unsure: [2], unknown: ["graue <i>Socken</i>"] }
    : p.includes("<kleiderschrank>") ? { items: [1, 99], style: "Smart Casual" }
    : { name: "<b>Trikot</b> Heim", category: "Sportkleidung", color: "Blau", styles: ["Sport"], hockeyType: "Trikot", number: "17" };
  window.claude = { use: async n => api[n] ?? null };
  const real = window.fetch;
  window.fetch = async (url, o) => String(url).startsWith("/_blob/")
    ? (blobs[url.slice(7)] ? new Response(blobs[url.slice(7)]) : new Response("", { status: 404 })) : real(url, o);
})();
