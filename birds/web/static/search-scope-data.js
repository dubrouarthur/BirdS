// Search sources and speed (« + Outils » › Recherche), pure part: what the person chose for Bird's web searches. The
// model still decides whether to search; this is only a hint the server checks again (birds/harness/tools/scope.py)
// and applies inside web_search. Kept in this browser (localStorage « bird.searchScope »). Tested in
// tests/js/search-scope.test.mjs.

export const SOURCES = ["web", "public", "academic"];
export const DEPTHS = ["fast", "deep"];
export const DEFAULT = Object.freeze({ sources: "web", depth: "fast" });
const KEY = "bird.searchScope";

/** A scope from anything stored or sent: unknown values fall back to the default. */
export function normalize(raw) {
  let v = raw;
  if (typeof v === "string") {
    try {
      v = JSON.parse(v);
    } catch {
      v = null;
    }
  }
  return {
    sources: SOURCES.includes(v?.sources) ? v.sources : DEFAULT.sources,
    depth: DEPTHS.includes(v?.depth) ? v.depth : DEFAULT.depth,
  };
}

export const isDefault = (s) => s.sources === DEFAULT.sources && s.depth === DEFAULT.depth;

/** The person's choice, from `store` ({get(key)}). */
export function load(store) {
  try {
    return normalize(store?.get(KEY));
  } catch {
    return { ...DEFAULT };
  }
}

/** Keep the choice (the default is not stored: nothing to remember). */
export function save(store, scope) {
  const s = normalize(scope);
  try {
    store?.set(KEY, isDefault(s) ? null : JSON.stringify(s));
  } catch {
    /* storage off: the choice holds for this page only */
  }
  return s;
}

/** The request field of /api/chat: none for the default (requests stay as they were). */
export function payload(scope) {
  const s = normalize(scope);
  return isDefault(s) ? {} : { search: s };
}

/** A short label: « Sources publiques · Approfondi ». `t` translates the ss.* keys. */
export function label(scope, t) {
  const s = normalize(scope);
  return `${t(`ss.src.${s.sources}`)} · ${t(`ss.depth.${s.depth}`)}`;
}
