// Only the trusted toolbar can initiate a read. Never forward messages, URLs or options from an iframe.
const photos = new Set(["upload.wikimedia.org", "images.unsplash.com", "images.pexels.com"]);
const data = new Set(["geo.api.gouv.fr", "api.open-meteo.com", "data.gouv.fr", "www.data.gouv.fr"]);
const limit = 8;

export function resources(files) {
  const sources = new Map();
  for (const file of files) {
    // Match complete URL literals only. Never evaluate templates, expressions or project code.
    for (const found of file.text.matchAll(/(["'`(=])(https:\/\/[A-Za-z0-9._~%/:?&=;+,-]{1,1024})(["'`)\s>])/g)) {
      const [, lead, raw, tail] = found;
      if (lead === "(" ? tail !== ")" : lead !== "=" && lead !== tail) continue;
      const before = file.text.slice(Math.max(0, found.index - 128), found.index);
      const after = file.text.slice(found.index + found[0].length, found.index + found[0].length + 128);
      if (/\+\s*$/.test(before) || /^\s*[+.]/.test(after)) continue;
      const url = raw.replaceAll("&amp;", "&");
      if (/(?:token|authorization|signature|api[_-]?key|password|secret|access[_-]?key)\s*=/i.test(url)) continue;
      const host = /^https:\/\/([a-z0-9.-]+)\//.exec(url)?.[1];
      const kind = data.has(host) ? "json" : photos.has(host) ? "image" : "";
      if (!kind || sources.has(url)) continue;
      sources.set(url, { url, kind, host });
      if (sources.size === limit) return [...sources.values()];
    }
  }
  return [...sources.values()];
}

export function previewResources(view, doc, files) {
  // Grants last only for this open document and version. Nothing goes into history, Git or exports.
  if (!doc || view.webReads?.doc !== doc) {
    for (const request of view.webReads?.pending.values() || []) request.abort();
    view.webReads = { doc, saved: new Map(), pending: new Map() };
  }
  const ctx = view.webReads;
  const items = doc ? resources(files) : [];
  const selected = items.filter(x => ctx.saved.has(x.url)).map(x => [x.url, ctx.saved.get(x.url)]);
  const images = new Map();
  const payload = [];
  for (const [url, result] of selected) {
    const id = payload.length;
    if (result.kind === "image") {
      images.set(url, "bird-public:" + id);
      images.set(url.replaceAll("&", "&amp;"), "bird-public:" + id);
    }
    payload.push({ url, ...result });
  }
  return { ctx, items, images, payload };
}

export function resourcePicker(reads, { h, en, headers, active, redraw }) {
  const { ctx, items } = reads;
  if (!items.length) return "";
  const msg = (english, french) => (en ? english : french);
  const details = h("details", { class: "cv-resources", open: ctx.open },
    h("summary", {}, msg("Public web", "Web public") + " · " + ctx.saved.size + "/" + items.length),
    h("p", { class: "cv-muted", text: msg(
      "Load a public URL for this preview only. Bird sends the address to that site without your cookies or keys. Reload to update the snapshot.",
      "Chargez une adresse publique pour cet aperçu. Bird la transmet au site sans vos cookies ni vos clés. Actualisez pour obtenir les dernières données.") }));
  details.addEventListener("toggle", () => { ctx.open = details.open; });
  for (const item of items) {
    const { url, kind } = item;
    const saved = ctx.saved.has(url);
    const info = h("span", { class: "cv-muted", role: "status" });
    const row = h("div", { class: "cv-resource-row" },
      h("span", { dir: "ltr", class: "cv-resource-url", text: url }));
    const action = (label, fn) => h("button", {
      type: "button", class: "btn btn-outline btn-small",
      "aria-label": label + " " + url, "data-k": "resource-" + items.indexOf(item),
      onclick: fn,
    }, label);
    const load = action(saved ? msg("Refresh", "Actualiser") : msg("Load", "Charger"), async () => {
      if (!details.isConnected || !active() || ctx.pending.has(url)) return;
      const controller = new AbortController();
      ctx.pending.set(url, controller);
      load.disabled = true;
      info.textContent = msg("Loading…", "Chargement…");
      const timer = setTimeout(() => controller.abort(), 15000);
      try {
        const response = await fetch("/api/canvas/resource", {
          method: "POST", cache: "no-store", redirect: "error", signal: controller.signal,
          headers: { ...headers(), "Content-Type": "application/json" },
          body: JSON.stringify({ url, kind }),
        });
        if (!active() || controller.signal.aborted) return;
        if (!response.ok) {
          info.textContent = response.status === 401 ? msg("Sign in first.", "Connectez-vous pour charger cette adresse.")
            : response.status === 429 ? msg("Try again later.", "Réessayez un peu plus tard.")
            : msg("Address unavailable or refused.", "Adresse indisponible ou refusée.");
          return;
        }
        const result = await response.json();
        if (!active() || controller.signal.aborted) return;
        if (result.kind !== kind) throw Error();
        if (kind === "image") {
          if (typeof result.src !== "string" || !/^data:image\/webp;base64,[A-Za-z0-9+/]+=*$/.test(result.src)) throw Error();
          ctx.saved.set(url, { kind, src: result.src });
        } else {
          if (typeof result.text !== "string") throw Error();
          JSON.parse(result.text);
          ctx.saved.set(url, { kind, text: result.text });
        }
        ctx.open = true;
        redraw(items.indexOf(item));
      } catch {
        info.textContent = msg("Couldn't load this address. Retry.", "Chargement impossible. Réessayez.");
      } finally {
        clearTimeout(timer);
        if (ctx.pending.get(url) === controller) ctx.pending.delete(url);
        load.disabled = false;
      }
    });
    row.append(load);
    if (saved) {
      const clear = action(msg("Remove", "Retirer"), () => {
        if (!details.isConnected || !active()) return;
        ctx.pending.get(url)?.abort();
        ctx.pending.delete(url);
        ctx.saved.delete(url);
        ctx.open = true;
        redraw(items.indexOf(item));
      });
      clear.removeAttribute("data-k");
      row.append(clear);
    }
    row.append(info);
    details.append(row);
  }
  return details;
}
