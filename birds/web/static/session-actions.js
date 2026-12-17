// Loaded when Session opens. Credentials and the network policy stay with the selected project.
import { $, h, icon, state, store, toast } from "./core.js";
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

// « Paramètres de la sandbox »: the dialog opens on the click (focus inside, Escape closes, focus back on the trigger),
// says what it waits for, then holds the project's VM controls or, without a project, the account's private VM (the
// same block as Réglages › Sandbox). A failure says so and offers « Réessayer »: never a click without an answer.
export function openSettings(ctx, trigger) {
  const { ui, panel, chip, T } = ctx;
  if (ui.webDialog?.open) return void focusIn(ui.webDialog);
  // The chat by its id: the newer copy another tab or device swaps in (app.js otherTabSoon, workspace reopen) is the
  // same chat, and its dialog keeps working. Another chat closes the dialog (session-panel.js changed()).
  const chat = state.conv?.id, key = trigger?.dataset.key;
  const x = h("button", { class: "btn btn-quiet btn-icon", type: "button", "aria-label": T("web.close"),
    onclick: () => dialog.close() }, icon("cross"));
  const head = h("div", { class: "modal-head" }, h("h2", { id: "sbx-title", text: T("web.manage") }), x);
  const box = h("div", { class: "modal-body sbx-body" }, head);
  const dialog = h("dialog", { class: "modal sbx-dialog", "aria-labelledby": "sbx-title" }, box);
  const alive = () => ui.webDialog === dialog && dialog.open && state.conv?.id === chat;
  // Below the title only: the focused × stays where it is. True when the focus was on what goes (« Réessayer »).
  const fill = (...nodes) => {
    const lost = !head.contains(document.activeElement);
    while (head.nextSibling) head.nextSibling.remove();
    box.append(...nodes);
    return lost;
  };
  const status = (text, retry) => {
    const line = h("p", { class: "sbx-status", role: retry ? "alert" : "status", tabindex: "-1" },
      retry ? icon("alert") : icon("retry", "sp-spin"), h("span", { text }));
    const again = retry && h("button", { class: "btn btn-outline", type: "button", text: T("retry"), onclick: retry });
    // « Réessayer » pressed: the focus goes to the waiting line, then to the next « Réessayer », never to <body>
    if (fill(line, again || "")) (again || line).focus({ preventScroll: true });
    dialog.setAttribute("aria-busy", String(!retry));
  };
  // « Réessayer » reads the snapshot again and waits for it: what opens is what the VM has now (another plan, say),
  // never the earlier answer's settings closed by the new one a moment later.
  const start = (loading) => run(loading).catch(() => alive() && failed());
  const failed = () => status(T("web.unavailable"), () => start(ctx.load(true)));
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (ui.webDialog !== dialog) return;
    ui.webDialog = null;
    const back = [trigger, key && panel.querySelector('[data-key="' + CSS.escape(key) + '"]'), chip]
      .find((el) => el?.isConnected && el.getClientRects().length);
    back?.focus({ preventScroll: true });
  }, { once: true });
  ui.webDialog = dialog;
  (panel.hidden ? document.body : panel).append(dialog); // a closed panel would hide it
  dialog.showModal();
  x.focus();

  async function run(loading) {
    status(T("web.opening"));
    await loading;
    if (!alive()) return;
    let target = ctx.target();
    for (let i = 0; target.kind === "wait" && i < 3; i++) {
      await ctx.load();
      if (!alive()) return;
      target = ctx.target();
    }
    if (target.kind === "project") return projectSettings(target.row);
    if (target.kind === "account") return accountSettings();
    failed();
  }

  async function projectSettings(row) {
    const selected = ctx.project();
    const snap = ctx.snapshotKey(state.conv, selected);
    // The key holds the chat's id, its project and the model route: a newer copy of the same chat is still the same.
    const same = () => ui.snapFor === snap && snap === ctx.snapshotKey(state.conv, ctx.project());
    const current = () => alive() && same();
    // The project or the route changed during the wait (another tab or device): read the snapshot again (the request
    // waited for, never a loop) and open what the chat has now, instead of a dialog left on « Ouverture… ».
    const reread = () => alive() && run(ctx.load());
    const [settings] = await Promise.all([import("./env-settings.js"), sheet("env-settings.css", 1200)]).catch(() => []);
    if (!current()) return reread();
    if (!settings) return failed();
    const extra = ui.snap?.environment?.package_access != null ? await settings.environment(selected.id, ui.headers) : null;
    if (!current()) return reread();
    if (extra?.failed) return failed();
    const policy = D.networkPolicy(extra?.data || ui.snap?.environment);
    if (!policy) return accountSettings();
    dialog.dataset.target = "project";
    dialog.removeAttribute("aria-busy");
    settings.openEnvSettings({ dialog, project: selected, policy, terminal: row?.terminal, T, extra, headers: ui.headers, current,
      saved(next) {
        if (!same() || !ui.snap?.environment) return; // called once the dialog has closed
        // Discard any state request started before the save. Only the server's acknowledgement updates the panel.
        ++ui.asked;
        ui.snap.environment = { ...ui.snap.environment, public_web: next.mode ? next : null,
          package_access: next.packages, etag: null };
        ui.snapState = "ok";
        ctx.draw();
        toast(T("web.saved"), "ok");
      },
    });
    focusIn(dialog);
  }

  async function accountSettings() {
    const [cloud, account] = await Promise.all([import("./cloud-center.js"), import("./account.js")]).catch(() => []);
    if (!alive()) return;
    if (!cloud) return failed();
    dialog.dataset.target = "account";
    dialog.removeAttribute("aria-busy");
    const root = h("div", { class: "sbx-account" });
    if (fill(root)) focusIn(dialog); // after « Réessayer »: the waiting line it had is gone
    await cloud.mount(root, { headers: ui.headers, visible: alive, email: account.accountEmail(),
      signIn: () => { dialog.close(); account.openPanel(); } });
  }

  start();
  return dialog;
}

// The first control of the form when it replaces the waiting line (showModal only focuses on opening).
function focusIn(dialog) {
  if (dialog.contains(document.activeElement) && document.activeElement !== dialog) return;
  dialog.querySelector(".modal-head .btn-icon, button, input, textarea, select, summary")?.focus({ preventScroll: true });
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
