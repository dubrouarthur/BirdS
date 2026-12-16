// Attachments: documents (text, PDF, Office) and images, from the picker, the camera, drag-and-drop or paste.
// Images are decoded, oriented (EXIF), downscaled and re-encoded HERE, in the browser; they are sent once with
// the message that carries them and never stored (localStorage keeps only their name and size).
import { blobs as keptBlobs } from "./keep.js";
import { INLINE_BYTES } from "./sync-data.js";
import {
  $,
  activeMode,
  announce,
  fmtBytes,
  fmtInt,
  h,
  icon,
  state,
  t,
  toast,
  uid,
} from "./core.js";

export const TEXT_EXT =
  /\.(txt|md|markdown|csv|tsv|json|log|rst|yaml|yml|xml|html?)$/i;
export const BINARY_EXT = /\.(pdf|docx|xlsx|xlsm|xls|pptx)$/i;
export const IMAGE_TYPES = /^image\/(png|jpeg|webp|heic|heif|gif|bmp|avif)$/i;
const IMAGE_EXT = /\.(png|jpe?g|webp|heic|heif|gif|bmp|avif)$/i;
const MAX_SIDE = 1568; // long side sent to the model: 1568 px = 49 patches of 32 px (Qwen3.5 vision: 16 px x merge 2)
const MAX_IMAGES = 3;

export const KINDS = {
  pdf: { label: "PDF", cls: "k-pdf" },
  docx: { label: "Word", cls: "k-word" },
  xlsx: { label: "Tableur", key: "att.kind.sheet", cls: "k-excel" },
  xlsm: { label: "Tableur", key: "att.kind.sheet", cls: "k-excel" }, // macros kept as they are, never run
  pptx: { label: "Présentation", key: "att.kind.slides", cls: "k-ppt" },
  csv: { label: "CSV", cls: "k-sheet" },
  tsv: { label: "TSV", cls: "k-sheet" },
  md: { label: "Markdown", cls: "k-text" },
  markdown: { label: "Markdown", cls: "k-text" },
  json: { label: "JSON", cls: "k-text" },
  txt: { label: "Texte", key: "att.kind.text", cls: "k-text" },
  image: { label: "Image", cls: "k-image" },
  zip: { label: "Archive", cls: "k-text" },
  tar: { label: "Archive", cls: "k-text" },
  gz: { label: "Archive", cls: "k-text" },
  tgz: { label: "Archive", cls: "k-text" },
  doc: { label: "Word", cls: "k-word" },
  odt: { label: "Document", cls: "k-word" },
  rtf: { label: "Document", cls: "k-word" },
  xls: { label: "Tableur", key: "att.kind.sheet", cls: "k-excel" },
  ods: { label: "Tableur", key: "att.kind.sheet", cls: "k-excel" },
  ppt: { label: "Présentation", key: "att.kind.slides", cls: "k-ppt" },
  odp: { label: "Présentation", key: "att.kind.slides", cls: "k-ppt" },
  db: { label: "Base", key: "att.kind.db", cls: "k-sheet" },
  sqlite: { label: "Base", key: "att.kind.db", cls: "k-sheet" },
  epub: { label: "EPUB", cls: "k-text" },
};
export const extOf = (name) =>
  (String(name).match(/\.([A-Za-z0-9]{1,8})$/) || ["", ""])[1].toLowerCase();
export const kindOf = (name) =>
  KINDS[extOf(name)] || {
    label: (extOf(name) || "txt").toUpperCase(),
    cls: "k-text",
  };

/** "un-tres-long-nom-de-fichier.pdf" -> "un-tres-lo…fichier.pdf" (the extension stays visible). */
export function middle(name, max = 26) {
  const s = String(name);
  if (s.length <= max) return s;
  const keep = max - 1;
  return `${s.slice(0, Math.ceil(keep * 0.55))}…${s.slice(s.length - Math.floor(keep * 0.45))}`;
}

// ------------------------------------------------------------------ pending images (this message only)

// In memory only. Reopening a saved chat recreates its object but keeps its id.
const imageDrafts = new Map();
function releaseImage(img) {
  for (const u of [img.thumb, img.view]) if (u?.startsWith("blob:")) URL.revokeObjectURL(u);
}
export const pending = {
  get images() { return imageDrafts.get(state.conv?.id) || []; },
  set images(list) {
    if (list.length) imageDrafts.set(state.conv.id, list);
    else imageDrafts.delete(state.conv?.id);
  },
  drop(id) {
    for (const key of id ? [id] : imageDrafts.keys()) {
      imageDrafts.get(key)?.forEach(releaseImage);
      imageDrafts.delete(key);
    }
  },
};

export function safeName(name, fallback) {
  const s = String(name || "")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/^[-.]+|[-.]+$/g, "");
  if (s.length <= 60) return s || fallback;
  // Keep the format and Office version even when shortening the title.
  const tail = s.match(/(?:-v\d{1,2})?\.[a-z0-9]{1,8}$/i)?.[0] || "";
  return s.slice(0, 60 - tail.length) + tail;
}

/** Width, height and EXIF orientation from the first bytes of a JPEG, PNG or WebP, without decoding the pixels. */
export async function imageSize(file) {
  const buf = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
  const u8 = (i) => buf.getUint8(i);
  const n = buf.byteLength;
  if (n > 24 && buf.getUint32(0) === 0x89504e47) return { w: buf.getUint32(16), h: buf.getUint32(20), o: 1 };
  if (n > 30 && buf.getUint32(0) === 0x52494646 && buf.getUint32(8) === 0x57454250) {
    const kind = buf.getUint32(12);
    if (kind === 0x56503820) return { w: buf.getUint16(26, true) & 0x3fff, h: buf.getUint16(28, true) & 0x3fff, o: 1 }; // VP8
    if (kind === 0x5650384c) {
      const b = buf.getUint32(21, true); // VP8L
      return { w: (b & 0x3fff) + 1, h: ((b >> 14) & 0x3fff) + 1, o: 1 };
    }
    if (kind === 0x56503858)
      return { w: 1 + (u8(24) | (u8(25) << 8) | (u8(26) << 16)), h: 1 + (u8(27) | (u8(28) << 8) | (u8(29) << 16)), o: 1 };
  }
  if (n > 4 && buf.getUint16(0) === 0xffd8) {
    let i = 2;
    let o = 1;
    while (i + 9 < n) {
      if (u8(i) !== 0xff) {
        i += 1;
        continue;
      }
      const marker = u8(i + 1);
      const len = buf.getUint16(i + 2);
      if (marker === 0xe1 && buf.getUint32(i + 4) === 0x45786966) {
        // EXIF: find the Orientation tag (0x0112) in IFD0
        const t = i + 10;
        const le = buf.getUint16(t) === 0x4949;
        const ifd = t + buf.getUint32(t + 4, le);
        const count = ifd + 2 <= n ? buf.getUint16(ifd, le) : 0;
        for (let k = 0; k < count && ifd + 2 + k * 12 + 10 <= n; k++) {
          const e = ifd + 2 + k * 12;
          if (buf.getUint16(e, le) === 0x0112) o = buf.getUint16(e + 8, le);
        }
      }
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker))
        return { h: buf.getUint16(i + 5), w: buf.getUint16(i + 7), o };
      i += 2 + len;
    }
  }
  return null; // unknown container (HEIC, GIF...): decode to learn the size
}

/** Decode the image already downscaled (the browser never holds a 48-megapixel bitmap) and upright (EXIF). */
async function decode(file, size) {
  if (size && typeof createImageBitmap === "function") {
    const rotated = size.o >= 5 && size.o <= 8; // EXIF 5-8: width and height are swapped once upright
    const w = rotated ? size.h : size.w;
    const hh = rotated ? size.w : size.h;
    const scale = Math.min(1, MAX_SIDE / Math.max(w, hh));
    try {
      return await createImageBitmap(file, {
        imageOrientation: "from-image",
        resizeWidth: Math.max(1, Math.round(w * scale)),
        resizeHeight: Math.max(1, Math.round(hh * scale)),
        resizeQuality: "high",
      });
    } catch {
      /* fall through */
    }
  }
  try {
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    // e.g. HEIC in Safari: the <img> decoder knows it; it also applies EXIF orientation (CSS image-orientation)
    const url = URL.createObjectURL(file);
    try {
      const img = new Image();
      img.decoding = "async";
      img.src = url;
      await img.decode();
      return img;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
}

function canvasOf(source, w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff"; // transparent PNGs become white, not black, once in JPEG
  ctx.fillRect(0, 0, w, h);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, w, h);
  return canvas;
}

/** A blob: URL for display: the CSP allows blob: images (made by this page), never data: ones. */
const blobUrl = (canvas, quality = 0.82) =>
  new Promise((resolve) =>
    canvas.toBlob((blob) => {
      const url = blob ? URL.createObjectURL(blob) : "";
      if (url) keptBlobs.set(url, blob); // a thumbnail can be kept for a reload (keep.js)
      resolve(url);
    }, "image/jpeg", quality),
  );

const fit = (w, h, side) => {
  const k = Math.min(1, side / Math.max(w, h));
  return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(h * k))];
};

// Isolated edits skip drafts and thumbnails.
export async function addImage(file, render, isolated = false) {
  const conv = state.conv;
  // the model the message goes with must read images (/api/health capabilities); said plainly, never sent unread
  const md = await import("./model-picker-data.js");
  if (conv !== state.conv) return;
  if (!md.acceptsImages(state.prefs.hostedModel || md.DEFAULT_MODEL, state.health, activeMode())) {
    const id = md.effectiveModel(state.prefs.hostedModel || md.DEFAULT_MODEL, state.health, activeMode());
    toast(t("att.img.model", { name: md.labelOf(id, state.health, "Bird") }), "error");
    return;
  }
  const lim = state.health?.image_limits || {};
  const minPixels = lim.min_pixels || 200_000;
  const minSide = lim.min_side || 300;
  const item = { id: uid("i"), name: safeName(file.name, "photo.jpg"), size: file.size, status: "reading", w: 0, h: 0 };
  if (!isolated && pending.images.length >= (lim.max || MAX_IMAGES)) {
    toast(t("att.img.toomany", { max: lim.max || MAX_IMAGES }), "error");
    return;
  }
  if (!isolated) pending.images = [...pending.images, item];
  const onChange = () => {
    if (isolated) return;
    if (!imageDrafts.get(conv.id)?.includes(item)) releaseImage(item);
    else if (state.conv?.id === conv.id) render();
  };
  onChange();
  let bitmap;
  try {
    const size = await imageSize(file).catch(() => null);
    if (size) {
      const rotated = size.o >= 5 && size.o <= 8;
      item.w0 = rotated ? size.h : size.w;
      item.h0 = rotated ? size.w : size.h;
    }
    bitmap = await decode(file, size);
  } catch {
    item.status = "error";
    item.error = /\.(heic|heif)$/i.test(file.name) || /hei[cf]/i.test(file.type) ? "att.img.heic" : "att.img.unreadable";
    if (isolated) {
      if (conv === state.conv) toast(t(item.error), "error");
      return;
    }
    announce(`${item.name}${state.prefs.lang === "en" ? ": " : " : "}${t(item.error)}`);
    onChange();
    return;
  }
  const bw = bitmap.width || bitmap.naturalWidth;
  const bh = bitmap.height || bitmap.naturalHeight;
  const w0 = item.w0 || bw;
  const h0 = item.h0 || bh;
  if (w0 * h0 < minPixels || Math.min(w0, h0) < minSide) {
    // the real rule, in its own numbers (/api/health image_limits): a side too short, or too few pixels in all
    // (« 400×400 » is not under « 600 × 340 » on either side: what is missing is the surface, audit 4)
    const side = Math.min(w0, h0) < minSide;
    const errorArgs = side
      ? { side: fmtInt(minSide) }
      : { px: fmtInt(minPixels), w: fmtInt(600), h: fmtInt(Math.ceil(minPixels / 600 / 10) * 10) };
    Object.assign(item, { status: "error", error: side ? "att.img.side" : "att.img.small", errorArgs, w: w0, h: h0 });
    if (isolated) {
      bitmap.close?.();
      if (state.conv === conv) toast(t(item.error, errorArgs), "error");
      return;
    }
    announce(`${item.name}${state.prefs.lang === "en" ? ": " : " : "}${t(item.error, errorArgs)}`);
    item.thumb = await blobUrl(canvasOf(bitmap, ...fit(bw, bh, 144)), 0.7);
    bitmap.close?.();
    onChange();
    return;
  }
  const [w, hgt] = fit(bw, bh, MAX_SIDE);
  const full = canvasOf(bitmap, w, hgt);
  let url = full.toDataURL("image/jpeg", 0.88); // what is sent (a string in the JSON body), never an <img> src
  if (url.length > 1_300_000) url = full.toDataURL("image/jpeg", 0.72);
  if (isolated) {
    bitmap.close?.();
    return { name: item.name, url };
  }
  item.view = await blobUrl(full, 0.85); // lightbox
  item.thumb = await blobUrl(canvasOf(bitmap, ...fit(bw, bh, 240)));
  bitmap.close?.();
  // the name stays the user's own (« capture.png »), even though the pixels sent are a JPEG
  Object.assign(item, { url, w, h: hgt, status: "ready", sent: Math.round((url.length * 3) / 4) });
  announce(t("att.added", { name: item.name }));
  onChange();
}

export function removeImage(id, onChange) {
  const i = pending.images.findIndex((x) => x.id === id);
  if (i >= 0) {
    const [gone] = pending.images.splice(i, 1);
    releaseImage(gone);
    announce(t("att.removed", { name: gone.name }));
  }
  onChange();
}

export const readyImages = () =>
  pending.images.filter((x) => x.status === "ready");
export const busyImages = () =>
  pending.images.some((x) => x.status === "reading");

// ------------------------------------------------------------------ documents (conversation-wide)

/** Whether a wide (UTF-16 / UTF-32) reading is real text in any script (Latin, Cyrillic, Greek, CJK): no control
 *  character but tab and line ends, (almost) no U+FFFD, private-use or unassigned code point; ``strict`` (the bytes
 *  are valid UTF-8 too): not one. As _plausible in birds/harness/textcodec.py. */
function plausible(text, strict) {
  const t = text.slice(0, 4000);
  if (!t) return false;
  const bad = (t.match(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\ufffd]|\p{Co}|\p{Cn}|\p{Cs}/gu) || []).length;
  return strict ? bad === 0 : bad <= 0.01 * t.length;
}

/** "utf-16le" / "utf-16be" / "utf-32le" / "utf-32be" for BOM-less wide text, from where its NUL bytes are (Latin
 *  text is half NULs; Cyrillic or CJK has them at its ASCII only, always on the same side). */
function nulGuess(b) {
  const s = b.subarray(0, 8192);
  let nuls = 0;
  for (const x of s) if (x === 0) nuls++;
  if (s.length < 4 || nuls < Math.max(2, 0.02 * s.length)) return null;
  const quads = Math.floor(s.length / 4);
  if (quads >= 2) {
    let le = 0;
    let be = 0;
    for (let i = 0; i < quads * 4; i += 4) {
      if (!s[i + 1] && !s[i + 2] && !s[i + 3]) le++;
      if (!s[i] && !s[i + 1] && !s[i + 2]) be++;
    }
    if (le >= 0.9 * quads) return "utf-32le";
    if (be >= 0.9 * quads) return "utf-32be";
  }
  let even = 0;
  let odd = 0;
  for (let i = 0; i < s.length; i++) if (s[i] === 0) i % 2 ? odd++ : even++;
  if (odd >= 0.9 * nuls && odd >= Math.max(2, 4 * even)) return "utf-16le";
  if (even >= 0.9 * nuls && even >= Math.max(2, 4 * odd)) return "utf-16be";
  return null;
}

function utf32(b, little) {
  const view = new DataView(b.buffer, b.byteOffset, b.length - (b.length % 4));
  let out = "";
  for (let i = 0; i + 3 < view.byteLength; i += 4) {
    const c = view.getUint32(i, little);
    out += c <= 0x10ffff ? String.fromCodePoint(c) : "�";
  }
  return out;
}

/** No NUL (and, when there were, no U+FFFD left by a UTF-16 BOM read as UTF-8), no BOM, NFC: as _tidy in
 *  birds/harness/textcodec.py. */
function tidy(text) {
  let t = text || "";
  if (t.includes("\0")) {
    t = t.replace(/\0/g, "");
    const lead = t.length - t.replace(/^\ufffd+/, "").length;
    if ([1, 2, 4].includes(lead)) t = t.slice(lead);
  }
  return t.replace(/^\ufeff/, "").normalize("NFC");
}

/** CP1252 code points 0x80-0x9F back to their byte (the other characters up to U+00FF are their own byte). */
const CP1252 = { 0x20ac: 0x80, 0x201a: 0x82, 0x192: 0x83, 0x201e: 0x84, 0x2026: 0x85, 0x2020: 0x86, 0x2021: 0x87,
  0x2c6: 0x88, 0x2030: 0x89, 0x160: 0x8a, 0x2039: 0x8b, 0x152: 0x8c, 0x17d: 0x8e, 0x2018: 0x91, 0x2019: 0x92,
  0x201c: 0x93, 0x201d: 0x94, 0x2022: 0x95, 0x2013: 0x96, 0x2014: 0x97, 0x2dc: 0x98, 0x2122: 0x99, 0x161: 0x9a,
  0x203a: 0x9b, 0x153: 0x9c, 0x17e: 0x9e, 0x178: 0x9f };

/** A UTF-16 text read as 8-bit and saved again as UTF-8 (« ÿþD\0a\0t\0e\0 »): its bytes recovered and read
 *  again, as clean_text in birds/harness/textcodec.py; null when it is not that. */
function recovered(text) {
  let nul = 0;
  for (const ch of text) if (ch === "\0") nul++;
  if (!text || nul < 0.2 * text.length) return null;
  const out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    const byte = c <= 0xff ? c : CP1252[c];
    if (byte === undefined) return null;
    out[i] = byte;
  }
  const again = decodeText(out, false);
  return again.wide ? again.text : null;
}

/** The text of a file's bytes whatever its encoding, as birds/harness/textcodec.py reads it: a BOM (UTF-8, UTF-16,
 *  UTF-32), BOM-less UTF-16 / UTF-32 (its NUL bytes), strict UTF-8, else Windows-1252. NFC, no BOM, no NUL. */
export function decodeText(bytes, again = true) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || []);
  const dec = (enc, part, fatal = false) => new TextDecoder(enc, { fatal }).decode(part);
  const at = (...xs) => xs.every((x, i) => b[i] === x);
  const wideOut = (text) => (again ? tidy(text) : { text: tidy(text), wide: true });
  const out = (text) => (again ? tidy(text) : { text: tidy(text), wide: false });
  if (at(0xff, 0xfe, 0, 0)) return wideOut(utf32(b.subarray(4), true));
  if (at(0, 0, 0xfe, 0xff)) return wideOut(utf32(b.subarray(4), false));
  if (at(0xef, 0xbb, 0xbf)) return out(dec("utf-8", b.subarray(3)));
  if (at(0xff, 0xfe)) return wideOut(dec("utf-16le", b.subarray(2)));
  if (at(0xfe, 0xff)) return wideOut(dec("utf-16be", b.subarray(2)));
  let utf8 = null;
  try {
    utf8 = dec("utf-8", b, true);
  } catch {
    /* not UTF-8 */
  }
  const wide = nulGuess(b);
  if (wide) {
    const text = wide.startsWith("utf-32")
      ? utf32(b, wide === "utf-32le")
      : dec(wide, b.subarray(0, b.length - (b.length % 2)));
    // ASCII in UTF-16 is valid UTF-8 too: then not one character may be odd
    if (plausible(text, utf8 !== null)) return wideOut(text);
  }
  if (utf8 !== null) return out((again && recovered(utf8)) || utf8);
  // nearly UTF-8 (a large export with one stray byte): keep every accent, the stray byte becomes U+FFFD; Windows-1252
  // only when the invalid bytes are the accents themselves
  const loose = dec("utf-8", b);
  let bad = 0;
  let good = 0;
  for (const ch of loose) {
    if (ch === "\uFFFD") bad += 1;
    else if (ch.codePointAt(0) > 127) good += 1;
  }
  if (good >= 4 * bad) return out(loose);
  try {
    return out(dec("windows-1252", b));
  } catch {
    return out(dec("latin1", b));
  }
}

/** A file only Bird's remote computer can open (a zip, a database, an old Office file): accepted when this
 *  deployment has that computer (/api/health « computer_files »), sent as it is. */
export const computerFile = (name, health = state.health) =>
  Array.isArray(health?.computer_files) && health.computer_files.includes(extOf(name));

// Project imports stay inline. Only chat can opt into a larger, staged upload.
// The browser encodes a picked file off the main thread: typing stays responsive while a 20 MB PDF is read.
async function base64Of(file) {
  if (typeof FileReader === "function" && typeof Blob === "function" && file instanceof Blob) {
    const url = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
    return url.slice(url.indexOf(",") + 1);
  }
  const buf = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000)
    bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return btoa(bin);
}

export async function readDocument(file, maxBinary = INLINE_BYTES) {
  const name = safeName(file.name, "document.txt");
  // An empty file would show « prêt » and then never reach the model.
  if (file.size === 0) return { error: "att.doc.empty", name, size: 0 };
  if (BINARY_EXT.test(name) || computerFile(name)) {
    if (file.size > maxBinary)
      return {
        error: /\.(xlsx|xlsm|xls)$/i.test(name) ? "att.sheet.toolarge" : "att.doc.toolarge",
        name,
        limit: maxBinary / 1_000_000,
        size: file.size,
      };
    return { name, size: file.size, content: await base64Of(file), encoding: "base64" };
  }
  if (
    TEXT_EXT.test(name) ||
    /^text\//.test(file.type) ||
    file.type === "application/json"
  ) {
    // never file.text(): it reads UTF-8 only, and a UTF-16 export (Aerogest, Excel « Unicode text ») came out as
    // « D□a□t□e » with its accents lost (owner's report, 04/12/2026)
    const text = decodeText(new Uint8Array(await file.arrayBuffer()));
    if (!text.trim()) return { error: "att.doc.empty", name, size: file.size };
    return {
      name: /\.[A-Za-z0-9]{1,8}$/.test(name) ? name : `${name}.txt`,
      size: file.size,
      content: text,
      encoding: "text",
    };
  }
  return { error: "att.doc.type", name, size: file.size };
}

/** decodeText on an ArrayBuffer (the FEC reader's name for it). */
export const decodeBytes = (buf) => decodeText(new Uint8Array(buf));

export const isImageFile = (file) =>
  IMAGE_TYPES.test(file.type || "") || IMAGE_EXT.test(file.name || "");

// ------------------------------------------------------------------ cards

/** A document card. `doc`: {name, size, encoding, status?, content?}. */
export function docCard(doc, { onRemove, status, compact, excerpt, onOpen, paired } = {}) {
  const k = kindOf(doc.name);
  const ext = extOf(doc.name) || "txt";
  // `onOpen`: a click (or Enter) on the card shows what Bird will read in it; the remove button keeps its own job
  const open = onOpen
    ? {
        onclick: (e) => !e.target.closest(".att-x, details") && onOpen(),
        onkeydown: (e) => (e.key === "Enter" || e.key === " ") && e.target === e.currentTarget && (e.preventDefault(), onOpen()),
        "aria-description": t("att.excerpt"),
      }
    : {};
  return h(
    "div",
    {
      class: `att-card att-doc ${k.cls}${compact ? " is-compact" : ""}${onOpen ? " cx-openable" : ""}`,
      tabindex: "0",
      role: "group",
      "aria-label": doc.name,
      title: doc.name,
      "data-att": doc.name,
      ...open,
    },
    h("span", {
      class: "att-badge",
      "aria-hidden": "true",
      text: ext.slice(0, 4).toUpperCase(),
    }),
    h(
      "span",
      { class: "att-meta" },
      h("span", {
        class: "att-name",
        text: middle(doc.name, paired ? 21 : compact ? 24 : 28),
      }),
      h(
        "span",
        { class: "att-sub" },
        [
          k.key ? t(k.key) : k.label, // a kind with a common name is shown in the reader's language
          doc.size
            ? fmtBytes(doc.size)
            : doc.content
              ? t("att.chars", { n: fmtInt(doc.content.length) })
              : "",
        ]
          .filter(Boolean)
          .join(" · "),
        status &&
          h("span", {
            class: `att-status st-${status.kind}`,
            text: status.text,
          }),
      ),
    ),
    onRemove &&
      h(
        "button",
        {
          class: "att-x",
          type: "button",
          "aria-label": t("composer.attach.remove", { name: doc.name }),
          onclick: onRemove,
        },
        icon("cross"),
      ),
    excerpt &&
      h(
        "details",
        { class: "att-excerpt" },
        h("summary", { text: t("att.excerpt") }),
        h("pre", {
          text: excerpt.slice(0, 4000) + (excerpt.length > 4000 ? "\n…" : ""),
        }),
      ),
  );
}

/** An image card: thumbnail (or a neutral placeholder after reload), size, status, remove. */
export function imageCard(img, { onRemove, onOpen, compact } = {}) {
  const status =
    img.status === "reading"
      ? { kind: "busy", text: t("att.img.preparing") }
      : img.status === "error"
        ? { kind: "err", text: t(img.error || "att.img.unreadable", img.errorArgs || {}) }
        : null;
  const thumb = img.thumb
    ? h("img", {
        class: "att-thumb",
        src: img.thumb,
        alt: img.name,
        width: "72",
        height: "72",
        draggable: "false",
      })
    : h(
        "span",
        { class: "att-thumb att-ghost", "aria-hidden": "true" },
        icon("image"),
      );
  const body = [
    thumb,
    !compact &&
      h(
        "span",
        { class: "att-meta" },
        h("span", { class: "att-name", text: middle(img.name, 22) }),
        h(
          "span",
          { class: "att-sub" },
          img.w ? `${img.w}×${img.h}` : img.thumb ? "" : t("att.img.notkept"),
          img.sent ? ` · ${fmtBytes(img.sent)}` : "",
          status &&
            h("span", {
              class: `att-status st-${status.kind}`,
              text: status.text,
            }),
        ),
      ),
  ];
  const el = h(
    onOpen && img.thumb ? "button" : "div",
    {
      class: `att-card att-img${compact ? " is-compact" : ""}${img.status === "error" ? " is-error" : ""}`,
      type: onOpen && img.thumb ? "button" : null,
      tabindex: onOpen && img.thumb ? null : "0",
      title: img.thumb ? img.name : t("att.img.notkept"),
      "aria-label":
        onOpen && img.thumb ? t("att.img.open", { name: img.name }) : null,
      onclick: onOpen && img.thumb ? onOpen : null,
    },
    body,
  );
  if (!onRemove) return el;
  return h(
    "div",
    { class: "att-wrap", "data-att": img.id },
    el,
    h(
      "button",
      {
        class: "att-x",
        type: "button",
        "aria-label": t("composer.attach.remove", { name: img.name }),
        onclick: onRemove,
      },
      icon("cross"),
    ),
  );
}

// ------------------------------------------------------------------ lightbox

let gallery = [];
let at = 0;
function paintLightbox() {
  const item = gallery[at];
  if (!item) return;
  $("lightbox-img").src = item.view || item.thumb;
  $("lightbox-img").alt = item.name;
  $("lightbox-cap").textContent =
    `${item.name}${item.w ? ` · ${item.w}×${item.h}` : ""}${gallery.length > 1 ? ` · ${at + 1}/${gallery.length}` : ""}`;
  $("lightbox-prev").hidden = $("lightbox-next").hidden = gallery.length < 2;
}
export function openLightbox(items, index) {
  gallery = items.filter((x) => x.thumb || x.view);
  at = Math.max(0, gallery.indexOf(items[index]));
  paintLightbox();
  const d = $("lightbox");
  if (!d.open) d.showModal();
  $("lightbox-close").focus();
}
export function bindLightbox() {
  const d = $("lightbox");
  const step = (n) => {
    at = (at + n + gallery.length) % gallery.length;
    paintLightbox();
  };
  $("lightbox-close").addEventListener("click", () => d.close());
  $("lightbox-prev").addEventListener("click", () => step(-1));
  $("lightbox-next").addEventListener("click", () => step(1));
  d.addEventListener("click", (e) => e.target === d && d.close());
  d.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") step(-1);
    else if (e.key === "ArrowRight") step(1);
  });
}
