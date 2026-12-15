// While Bird is still working on a turn (docs/UX.md « Pendant que Bird travaille »): the pure rules behind the one
// activity line. No DOM and no i18n here (keys and variables only), so node can test them:
//   groupSteps       the steps as the reader should see them (searches of one burst folded into one row, an
//                    internal refusal as a quiet note, never a red « échec »);
//   activityNow      what Bird is doing NOW, from the stream's events only (nothing is invented);
//   activitySummary  the folded line once the answer writes (« A réfléchi 12 s · 3 recherches · 2 sources »);
//   slowKey          the truthful line of a long wait;
//   planProgress     the checklist's compact progress and its current item.

/** Seconds before the elapsed time shows, and before the « still working » lines do. */
export const TIME_AFTER_S = 8;
export const SLOW_AFTER_S = 20;
export const SLOWER_AFTER_S = 60;

const FILE_TOOLS = /^make_(slides|document|sheet)$/;

/**
 * An internal refusal: the harness turned the model's call down (a tool not offered for this request, arguments it
 * could not fix) and the model went on. The person can do nothing about it: never a red row. The server says so
 * (`info.internal`, birds/web/backends.py); a genuine failure of a provider carries a code and stays visible.
 */
export function isInternal(step) {
  return (
    !!step &&
    step.status === "error" &&
    !!(step.info?.internal || step.internal) &&
    !FILE_TOOLS.test(step.tool || "")
  );
}

/** A failure the person should know about (a page that did not answer, a search engine down), in calm words. */
export function isFailure(step) {
  return !!step && step.status === "error" && !isInternal(step);
}

/** Steps that fold together when they follow each other. */
export function stepKind(step) {
  if (step?.tool === "web_search") return "search";
  if (step?.tool === "read_page") return "read";
  return "";
}

const groupStatus = (steps) =>
  steps.some((s) => s.status === "running")
    ? "running"
    : steps.some((s) => s.status === "done")
      ? "done"
      : steps.every((s) => s.status === "empty")
        ? "empty"
        : steps[steps.length - 1].status;

/**
 * The steps in the order they ran, as rows: `{ kind, steps, status }` (one step, or the consecutive searches / page
 * readings of one burst) and `{ quiet: true, tool, n }` for internal refusals (same tool in a row: one line). A
 * refusal between two searches does not split them: « 5 recherches », not 2 + 3.
 */
export function groupSteps(steps) {
  const rows = [];
  let open = null; // the foldable group still growing
  for (const step of steps || []) {
    if (!step || step.agent) continue;
    if (isInternal(step)) {
      const last = rows[rows.length - 1];
      if (last?.quiet && last.tool === step.tool) last.n += 1;
      else rows.push({ quiet: true, tool: step.tool, n: 1 });
      continue; // `open` stays: the next search joins the same group
    }
    const kind = stepKind(step);
    const flagged = (step.flags || []).includes("possible_injection");
    if (kind && open && open.kind === kind && !flagged) {
      open.steps.push(step);
      open.status = groupStatus(open.steps);
      continue;
    }
    const row = { kind, steps: [step], status: step.status };
    rows.push(row);
    open = kind && !flagged ? row : null; // a suspicious page keeps its own row, with its warning
  }
  return rows;
}

const str = (v) => (typeof v === "string" ? v.trim() : "");

export function hostOf(url) {
  try {
    const u = new URL(str(url));
    return /^https?:$/.test(u.protocol) ? u.host.replace(/^www\./, "") : "";
  } catch {
    return "";
  }
}

/** What a step is about, in the person's words: the query, the site, the file's title. */
export function stepTarget(step) {
  const a =
    step?.arguments && typeof step.arguments === "object" ? step.arguments : {};
  if (step?.tool === "draft_email")
    return [Array.isArray(a.to) ? a.to.join(", ") : str(a.to), str(a.subject)]
      .filter(Boolean)
      .join(" — ");
  if (str(a.url)) return hostOf(a.url) || str(a.url);
  return (
    str(a.query) ||
    str(a.path) ||
    str(a.title) ||
    str(a.subject) ||
    str(a.name) ||
    ""
  );
}

// a thumbnail Bird's server made of the page (Bird Browser): a JPEG in base64, never an address to load
const THUMB = /^data:image\/jpeg;base64,([A-Za-z0-9+/]{16,}={0,2})$/;
const THUMB_MAX = 90_000; // characters of base64 (about 66 KB once decoded)

/**
 * A page read in Bird's browser (birds/harness/tools/web.py `info.browser`): `{ site, url, title, thumb, consent }`
 * with `thumb` the base64 of the JPEG (or ""), `url` only an http(s) address; null for any other step.
 */
export function browserRead(step) {
  const b = step?.tool === "read_page" && step?.info?.browser;
  if (!b || typeof b !== "object") return null;
  const url = hostOf(b.url) ? str(b.url) : "";
  const m = typeof b.thumb === "string" && b.thumb.length <= THUMB_MAX ? THUMB.exec(b.thumb) : null;
  return {
    site: str(b.site) || hostOf(url),
    url,
    title: str(b.title).slice(0, 150),
    thumb: m ? m[1] : "",
    consent: b.consent === "refused",
  };
}

/** The turn's draft is being re-read (delta_reset « check »): it stays on screen, named « Premier jet ». */
export const reviewing = (turn) => !!turn?.redraft;

/**
 * What Bird is doing now. `{ state, key, vars, tool, ctx }`: `key`/`vars` for the line, `ctx` a list of
 * `{ key, vars }` for the quiet line under it (« 3ᵉ recherche », « nouvel essai · plus précis », « À compléter : … »).
 * States: waking | compacting | confirm | tool | review | results | thinking | starting | writing (the answer streams: no line,
 * the folded summary takes its place).
 */
export function activityNow(turn) {
  if (turn?.status === "running" && turn.live?.state === "compacting")
    return { state: "compacting", key: "live.compacting", vars: {}, tool: "", ctx: [] };
  const steps = (turn?.steps || []).filter((s) => !s.agent);
  const running = steps.filter((s) => s.status === "running");
  const review = reviewing(turn);
  const missing = (turn?.checking?.missing || [])
    .filter((m) => typeof m === "string" && m)
    .slice(0, 4);
  const ctx = [];
  if (turn?.live?.state === "waking")
    return {
      state: "waking",
      key: "live.waking",
      vars: {},
      tool: "",
      ctx: [{ key: "live.waking.sub", vars: {} }],
    };
  if (running.length) {
    const step = running[running.length - 1];
    const kind = stepKind(step);
    const what = stepTarget(step);
    if (kind === "search") {
      const n = steps.filter(
        (s) => stepKind(s) === "search" && !isInternal(s),
      ).length;
      // while a draft is re-read, what matters is what was missing (« À compléter : 2021 · 2020 »)
      if (review && missing.length) ctx.push({ key: "live.checking.missing", vars: { items: missing.join(" · ") } });
      else if (n > 1) ctx.push({ key: "act.nth.search", vars: { n } });
      if (step.info?.ladder)
        ctx.push({
          key: `step.ladder.${step.info.ladder}`,
          vars: {},
          fallback: "step.ladder",
        });
      const more = review ? ".more" : "";
      return {
        state: "tool",
        tool: step.tool,
        key: what ? `act.search${more}` : `act.search${more}.bare`,
        vars: { what },
        ctx,
      };
    }
    if (kind === "read") {
      if (running.filter((s) => stepKind(s) === "read").length > 1)
        return {
          state: "tool",
          tool: step.tool,
          key: "act.read.many",
          vars: { n: running.filter((s) => stepKind(s) === "read").length },
          ctx,
        };
      if (step.info?.ladder)
        ctx.push({
          key: `step.ladder.${step.info.ladder}`,
          vars: {},
          fallback: "step.ladder",
        });
      return {
        state: "tool",
        tool: step.tool,
        key: what ? "act.read" : "act.read.bare",
        vars: { what },
        ctx,
      };
    }
    // any other tool: its own sentence (« Bird prépare les diapositives »), with what it is about
    return {
      state: "tool",
      tool: step.tool,
      key: "",
      vars: { what },
      ctx,
      step,
    };
  }
  if (review) {
    // a full draft went back once: the line says what Bird does about it, and what was missing
    if (missing.length)
      ctx.push({
        key: "live.checking.missing",
        vars: { items: missing.join(" · ") },
      });
    const after = steps.length > (turn.checking?.steps ?? steps.length); // a complementary search just ended
    return {
      state: "review",
      tool: "",
      key: after
        ? "act.review.after"
        : turn.checking?.action === "search"
          ? "act.review.search"
          : "act.review",
      vars: {},
      ctx,
    };
  }
  if (turn?.text)
    return { state: "writing", tool: "", key: "live.writing", vars: {}, ctx };
  if (steps.some((s) => s.status === "done"))
    return { state: "results", tool: "", key: "live.reading", vars: {}, ctx };
  if (turn?.flight?.level)
    return {
      state: "thinking",
      tool: "",
      key: "rf.flying",
      vars: { level: turn.flight.level },
      ctx,
    };
  if (turn?.thinking || str(turn?.reasoning))
    return { state: "thinking", tool: "", key: "act.thinking", vars: {}, ctx };
  return { state: "starting", tool: "", key: "live.starting", vars: {}, ctx };
}

/** The line of a long wait, by what is still running: said after 20 s, with the way out after 60 s. */
export function slowKey(seconds, state) {
  if (!(seconds >= SLOW_AFTER_S) || state === "waking" || state === "compacting" || state === "writing")
    return "";
  const kind =
    state === "tool" ? "tool" : state === "review" ? "review" : "think";
  return seconds < SLOWER_AFTER_S ? `act.slow.${kind}` : "act.slower";
}

/** The elapsed time is not a stopwatch on every answer: shown once the wait is felt. */
export const showsTime = (seconds, state) =>
  state === "waking" || seconds >= TIME_AFTER_S;

/**
 * The folded line: what the turn did so far, counted from its steps. Parts `{ key, vars }` in reading order:
 * the time thought before the answer began, the searches, the pages read, the other tools by name, the sources of
 * the answer (once it is here: never guessed while it writes), the steps that did not come through.
 */
export function activitySummary(turn) {
  const steps = (turn?.steps || []).filter((s) => !s.agent && !isInternal(s));
  const parts = [];
  const thought = Math.round(Number(turn?.thought_s) || 0);
  if (thought >= 1)
    parts.push({ key: `act.sum.${beforeAnswer(turn)}`, vars: { s: thought } });
  const count = (kind) =>
    steps.filter((s) => stepKind(s) === kind && s.status !== "error").length;
  const searches = count("search");
  const reads = count("read");
  if (searches)
    parts.push({
      key: searches === 1 ? "act.sum.search.one" : "act.sum.search.many",
      vars: { n: searches },
    });
  if (reads)
    parts.push({
      key: reads === 1 ? "act.sum.read.one" : "act.sum.read.many",
      vars: { n: reads },
    });
  const others = [];
  for (const s of steps)
    if (!stepKind(s) && s.status !== "error" && !others.includes(s.tool))
      others.push(s.tool);
  for (const tool of others.slice(0, 3))
    parts.push({ key: "act.sum.tool", vars: { tool } });
  const sources = Array.isArray(turn?.answer?.sources)
    ? turn.answer.sources.length
    : 0;
  if (sources)
    parts.push({
      key: sources === 1 ? "act.sum.source.one" : "act.sum.source.many",
      vars: { n: sources },
    });
  const failed = steps.filter(isFailure).length;
  if (failed)
    parts.push({
      key: failed === 1 ? "act.sum.failed.one" : "act.sum.failed.many",
      vars: { n: failed },
    });
  return parts;
}

/**
 * The honest word for the time before the answer began (`thought_s`, the server's wake-up left out): « thought »
 * only when Bird did nothing but reason (a reasoning was read, no tool ran, no draft was sent back); « worked » as
 * soon as that time also holds searches, pages, other tools or a first draft (`worked`, kept by app.js).
 */
export function beforeAnswer(turn) {
  const tools = (turn?.steps || []).some((s) => !s.agent);
  return !tools && !turn?.worked && !turn?.redraft && str(turn?.reasoning)
    ? "thought"
    : "worked";
}

/** Characters of the live reasoning kept in memory while it is written (its tail is all the line shows). */
export const LIVE_KEEP = 4000;

/**
 * The reasoning while it is written (`reasoning_live` events): `{start: true}` begins a new one (a new generation:
 * the live text starts over), `{content}` adds a few whole words. The text is transient (`turn.thinkingLive`): never
 * saved, dropped by endThinking once the whole reasoning, the answer, an error or Stop arrives. True when it changed.
 */
export function applyThinkEvent(turn, event) {
  if (!turn || !event || event.type !== "reasoning_live") return false;
  if (event.start) {
    const had = !!turn.thinkingLive;
    turn.thinkingLive = "";
    return had;
  }
  const piece = typeof event.content === "string" ? event.content : "";
  if (!piece) return false;
  turn.thinkingLive = `${turn.thinkingLive || ""}${piece}`.slice(-LIVE_KEEP);
  return true;
}

/**
 * The activity line, opened on a reasoning being written, folds by itself when the answer starts streaming: the
 * reader reads the answer, the reasoning is one click away (« Réflexion · 4 s · 310 jetons »). Opened again while
 * the answer writes, it stays open. Kimi Code's ThinkingBlock closes the same way (MoonshotAI, MIT); no code taken.
 */
export function foldsOnAnswer(before, now) {
  return before === "thinking" && now === "writing";
}

/** The live reasoning is over (the whole one is in, the answer came, the turn failed or was stopped). */
export function endThinking(turn) {
  if (turn) delete turn.thinkingLive;
}

/**
 * The freshest thoughts of a reasoning that is still being written, as plain words: no tags (an unfinished one
 * neither), no bullets' marks, no code; the TAIL of the text, cut at a word, « … » in front when something came
 * before. The line shows its last two lines (CSS).
 */
export function thinkingTail(text, max = 280) {
  const flat = String(text || "")
    .replace(/```[\s\S]*?(?:```|$)/g, " ")
    .replace(/<\/?[a-z_|][^>\n]{0,40}>/gi, " ")
    .replace(/<\/?[a-z_|][^>\n]{0,40}$/i, " ") // a tag cut by the stream: « <thi »
    .replace(/^\s*(?:[-*•–]|#{1,6}|\d+[.)])\s+/gm, "")
    .replace(/[*_`]{1,3}/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (flat.length <= max) return flat;
  const cut = flat.slice(-max);
  const at = cut.indexOf(" ");
  return `…${(at >= 0 && at < 40 ? cut.slice(at + 1) : cut).trim()}`;
}

/** There is something to fold and to open again: steps, or a reasoning to read. A quick answer has neither. */
export function hasWork(turn) {
  return (turn?.steps || []).some((s) => !s.agent) || !!str(turn?.reasoning);
}

/** The last thoughts as a short plain summary: no tags, no bullets' marks, no code fences; the tail when long. */
export function reasoningPeek(text, max = 320) {
  const flat = String(text || "")
    .replace(/<\/?[a-z_|][^>\n]{0,40}>/gi, " ") // « <think> », « <|channel|> »: scaffolding, never shown
    .replace(/```[\s\S]*?```/g, " ")
    .split(/\n{2,}/)
    .map((p) =>
      p
        .replace(/^\s*(?:[-*•–]|#{1,6}|\d+[.)])\s+/gm, "")
        .replace(/[*_`]{1,3}/g, "")
        .replace(/\s+/g, " ")
        .trim(),
    )
    .filter(Boolean);
  const last = flat[flat.length - 1] || "";
  if (last.length <= max) return last;
  const cut = last.slice(0, max);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), max - 40)).trim()}…`;
}

/** The checklist's compact progress: « 2 / 3 », and the item in hand (running, or else the next one to do). */
export function planProgress(plan, running) {
  const items = Array.isArray(plan?.items) ? plan.items : [];
  const done = items.filter((i) => i.status === "done").length;
  let current = items.findIndex((i) => i.status === "running");
  if (current < 0 && running)
    current = items.findIndex((i) => i.status === "todo");
  return {
    done,
    total: items.length,
    current: running ? current : -1,
    // `busy` goes with `current`: a turn that no longer runs (a slice between two segments, the end) with an item
    // left « running » gave {current: -1, busy: true}, and plan.js read `plan.items[-1].label`: the page threw
    // and the turn stayed busy for good (live 11/12/2026: the 3D game at 185 s, and « Fais une présentation sur
    // la tour Eiffel », 400 s with no answer drawn, docs/measures/chat-ux-2026-12-11.md)
    busy: !!running && current >= 0 && items[current].status === "running",
  };
}
