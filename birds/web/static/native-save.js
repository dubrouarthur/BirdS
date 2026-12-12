// Serialize just the local commit, never the network request. Recheck the
// conversation after IndexedDB as the tab or the active file may have changed.
import { store } from "./core.js";
import { revisions, includeRevisions, keepGenerated, generatedKey, load } from "./keep.js";
import { nextOfficeName } from "./made-data.js";

export function saveRevision({conv,turn,file,next,L,valid,commit}) {
  const read = () => conv.temp ? null : store.json("bird.conv." + conv.id, null);
  const available = found => nextOfficeName({
    attachments:conv.attachments,
    turns:[...conv.turns, ...Array.from(found.values(),files => ({role:"assistant",files}))],
  },file);
  async function save() {
    if (!valid()) throw new Error("changed");
    const found = revisions(conv, read());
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
    if (!valid() || available(revisions(conv,read())) !== name) throw new Error("changed");
    includeRevisions(found);
    (turn.files ||= []).unshift(next);
    commit(kept);
  }
  if (conv.temp || !navigator.locks) return save();
  return navigator.locks.request("bird.office." + conv.id,save);
}
