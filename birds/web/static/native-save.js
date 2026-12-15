// Serialize local commits. Other tabs can change any file during IndexedDB writes.
import { b64ToBytes, store } from "./core.js";
import { revisions, includeRevisions, keepGenerated, generatedKey, load } from "./keep.js";
import { nextOfficeName } from "./made-data.js";

// Validate the returned Office bytes before replacing the draft. On local HTTP
// without Web Crypto, a read-only inspection verifies the same digest server-side.
export async function verifiedSize(name,{kind,blocks,data,sha256},inspect) {
  if (kind !== (/\.pptx$/i.test(name) ? "slides" : "document") || !Array.isArray(blocks) ||
      typeof data !== "string" || !data || !/^[a-f0-9]{64}$/.test(sha256)) throw new Error("revision");
  const bytes = b64ToBytes(data);
  const digest = globalThis.crypto?.subtle?.digest
    ? Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),v=>v.toString(16).padStart(2,"0")).join("")
    : (await inspect({name,data},[],sha256)).sha256;
  if (!bytes.length || digest !== sha256) throw new Error("digest");
  return bytes.length;
}

export function saveRevision({conv,turn,file,next,L,valid,commit}) {
  const read = () => conv.temp ? null : store.get("bird.conv." + conv.id);
  const available = found => nextOfficeName({
    attachments:conv.attachments,
    turns:[...conv.turns, ...Array.from(found.values(),files => ({role:"assistant",files}))],
  },file);
  async function save() {
    if (!valid()) throw new Error("changed");
    const snapshot = read();
    const found = revisions(conv, JSON.parse(snapshot));
    const name = available(found);
    if (!name) throw new Error("versions");
    if (name !== next.name && !window.confirm(L(
      "Une autre version existe. Enregistrer vos modifications dans " + name + " sans fusionner les deux versions ?",
      "Another version exists. Save your changes as " + name + " without merging the two versions?"
    ))) return;
    next.name = name;
    const kept = await keepGenerated(conv,turn,next);
    if (Array.from(found.values()).some(files => files.some(f => !f.data))) {
      const saved = await load(conv.id);
      for (const [t,files] of found) for (const f of files)
        if (!f.data) f.data = saved.get("generated/" + generatedKey(t,f))?.content || null;
    }
    if (!valid() || read() !== snapshot || available(found) !== name) throw new Error("changed");
    includeRevisions(found);
    (turn.files ||= []).unshift(next);
    commit(kept);
  }
  if (conv.temp || !navigator.locks) return save();
  return navigator.locks.request("bird.office." + conv.id,save);
}

export function saveError(e,op,edits,L) {
  return e.status===422 && op ? L("Cette opération est indisponible sur ce contenu. Vos modifications restent ici.","This action is unavailable on this content. Your edits are still here.") :
    [...edits.values()].some(e=>e.imageData) && [413,422].includes(e.status) ?
      L("Essayez une image PNG ou JPEG plus petite. Vos modifications restent ici.","Try a smaller PNG or JPEG. Your edits are still here.") :
    e.status===422 && [...edits.values()].some(e=>e.chartValues) ?
      L("Vérifiez les données du graphique. Vos modifications restent ici.","Check the chart values. Your changes are still here.") :
    e.status===422 ? L("Modification non prise en charge. Vérifiez le texte ajouté.","Unsupported edit. Check the inserted text.") :
    L("Enregistrement impossible. Vos modifications restent ici.","Could not save. Your edits are still here.");
}
