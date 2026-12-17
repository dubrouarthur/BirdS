// Image card under an answer (generate_image, docs/IMAGES.md): a picture made by the deployment's image model.
// The card's fields come from the tool's result (birds/harness/tools/image.py, checked again by
// birds/web/images_web.py); the picture itself is one of the answer's files (base64, held by this page) and is shown
// from memory through a blob: address. The browser never contacts the image service (CSP: img-src 'self' blob:).
// Built with h() only. States: ok (skeleton until the picture is decoded), refused (content rules), quota (the day's
// allowance), and « the picture is no longer on this device » (a conversation reopened elsewhere).
import { button, copyText, download, h, icon, state } from "./core.js";
import { IMAGE_PUBLIC_NAME } from "./answers-i18n.js";

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");
const FILE = /^bird-image-([0-9a-f]{8})-v(\d{1,3})\.jpg$/;
const B64 = /^[A-Za-z0-9+/=]+$/;

export const IMAGE_STRINGS = {
  fr: {
    title: "Image",
    preparing: "Préparation de l’image…",
    creating: "Création de l’image…",
    editing: "Retouche de l’image…",
    receiving: "Réception de l’image…",
    edit: "Retoucher",
    used: "Votre image du jour a été créée.",
    nextImage: "Vous pouvez déjà l’utiliser dans Word ou PowerPoint. Prochaine création ou retouche à {time}.",
    "quota.one": "Vous avez utilisé votre image du jour. Une nouvelle image sera disponible à {time}.",
    "quota.title.one": "Image du jour utilisée",
    version: "Version {n}",
    caption: "Image générée par IA",
    license: "licence {license}",
    loading: "Affichage de l'image…",
    download: "Télécharger",
    regen: "Régénérer",
    "regen.ask": "Régénère cette image avec la même description (un autre tirage).",
    vary: "Varier",
    "vary.ask": "Propose une variante de cette image : même sujet, autre composition.",
    zoom: "Agrandir",
    close: "Fermer",
    copy: "Copier la description",
    copied: "Description copiée",
    details: `Description envoyée à ${IMAGE_PUBLIC_NAME}`,
    negative: "À éviter",
    seed: "Graine",
    size: "{w} × {h} px",
    next: "Faire évoluer l'image",
    chips: [
      ["Plus réaliste", "Retouche l'image : plus réaliste, comme une photographie."],
      ["Au coucher du soleil", "Retouche l'image : la même scène au coucher du soleil."],
      ["En aquarelle", "Retouche l'image : la même scène en aquarelle."],
      ["Format paysage", "Refais l'image au format paysage."],
    ],
    versions: "Versions précédentes",
    "versions.hide": "Masquer les versions",
    restore: "Reprendre la v{n}",
    "version.alt": "Version {n} : {title}",
    left: "{left} sur {limit} images restantes aujourd'hui",
    set: "Images",
    "set.role": "carrousel",
    "set.slide": "diapositive",
    "set.label": "{i} sur {n} : {title}",
    "set.live": "Image {i} sur {n} : {title}",
    "set.count": "{i} / {n}",
    "set.pick": "Choisir une image",
    "set.thumb": "Image {i} : {title}",
    "set.prev": "Image précédente",
    "set.next": "Image suivante",
    gone: "L'image n'est plus sur cet appareil.",
    "gone.tip": "Joignez votre exemplaire pour le retoucher, ou créez une autre image avec la même description.",
    "refused.title": "Image non générée",
    refused: {
      sexual: "Bird ne crée pas d'images à caractère sexuel ou de nudité.",
      minor: "Bird ne crée aucune image sexualisée impliquant une personne mineure.",
      gore: "Bird ne crée pas d'images de violence très crue.",
      provider: "Le filtre de sécurité du service d'image a retenu cette description.",
    },
    "refused.tip": "Reformulez la scène, ou demandez une autre image.",
    "quota.title": "Images du jour utilisées",
    "quota.person": "Vous avez créé vos {limit} images d'aujourd'hui. Le compteur repart à {time}.",
    "quota.deployment": "Bird a atteint son nombre d'images pour aujourd'hui. Cela repart à {time}.",
    "quota.anon": "Création et retouche avec un forfait payant.",
    "closed.title": "Création d’images indisponible",
    "closed.title.anon": `Créer avec ${IMAGE_PUBLIC_NAME}`,
    "quota.closed": "Ce compte ne permet pas de créer ou de retoucher des images.",
    "quota.closed.anon": "Connectez-vous avec un forfait payant pour créer ou retoucher des images.",
    text: "Image générée par IA — {title}",
  },
  en: {
    title: "Picture",
    preparing: "Preparing your image…",
    creating: "Creating your image…",
    editing: "Editing your image…",
    receiving: "Receiving your image…",
    edit: "Edit",
    used: "You’ve created your image for today.",
    nextImage: "You can use it in Word or PowerPoint now. Create or edit another image from {time}.",
    "quota.one": "You’ve used your image for today. You can create another at {time}.",
    "quota.title.one": "Daily image used",
    version: "Version {n}",
    caption: "AI-generated picture",
    license: "licence {license}",
    loading: "Showing the picture…",
    download: "Download",
    regen: "Regenerate",
    "regen.ask": "Regenerate this picture with the same description (another draw).",
    vary: "Vary",
    "vary.ask": "Offer a variant of this picture: same subject, another composition.",
    zoom: "Enlarge",
    close: "Close",
    copy: "Copy the description",
    copied: "Description copied",
    details: `Description sent to ${IMAGE_PUBLIC_NAME}`,
    negative: "To avoid",
    seed: "Seed",
    size: "{w} × {h} px",
    next: "Take the picture further",
    chips: [
      ["More realistic", "Change the picture: more realistic, like a photograph."],
      ["At sunset", "Change the picture: the same scene at sunset."],
      ["As a watercolour", "Change the picture: the same scene as a watercolour."],
      ["Landscape format", "Make the picture again in landscape format."],
    ],
    versions: "Earlier versions",
    "versions.hide": "Hide the versions",
    restore: "Go back to v{n}",
    "version.alt": "Version {n}: {title}",
    left: "{left} of {limit} pictures left today",
    set: "Pictures",
    "set.role": "carousel",
    "set.slide": "slide",
    "set.label": "{i} of {n}: {title}",
    "set.live": "Picture {i} of {n}: {title}",
    "set.count": "{i} / {n}",
    "set.pick": "Choose a picture",
    "set.thumb": "Picture {i}: {title}",
    "set.prev": "Previous picture",
    "set.next": "Next picture",
    gone: "The picture is no longer on this device.",
    "gone.tip": "Attach your copy to edit it, or create a different image from the same description.",
    "refused.title": "Picture not made",
    refused: {
      sexual: "Bird does not make sexual pictures or nudity.",
      minor: "Bird never makes a sexualised picture involving a minor.",
      gore: "Bird does not make pictures of graphic violence.",
      provider: "The image service's safety filter withheld this description.",
    },
    "refused.tip": "Describe the scene another way, or ask for another picture.",
    "quota.title": "Today's pictures are used up",
    "quota.person": "You have made your {limit} pictures for today. The count starts again at {time}.",
    "quota.deployment": "Bird has reached its number of pictures for today. It starts again at {time}.",
    "quota.anon": "Image creation and editing require a paid plan.",
    "closed.title": "Image generation unavailable",
    "closed.title.anon": `Create with ${IMAGE_PUBLIC_NAME}`,
    "quota.closed": "This account does not allow image creation or editing.",
    "quota.closed.anon": "Sign in with a paid plan to create or edit images.",
    text: "AI-generated picture — {title}",
  },
};

export function it(key, vars) {
  const pick = (o) => key.split(".").reduce((x, k) => (x == null ? x : x[k]), o);
  let s = IMAGE_STRINGS[lang()][key] ?? pick(IMAGE_STRINGS[lang()]) ?? IMAGE_STRINGS.fr[key] ?? pick(IMAGE_STRINGS.fr) ?? key;
  for (const [k, v] of Object.entries(vars || {})) s = String(s).replaceAll(`{${k}}`, String(v));
  return s;
}

// the card's sheet, loaded with the module (same directory, same version): no other file needs to know about it
let sheetAsked = false;
export function useSheet() {
  if (sheetAsked || typeof document === "undefined" || !document.head) return;
  sheetAsked = true;
  const href = new URL("./image-card.css", import.meta.url).href;
  if ([...document.querySelectorAll('link[rel="stylesheet"]')].some((l) => l.href === href)) return;
  document.head.append(h("link", { rel: "stylesheet", href }));
}

// Visual feedback belongs to the actual tool call. No guessed percentage or simulated preview.
// Never copy a prompt, an uploaded image or a provider URL into this temporary element.
export function imageProgress(turn, pending, entry) {
  if (turn.status !== "running" || turn.answer || turn.error) return null;
  const step = pending || turn.steps?.at(-1);
  if (step?.tool !== "generate_image") return null;
  const result = turn.widgets?.find(w => w?.type === "image" && w.step === step.index);
  if (result && result.state !== "ok") return null;
  const phase = pending ? "preparing" : step.status === "running"
    ? (step.arguments?.edit === "change" ? "editing" : "creating")
    : step.status === "done" && result ? "receiving" : "";
  if (!phase) return null;
  useSheet();
  if (!entry.imageStage || entry.imageStage.index !== step.index) {
    const label = h("span");
    const el = h("div", { class: "image-progress", role: "status", "aria-atomic": "true" },
      h("div", { class: "image-progress-label" }, icon("spark"), label));
    entry.imageStage = { el, label, index: step.index };
  }
  const { el, label } = entry.imageStage;
  const text = it(phase);
  if (label.textContent !== text) label.textContent = text;
  el.setAttribute("data-phase", phase);
  return el;
}

export function checkImage(w) {
  if (!w || w.type !== "image") return false;
  if (w.state === "refused" || w.state === "quota") return true;
  const m = FILE.exec(String(w.file || ""));
  return w.state === "ok" && !!m && m[1] === w.id && Number(m[2]) === w.version && w.width >= 16 && w.height >= 16;
}

/** The base64 of a file of this conversation, by its name: this turn first, then the earlier ones (the versions). */
export function findFile(name, turn, turns = state.conv?.turns || []) {
  const ok = (f) => f && f.name === name && typeof f.data === "string" && f.data && B64.test(f.data.slice(0, 2000));
  const own = (turn?.files || []).find(f => f?.name === name);
  if (own) return ok(own) ? own : null;
  const at = turns.indexOf(turn);
  for (let i = (at < 0 ? turns.length : at) - 1; i >= 0; i -= 1) {
    if (turns[i]?.shared || turns[i]?.hidden) continue;
    const f = (turns[i]?.files || []).find(x => x?.name === name);
    if (f) return ok(f) ? f : null;
  }
  return null;
}

const urls = new Map(); // file object -> blob: address (one per picture, kept while the page lives: redraws reuse it)
function blobOf(file) {
  if (urls.has(file)) return urls.get(file);
  try {
    const raw = atob(file.data);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i);
    const made = { blob: new Blob([bytes], { type: "image/jpeg" }) };
    made.url = URL.createObjectURL(made.blob);
    if (urls.size >= 40) {
      const [old, gone] = urls.entries().next().value;
      URL.revokeObjectURL(gone.url);
      urls.delete(old);
    }
    urls.set(file, made);
    return made;
  } catch {
    return null;
  }
}

export function fileName(w) {
  const base = String(w.title || "image")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\w-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 50)
    .toLowerCase();
  return `${base || "image"}-v${w.version || 1}.jpg`;
}

export function sourceLine(w) {
  // Under the picture: the public name and the licence, nothing else. Never the provider, nor an older engine name
  // a saved conversation may hold in source.label / source.model. « Générée par IA » stays in the alt text, the copy
  // (imageText) and the file's own metadata.
  const license = typeof w.source?.license === "string" ? w.source.license.trim() : "";
  return [IMAGE_PUBLIC_NAME, license && it("license", { license })].filter(Boolean).join(" · ");
}

const ruleOf = (w) => (Object.hasOwn(IMAGE_STRINGS.fr.refused, String(w.rule)) ? String(w.rule) : "provider");

/** The card as plain text (copy, export). */
export function imageText(w) {
  if (!checkImage(w)) return "";
  if (w.state === "refused") return `${it("refused.title")} — ${it(`refused.${ruleOf(w)}`)}`;
  if (w.state === "quota") return it(w.cap === "closed" ? "closed.title" :
    w.cap === "person" && w.limit === 1 ? "quota.title.one" : "quota.title");
  return [
    it("text", { title: w.title || "" }) + (w.version > 1 ? ` (${it("version", { n: w.version })})` : ""),
    w.prompt,
    w.negative && `${it("negative")} : ${w.negative}`,
    sourceLine(w),
  ]
    .filter(Boolean)
    .join("\n");
}

/** Suggestions open an editable instruction bound to this specific image. */
export function imageAsks(w) {
  if (!w || w.state !== "ok") return [];
  const landscape = w.aspect === "landscape" || w.aspect === "wide";
  return it("chips").filter((c, i) => !(i === 3 && landscape)).slice(0, 4);
}

const edit = (file, title, prompt = "") =>
  document.dispatchEvent(new CustomEvent("bird:retouch", { detail: { file, title, prompt } }));
let seq = 0;

function clock(ts) {
  if (!ts) return "";
  try {
    return new Date(ts * 1000).toLocaleTimeString(lang() === "en" ? "en-GB" : "fr-FR", { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

/** The usual sign-in (Google, Microsoft, emailed code) right in the card: account.js is already loaded by the app,
 *  so the import resolves at once; the slot stays empty when signed in or when the module cannot load. */
function signIn(uid) {
  const slot = h("div", { class: "image-signin", id: `${uid}-signin` });
  import("./account.js")
    .then((m) => {
      const card = m.signInSlot?.(`image-${uid}`);
      if (card) slot.replaceChildren(card);
    })
    .catch(() => {});
  return slot;
}

function notice(kind, uid, title, lines, extra) {
  return h(
    "section",
    { class: `widget widget-image od-card image-notice image-${kind}`, "aria-labelledby": `${uid}-name`, "data-widget": "image", "data-state": kind },
    h("h3", { class: "eyebrow widget-title", text: it("title") }),
    h("p", { class: "image-name", id: `${uid}-name`, text: title }),
    lines.filter(Boolean).map((text) => h("p", { class: "image-note muted", text })),
    extra,
  );
}

function allowance(w) {
  if (!Number.isInteger(w.left) || !Number.isInteger(w.limit) || w.left > 3) return null;
  // A saved image stays usable after the allowance shown at creation has expired.
  const reset = Number.isSafeInteger(w.resets) && w.resets > 0 ? w.resets : 0;
  if (reset && reset * 1000 <= Date.now()) return null;
  const text = w.limit === 1 && w.left === 0
    ? [it("used"), reset && it("nextImage", { time: clock(reset) })].filter(Boolean).join(" ")
    : it("left", { left: w.left, limit: w.limit });
  return h("p", { class: "image-left muted", text });
}

/** « Agrandir »: the picture full size. `list` holds [{made, w}]; with several (a carousel, image-set.js), previous /
 *  next and the arrow keys move between them, `moved(i)` follows, `done()` runs once the viewer is closed. */
export function zoom(list, at = 0, moved, done) {
  const n = list.length;
  let i = Math.max(0, Math.min(n - 1, at));
  const img = h("img", {});
  const name = n > 1 && h("p", { class: "image-zoom-name", "aria-live": "polite" });
  const step = (d) => {
    const k = Math.max(0, Math.min(n - 1, i + d));
    if (k !== i) (i = k), show(), moved?.(i);
  };
  const nav = n > 1 && ["prev", "next"].map((d) =>
    button(`btn-ghost btn-icon image-zoom-${d}`, "chevron", it(`set.${d}`), () => step(d === "next" ? 1 : -1), { "data-act": `zoom-${d}` }));
  const dlg = h(
    "dialog",
    { class: n > 1 ? "image-zoom image-zoom-set" : "image-zoom" },
    img,
    h("form", { method: "dialog", class: "image-zoom-bar" }, name, nav,
      h("button", { class: "btn btn-outline btn-small", type: "submit", autofocus: true, text: it("close") })),
  );
  if (n > 1) {
    // one frame for the group, as wide as its widest picture and as tall as its tallest, each fitted to the screen
    // as it would be alone: previous / next stay in place from one picture to the next (a click left in place never
    // lands outside the viewer, which would close it). CSSOM (CSP: no style attribute)
    const fit = (a, b) => `max(${list.map(({ w }) =>
      `min(${Math.round(w[a])}px, var(--zoom-max-${a[0]}), var(--zoom-max-${b[0]}) * ${(w[a] / w[b]).toFixed(4)})`).join(", ")})`;
    dlg.style.setProperty("--zoom-w", fit("width", "height"));
    dlg.style.setProperty("--zoom-h", fit("height", "width"));
  }
  function show() {
    const { made, w } = list[i];
    img.src = made.url;
    for (const [k, v] of [["alt", w.alt || ""], ["width", w.width], ["height", w.height]]) img.setAttribute(k, v);
    dlg.setAttribute("aria-label", w.title || it("title"));
    if (!name) return;
    name.textContent = `${it("set.count", { i: i + 1, n })} · ${w.title || it("title")}`;
    nav.forEach((b, k) => b.setAttribute("aria-disabled", String(k ? i === n - 1 : i === 0)));
  }
  show();
  dlg.addEventListener("keydown", (e) => {
    if (n < 2 || e.altKey || e.ctrlKey || e.metaKey || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    step(e.key === "ArrowRight" ? 1 : -1);
  });
  dlg.addEventListener("close", () => (dlg.remove(), done?.()));
  dlg.addEventListener("click", (e) => e.target === dlg && dlg.close());
  document.body.append(dlg);
  if (dlg.showModal) dlg.showModal();
  else dlg.setAttribute("open", "");
}

function versions(w, turn, uid) {
  const hist = (Array.isArray(w.history) ? w.history : []).filter((x) => x && FILE.test(String(x.file || "")));
  if (!hist.length) return [null, null];
  const list = h(
    "ol",
    { class: "image-versions", id: `${uid}-versions`, hidden: true },
    hist.map((s) => {
      const file = findFile(s.file, turn);
      const made = file && blobOf(file);
      return h(
        "li",
        { class: "image-version" },
        made
          ? h("img", { class: "image-thumb", src: made.url, alt: it("version.alt", { n: s.version, title: s.title || "" }), loading: "lazy", width: 56, height: 56 })
          : h("span", { class: "image-thumb image-thumb-none", "aria-hidden": "true" }),
        h("span", { class: "image-version-name", text: `v${s.version} · ${String(s.title || s.prompt || "").slice(0, 60)}` }),
        made && button("btn-ghost btn-small", "edit", it("restore", { n: s.version }), () => edit(file, s.title), { "data-act": "image-restore" }),
      );
    }),
  );
  const toggle = button(
    "btn-ghost btn-small image-versions-toggle",
    "down",
    it("versions"),
    (e) => {
      const open = list.hidden;
      list.hidden = !open;
      const b = e.currentTarget;
      b.setAttribute("aria-expanded", String(open));
      const label = b.querySelector(".btn-label");
      if (label) label.textContent = open ? it("versions.hide") : it("versions");
    },
    { "aria-expanded": "false", "aria-controls": `${uid}-versions`, "data-act": "image-versions" },
  );
  return [toggle, list];
}

export function renderImage(w, turn) {
  if (!checkImage(w)) return null;
  useSheet();
  const uid = `image-${++seq}`;
  if (w.state === "refused") {
    return notice("refused", uid, it("refused.title"), [it(`refused.${ruleOf(w)}`), it("refused.tip")]);
  }
  if (w.state === "quota" && w.cap === "closed") {
    const anon = w.tier === "anon";
    return notice("quota", uid, it(anon ? "closed.title.anon" : "closed.title"), [it(anon ? "quota.closed.anon" : "quota.closed")], anon ? signIn(uid) : null);
  }
  if (w.state === "quota") {
    const one = w.limit === 1 && w.cap === "person";
    const key = w.cap === "deployment" ? "quota.deployment" : one ? "quota.one" : "quota.person";
    const anon = w.cap !== "deployment" && w.tier === "anon";
    return notice("quota", uid, it(one ? "quota.title.one" : "quota.title"), [it(key, { limit: w.limit, time: clock(w.resets) }), anon && it("quota.anon")], anon ? signIn(uid) : null);
  }

  const section = h("section", { class: "widget widget-image od-card", "aria-labelledby": `${uid}-name`, "data-widget": "image", "data-state": "ok", "data-version": String(w.version) });
  imageParts(w, turn, section, { uid });
  return section;
}

/**
 * A ready picture (state ok) drawn into `root`: a card of its own, or one slide of a carousel (image-set.js) with
 * exactly the same actions on that picture. opts.slide: the picture first, its name under it (the frame's size is the
 * carousel's), opts.gap right under the picture; opts.zoom(): the viewer over the group; opts.shown(made): decoded.
 */
export function imageParts(w, turn, root, opts = {}) {
  const uid = opts.uid || `image-${++seq}`;
  const figure = h("figure", { class: "image-figure", "data-loading": "1", "aria-busy": "true" });
  if (!opts.slide) {
    figure.style.setProperty("--image-ratio", `${w.width} / ${w.height}`); // CSSOM (CSP: no style attribute)
    figure.style.setProperty("--image-w", String(Math.round((w.width / w.height) * 1000) / 1000));
  }
  const status = h("p", { class: "image-status muted", role: "status", text: it("loading") });
  const actions = h("div", { class: "image-actions" });
  const more = h("div", { class: "image-more" });
  const [toggle, list] = versions(w, turn, uid);
  const head = h(
    "div",
    { class: "image-head" },
    !opts.slide && h("h3", { class: "eyebrow widget-title", text: it("title") }),
    h("p", { class: "image-name", id: `${uid}-name`, text: w.title || it("title") }),
    w.version > 1 && h("span", { class: "image-badge", text: it("version", { n: w.version }) }),
  );
  const caption = h("p", { class: "image-caption muted", "data-part": "source", text: sourceLine(w) });
  root.append(...(opts.slide ? [figure, opts.gap, head] : [head, figure]).filter(Boolean), status, caption, actions, more);

  const gone = () => {
    if (opts.slide) figure.replaceChildren(icon("image")); // a slide keeps its frame: the carousel does not move
    else figure.remove();
    figure.removeAttribute("data-loading");
    figure.removeAttribute("aria-busy");
    status.className = "image-note image-note-main";
    status.textContent = it("gone");
    actions.replaceChildren(
      button("btn-outline btn-small", "copy", it("copy"), () => copyText(w.prompt || "", it("copied")), { "data-act": "image-copy" }),
    );
    more.replaceChildren(h("p", { class: "image-note muted", text: it("gone.tip") }));
    root.setAttribute("data-state", "gone");
  };

  const show = (file) => {
    const made = blobOf(file);
    if (!made) return gone();
    const img = h("img", { class: "image-picture", alt: w.alt || w.title || it("caption"), width: w.width, height: w.height, decoding: "async" });
    img._birdImageFile = file; // DOM only: match the actual download, even when two turns reuse a name
    const ready = () => {
      figure.removeAttribute("data-loading");
      figure.removeAttribute("aria-busy");
      status.remove();
      opts.shown?.(made);
    };
    img.addEventListener("load", ready, { once: true });
    img.addEventListener("error", gone, { once: true });
    img.src = made.url;
    figure.append(img);
    if (img.complete && img.naturalWidth) ready();
    const chips = imageAsks(w);
    actions.replaceChildren(
      ...[
      button("btn-primary btn-small", "edit", it("edit"), () => edit(file, w.title), { "data-act": "image-edit", "aria-haspopup": "dialog" }),
      button("btn-outline btn-small", "download", it("download"), () => download(fileName(w), "image/jpeg", made.blob), { "data-act": "image-download" }),
      button("btn-outline btn-small", "retry", it("regen"), () => edit(file, w.title, it("regen.ask")), { "data-act": "image-regen" }),
      button("btn-outline btn-small", "spark", it("vary"), () => edit(file, w.title, it("vary.ask")), { "data-act": "image-vary" }),
      button("btn-ghost btn-small", "expand", it("zoom"), () => (opts.zoom ? opts.zoom() : zoom([{ made, w }])), { "data-act": "image-zoom", "aria-haspopup": "dialog" }),
      toggle,
      ].filter(Boolean),
    );
    more.replaceChildren(
      ...[
        list,
        chips.length > 0 &&
          h(
            "div",
            { class: "image-next", role: "group", "aria-label": it("next") },
            chips.map(([label, q]) => h("button", { class: "image-chip", type: "button", "data-act": "image-chip", onclick: () => edit(file, w.title, q), text: label })),
          ),
        h(
          "details",
          { class: "image-details" },
          h("summary", { "data-act": "image-details", text: it("details") }),
          h("p", { class: "image-prompt", lang: "en", text: w.prompt || "" }),
          w.negative && h("p", { class: "image-prompt-meta muted", text: `${it("negative")} : ${w.negative}` }),
          h(
            "p",
            { class: "image-prompt-meta muted" },
            [it("size", { w: w.width, h: w.height }), Number.isInteger(w.seed) && `${it("seed")} ${w.seed}`].filter(Boolean).join(" · "),
          ),
          button("btn-ghost btn-small", "copy", it("copy"), () => copyText(w.prompt || "", it("copied")), { "data-act": "image-copy" }),
        ),
        allowance(w),
      ].filter(Boolean),
    );
  };

  // the card's event may come a moment before the answer's files: the skeleton waits for them, then says plainly
  // when the picture is not on this device (a conversation reopened in another browser)
  let tries = 0;
  const look = () => {
    const file = findFile(w.file, turn);
    if (file) return show(file);
    tries += 1;
    const final = Boolean(turn?.answer); // the answer is complete: its files are all here
    if ((final && tries > 4) || tries > 450) return gone();
    if (tries > 8 && !root.isConnected) return undefined; // replaced by a newer drawing of the same card
    return setTimeout(look, 400);
  };
  look();
  return { uid };
}

export const IMAGE_RENDER = { image: renderImage };
