import { deckSlug } from "./keep.js";

// Only make_deck archives ending with Bird's XML. Compare all parts on replay.
const PART = "customXml/birdDeck.xml";
const CHART = /^ppt\/embeddings\/Microsoft_Excel_Sheet\d+\.xlsx$/;
const MAX_XML = 512 * 1024;
const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

async function unpack({bytes, method, size}, limit) {
  if (!size || size > limit || bytes.length > limit) throw new Error("size");
  if (method === 0) return bytes;
  const reader = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  const out = new Uint8Array(size);
  let pos = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      if (pos !== size) throw new Error("size");
      return out;
    }
    if (pos + value.length > size) {
      await reader.cancel();
      throw new Error("size");
    }
    out.set(value, pos);
    pos += value.length;
  }
}

async function digest(bytes) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), n => n.toString(16).padStart(2,"0")).join("");
}

// Contiguous, single-volume ZIPs. Hash compressed parts with local headers.
function archive(bytes, limit) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const u16 = at => view.getUint16(at, true), u32 = at => view.getUint32(at, true);
  const end = bytes.length - 22;
  if (u32(end) !== 0x06054b50 || u32(end+4) || u16(end+20)) return null;
  const count = u16(end+10), directory = u32(end+16);
  if (count < 3 || count > limit || u16(end+8) !== count || directory + u32(end+12) !== end) return null;
  let offset = 0, entry = directory;
  const parts = new Map();
  for (let i = 0; i < count; i++) {
    if (u32(entry) !== 0x02014b50 || u32(entry+42) !== offset || u32(offset) !== 0x04034b50) return null;
    const flags = u16(entry+8), method = u16(entry+10);
    const packed = u32(entry+20), size = u32(entry+24), len = u16(entry+28);
    if ((flags & ~0x800) || flags !== u16(offset+6) || method !== u16(offset+8) ||
        (method !== 8 && (method !== 0 || packed !== size)) || u16(entry+34) ||
        packed !== u32(offset+18) || size !== u32(offset+22) || u32(entry+16) !== u32(offset+14) ||
        !len || len !== u16(offset+26) || u16(entry+30) || u16(entry+32) || u16(offset+28)) return null;
    const start = offset + 30 + len, next = start + packed;
    const name = text.decode(bytes.subarray(offset+30, start));
    if (next > directory || parts.has(name) || name !== text.decode(bytes.subarray(entry+46, entry+46+len))) return null;
    entry += 46 + len;
    bytes.fill(0, offset+10, offset+14); // DOS timestamp
    parts.set(name, {offset, next, method, size, bytes:bytes.subarray(start, next)});
    offset = next;
  }
  return offset === directory && entry === end ? {parts, directory} : null;
}

// Ignore only XlsxWriter's regenerated timestamps.
async function chartKey(book) {
  const zip = archive(book, 512);
  const core = zip?.parts.get("docProps/core.xml");
  if (!core || !zip.parts.has("xl/workbook.xml")) throw new Error("xlsx");
  const props = text.decode(await unpack(core, MAX_XML)).replace(
    /(<dcterms:(created|modified) xsi:type="dcterms:W3CDTF">)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z(<\/dcterms:\2>)/g, "$1$3");
  return [await digest(book.subarray(0, core.offset)), await digest(new TextEncoder().encode(props)),
    await digest(book.subarray(core.next, zip.directory))];
}

const hash = value => digest(new TextEncoder().encode(JSON.stringify(value)));

export async function inspectDeck(file) {
  try {
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(file.data) : Uint8Array.from(atob(file.data), c => c.charCodeAt(0));
    const zip = archive(bytes, 3000);
    const part = zip?.parts.get(PART);
    if (!part || !zip.parts.has("ppt/presentation.xml") || part.next !== zip.directory) return null;
    const descriptor = text.decode(await unpack(part, MAX_XML));
    if (!descriptor.includes('<deck xmlns="urn:bird:deck:1"><script>')) return null;
    const split = descriptor.indexOf("</script><manifest>");
    if (split < 0 || !descriptor.endsWith("</manifest></deck>")) return null;
    const raw = descriptor.slice(split + "</script><manifest>".length, -"</manifest></deck>".length);
    const manifest = JSON.parse(raw.replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&"));
    if (!/^[a-f0-9]{24}$/.test(manifest.fp) || !Number.isFinite(manifest.seconds) || manifest.seconds < 0) return null;
    const slug = deckSlug(manifest.title);
    if (!new RegExp("^" + slug + "(?:-(?:[2-9]|[1-9][0-9]+))?\\.pptx$").test(file.name)) return null;
    delete manifest.seconds;
    delete manifest.preview_keys;
    delete manifest.design_suggestions;

    const keys = [];
    let start = 0, remaining = 8 * 1024 * 1024;
    for (const [name, entry] of zip.parts) {
      if (!CHART.test(name)) continue;
      remaining -= entry.size;
      if (remaining < 0 || keys.length >= 64) return null;
      const book = await unpack(entry, 2 * 1024 * 1024);
      keys.push([await digest(bytes.subarray(start, entry.offset)), name, await chartKey(book)]);
      start = entry.next;
    }
    if (keys.length) delete manifest.fp;
    keys.push(await digest(bytes.subarray(start, part.offset)), descriptor.slice(0, split), manifest);
    // Cover bytes and outline are for display only. Never discard a revision.
    const cover = zip.parts.get("ppt/slides/slide1.xml"), {title, slides} = manifest;
    const group = cover?.size && typeof title === "string" && title && Array.isArray(slides) && slides.length > 1 &&
      slides.every(s => typeof s?.title === "string" && s.title) &&
      await hash([title, await digest(cover.bytes), manifest.sources, slides.map(s => [s.title, s.layout, s.sources])]);
    return {key:await hash(keys), group, slug};
  } catch { /* Unsupported: keep both files. */ }
  return null;
}
