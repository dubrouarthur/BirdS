// The message queue while Bird answers (docs/UX.md § File d'attente), pure part (no DOM): the messages written
// while an answer is being written wait in `conv.queue` ([{id, text, at}]), in order, and go one by one once the
// answer ends well. Stop, an error or a question Bird asks back (approval, plan card) pause the queue: the person
// decides (« Reprendre »). Nothing here calls the model. Tested in tests/js/queue.test.mjs.

export const MAX_QUEUE = 5; // a calm list above the message box, never a backlog
export const MAX_TEXT = 24000; // the message box's own limit (index.html maxlength)

let seq = 0;
const newId = () => `q${Date.now().toString(36)}${(seq++).toString(36)}`;

/** The queue of a conversation, cleaned (a stored one may be anything): [{id, text, at}]. */
export function queueOf(conv) {
  const raw = Array.isArray(conv?.queue) ? conv.queue : [];
  return raw
    .filter((q) => q && typeof q.text === "string" && q.text.trim() && typeof q.id === "string")
    .slice(0, MAX_QUEUE);
}

/** Add `text` at the end. Returns the item, or null (empty text, or the queue is full). */
export function enqueue(conv, text) {
  const clean = String(text ?? "").trim().slice(0, MAX_TEXT);
  if (!conv || !clean) return null;
  const list = queueOf(conv);
  if (list.length >= MAX_QUEUE) return null;
  const item = { id: newId(), text: clean, at: Date.now() };
  conv.queue = [...list, item];
  return item;
}

/** Take the item `id` out. Returns it, or null. */
export function remove(conv, id) {
  const list = queueOf(conv);
  const item = list.find((q) => q.id === id) || null;
  if (item) setList(conv, list.filter((q) => q.id !== id));
  return item;
}

/** Replace the text of `id` (an empty text removes it). Returns true when something changed. */
export function edit(conv, id, text) {
  const list = queueOf(conv);
  const item = list.find((q) => q.id === id);
  if (!item) return false;
  const clean = String(text ?? "").trim().slice(0, MAX_TEXT);
  if (!clean) return !!remove(conv, id);
  if (clean === item.text) return false;
  setList(conv, list.map((q) => (q.id === id ? { ...q, text: clean } : q)));
  return true;
}

/** The first item, without taking it out (it leaves the queue only once its message is really sent). */
export function peek(conv) {
  return queueOf(conv)[0] || null;
}

/** Empty the queue. */
export function clear(conv) {
  if (conv) delete conv.queue;
  if (conv) delete conv.queuePaused;
}

function setList(conv, list) {
  if (list.length) conv.queue = list;
  else clear(conv);
}

/** What the end of a turn does with the queue: "send" the next message (the answer ended well), "pause" (Stop, an
 *  error, a question Bird asks back: the person decides), "wait" (a long task's next slice follows), or "none". */
export function afterTurn(conv, status) {
  if (!queueOf(conv).length) return "none";
  if (status === "slice") return "wait"; // a long task goes on with its next slice: the queue waits for its end
  if (conv.queuePaused) return "pause";
  return status === "done" ? "send" : "pause";
}
