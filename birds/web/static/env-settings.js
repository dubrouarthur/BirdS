import { h, icon } from "./core.js";
import { sheet } from "./lazy.js";
import { webHosts, networkPolicy } from "./session-panel-data.js";

const url = "/api/session/environment";

// The project's VM controls. Older servers only expose public-web: undefined. A slow or failed answer is not that:
// ``{failed: true}``, so the caller says so instead of opening fewer settings than the VM has.
export async function environment(project, headers) {
  try {
    const r = await fetch(url, { method: "POST", headers: headers(), signal: AbortSignal.timeout(15000),
      body: JSON.stringify({ project }) });
    if (r.status === 404) return;
    if (!r.ok) return { failed: true };
    const data = await r.json();
    if (!data?.revision || !networkPolicy(data)) return;
    const [{ mount }] = await Promise.all([import("./env-cloud.js"), sheet("env-cloud.css", 1200)]);
    return { data, mount };
  } catch { return { failed: true }; }
}

// ``dialog``: the one already open on the click (Session), filled here; otherwise a new one in ``panel``.
export function openEnvSettings({ dialog: open, panel, project, policy, terminal, T, extra, headers, current, saved }) {
  const max = policy.max_hosts;
  let enabled = !!policy.mode && policy.mode !== "off";
  const packages = h("input", { type: "checkbox", checked: policy.packages === true });
  const dialog = open || h("dialog");
  dialog.className = "modal sp-web-modal";
  dialog.setAttribute("aria-labelledby", "sp-web-title");
  dialog.setAttribute("aria-describedby", "sp-web-scope");
  const toggle = h("button", { class: "switch", type: "button", role: "switch", "aria-checked": String(enabled),
    "aria-labelledby": "sp-web-title", "aria-controls": "sp-web-options" },
    h("span", { class: "switch-track", "aria-hidden": "true" }, h("span", { class: "switch-thumb" })));
  const error = h("p", { class: "sp-web-error", id: "sp-web-error", role: "alert", hidden: true });
  const input = h("textarea", { class: "sp-web-input", id: "sp-web-hosts", rows: "3", maxlength: max * 260,
    spellcheck: "false", autocapitalize: "none", autocomplete: "off", dir: "ltr",
    "aria-describedby": "sp-web-example sp-web-error", placeholder: "docs.python.org\nfr.wikipedia.org" });
  input.value = policy.hosts.join("\n");
  const list = h("div", { class: "sp-web-domains", hidden: policy.mode !== "hosts" },
    h("label", { for: input.id, text: T("web.domains") }), input,
    h("p", { id: "sp-web-example", text: T("web.example", { n: max }) }));
  const options = h("fieldset", { class: "sp-web-options", id: "sp-web-options", hidden: !enabled },
    h("legend", { class: "sr-only", text: T("web.group") }),
    ["ask", "auto", "hosts"].map((mode) =>
      h("label", { class: "sp-web-option" },
        h("input", { type: "radio", name: "mode", value: mode, checked: mode === (enabled ? policy.mode : "ask") }),
        h("span", {}, h("strong", { text: T(mode === "hosts" ? "web.hosts.title" : "web." + mode) }),
          h("span", { text: T("web." + mode + ".detail") })))), list);
  const off = h("p", { hidden: enabled, text: T("web.off.detail") });
  const submit = h("button", { class: "btn btn-primary", type: "submit", text: T("web.save") });
  const cancel = h("button", { class: "btn btn-quiet", type: "button", text: T("web.cancel"), onclick: () => dialog.close() });
  const form = h("form", { class: "modal-body" },
    h("header", {}, h("p", { class: "sp-web-project" }, icon("folder"),
      [project.github || project.name, project.branch].filter(Boolean).join(" · ")),
      h("div", { class: "modal-head" }, h("h2", { id: "sp-web-title", text: T(policy.mode ? "web.title" : "env.net.packages") }), policy.mode && toggle),
      h("p", { id: "sp-web-scope", text: T("web.scope") })),
    options, policy.mode && off,
    h("p", { class: "sp-web-terminal" }, icon("terminal"), T("web.terminal"), h("span", { text: terminal })),
    policy.packages != null && h("label", { class: "sp-web-option" }, packages,
      h("span", {}, h("strong", { text: T("web.packages") }), h("span", { text: T("web.packages.detail") }))),
    error,
    h("footer", { class: "sp-web-actions" }, cancel, submit));
  const cloud = extra?.mount({ dialog, form, error, data: extra.data, T });
  function displayError(code) {
    error.hidden = !code;
    error.textContent = code ? T("web." + code, { n: max }) : "";
    const invalid = code && code !== "error" && !list.hidden;
    input.setAttribute("aria-invalid", String(!!invalid));
    if (invalid) {
      if (cloud) input.closest("details").open = true;
      input.focus();
    }
  }
  function busy(value) {
    submit.disabled = cancel.disabled = toggle.disabled = options.disabled = packages.disabled = value;
    if (cloud) cloud.body.inert = submit.disabled = value || cloud.conflict;
    submit.textContent = T(value ? "web.saving" : "web.save");
  }
  toggle.addEventListener("click", () => {
    enabled = !enabled;
    toggle.setAttribute("aria-checked", String(enabled));
    options.hidden = !enabled;
    off.hidden = enabled;
    displayError();
  });
  options.addEventListener("change", () => {
    list.hidden = form.elements.mode.value !== "hosts";
    displayError();
  });
  input.addEventListener("input", () => displayError());
  dialog.addEventListener("cancel", (e) => { if (cancel.disabled) e.preventDefault(); });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (submit.disabled || !current()) return;
    const mode = enabled ? form.elements.mode.value : "off";
    const parsed = mode === "hosts" ? webHosts(input.value, max) : { hosts: [] };
    if (parsed.error) return displayError(parsed.error);
    const change = policy.packages != null && packages.checked !== policy.packages;
    const web = policy.mode && ((!cloud && !change) || mode !== policy.mode || parsed.hosts.join() !== policy.hosts.join());
    displayError();
    const patch = cloud?.changes();
    if (cloud && !patch) return;
    if (!web && !change && Object.keys(patch || {}).length < 2) return dialog.close();
    busy(true);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const r = await fetch(cloud ? url : "/api/session/public-web", {
        method: "POST", headers: headers(), signal: controller.signal,
        redirect: "error", body: JSON.stringify({ project: project.id, ...patch, ...(web && { mode, hosts: parsed.hosts }),
          ...(change && { packages: packages.checked }) }),
      });
      const result = await r.json();
      if (!current() || !dialog.open) return;
      if (cloud && !cloud.confirm(r, result, patch)) return;
      const next = r.ok && networkPolicy(result);
      if (!next || (change && next.packages !== packages.checked) || (web && (next.mode !== mode ||
          next.hosts.length !== parsed.hosts.length || next.hosts.some(host => !parsed.hosts.includes(host))))) {
        return displayError(mode === "hosts" && result.detail?.code === "invalid_web_policy" ? "invalid" : "error");
      }
      dialog.close();
      saved(next);
    } catch {
      if (current()) displayError("error");
    } finally {
      clearTimeout(timeout);
      busy(false);
      if (!error.hidden && !list.hidden && input.getAttribute("aria-invalid") === "true") input.focus();
      // Still open, the save failed: the focus its disabled state dropped to <body> goes back to « Enregistrer », or to
      // « Annuler » when a conflict keeps it off (env-cloud.js: close and reopen).
      else if (dialog.open && !dialog.contains(document.activeElement)) (submit.disabled ? cancel : submit).focus({ preventScroll: true });
    }
  });
  if (open) return open.replaceChildren(form), open;
  dialog.append(form);
  panel.append(dialog);
  dialog.showModal();
  return dialog;
}
