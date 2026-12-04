// Export and import of the conversations kept in this browser (Réglages → Données, SYS-11): one .json file in the
// format saveConv writes (app.js): the index « bird.convs » and each « bird.conv.<id> ». Nothing leaves the device but
// the file the person saves. An import adds what is missing and keeps the newer copy of a conversation both have.
// `store` is core.js's store (get / set / json / keys), passed in so node tests can use a plain one.

import { merge as mergeRequests } from "./answer-menu-data.js"; // « Mes demandes » travel in the same file

export const FORMAT = "bird.conversations";
export const VERSION = 1;
const ID = /^[\w-]{1,80}$/;

/** Everything kept, as one object ready for JSON.stringify. */
export function exportData(store, now = new Date()) {
  const index = (store.json("bird.convs", []) || []).filter(
    (c) => c && ID.test(String(c.id)),
  );
  const conversations = {};
  for (const c of index) {
    const conv = store.json(`bird.conv.${c.id}`, null);
    if (conv && Array.isArray(conv.turns)) conversations[c.id] = conv;
  }
  return {
    format: FORMAT,
    version: VERSION,
    exported: now.toISOString(),
    index: index.filter((c) => conversations[c.id]),
    conversations,
    requests: store.json("bird.requests", []) || [], // « Mes demandes » (answer-menu.js)
  };
}

export const exportName = (now = new Date()) =>
  `bird-conversations-${now.toISOString().slice(0, 10)}.json`;

/** Adds the file's conversations to `store`; returns { added, updated } or throws Error("format") on a foreign file. */
export function importData(store, data) {
  // « Exporter toutes mes données » (an account's export, docs/SYNC.md): its conversations section is this format
  if (data?.format === "bird.account-export" && data.conversations) data = data.conversations;
  if (
    !data ||
    data.format !== FORMAT ||
    typeof data.version !== "number" ||
    data.version > VERSION
  )
    throw new Error("format");
  if (
    !Array.isArray(data.index) ||
    typeof data.conversations !== "object" ||
    !data.conversations
  )
    throw new Error("format");
  const index = (store.json("bird.convs", []) || []).filter((c) => c && c.id);
  const byId = new Map(index.map((c) => [c.id, c]));
  let added = 0;
  let updated = 0;
  for (const entry of data.index) {
    const id = String(entry?.id ?? "");
    const conv = data.conversations[id];
    if (
      !ID.test(id) ||
      !conv ||
      !Array.isArray(conv.turns) ||
      !conv.turns.length
    )
      continue;
    const have = byId.get(id);
    if (have && (Number(have.updated) || 0) >= (Number(entry.updated) || 0))
      continue; // ours is as new
    if (!store.set(`bird.conv.${id}`, JSON.stringify({ ...conv, id }))) break; // storage full: stop here
    byId.set(id, {
      id,
      title: String(entry.title ?? conv.title ?? ""),
      created: Number(entry.created) || Date.now(),
      updated: Number(entry.updated) || Date.now(),
      n: conv.turns.length,
      att: typeof entry.att === "string" ? entry.att : "",
      // pinned / archived (personal.js): a timestamp each, kept when the file has one
      ...(Number(entry.pin) > 0 ? { pin: Number(entry.pin) } : {}),
      ...(Number(entry.arch) > 0 ? { arch: Number(entry.arch) } : {}),
    });
    if (have) updated += 1;
    else added += 1;
  }
  const merged = [...byId.values()].sort(
    (a, b) => (Number(b.updated) || 0) - (Number(a.updated) || 0),
  );
  store.set("bird.convs", JSON.stringify(merged));
  // « Mes demandes »: merged with this browser's (the newer copy of one both have), never a loss
  if (Array.isArray(data.requests) && data.requests.length)
    store.set("bird.requests", JSON.stringify(mergeRequests(store.json("bird.requests", []) || [], data.requests)));
  return { added, updated };
}
