// Shared pieces: state, storage, i18n, DOM helpers, icons, formatting, toasts.
import { normalizeChoice, thinks } from "./reflexion-data.js";
import { STRINGS, makeT } from "./i18n.js";
import { publicLabel } from "./model-picker-data.js";
import {
  DEFAULT_PORT,
  isLoopback,
  localBases,
  pairStore,
} from "./local-data.js";
import { ANSWER_STRINGS } from "./answers-i18n.js";

// the answer-content strings (tool labels, math, citations, copy, feedback) join the dictionary at load
for (const [lang, strings] of Object.entries(ANSWER_STRINGS))
  Object.assign(STRINGS[lang], strings);

export const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------------ storage (always optional)

import { browserPrefs, inTab, sessionChats } from "./chat-memory.js";
export const store = {
  get(key) {
    try {
      if (inTab(key)) return sessionChats.get(key) ?? null;
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      if (inTab(key)) {
        if (value == null) sessionChats.delete(key);
        else sessionChats.set(key, value);
        return true;
      }
      if (value === null || value === undefined) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
      return true;
    } catch {
      return false; // private mode or quota: persistence is optional
    }
  },
  json(key, fallback) {
    try {
      const value = JSON.parse(store.get(key) ?? "null");
      return value ?? fallback;
    } catch {
      return fallback;
    }
  },
  keys(prefix) {
    try {
      if (inTab(prefix)) return [...sessionChats.keys()].filter(k => k.startsWith(prefix));
      return Object.keys(localStorage).filter((k) => k.startsWith(prefix));
    } catch {
      return [];
    }
  },
};

const DEFAULT_PREFS = {
  lang: "fr",
  theme: "system",
  thinking: true,
  thinkingV: 2,
  mode: "",
  endpoint: "",
  token: "",
  model: "",
  hostedModel: "", // the selector's choice among the hosted models (model-picker.js), "" = the default
  access: "",
  localBase: "", // Bird local: the loopback origin that answered (127.0.0.1 or localhost)
  welcomed: false,
};

/** First visit (nothing stored): French when any of the browser's languages is French, English otherwise. */
function detectLang() {
  try {
    const list = navigator.languages?.length
      ? navigator.languages
      : [navigator.language || ""];
    return list.some((l) => /^fr/i.test(l || "")) ? "fr" : "en";
  } catch {
    return "fr";
  }
}
const storedPrefs = browserPrefs(store.json("bird.prefs", null));

export const state = {
  prefs: {
    ...DEFAULT_PREFS,
    ...(storedPrefs?.lang ? {} : { lang: detectLang() }),
    ...(storedPrefs || {}),
  },
  health: null,
  convs: [], // index: [{id, title, created, updated, n}]
  conv: null, // the open conversation {id, title, created, updated, turns, attachments}
  view: "chat",
  thinking: true,
  busy: false,
  abort: null,
  online: typeof navigator === "undefined" ? true : navigator.onLine !== false,
  editing: false,
  seq: 0,
  demoNow: false, // « Essayer en mode démo » after a failure: the demo for this visit only, never saved
  modelTrouble: null, // « waking » or « down » after a failed turn on the hosted model, until one succeeds
  stale: "", // the server's newer version, once seen (update.js): the page's code is older than its server
};
if (state.prefs.lang !== "en") state.prefs.lang = "fr";
// Reasoning became the default (v2). Prefs saved before kept the old default (false) without anyone choosing
// it: switch them on once; a choice made in Settings after that is kept.
if (storedPrefs && storedPrefs.thinkingV !== 2) {
  state.prefs.thinking = true;
  state.prefs.thinkingV = 2;
}
state.thinking = !!state.prefs.thinking;
// Mode Réflexion: « auto » or a bird (reflexion-data.js); an older « no reasoning » preference reads as Colibri
state.reflexion = normalizeChoice(
  store.get("bird.reflexion") || (state.prefs.thinking ? "auto" : "colibri"),
);
state.thinking = thinks(state.reflexion);

export const t = makeT(() => state.prefs.lang);
// who wants to know a setting changed (workspace.js: the synced settings follow the person)
export const prefsListeners = new Set();
export const savePrefs = () => {
  const ok = store.set("bird.prefs", JSON.stringify(browserPrefs(state.prefs)));
  for (const fn of prefsListeners) fn();
  return ok;
};
if (storedPrefs && storedPrefs.thinkingV !== 2) savePrefs();
export const resetPrefs = () =>
  (state.prefs = { ...DEFAULT_PREFS, lang: state.prefs.lang, welcomed: true });

const webStorage = (name) => {
  try {
    return globalThis[name] || null;
  } catch {
    return null;
  }
};
/** Bird local's pairing code (sessionStorage; localStorage only with « Se souvenir »). */
export const localPair = pairStore(
  webStorage("sessionStorage"),
  webStorage("localStorage"),
);
/** This page is served by Bird local itself (http://127.0.0.1:8765): it is the local machine already. Known from
 * its health only (a hosted copy may also run on 127.0.0.1 while developing): the code never goes elsewhere. */
export const onLocalOrigin = () =>
  !!state.health?.bird_local &&
  typeof location !== "undefined" &&
  isLoopback(location.hostname);
export const localBase = () => {
  // only one of the two exact loopback origins of the port (a stored or imported value is never trusted as a host)
  const bases = localBases(state.health?.local_bird?.port || DEFAULT_PORT);
  return bases.includes(state.prefs.localBase)
    ? state.prefs.localBase
    : bases[0];
};

/** The mode actually used for requests: the saved choice if this server offers it, else the server default. */
export function activeMode() {
  // Bird local, chosen by the user: it holds even before health answers and even when this tab has no code yet (a
  // new tab, the code kept for one tab only): never a silent fall back to the hosted model, which would send a
  // conversation meant for the user's machine to the host. Without the code, Bird local asks for it (pair_required).
  if (
    state.prefs.mode === "local" &&
    !onLocalOrigin() &&
    state.health?.local_bird !== null
  )
    return "local";
  // no health yet (cold start, slow network): the real model, never the demo; a failed send then says so plainly
  if (!state.health) return "server";
  const modes = state.health.modes || {};
  if (state.demoNow && modes.demo) return "demo";
  const wanted = state.prefs.mode;
  // a deployment with a real model never answers from the demo, whatever an earlier visit stored
  if (wanted === "demo" && modes.server) return "server";
  if (wanted && modes[wanted]) return wanted;
  return state.health.default_mode || (modes.server ? "server" : "demo");
}
export const isDemo = () => activeMode() === "demo";

// A temporarily empty catalogue or a failed command cannot certify an intentional pause.
export function confirmedPause(health = state.health) {
  if (health?.models_paused !== true || health.bird_local || health.model_selection_pending ||
      health.cloud_usage?.unavailable || !health.modes?.server || health.models?.some?.(m => m?.available)) return false;
  return health.model_state === "off" ? health.models_off === true :
    health.model_state === "down" && !health.models_off && health.models?.some?.(m => m?.reason === "down") === true;
}

// Status for the model picker and composer, from the catalogue and last turn.
export function modelState() {
  const mode = activeMode();
  if (mode === "demo" || mode === "local") return "ready";
  if (mode === "user")
    return state.prefs.endpoint ? state.modelTrouble || "ready" : "setup";
  if (state.health?.model_selection_pending) return "down";
  if (state.health?.models_off === true || state.health?.model_state === "off") return "off";
  if (state.modelTrouble) return state.modelTrouble;
  const s = state.health?.model_state;
  return s === "waking" || s === "down" ? s : "ready";
}
// Keep a personal server failure distinct from a hosted pause.
export function downKey(kind) {
  const own = activeMode() === "user";
  return {
    status: own ? "status.own_down" : "status.down",
    pill: own ? "model.state.own_down" : "model.state.asleep",
    menu: own ? "mm.own_down" : "mm.down",
    title: own ? "title.waking" : "title.maintenance",
  }[kind];
}
/** The product name shown to people (the technical name served by the endpoint stays in the details). */
export const modelLabel = () =>
  activeMode() === "local"
    ? "Bird local"
    : modelState() === "off"
      ? "Bird"
      : state.hostedLabel || publicLabel(state.health?.model_label) || "Bird S 4B";
export function activeModel() {
  const mode = activeMode();
  if (mode === "local") return state.localHealth?.model || "Bird local";
  if (mode === "demo") return state.health?.demo_model || "bird-demo";
  if (mode === "user") return state.prefs.model || modelLabel();
  return modelLabel(); // the hosted model's repository stays private (/api/health/full)
}

// ------------------------------------------------------------------ DOM

/** The behaviour of a scroll started from code: smooth, unless the person asked for less motion (an explicit
 * smooth behaviour given in code would override the stylesheet's reduced-motion rule; tests/js/smooth_scroll.test.mjs). */
export const smooth = () =>
  globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(3)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

// Icons are constants defined here, never model output.
const ICONS = {
  web_search: '<circle cx="9" cy="9" r="5.2"/><path d="M13 13l4 4"/>',
  about_bird: '<circle cx="10" cy="10" r="7"/><path d="M10 9.200v4.800M10 6.200v.300"/>',
  lookup_entity:
    '<path d="M10 5.500C8.300 4.300 6 3.800 3.500 4v11c2.500-.200 4.800.300 6.500 1.500 1.700-1.200 4-1.700 6.500-1.500V4c-2.500-.200-4.800.300-6.500 1.500z"/><path d="M10 5.500v11"/>',
  read_page:
    '<circle cx="10" cy="10" r="6.5"/><path d="M3.5 10h13M10 3.5c2 2 2.8 4.2 2.8 6.5S12 14.500 10 16.500C8 14.500 7.200 12.300 7.200 10S8 5.500 10 3.500z"/>',
  // « Inspire-toi de ce site »: an eye over a page (look_at_site)
  look_at_site:
    '<rect x="3" y="3.500" width="14" height="13" rx="1.800"/><path d="M5.500 10.500S7.300 7.500 10 7.500s4.500 3 4.500 3-1.800 3-4.500 3-4.500-3-4.500-3z"/><circle cx="10" cy="10.500" r="1.200"/>',
  read_file:
    '<path d="M5.500 3h6l3.500 3.500V17h-9.500z"/><path d="M11.500 3v3.500H15M8 10.500h4.500M8 13.500h4.500"/>',
  draft_email:
    '<rect x="3" y="5" width="14" height="10.500" rx="1.500"/><path d="M3.500 6.500l6.500 5 6.500-5"/>',
  make_slides:
    '<rect x="3" y="4" width="14" height="9" rx="1.200"/><path d="M10 13v3.500M7 16.500h6"/>',
  // « Résumer »: the text shortening, line after line (not the page of « Document »)
  summarize: '<path d="M4 5.500h12M4 9.500h9M4 13.500h5.500"/>',
  // « Traduire »: one script beside another (a character, then a Latin A)
  translate:
    '<path d="M3 5.500h7.500M6.800 3.500v2M9 5.500c-.600 2.800-2.500 5-5.500 6.300M5 8c1 1.700 2.400 2.900 4.200 3.600M10.500 16.500l3-7.500 3 7.500M11.600 14h3.800"/>',
  make_document:
    '<path d="M5.500 3h6l3.500 3.500V17h-9.500z"/><path d="M8 9h4.500M8 11.500h4.500M8 14h3"/>',
  make_sheet:
    '<rect x="3.500" y="4" width="13" height="12" rx="1.200"/><path d="M3.500 8h13M3.500 12h13M8 4v12"/>',
  dashboard: '<path d="M3 16h14M3 4v12M6 12l3-4 3 2 4-6m-4 0h4v4"/>',
  make_chart:
    '<path d="M3.500 16.500h13"/><path d="M5.500 16.500V10.500M10 16.500V5M14.500 16.500V8.500" stroke-width="2.400"/>',
  edit_chart:
    '<path d="M3.500 16.500h13"/><path d="M5.500 16.500V10.500M10 16.500V5M14.500 16.500V8.500" stroke-width="2.400"/>',
  // « Code » in « + Outils »: a terminal prompt (« Site & mini-app » keeps the </> chevrons)
  terminal:
    '<rect x="3" y="4" width="14" height="12" rx="1.500"/><path d="M6.500 8.500l2.500 2-2.500 2M10.500 13h3"/>',
  // « Compte rendu »: a notepad with a check (« Document » keeps the page with lines)
  minutes:
    '<rect x="4.500" y="4" width="11" height="13" rx="1.500"/><path d="M7.500 2.500v3M12.500 2.500v3M7.500 11.500l1.800 1.800 3.500-3.600"/>',
  run_python:
    '<rect x="4.500" y="3" width="11" height="14" rx="1.500"/><path d="M7.500 6.500h5M7.500 10.500h.01M10 10.500h.01M12.500 10.500h.01M7.500 13.500h.01M10 13.500h.01M12.500 13.500h.01"/>',
  // the console of Bird's remote computer: a prompt in a window
  run_command:
    '<rect x="3" y="4" width="14" height="12" rx="1.500"/><path d="M6.500 8.500l2.500 2-2.500 2M10.500 13h3"/>',
  // a vetted job on the conversation's files (Bird Runner): one page turned into another
  file_job:
    '<path d="M4.500 3.500h4l2 2v4h-6zM11.500 10.500h4v6h-6v-4z"/><path d="M12.500 4.500a3 3 0 0 1 3 3M14.300 6.300l1.200 1.200 1.200-1.200M7.500 15.500a3 3 0 0 1-3-3M5.700 13.700l-1.200-1.200-1.200 1.200"/>',
  tool: '<circle cx="10" cy="10" r="2.200"/><circle cx="10" cy="10" r="6.500"/>',
  find_places:
    '<path d="M10 17s-5-4.600-5-8.600a5 5 0 0 1 10 0C15 12.400 10 17 10 17z"/><circle cx="10" cy="8.400" r="1.800"/>',
  find_company:
    '<rect x="4" y="3.500" width="8" height="13" rx="1"/><path d="M12 8h3.500a.5.5 0 0 1 .5.5v8H12M6.500 6.500h3M6.500 9.500h3M6.500 12.500h3"/>',
  convert_currency: '<path d="M4 7h11l-3-3M16 13H5l3 3"/>',
  get_weather:
    '<path d="M7 16h7.500a3.200 3.200 0 0 0 .300-6.400A4.500 4.500 0 0 0 6.300 9.300 3.400 3.400 0 0 0 7 16z"/><path d="M3 5.500l1.200 1.200M7.500 2.500v1.600M2 9.500h1.600M12 4l-1.100 1.100"/>',
  check_identifier:
    '<rect x="2.500" y="4.500" width="15" height="11" rx="2"/><path d="M5.500 8.500h4M5.500 11.500h2.500M11.500 11l1.500 1.500 2.500-3"/>',
  water_quality: '<path d="M10 2.800c2.700 3.300 5 6.300 5 9a5 5 0 0 1-10 0c0-2.700 2.300-5.700 5-9z"/><path d="M7.600 12.300a2.400 2.400 0 0 0 2.400 2.400"/>',
  energy_now: '<path d="M4 16c0-7 4.500-11.500 12-12 .500 7.500-4 12-11 12"/><path d="M10.800 7.500L8.600 10.600h2.600l-2 3"/>',
  air_quality: '<path d="M3 8h8.500a2.300 2.300 0 1 0-2.300-2.300M3 11.500h12a2.300 2.300 0 1 1-2.300 2.300M3 15h5.500"/>',
  natural_risks: '<path d="M10 3.500l7 12.500H3z"/><path d="M10 8.500v3.500M10 14.200h.01"/>',
  energy_label: '<path d="M3.500 5h6l2 1.500-2 1.500h-6zM3.500 9.500h9l2 1.500-2 1.500h-9zM3.500 14h12l1.500 1.500-1.500 1.500h-12z"/>',
  find_medicine: '<rect x="2.500" y="6.500" width="15" height="7" rx="3.500"/><path d="M10 6.500v7"/>',
  fuel_prices:
    '<path d="M4 16.500v-12a1 1 0 0 1 1-1h5a1 1 0 0 1 1 1v12M3 16.500h9M6 6.500h3v3h-3zM11 9h1.500a1.500 1.500 0 0 1 1.500 1.500v3a1.250 1.250 0 0 0 2.500 0v-6l-2-2"/>',
  find_school:
    '<path d="M2.500 8l7.500-4 7.500 4-7.500 4z"/><path d="M5.500 9.800v3.700c1.200 1 2.700 1.500 4.500 1.500s3.300-.500 4.500-1.500v-3.700M17.500 8v4.500"/>',
  find_demarche:
    '<path d="M5.500 2.500h6.500l3.500 3.500v11.500h-10z"/><path d="M12 2.500V6h3.500M8 9.500h5M8 12.500h3M10.500 15.200l1.100 1.100 2.200-2.400"/>',
  find_recipe:
    '<path d="M4 9.500h12v4a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3z"/><path d="M2.500 9.500h15M8 6.500c0-1 1-1 1-2M12 6.500c0-1 1-1 1-2"/>',
  draw_scene: '<path d="M4 16l1.200-4.200 8.300-8.300 3 3-8.300 8.300z"/><path d="M12 5l3 3M4 16h4"/>',
  make_diagram: '<rect x="7" y="2.500" width="6" height="4" rx="1"/><rect x="2.500" y="13.500" width="6" height="4" rx="1"/><rect x="11.500" y="13.500" width="6" height="4" rx="1"/><path d="M10 6.500v3.500M5.500 13.500V10h9v3.500"/>',
  make_qr: '<rect x="3" y="3" width="5" height="5" rx="0.800"/><rect x="12" y="3" width="5" height="5" rx="0.800"/><rect x="3" y="12" width="5" height="5" rx="0.800"/><path d="M12 12h2v2h-2zM15 15h2v2h-2zM12 16h1M16 12v1"/>',
  get_brief:
    '<circle cx="10" cy="9" r="3"/><path d="M10 2.500v1.500M4.200 4.700l1 1M15.800 4.700l-1 1M2.500 11h2M15.500 11h2M3 15.500h14"/>',
  connect_mcp:
    '<path d="M7 3v4M13 3v4M5 7h10v3a5 5 0 0 1-10 0zM10 15v2.500"/>',
  route_travel:
    '<circle cx="5" cy="15" r="2"/><circle cx="15" cy="5" r="2"/><path d="M6.600 13.700c2.600-1.300.800-4.300 3.400-5.400s2.600-1.700 3.400-2"/>',
  car: '<path d="M4.500 11.500l1.300-3.700A1.600 1.600 0 0 1 7.300 6.800h5.400a1.600 1.600 0 0 1 1.500 1L15.500 11.500"/><rect x="3" y="11.500" width="14" height="3.600" rx="1"/><path d="M5.500 15.100v1.400M14.500 15.100v1.400"/>',
  walk: '<circle cx="11" cy="3.800" r="1.500"/><path d="M10.200 7L7.800 10l.600 3.200M10.200 7l2.400 2.200 2.400.800M10.600 11.200l2 2.400.600 3.400M8.400 13.200l-2.200 3.800"/>',
  bike: '<circle cx="5" cy="13.500" r="3"/><circle cx="15" cy="13.500" r="3"/><path d="M5 13.500L8 7.500h4.500L15 13.500M8 7.500l2.500 6H5M12.500 7.500l-1-2.300H9.500"/>',
  minus: '<path d="M4 10h12"/>',
  swap: '<path d="M6.500 16V4M3.500 7l3-3 3 3M13.500 4v12M10.500 13l3 3 3-3"/>',
  check: '<path d="M4.500 10.500l3.500 3.500 7.500-8"/>',
  cross: '<path d="M5.500 5.500l9 9M14.500 5.500l-9 9"/>',
  ban: '<circle cx="10" cy="10" r="6.500"/><path d="M5.500 14.500l9-9"/>',
  alert:
    '<path d="M10 3.500l7 12.500H3z"/><path d="M10 8.500v3.500M10 14.200h.01"/>',
  shield:
    '<path d="M10 3l6 2.200v4.300c0 3.600-2.400 6.300-6 7.500-3.600-1.200-6-3.900-6-7.500V5.200z"/><path d="M7.500 10l1.800 1.800 3.200-3.600"/>',
  download: '<path d="M10 3.500v9M6 9l4 4 4-4M4 16.500h12"/>',
  upload: '<path d="M10 16.500v-9M6 11l4-4 4 4M4 3.500h12"/>',
  copy: '<rect x="7" y="7" width="9.500" height="9.500" rx="1.500"/><path d="M13 7V5a1.500 1.500 0 0 0-1.500-1.500H5A1.500 1.500 0 0 0 3.500 5v6.500A1.500 1.500 0 0 0 5 13h2"/>',
  markdown:
    '<rect x="2.500" y="5" width="15" height="10" rx="1.500"/><path d="M5.500 12.500v-5l2.200 2.600 2.200-2.600v5M13.800 7.500v5M11.800 10.700l2 2 2-2"/>',
  leaf: '<path d="M4 16c0-6.500 4.200-11 12-12 .2 7.600-3.600 12-9.600 12.400M4 16.600C6 12.500 8.600 10 12 8.200"/>',
  chevron: '<path d="M7.500 5l5 5-5 5"/>',
  expand:
    '<path d="M11.500 3.500H16.500V8.500M8.500 16.500H3.500V11.500M16.500 3.500L11 9M3.500 16.500L9 11"/>',
  split: '<rect x="2.500" y="3.500" width="15" height="13" rx="1.600"/><path d="M11.500 3.500v13"/>',
  down: '<path d="M10 4v12M5 11l5 5 5-5"/>',
  file: '<path d="M5.500 3h6l3.500 3.500V17h-9.500z"/><path d="M11.500 3v3.500H15"/>',
  folder: '<path d="M2.500 6A1.500 1.500 0 0 1 4 4.500h3.300l1.700 2h7a1.500 1.500 0 0 1 1.500 1.500v6.500A1.500 1.500 0 0 1 16 16H4a1.500 1.500 0 0 1-1.500-1.500z"/>',
  retry: '<path d="M4.500 10a5.500 5.500 0 1 0 1.800-4.100M4.500 4v3h3"/>',
  edit: '<path d="M4 16l.600-3.200L13.500 4l2.500 2.500-8.800 8.800z"/><path d="M12 5.500L14.500 8"/>',
  up: '<path d="M6.500 9.500l3-6c1.200.200 1.800 1 1.600 2.200L10.700 8h4.100c1 0 1.700.900 1.500 1.900l-1 4.800c-.200.800-.800 1.300-1.600 1.300H6.500z"/><path d="M6.500 9.500h-3v6.500h3"/>',
  thumbdown:
    '<path d="M13.500 10.500l-3 6c-1.200-.200-1.800-1-1.600-2.200L9.300 12H5.200c-1 0-1.700-.900-1.500-1.900l1-4.800C4.900 4.500 5.500 4 6.300 4h7.200z"/><path d="M13.500 10.500h3V4h-3"/>',
  mail: '<path d="M11 4h5v5M16 4l-7 7"/><path d="M14 11.500V15a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3.500"/>',
  clip: '<path d="M14.500 9.500l-5 5a3 3 0 0 1-4.200-4.200l6-6a2 2 0 0 1 2.800 2.800l-5.800 5.800a1 1 0 0 1-1.400-1.400l5-5"/>',
  plus: '<path d="M10 4v12M4 10h12"/>',
  search: '<circle cx="9" cy="9" r="5.200"/><path d="M13 13l4 4"/>',
  more: '<path d="M5 10h.01M10 10h.01M15 10h.01"/>',
  trash:
    '<path d="M4.500 6h11M8 6V4.200h4V6M6 6l.700 10h6.600L14 6M8.500 9v4.500M11.500 9v4.500"/>',
  gear: '<circle cx="10" cy="10" r="2.400"/><path d="M10 3v2M10 15v2M3 10h2M15 10h2M5.100 5.100l1.400 1.400M13.500 13.500l1.400 1.400M5.100 14.900l1.400-1.400M13.500 6.500l1.400-1.400"/>',
  info: '<circle cx="10" cy="10" r="6.500"/><path d="M10 9.200v4M10 6.600h.01"/>',
  keyboard:
    '<rect x="2.500" y="5.500" width="15" height="9" rx="1.500"/><path d="M5.500 8.500h.01M8.500 8.500h.01M11.500 8.500h.01M14.500 8.500h.01M6.500 11.500h7"/>',
  menu: '<path d="M3.500 6h13M3.500 10h13M3.500 14h13"/>',
  back: '<path d="M11.500 5l-5 5 5 5M7 10h9"/>',
  send: '<path d="M10 16V4.500M5 9.200l5-5 5 5"/>',
  pause: '<path d="M7.500 5v10M12.500 5v10"/>',
  chat: '<path d="M4.500 4.500h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H9l-3.500 2.800V13.500h-1a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z"/>',
  play: '<path d="M7 4.800l8 5.200-8 5.200z"/>',
  stop: '<rect class="fill" x="5.500" y="5.500" width="9" height="9" rx="1.500"/>',
  eye: '<path d="M2.500 10S5.300 5 10 5s7.500 5 7.500 5-2.800 5-7.500 5-7.500-5-7.500-5z"/><circle cx="10" cy="10" r="2.200"/>',
  spark:
    '<path d="M10 3l1.600 4.400L16 9l-4.400 1.600L10 15l-1.600-4.400L4 9l4.400-1.600z"/>',
  image:
    '<rect x="3" y="4" width="14" height="12" rx="1.600"/><circle cx="7.500" cy="8.300" r="1.400"/><path d="M3.500 14.500l4-4 3 3 2.500-2.500 3.500 3.500"/>',
  find_images:
    '<rect x="3" y="4" width="14" height="12" rx="1.600"/><circle cx="7.500" cy="8.300" r="1.400"/><path d="M3.500 14.500l4-4 3 3 2.500-2.500 3.500 3.500"/>',
  read_image:
    '<rect x="3" y="4" width="14" height="12" rx="1.600"/><circle cx="7.500" cy="8.300" r="1.400"/><path d="M3.500 14.500l4-4 3 3 2.500-2.500 3.500 3.500"/>',
  camera:
    '<path d="M3 7.2c0-.9.7-1.6 1.6-1.6h2l1.2-1.800h4.400l1.200 1.800h2c.900 0 1.600.700 1.600 1.600v7.200c0 .900-.700 1.600-1.600 1.600H4.600c-.900 0-1.600-.700-1.600-1.600z"/><circle cx="10" cy="10.600" r="3"/>',
  word: '<path d="M5.500 3h6l3.500 3.500V17h-9.500z"/><path d="M11.500 3v3.500H15M7.500 9.500l1 4 1.500-3 1.500 3 1-4"/>',
  phone:
    '<rect x="6" y="2.500" width="8" height="15" rx="1.600"/><path d="M9 15h2"/>',
  tablet:
    '<rect x="3.500" y="3" width="13" height="14" rx="1.600"/><path d="M9 14.500h2"/>',
  monitor:
    '<rect x="2.500" y="3.500" width="15" height="10" rx="1.400"/><path d="M7 17h6M10 13.500V17"/>',
  calendar: '<rect x="3.5" y="4.5" width="13" height="12" rx="2"/><path d="M3.5 8.500h13M7 3v3M13 3v3"/>',
  moon: '<path d="M16 11.600A6.600 6.600 0 0 1 8.400 4a6.600 6.600 0 1 0 7.600 7.600z"/>',
  code: '<path d="M7.500 6L3.500 10l4 4M12.500 6l4 4-4 4"/>',
  tools: '<path d="M10 4v12M4 10h12"/><circle cx="10" cy="10" r="7.200"/>',
  // the answers' menu (answer-menu.js): keep a request, quote a passage, branch, shorter / more detailed
  star: '<path d="M10 3.200l2.050 4.300 4.700.600-3.450 3.250.880 4.650L10 13.700l-4.180 2.300.880-4.650L3.250 8.100l4.700-.600z"/>',
  quote:
    '<path d="M8.500 6.500C6 7.200 4.500 8.900 4.500 11.300V14h4v-4H6.300c.200-1.300 1.100-2.200 2.600-2.700zM15.500 6.500c-2.500.700-4 2.400-4 4.800V14h4v-4h-2.200c.200-1.300 1.100-2.200 2.600-2.700z"/>',
  branch: '<circle cx="6" cy="4.800" r="1.800"/><circle cx="6" cy="15.200" r="1.800"/><circle cx="14.500" cy="8" r="1.800"/><path d="M6 6.600v6.800M14.500 9.800c0 2.600-2.200 3.400-5 3.700L6.900 13.900"/>',
  shorter: '<path d="M4 6h12M4 10h8M4 14h4"/>',
  longer: '<path d="M4 5h12M4 8.500h12M4 12h12M4 15.500h7"/>',
};

export function icon(name, cls = "") {
  const wrap = document.createElement("span");
  wrap.innerHTML = `<svg class="icon ${cls}" viewBox="0 0 20 20" aria-hidden="true" focusable="false">${ICONS[name] || ICONS.tool}</svg>`;
  return wrap.firstChild;
}

export function button(cls, iconName, label, onclick, extra = {}) {
  const iconOnly = cls.includes("btn-icon");
  return h(
    "button",
    {
      class: `btn ${cls}`,
      type: "button",
      onclick,
      "aria-label": iconOnly ? label : null,
      title: iconOnly ? label : null,
      ...extra,
    },
    iconName && icon(iconName),
    !iconOnly && h("span", { class: "btn-label", text: label }),
  );
}

// ------------------------------------------------------------------ formatting

// Intl formatters are costly to build (≈ 0.3 ms each at 4x CPU): one per language and options, reused (a sidebar of
// 300 conversations built 300 of them on every redraw, audit 4)
const fmtCache = new Map();
function cached(Kind, options) {
  const loc = state.prefs.lang === "en" ? "en-GB" : "fr-FR";
  const key = `${Kind.name}|${loc}|${JSON.stringify(options || {})}`;
  let f = fmtCache.get(key);
  if (!f) {
    f = new Kind(loc, options);
    if (fmtCache.size > 200) fmtCache.clear();
    fmtCache.set(key, f);
  }
  return f;
}
const nf = (options) => cached(Intl.NumberFormat, options);
export const fmtInt = (n) => nf({ maximumFractionDigits: 0 }).format(n || 0);
/** « 4,2 s » under a minute; « 4 min 32 s » past it (a long team run read « 272,4 s »). */
export const fmtSeconds = (s) => {
  const whole = Math.round(Number(s) || 0);
  if (whole >= 60) return `${Math.floor(whole / 60)} min ${String(whole % 60).padStart(2, "0")} ${t("unit.s")}`;
  return `${nf({ minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(s || 0)} ${t("unit.s")}`;
};
export const fmtSig = (v) => nf({ maximumSignificantDigits: 3 }).format(v);
/** A running timer's text (« 4 s », « 1 min 05 »), blank in its first second; turns.js tick() refreshes it. */
export const elapsed = (since) => {
  const s = Math.max(0, Math.round((Date.now() - Number(since)) / 1000));
  return s < 1
    ? ""
    : s < 60
      ? `${s} s`
      : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")}`;
};

export function fmtBytes(bytes) {
  if (!bytes) return `0 ${t("unit.kb")}`;
  if (bytes < 1000) return `${fmtInt(bytes)} ${t("unit.b")}`;
  if (bytes < 1e6)
    return `${nf({ maximumFractionDigits: bytes < 1e4 ? 1 : 0 }).format(bytes / 1000)} ${t("unit.kb")}`;
  return `${nf({ maximumFractionDigits: 1 }).format(bytes / 1e6)} ${t("unit.mb")}`;
}

export const hasEnergy = (u) =>
  !!u &&
  typeof u.energy_wh === "number" &&
  (u.energy_kind === "measured" || u.energy_kind === "estimated");
// readable at every size, never "0 Wh": 1,3 Wh · 0,25 Wh · 0,012 Wh · 0,4 mWh · < 0,01 mWh
export function fmtEnergy(wh, kind) {
  const pre = kind === "estimated" ? "≈ " : "";
  const v = Math.max(0, Number(wh) || 0);
  const two = nf({ maximumSignificantDigits: 2 });
  if (v >= 1) return `${pre}${fmtSig(v)} Wh`;
  if (v >= 0.001) return `${pre}${two.format(v)} Wh`;
  if (v >= 0.00001) return `${pre}${two.format(v * 1000)} mWh`;
  return `< ${nf({ maximumFractionDigits: 2 }).format(0.01)} mWh`;
}
/** A decimal in the interface's language (« 1,2 » in French, "1.2" in English). */
export const fmtNum = (v, digits = 1) => nf({ maximumFractionDigits: digits }).format(Number(v) || 0);
export const fmtCo2 = (g) => `≈ ${fmtSig(g)} g CO₂e`;
// Studio labels come from the server as plain text.
export const extraToolLabels = new Map();
// Display aliases keep the original Atelier events intact.
const atelierLabels = new Map([
  ["run_shell_command", "run_command"], ["edit", "edit_file"], ["notebook_edit", "edit_file"],
  ["glob", "grep_search"], ["read_many_files", "read_file"], ["zoom_image", "read_image"],
  ["tool_search", "search_tools"], ["mcp__bird__calculate", "calculate"],
  ["mcp__bird__get_statistics", "get_statistics"], ["mcp__bird__lookup_entity", "lookup_entity"],
  ["make_deck", "make_slides"], ["mcp__bird__make_deck", "make_slides"],
  ["make_word", "make_document"], ["mcp__bird__make_word", "make_document"],
  ["make_excel", "make_sheet"], ["mcp__bird__make_excel", "make_sheet"],
]);
const displayTool = (tool) =>
  atelierLabels.get(tool) || (typeof tool === "string" && tool.startsWith("mcp__connectors__") ? "connect_mcp" : tool);
export const stepTool = (step) =>
  step?.tool === "lookup_entity" && step?.info?.first_party ? "about_bird" : displayTool(step?.tool);
export const toolLabel = (tool) => {
  const key = `tool.${displayTool(tool)}`;
  const label = t(key);
  return label === key ? extraToolLabels.get(tool) || (state.stale && newTool(tool)) || t("tool.unknown") : label;
};
// Only stale clients fall back to words derived from a new tool id.
export function newTool(id) {
  const s = String(id || "");
  if (!/^[a-z][a-z0-9_]{1,47}$/.test(s)) return "";
  const words = s.replace(/_+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
export function fmtDate(ts) {
  try {
    return cached(Intl.DateTimeFormat, { dateStyle: "medium", timeStyle: "short" }).format(new Date(ts));
  } catch {
    return "";
  }
}

// ------------------------------------------------------------------ feedback to the user

// Texts announced within the same 30 ms (a lane finishing, the version kept, the checker done: one SSE chunk) are
// read as one sentence: the last one no longer wipes the others before the screen reader reads them.
let said = "";
let sayTimer = 0;
export function announce(text) {
  const live = $("live");
  text = String(text || "").trim();
  if (!text) return;
  if (sayTimer) {
    said = /[.…!?:]$/.test(said) ? `${said} ${text}` : `${said}. ${text}`;
    return;
  }
  said = text;
  live.textContent = "";
  sayTimer = window.setTimeout(() => {
    live.textContent = said;
    sayTimer = 0;
  }, 30);
}

/** A short message. `action` ({label, run}) adds one button (e.g. "Annuler"); `ms` overrides how long it stays. */
/** A short message over the page. `key`: one toast per key, a new one replaces the one before (the network's
 * « Hors ligne » gives way to « De nouveau en ligne », C4). */
export function toast(text, kind = "info", { action, ms, key } = {}) {
  const host = $("toasts");
  // a phone puts the toast just above the message box (app.css): its height now (a note, a typed line, the keyboard)
  const form = document.getElementById("composer");
  const top = form?.getBoundingClientRect?.().top;
  if (top > 0 && globalThis.innerHeight > top) host.style?.setProperty?.("--dock-h", `${Math.round(innerHeight - top)}px`);
  for (const old of [...host.children])
    if ((old.dataset.text === text && !old.classList.contains("toast-out")) || (key && old.dataset.key === key))
      old.remove(); // the same message once; a keyed one replaces the one before
  const el = h(
    "div",
    {
      class: `toast toast-${kind}${action ? " has-action" : ""}`,
      role: kind === "error" ? "alert" : "status",
      "data-text": text,
      "data-key": key || null,
    },
    icon(kind === "error" ? "alert" : kind === "ok" ? "check" : "info"),
    h("span", { text }),
  );
  const close = () => {
    el.classList.add("toast-out");
    window.setTimeout(() => el.remove(), 250);
  };
  if (action)
    el.append(
      h("button", {
        class: "toast-action",
        type: "button",
        text: action.label,
        onclick: () => {
          close();
          action.run();
        },
      }),
    );
  host.append(el);
  // a phone keeps one toast (they sit under the top bar there, never over the last answer)
  const keep = globalThis.matchMedia?.("(max-width: 640px)").matches ? 1 : 3;
  while (host.children.length > keep) host.firstChild.remove();
  window.setTimeout(close, ms || (kind === "error" ? 6000 : 2600));
  return el;
}

/** The button that copied shows a check for 1.5 s and a screen reader hears `said` (the answer's own Copier does
 * the same): no toast for a copy whose button is right under the finger. */
export function markCopied(button, said) {
  if (!button?.isConnected) return;
  if (!button._resting) button._resting = { kids: [...button.childNodes], label: button.getAttribute("aria-label") };
  button.classList.add("is-copied");
  button.replaceChildren(icon("check"));
  button.setAttribute("aria-label", said);
  announce(said);
  clearTimeout(button._copiedTimer);
  button._copiedTimer = setTimeout(() => {
    const { kids, label } = button._resting;
    button.classList.remove("is-copied");
    button.replaceChildren(...kids);
    if (label === null) button.removeAttribute("aria-label");
    else button.setAttribute("aria-label", label);
    button._resting = null;
  }, 1500);
}

/** Copy plain text; « Copié » only when the copy worked, else a way to do it by hand. Returns whether it worked.
 * `button`: the copy button itself, which shows the check (markCopied) in place of the toast. */
export async function copyText(text, message, { button = null } = {}) {
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const area = h("textarea", {
      class: "sr-only",
      "aria-hidden": "true",
      tabindex: "-1",
    });
    area.value = text;
    document.body.append(area);
    area.select();
    try {
      ok = document.execCommand("copy") === true;
    } catch {
      ok = false;
    }
    area.remove();
  }
  if (ok && button) markCopied(button, message || t("toast.copied"));
  else if (ok) toast(message || t("toast.copied"), "ok");
  else toast(t("toast.copy.failed"), "error");
  return ok;
}

/** Offer bytes as a download through a Blob URL (no server round trip, nothing leaves the browser). */
export function download(name, mime, data) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = h("a", {
    href: url,
    download: name,
    class: "sr-only",
    tabindex: "-1",
  });
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export const uid = (prefix) =>
  `${prefix}${Date.now().toString(36)}${(state.seq++).toString(36)}${Math.random().toString(36).slice(2, 6)}`;

// ---------------------------------------------------------------- the selection a turn carries (workbook)
export const A1_RANGE = /^[A-Z]{1,3}\d{1,7}(:[A-Z]{1,3}\d{1,7})?$/;

/** The selection a turn carries for the workbook `name`: {selection: {sheet, range, ranges?, soft?}} or {}. From the
 * chip of the workbook's Bird panel (`scope`: the request is about these cells), or what was selected in the open
 * sheet when the message was typed with no chip (`sel`, sent `soft`: used only when the words point at it, « la
 * sélection », « ces cellules », « ici »). */
export function selectionOf(user, name) {
  // A photo edit can replay a saved turn while a sheet is open beside the chat.
  if (user?.scope?.kind === "photo") return {};
  const sc = [user?.scope, user?.sel].find((x) => x && x.name === name && typeof x.range === "string" && A1_RANGE.test(x.range));
  if (!sc || typeof sc.sheet !== "string" || !sc.sheet || sc.sheet.length > 64) return {};
  const ranges = Array.isArray(sc.ranges) ? sc.ranges.filter((r) => typeof r === "string" && A1_RANGE.test(r)).slice(0, 10) : [];
  return { selection: { sheet: sc.sheet, range: sc.range, ...(ranges.length > 1 ? { ranges } : {}),
    ...(sc === user.sel ? { soft: true } : {}) } }; // prettier-ignore
} // prettier-ignore
