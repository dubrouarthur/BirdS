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

// The displayed route applies to this draft only. Editing, restoring or syncing it requires a fresh decision.
const displayedRoute = new WeakMap();

/** Add `text` at the end. Returns the item, or null (empty text, or the queue is full). */
export function enqueue(conv, text, displayedModel = "") {
  const clean = String(text ?? "").trim().slice(0, MAX_TEXT);
  if (!conv || !clean) return null;
  const list = queueOf(conv);
  if (list.length >= MAX_QUEUE) return null;
  const item = { id: newId(), text: clean, at: Date.now() };
  if (displayedModel) displayedRoute.set(item, displayedModel);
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
export function afterTurn(conv, status, unfinished = false, route = "") {
  const first = peek(conv);
  if (!first) return "none";
  if (status === "slice") return "wait"; // a long task goes on with its next slice: the queue waits for its end
  if (conv.queuePaused || unfinished || (route && displayedRoute.get(first) !== route)) return "pause";
  return status === "done" ? "send" : "pause";
}

// ------------------------------------------------------------------ steering a running code task

// While the code work loop runs (an agent writing, testing, fixing), a queued message can go to the agent now
// (« Envoyer maintenant à l'agent »): the server's inbox for that turn hands it to the model between two steps, as
// the person's message (birds/canvas/work.py Steering). The turn keeps `turn.steers` ([{id, text, status}]):
// "sent" (in the inbox), "pending" (no inbox right now: it rides with the next segment), "seen" (the agent read it).
// What the agent never read when the turn ends goes back to the head of the queue: nothing the person wrote is lost.

export const MAX_STEER = 8; // the server's own cap per turn (work.py STEER_MAX)

/** The messages sent to the running agent of `turn`, cleaned: [{id, text, status}]. */
export function steersOf(turn) {
  const raw = Array.isArray(turn?.steers) ? turn.steers : [];
  return raw
    .filter((s) => s && typeof s.id === "string" && typeof s.text === "string" && s.text.trim())
    .slice(0, MAX_STEER);
}

/** True when `turn` can take a message now: its work loop announced an inbox, and the cap is not reached. */
export function canSteer(turn) {
  return !!turn?.steerRun && steersOf(turn).length < MAX_STEER;
}

/** Record `item` ({id, text}) as sent to the agent, with `status` ("sent" or "pending"). Returns the entry or null. */
export function addSteer(turn, item, status = "sent") {
  if (!turn || !item?.id || !String(item.text ?? "").trim()) return null;
  const list = steersOf(turn);
  if (list.length >= MAX_STEER) return null;
  const entry = { id: item.id, text: String(item.text).slice(0, MAX_TEXT), status: status === "pending" ? "pending" : "sent" };
  turn.steers = [...list.filter((s) => s.id !== item.id), entry];
  return entry;
}

/** Forget the message `id` of `turn` (declined under the usage policy): never carried, never queued again. */
export function dropSteer(turn, id) {
  const rest = steersOf(turn).filter((s) => s.id !== id);
  if (rest.length) turn.steers = rest;
  else delete turn.steers;
}

/** The agent read these ids (event work_steer_seen). Returns how many changed. */
export function markSeen(turn, ids) {
  const set = new Set(Array.isArray(ids) ? ids : []);
  let n = 0;
  turn.steers = steersOf(turn).map((s) => {
    if (!set.has(s.id) || s.status === "seen") return s;
    n += 1;
    return { ...s, status: "seen" };
  });
  return n;
}

/** The messages to carry with the next segment of the loop (unread: an inbox that closed, or none yet). */
export function carrySteers(turn) {
  return steersOf(turn)
    .filter((s) => s.status !== "seen")
    .map((s) => ({ id: s.id, text: s.text }));
}

/** The end of `turn` (not a next segment): its unread messages go back to the head of the queue of `conv`, in
 *  order, as far as the queue has room. Returns how many went back. */
export function requeueUnseen(conv, turn) {
  const unseen = steersOf(turn).filter((s) => s.status !== "seen");
  if (!conv || !unseen.length) return 0;
  const list = queueOf(conv);
  const going = unseen.slice(0, Math.max(0, MAX_QUEUE - list.length));
  const gone = new Set(going.map((s) => s.id));
  const rest = steersOf(turn).filter((s) => !gone.has(s.id));
  if (rest.length) turn.steers = rest;
  else delete turn.steers;
  if (going.length) conv.queue = [...going.map((s) => ({ id: newId(), text: s.text, at: Date.now() })), ...list];
  return going.length;
}
