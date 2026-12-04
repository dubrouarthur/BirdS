// « Projets » (docs/PROJECTS.md), pure logic (node tests: tests/js/projects.test.mjs); projects.js draws them.
// A project groups conversations, the person's instructions for all of them and a few files reused as context.
//   - kept in this browser: the list in localStorage « bird.projects » (names, instructions, the files' names and
//     sizes), the files' contents in IndexedDB (keep.js, under « project:<id> »); which conversation belongs to which
//     project is the « project » field of its sidebar index entry (« bird.convs ») and of its stored body;
//   - signed in with the synced workspace: each project follows the person (sealed by the server, last write wins on
//     the client's clock, a tombstone for a deleted one); the conversation's project is sealed with its title;
//   - in a turn: the instructions are quoted in their own block (birds.harness.personal.project_block), never Bird's
//     rules; the files travel as the conversation's attachments, within the very same limits (count, size).

export const KEY = "bird.projects";
export const MAX_NAME = 60;
export const MAX_INSTRUCTIONS = 4000; // birds/harness/personal.py MAX_PROJECT_CHARS, the server's ProjectIn
export const MAX_PROJECTS = 100; // birds/web/workspace/store.py MAX_PROJECTS
export const MAX_FILES = 4; // an attachment's count (Settings.max_attachments): a project never needs more room
export const COLORS = ["", "blue", "green", "amber", "rose", "violet", "slate"];
export const EMOJIS = ["", "📁", "📊", "⚖️", "🏗️", "🌱", "💡", "🧾", "🎓", "🤝"];
const ID = /^p[A-Za-z0-9_-]{4,40}$/;
export const isId = (id) => ID.test(String(id || ""));
/** Where a project's text file keeps its words (localStorage, like a conversation's text attachments; PDFs and office
 * files go to IndexedDB, keep.js « project:<id> »). */
export const textKey = (id, name) => `bird.pfile.${id}/${name}`;

/** A new project id: « p » and 12 random characters (never shown). */
export function newId(rand = Math.random) {
  const abc = "abcdefghijklmnopqrstuvwxyz0123456789";
  let s = "p";
  for (let i = 0; i < 12; i++) s += abc[Math.floor(rand() * abc.length)];
  return s;
}

/** One line, no control character, at most MAX_NAME characters. */
export const cleanName = (v) =>
  String(v ?? "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_NAME);

const cleanText = (v) =>
  String(v ?? "")
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "")
    .slice(0, MAX_INSTRUCTIONS);

/** A safe file name (the conversation's attachments' rule, app.js addAttachment). */
export function safeFileName(name) {
  let safe =
    String(name || "")
      .normalize("NFKD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^[-.]+|[-.]+$/g, "")
      .slice(0, 60) || "document.txt";
  if (!/\.[A-Za-z0-9]{1,8}$/.test(safe)) safe += ".txt";
  return safe;
}

function cleanFile(f) {
  if (!f || typeof f !== "object") return null;
  const name = String(f.name || "");
  if (!name || name.length > 160 || /[<>{}[\]\\|"\n\r\t/]/.test(name)) return null;
  return {
    name,
    size: Math.max(0, Math.min(50_000_000, Number(f.size) || 0)),
    encoding: f.encoding === "base64" ? "base64" : "text",
  };
}

/** One project as kept, always well formed; null when unusable. */
export function cleanProject(p) {
  if (!p || typeof p !== "object" || !isId(p.id)) return null;
  const out = {
    id: p.id,
    name: cleanName(p.name) || "…",
    emoji: EMOJIS.includes(p.emoji) ? p.emoji : "",
    color: COLORS.includes(p.color) ? p.color : "",
    instructions: cleanText(p.instructions),
    files: [],
    created: Number(p.created) || Number(p.updated) || 0,
    updated: Number(p.updated) || 0,
  };
  for (const f of Array.isArray(p.files) ? p.files : []) {
    const c = cleanFile(f);
    if (c && !out.files.some((x) => x.name === c.name) && out.files.length < MAX_FILES) out.files.push(c);
  }
  for (const k of ["rev", "deleted"]) if (Number(p[k]) > 0) out[k] = Number(p[k]);
  if (p.dirty) out.dirty = true;
  if (typeof p.own === "string" && /^[0-9a-f]{16}$/.test(p.own)) out.own = p.own;
  return out;
}

/** The kept list (tombstones of deleted projects waiting to be sent included). */
export function readProjects(raw) {
  let list = raw;
  if (typeof raw === "string") {
    try {
      list = JSON.parse(raw);
    } catch {
      list = [];
    }
  }
  const out = [];
  for (const p of Array.isArray(list) ? list : []) {
    const c = cleanProject(p);
    if (c && !out.some((x) => x.id === c.id)) out.push(c);
  }
  return out;
}

/** The projects shown (no tombstone, none of another account on this device), by name. */
export function live(list, owner = "") {
  return (list || [])
    .filter((p) => !p.deleted && !(p.own && owner && p.own !== owner))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true }));
}

export const find = (list, id) => (list || []).find((p) => p.id === id && !p.deleted) || null;

/** A copy of the list with a new project; {list, project} or {error: "name" | "full"}. */
export function create(list, { name, emoji = "", color = "" } = {}, now = Date.now(), id = newId()) {
  const n = cleanName(name);
  if (!n) return { error: "name" };
  if ((list || []).filter((p) => !p.deleted).length >= MAX_PROJECTS) return { error: "full" };
  const project = cleanProject({ id, name: n, emoji, color, instructions: "", files: [], created: now, updated: now });
  project.dirty = true;
  return { list: [...(list || []), project], project };
}

/** A copy with one project changed (name, emoji, color, instructions, files); its clock moves, it is to be sent. */
export function update(list, id, patch, now = Date.now()) {
  return (list || []).map((p) => {
    if (p.id !== id || p.deleted) return p;
    const next = cleanProject({ ...p, ...patch, id, updated: Math.max(now, (p.updated || 0) + 1) });
    if (!next) return p;
    if (patch.name !== undefined && !cleanName(patch.name)) next.name = p.name; // an emptied name keeps the old one
    next.dirty = true;
    return next;
  });
}

/** A copy without the project: a tombstone when the server knows it (to delete it on the other devices too). */
export function remove(list, id, now = Date.now()) {
  return (list || [])
    .map((p) => {
      if (p.id !== id) return p;
      if (!p.rev) return null;
      return { id, name: p.name, files: [], created: p.created, updated: Math.max(now, (p.updated || 0) + 1),
               deleted: now, rev: p.rev, dirty: true, ...(p.own ? { own: p.own } : {}) }; // prettier-ignore
    })
    .filter(Boolean);
}

/** The conversations of a project (index entries), last used first; archived ones apart. */
export function convsOf(index, id) {
  return (index || []).filter((c) => c.project === id && !c.arch).sort((a, b) => (b.updated || 0) - (a.updated || 0));
}

/** How many conversations each project has (archived ones excluded). */
export function counts(index) {
  const out = new Map();
  for (const c of index || []) if (c.project && !c.arch) out.set(c.project, (out.get(c.project) || 0) + 1);
  return out;
}

/** A copy of the index with a conversation moved into a project (or out of any, with ""); its flags' clock moves. */
export function moveConv(index, convId, projectId, now = Date.now()) {
  return (index || []).map((c) => {
    if (c.id !== convId) return c;
    const out = { ...c, flagsAt: now };
    if (isId(projectId)) out.project = projectId;
    else delete out.project;
    return out;
  });
}

/** A copy of the index where the conversations of a deleted (or unknown) project belong to none. */
export function releaseConvs(index, isKnown) {
  let changed = false;
  const out = (index || []).map((c) => {
    if (!c.project || isKnown(c.project)) return c;
    changed = true;
    const { project, ...rest } = c;
    return rest;
  });
  return { index: out, changed };
}

/** The sidebar shows a conversation of a project under the project, not in the dates (a search finds it anyway). */
export const inSidebar = (entry, known, searching) => searching || !entry.project || !known.has(entry.project);

// ------------------------------------------------------------------ the turn

/** The files of the project added to the turn's attachments, within the conversation's own limits: what the
 * conversation brings goes first; then the project's files while the count and the sizes allow.
 * `contents`: Map name -> {content, encoding} (keep.js); a file whose content is not on this device is skipped.
 * {attachments, skipped} where skipped lists the names left out (shown on the project's pill). */
export function turnFiles(project, convDocs, contents, limits = {}) {
  const maxCount = limits.max_attachments || 4;
  const maxChars = limits.max_attachment_chars || 60_000;
  const maxBinary = limits.max_binary_chars || 2_800_000;
  const taken = new Set((convDocs || []).map((d) => d.name));
  let count = (convDocs || []).length;
  let binary = (convDocs || []).filter((d) => d.encoding === "base64").reduce((n, d) => n + (d.content || "").length, 0);
  const attachments = [];
  const skipped = [];
  for (const f of project?.files || []) {
    const got = contents?.get?.(f.name);
    if (!got || typeof got.content !== "string" || !got.content) {
      skipped.push(f.name);
      continue;
    }
    const isBin = got.encoding === "base64";
    if (taken.has(f.name) || count >= maxCount || (!isBin && got.content.length > maxChars) ||
        (isBin && binary + got.content.length > maxBinary)) { // prettier-ignore
      if (!taken.has(f.name)) skipped.push(f.name);
      continue;
    }
    taken.add(f.name);
    count += 1;
    if (isBin) binary += got.content.length;
    attachments.push({ name: f.name, content: got.content, encoding: isBin ? "base64" : "text", fresh: false });
  }
  return { attachments, skipped };
}

/** What the turn carries: {project: {name, instructions, files}} (the files sent this turn), or {}. */
export function turnPayload(project, sentNames = []) {
  if (!project) return {};
  return {
    project: {
      name: project.name,
      instructions: (project.instructions || "").trim(),
      files: sentNames.slice(0, 8),
    },
  };
}

// ------------------------------------------------------------------ the synced workspace

/** What PUT /api/workspace/projects/{id} carries: the text files' words (from `contents`), the others' names only. */
export function forSync(p, contents) {
  return {
    updated: p.updated,
    project: {
      name: p.name,
      emoji: p.emoji,
      color: p.color,
      instructions: p.instructions,
      created: p.created || null,
      files: p.files.map((f) => {
        const got = contents?.get?.(f.name);
        return {
          name: f.name,
          size: f.size,
          encoding: f.encoding,
          ...(f.encoding === "text" && typeof got?.content === "string" ? { content: got.content.slice(0, 60_000) } : {}),
        };
      }),
    },
  };
}

/** The server's list merged into ours (last write wins on the client's clock). A local change not yet sent that is
 * newer than the server's copy wins; a project deleted elsewhere goes, unless we changed it later here.
 * {list, files: [[id, name, content]] text files to keep, drop: ids gone, changed} */
export function mergeRemote(local, items, owner = "") {
  const list = (local || []).map((p) => ({ ...p }));
  const files = [];
  const drop = [];
  let changed = false;
  for (const item of items || []) {
    if (!isId(item?.id) || item.unreadable) continue;
    const i = list.findIndex((p) => p.id === item.id);
    const cur = i < 0 ? null : list[i];
    if (cur && cur.own && owner && cur.own !== owner) continue;
    const newerHere = cur && cur.dirty && (cur.updated || 0) > (item.updated || 0);
    if (item.deleted) {
      if (!cur || newerHere) {
        if (cur && newerHere) cur.rev = item.rev; // ours goes back up as a new project under the same id
        continue;
      }
      list.splice(i, 1);
      drop.push(item.id);
      changed = true;
      continue;
    }
    if (newerHere) {
      cur.rev = item.rev;
      continue;
    }
    if (cur && !cur.dirty && cur.rev === item.rev) continue;
    if (cur && (cur.updated || 0) > (item.updated || 0)) continue;
    const next = cleanProject({ ...(item.project || {}), id: item.id, updated: item.updated, rev: item.rev, own: owner });
    if (!next) continue;
    for (const f of item.project?.files || []) if (f.encoding !== "base64" && typeof f.content === "string")
      files.push([item.id, f.name, f.content]); // prettier-ignore
    if (i < 0) list.push(next);
    else list[i] = next;
    changed = true;
  }
  return { list, files, drop, changed };
}

// ------------------------------------------------------------------ export and import (backup.js)

/** The projects of an export file, as kept (no tombstone, no sync mark): text files' words in `texts`. */
export function exportList(list, texts = new Map()) {
  return live(list).map((p) => ({
    id: p.id,
    name: p.name,
    emoji: p.emoji,
    color: p.color,
    instructions: p.instructions,
    created: p.created,
    updated: p.updated,
    files: p.files.map((f) => ({ ...f, ...(texts.has(`${p.id}/${f.name}`) ? { content: texts.get(`${p.id}/${f.name}`) } : {}) })),
  }));
}

/** A file's projects added to ours (the newer copy of one both have wins); {list, added, files} with the text files
 * to keep ([id, name, content]). PDFs and office files are not in a file: « à joindre de nouveau ». */
export function importList(local, incoming, now = Date.now()) {
  const list = (local || []).map((p) => ({ ...p }));
  const files = [];
  let added = 0;
  for (const raw of Array.isArray(incoming) ? incoming : []) {
    const p = cleanProject({ ...raw, rev: 0, deleted: 0, own: "" });
    if (!p) continue;
    const i = list.findIndex((x) => x.id === p.id);
    if (i >= 0 && !list[i].deleted && (list[i].updated || 0) >= (p.updated || 0)) continue;
    if (i < 0 && list.filter((x) => !x.deleted).length >= MAX_PROJECTS) break;
    p.updated = p.updated || now;
    p.dirty = true;
    if (i >= 0) {
      p.rev = list[i].rev;
      list[i] = p;
    } else list.push(p);
    added += 1;
    for (const f of raw.files || []) if (f?.encoding !== "base64" && typeof f?.content === "string" && p.files.some((x) => x.name === f.name))
      files.push([p.id, f.name, String(f.content).slice(0, 60_000)]); // prettier-ignore
  }
  return { list, added, files };
}
