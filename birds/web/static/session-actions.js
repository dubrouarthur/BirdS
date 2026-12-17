// Loaded when Session opens. Credentials and the network policy stay with the selected project.
import { $, state, store, toast } from "./core.js";
import { sheet } from "./lazy.js";
import * as D from "./session-panel-data.js";

function localConnectors() {
  try {
    const list = JSON.parse(localStorage.getItem("bird.connectors") || "[]");
    return (Array.isArray(list) ? list : []).map((c) => ({ id: c?.id, name: c?.label, state: c?.sealed || c?.auth === "none" ? "connected" : "signin" }));
  } catch {
    return [];
  }
}

export async function loadConnectors(ui) {
  const local = localConnectors();
  const account = store.json("bird.connectors.account", null);
  if (!(Number(account?.n) > 0)) return void (ui.connectors = local);
  if (Date.now() - ui.connectorsAt < 60_000) return;
  const started = ui.connectorsAt = Date.now();
  try {
    const r = await fetch("/api/connectors", { headers: ui.headers() });
    const got = r.ok ? await r.json() : null;
    if (ui.connectorsAt !== started) return;
    if (got?.storage === "account" && Array.isArray(got.connectors))
      ui.connectors = got.connectors.map((c) => ({ id: c?.id, name: c?.label || c?.name, state: c?.needs_auth || c?.expired ? "signin" : "connected" }));
    else ui.connectors = local;
  } catch {
    if (ui.connectorsAt === started) ui.connectors = local;
  }
}

// Reuse the real repository chooser. Merely opening the settings never creates a project.
function chooseProject(ui, close, T) {
  const picker = $("rp-button"), menu = $("rp-menu"), conv = state.conv;
  if (!ui.snap?.environment?.can_configure_project || !picker || picker.hidden || !menu)
    return toast(T("offline"));
  ui.autoFor = conv?.id || "";
  close({quiet:true});
  const observer = new MutationObserver(() => {
    if (!menu.hidden) return;
    observer.disconnect();
    if (conv !== state.conv || !D.projectOf({repo:conv?.repo})) return;
    document.dispatchEvent(new CustomEvent("bird:project-environment", {detail:{configure:true}}));
  });
  observer.observe(menu, {attributes:true, attributeFilter:["hidden"]});
  if (menu.hidden) picker.click();
}

export async function manageWeb({ ui, panel, body, project, snapshotKey, draw, close, T }, { terminal, setup }, trigger) {
  if (setup) return chooseProject(ui, close, T);
  const selected = project();
  const key = snapshotKey(state.conv, selected);
  if (!selected || ui.snapFor !== key || ui.webDialog?.open || ui.loadingWeb === key) return;
  const current = () => ui.snapFor === key && key === snapshotKey(state.conv, project());
  ui.loadingWeb = key;
  const [settings] = await Promise.all([import("./env-settings.js"), sheet("env-settings.css", 1200)]).catch(() => []);
  const extra = settings && current() && ui.open && ui.snap?.environment?.package_access != null
    ? await settings.environment(selected.id, ui.headers) : null;
  if (ui.loadingWeb === key) ui.loadingWeb = null;
  const policy = D.networkPolicy(extra?.data || ui.snap?.environment);
  if (!current() || !ui.open || ui.webDialog?.open || !policy) return;
  if (!settings) return toast(T("offline"));
  const dialog = settings.openEnvSettings({ panel, project: selected, policy, terminal, T, extra, headers: ui.headers, current,
    saved(next) {
      if (!current() || !ui.snap?.environment) return;
      // Discard any state request started before the save. Only the server's acknowledgement updates the panel.
      ++ui.asked;
      ui.snap.environment = { ...ui.snap.environment, public_web: next.mode ? next : null,
        package_access: next.packages, etag: null };
      ui.snapState = "ok";
      draw();
      toast(T("web.saved"), "ok");
    },
  });
  ui.webDialog = dialog;
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (ui.webDialog !== dialog) return;
    ui.webDialog = null;
    if (current() && ui.open) (trigger || body.querySelector('[data-key="env-web"]'))?.focus({ preventScroll: true });
  }, { once: true });
}

// The original array index survives filtered-out cards and duplicate download names.
function outputCard(el, o) {
  if (o.type === "mail") return el.querySelector(".email-card");
  const name = state.conv.turns.find(t => t.id === o.turn)?.files?.[o.index]?.name;
  if (!name) return null;
  const matches = el.querySelectorAll('.file-card[data-file-index="'+CSS.escape(String(o.index))+'"],.widget-image[data-file="'+CSS.escape(name)+'"]');
  return matches.length === 1 ? matches[0] : null;
}

export function openOutput(o, mode, close) {
  if (mode() !== "rail") close();
  const card = o.aid && document.querySelector(`[data-act="cv-open-${CSS.escape(o.aid)}"]`);
  if (card) return void card.click(); // the canvas's own card opens it (canvas.js)
  const el = o.turn && document.querySelector(`[data-turn="${CSS.escape(String(o.turn))}"]`);
  if (el) {
    const file = outputCard(el, o);
    if (!file && $("btn-deliverables")) return $("btn-deliverables").click();
    const edit = file?.querySelector('[data-act="open-office"],[data-act="open-workbook"]');
    if (edit) return edit.click();
    const target = file || el;
    target._reveal?.(); // a picture in a carousel (image-set.js): its slide first
    target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    target.querySelector("button, a")?.focus({ preventScroll: true });
  } else $("btn-deliverables")?.click(); // an old exchange not drawn yet: the list that knows how to reach it
}
