// Replayed make_deck deliveries only. The ZIP from deckcode.embed ends with Bird's XML.
// Compare the actual compressed parts, including media and notes, not a title, thumbnail,
// or a self-reported fingerprint. Unknown ZIP layouts stay separate.
const PART = "customXml/birdDeck.xml";
const MAX_XML = 512 * 1024;
const text = new TextDecoder("utf-8", { fatal: true });

async function xml(bytes, method, size) {
  if (!size || size > MAX_XML || bytes.length > MAX_XML) return null;
  if (method === 0) return bytes.length === size ? text.decode(bytes) : null;
  if (method !== 8 || typeof DecompressionStream === "undefined") return null;
  const reader = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  const out = new Uint8Array(size);
  let pos = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return pos === size ? text.decode(out) : null;
    if (pos + value.length > size) {
      await reader.cancel();
      return null;
    }
    out.set(value, pos);
    pos += value.length;
  }
}

async function digest(bytes) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), n => n.toString(16).padStart(2,"0")).join("");
}

export async function deckKey(file) {
  try {
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(file.data) : Uint8Array.from(atob(file.data), c => c.charCodeAt(0));
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const u16 = at => view.getUint16(at, true), u32 = at => view.getUint32(at, true);
    const end = bytes.length - 22;
    if (u32(end) !== 0x06054b50 || u32(end+4) || u16(end+20)) return null;
    const count = u16(end+10), directory = u32(end+16);
    if (count < 3 || count > 3000 || u16(end+8) !== count || directory + u32(end+12) !== end) return null;
    let offset = 0, entry = directory, hasDeck = false;
    for (let i = 0; i < count; i++) {
      if (u32(entry) !== 0x02014b50 || u32(entry+42) !== offset || u32(offset) !== 0x04034b50) return null;
      const flags = u16(entry+8), method = u16(entry+10);
      const packed = u32(entry+20), size = u32(entry+24), len = u16(entry+28);
      if ((flags & ~0x800) || flags !== u16(offset+6) || method !== u16(offset+8) ||
          packed !== u32(offset+18) || size !== u32(offset+22) || u32(entry+16) !== u32(offset+14) ||
          !len || len !== u16(offset+26) || u16(entry+30) || u16(entry+32) || u16(offset+28)) return null;
      const start = offset + 30 + len, next = start + packed;
      const name = text.decode(bytes.subarray(offset+30, start));
      if (next > directory || name !== text.decode(bytes.subarray(entry+46, entry+46+len))) return null;
      entry += 46 + len;
      if (name === "ppt/presentation.xml") hasDeck = true;
      if (name === PART) {
        if (!hasDeck || i !== count-1 || next !== directory || entry !== end) return null;
        const descriptor = await xml(bytes.subarray(start, next), method, size);
        if (!descriptor?.includes('<deck xmlns="urn:bird:deck:1"><script>')) return null;
        const split = descriptor.indexOf("</script><manifest>");
        if (split < 0 || !descriptor.endsWith("</manifest></deck>")) return null;
        const raw = descriptor.slice(split + "</script><manifest>".length, -"</manifest></deck>".length);
        const manifest = JSON.parse(raw.replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&"));
        if (!/^[a-f0-9]{24}$/.test(manifest.fp) || !Number.isFinite(manifest.seconds)) return null;
        const slug = String(manifest.title || "presentation").normalize("NFKD").replace(/[^\x00-\x7f]/g, "")
          .toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "presentation";
        if (!new RegExp("^" + slug + "(?:-(?:[2-9]|[1-9][0-9]+))?\\.pptx$").test(file.name)) return null;
        delete manifest.seconds;
        const source = descriptor.slice(0, split) + "</script>" + JSON.stringify(manifest);
        return await digest(bytes.subarray(0, offset)) + await digest(new TextEncoder().encode(source));
      }
      bytes.fill(0, offset+10, offset+14); // DOS time and date, in the private decoded buffer
      offset = next;
    }
  } catch { /* Corrupt, unsupported or resource-limited: keep both files. */ }
  return null;
}
