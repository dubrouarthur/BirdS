// « Lien de partage », pure logic (node tests: tests/js/share.test.mjs); share.js draws the chat's side, share-page.js
// the public page. The server keeps the allowlist (birds/web/share.py): what the page sends is the conversation as it
// is shown (the versions picked, never the others), and the snapshot it gets back is what the link will show.

export const EXPIRY = ["1d", "7d", "30d", "never"];
export const DEFAULT_EXPIRY = "7d";
export const RESUME_PARAM = "partage"; // /?partage=<id>: « Reprendre dans Bird » from a shared page
const ID = /^[A-Za-z0-9_-]{22}$/;

/** Why this conversation cannot be shared here, or "" when it can. ctx: {available, signedIn, secure, busy}. */
export function blocked(conv, ctx = {}) {
  if (!conv || !(conv.turns || []).some((t) => t?.role === "assistant" && t.answer)) return "empty";
  if (conv.temp) return "temporary";
  if (ctx.secure || conv.secure) return "secure";
  if (!ctx.available) return "off";
  if (ctx.busy) return "busy";
  if (!ctx.signedIn) return "signin";
  return "";
}

/** Is the « Partager » button shown in the top bar? Only on a conversation with an answer, where sharing exists. */
export function buttonShown(conv, ctx = {}) {
  if (!ctx.available || ctx.secure || ctx.view !== "chat") return false;
  return !!conv && !conv.temp && (conv.turns || []).some((t) => t?.role === "assistant" && t.answer);
}

/** The conversation as sent to the server: its shown turns, the device-only parts left out at once (a file's bytes,
 * a thumbnail, the UI state, the alternative versions). The server filters again: this only keeps the request small. */
export function payloadOf(conv) {
  const turns = (conv?.turns || [])
    .filter((t) => t && (t.role === "user" || t.role === "assistant"))
    .map((t) => {
      if (t.role === "user")
        return {
          role: "user",
          id: t.id,
          content: String(t.content ?? ""),
          attachments: (t.attachments || []).map((a) => ({ name: typeof a === "string" ? a : a?.name || "" })),
          images: (t.images || []).map(() => ({})),
          ...(t.hidden ? { hidden: true } : {}),
        };
      const { ui, alts, steps, reasoning, files, live, crew, studio, feedback, ...rest } = t;
      return { ...rest, files: (files || []).map((f) => ({ name: f?.name || "" })) };
    });
  return {
    id: String(conv?.id || ""),
    title: String(conv?.title || ""),
    turns,
    ...(conv?.temp ? { temp: true } : {}),
    ...(conv?.secure ? { secure: true } : {}),
  };
}

/** A new conversation of the visitor from a shared snapshot (« Reprendre dans Bird »): their own, on their device;
 * the exchanges are the snapshot's as they were shown, the next message is theirs. */
export function fromSnapshot(snap, shareId, newId, now = Date.now()) {
  const turns = (snap?.turns || [])
    .filter((t) => t && (t.role === "user" || t.role === "assistant"))
    .map((t, i) =>
      t.role === "user"
        ? { role: "user", id: `s${i}${t.id ? `-${String(t.id).slice(0, 40)}` : ""}`, content: String(t.content ?? ""), attachments: [], images: [] }
        : {
            role: "assistant",
            id: `s${i}${t.id ? `-${String(t.id).slice(0, 40)}` : ""}`,
            status: "done",
            steps: [],
            files: [],
            answer: { content: "", ...(t.answer || {}) },
            ...(t.usage ? { usage: { ...t.usage, model: "bird" } } : {}),
            shared: true,
            counted: true, // the energy was spent by the person who shared, never added to the visitor's footprint
          },
    );
  return {
    id: newId,
    title: String(snap?.title || "").slice(0, 200),
    created: now,
    updated: now,
    ...(snap?.lang === "fr" || snap?.lang === "en" ? { lang: snap.lang } : {}),
    turns,
    attachments: [],
    from_share: { id: shareId, at: now },
  };
}

/** The shared link's id in a « Reprendre dans Bird » address, or "". */
export function resumeId(search) {
  const id = new URLSearchParams(search || "").get(RESUME_PARAM) || "";
  return ID.test(id) ? id : "";
}

/** The lines « Ce qui n'est pas partagé », from the server's report: [key, n] pairs, in a fixed order. */
export function excludedLines(report) {
  const ex = report?.excluded || {};
  return ["attachments", "images", "file_cards", "personal_cards", "files", "canvas", "drafts", "unanswered", "too_large"]
    .filter((k) => ex[k] > 0)
    .map((k) => [k, ex[k]]);
}

/** The personal data found, [kind, n] pairs (e-mail, phone, IBAN, card). */
export function foundLines(report) {
  const f = report?.found || {};
  return ["email", "phone", "iban", "card"].filter((k) => f[k] > 0).map((k) => [k, f[k]]);
}

/** A short date in the reader's language. */
export function fmtDay(iso, lang = "fr") {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(lang === "en" ? "en-GB" : "fr-FR", { day: "numeric", month: "long", year: "numeric" });
}

/** « expire dans 3 jours », « expiré », « sans expiration » as a key and its number. */
export function expiryState(iso, now = Date.now()) {
  if (!iso) return ["never", 0];
  const left = new Date(iso).getTime() - now;
  if (!(left > 0)) return ["gone", 0];
  const days = Math.ceil(left / 86_400_000);
  return days <= 1 ? ["today", 1] : ["days", days];
}

/** The energy of the whole shared conversation (sum of the receipts), or null when none was measured. */
export function totalEnergy(turns) {
  let wh = 0;
  let n = 0;
  let estimated = false;
  for (const t of turns || []) {
    const u = t?.usage;
    if (u && typeof u.energy_wh === "number" && u.energy_wh >= 0) {
      wh += u.energy_wh;
      n += 1;
      if (u.energy_kind === "estimated") estimated = true;
    }
  }
  return n ? { wh, n, kind: estimated ? "estimated" : "measured" } : null;
}
