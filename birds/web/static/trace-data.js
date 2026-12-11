// The turn's trace (« Réflexion »), without the DOM (tests/js/trace-data.test.mjs): the reasonings of a turn placed
// among its steps, in the order they happened (search → pages read → thinking → code run → answer). The server says
// where each reasoning sits (« thought » event: {at, content, seconds, tokens}, birds/harness/agent.py
// Hooks.on_thought): before the step numbered ``at``. ``tokens``: the share of the step's counted tokens spent
// reasoning (agent.think_tokens), the same figures the Consumption panel sums as « dont réflexion ». Every word comes from the stream; nothing here is written by the page.

export const THOUGHT_KEEP = 6000; // characters of one reasoning kept on the turn (the server already cuts there)
export const MAX_THOUGHTS = 40; // reasonings kept on one turn (a long agent run: its last ones)

const str = (v) => (typeof v === "string" ? v : "");

/** One « thought » event into the turn; false when it says nothing usable (an older or a broken event). */
export function addThought(turn, event) {
  if (!turn || !event || event.type !== "thought") return false;
  const text = str(event.content).trim();
  const at = Number(event.at);
  if (!text || !Number.isInteger(at) || at < 0) return false;
  const seconds = Number(event.seconds);
  const tokens = typeof event.tokens === "number" ? event.tokens : 0; // a number from the server, nothing else
  const item = { at, text: text.slice(0, THOUGHT_KEEP), s: Number.isFinite(seconds) && seconds > 0 ? Math.round(seconds * 10) / 10 : 0 };
  if (Number.isInteger(tokens) && tokens > 0) item.n = tokens; // an older server says none: the line shows seconds only
  turn.thoughts = [...(Array.isArray(turn.thoughts) ? turn.thoughts : []), item].slice(-MAX_THOUGHTS);
  return true;
}

/** The thoughts a stored turn holds, cleaned (a turn saved by an older page has none). */
export function thoughtsOf(turn) {
  const list = Array.isArray(turn?.thoughts) ? turn.thoughts : [];
  return list.filter((x) => x && typeof x.text === "string" && x.text.trim() && Number.isInteger(x.at) && x.at >= 0);
}

/** The steps the turn's own trace shows (a team's steps sit in their lanes). */
const ownSteps = (turn) => (Array.isArray(turn?.steps) ? turn.steps : []).filter((s) => s && !s.agent);

/**
 * The trace is worth showing: at least one reasoning AND at least one step of the turn's own (a pure reasoning keeps
 * its one « Réflexion » block, a turn with no reasoning keeps its steps' timeline).
 */
export function traced(turn) {
  return thoughtsOf(turn).length > 0 && ownSteps(turn).length > 0;
}

/**
 * The trace's segments, in order: `{thought}` and `{steps: [...]}` (consecutive steps with no reasoning between them,
 * grouped later as the timeline groups them). A thought goes before the first step whose index is ``at`` or more;
 * the ones after the last step (the reasoning that wrote the answer) close the list.
 */
export function traceSegments(steps, thoughts) {
  const list = (Array.isArray(steps) ? steps : []).filter(Boolean);
  const pending = [...(Array.isArray(thoughts) ? thoughts : [])].sort((a, b) => a.at - b.at);
  const out = [];
  let run = [];
  for (const step of list) {
    const index = Number(step.index);
    while (pending.length && pending[0].at <= index) {
      if (run.length) out.push({ steps: run }), (run = []);
      out.push({ thought: pending.shift() });
    }
    run.push(step);
  }
  if (run.length) out.push({ steps: run });
  for (const thought of pending) out.push({ thought });
  return out;
}

/** The first words of a reasoning, as its row's title: its first sentence, cut at a word (≤ max characters). */
export function thoughtHead(text, max = 90) {
  const flat = str(text)
    .replace(/```[\s\S]*?(?:```|$)/g, " ")
    .replace(/^\s*(?:[-*•–]|#{1,6}|\d+[.)])\s+/gm, "")
    .replace(/[*_`]{1,3}/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const sentence = (flat.match(/^.+?[.!?…](?=\s|$)/) || [flat])[0];
  if (sentence.length <= max) return sentence;
  const cut = sentence.slice(0, max);
  const at = cut.lastIndexOf(" ");
  return `${(at > max / 2 ? cut.slice(0, at) : cut).replace(/[\s,;:.]+$/, "")}…`;
}

/** The tokens a reasoning took (« Réflexion · 4 s · 310 jetons »), 0 when the server did not say. */
export const thoughtTokens = (thought) => (Number.isInteger(thought?.n) && thought.n > 0 ? thought.n : 0);

/** The tokens of all the turn's reasonings: the total the Consumption panel shows as « dont réflexion ». */
export function thinkingTokens(turn) {
  return thoughtsOf(turn).reduce((sum, x) => sum + thoughtTokens(x), 0);
}

/** The whole time spent reasoning in the trace (seconds, one decimal), 0 when none was said. */
export function thinkingSeconds(turn) {
  return Math.round(thoughtsOf(turn).reduce((sum, x) => sum + (Number(x.s) || 0), 0) * 10) / 10;
}
