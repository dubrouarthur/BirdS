// Only the person can change the next Workshop task's public page access. The terminal has a separate policy.
// Keep the dialog outside the panel's redrawn list so background task ticks never clear an edit.
import { h } from "./core.js";
import { webHosts, webPolicy } from "./session-panel-data.js";

export function openEnvSettings({ panel, project, policy, T, headers, current, saved }) {
  const max = policy.max_hosts;
  const dialog = h("dialog", { class: "modal sp-web-modal", "aria-labelledby": "sp-web-title", "aria-describedby": "sp-web-scope" });
  const error = h("p", { class: "sp-web-error", id: "sp-web-error", role: "alert", hidden: true });
  const input = h("textarea", { class: "sp-web-input", id: "sp-web-hosts", rows: "3", maxlength: max * 260,
    spellcheck: "false", autocapitalize: "none", autocomplete: "off", dir: "ltr",
    "aria-describedby": "sp-web-example sp-web-error", placeholder: "docs.python.org\nfr.wikipedia.org" });
  input.value = policy.hosts.join("\n");
  const list = h("div", { class: "sp-web-domains", hidden: policy.mode !== "hosts" },
    h("label", { for: input.id, text: T("web.domains") }), input,
    h("p", { id: "sp-web-example", text: T("web.example", { n: max }) }));
  const options = h("fieldset", { class: "sp-web-options" }, h("legend", { class: "sr-only", text: T("web.group") }),
    ["ask", "hosts", "off"].map((mode) =>
      h("label", { class: "sp-web-option" },
        h("input", { type: "radio", name: "mode", value: mode, checked: policy.mode === mode }),
        h("span", {}, h("strong", { text: T(mode === "hosts" ? "web.hosts.title" : "web." + mode) }),
          h("span", { text: T("web." + mode + ".detail") })))));
  const submit = h("button", { class: "btn btn-primary", type: "submit", text: T("web.save") });
  const cancel = h("button", { class: "btn btn-quiet", type: "button", text: T("web.cancel"), onclick: () => dialog.close() });
  const form = h("form", { class: "modal-body" },
    h("header", {}, h("p", { class: "sp-web-project", text: [project.github || project.name, project.branch].filter(Boolean).join(" · ") }),
      h("h2", { id: "sp-web-title", text: T("web.title") })),
    h("p", { id: "sp-web-scope", text: T("web.scope") }), options, list, error,
    h("footer", { class: "sp-web-actions" }, cancel, submit));
  function displayError(code) {
    error.hidden = !code;
    error.textContent = code ? T("web." + code, { n: max }) : "";
    const invalid = code && code !== "error" && !list.hidden;
    input.setAttribute("aria-invalid", String(!!invalid));
    if (invalid) input.focus();
  }
  function busy(value) {
    submit.disabled = cancel.disabled = input.disabled = options.disabled = value;
    submit.textContent = T(value ? "web.saving" : "web.save");
  }
  options.addEventListener("change", () => {
    list.hidden = form.elements.mode.value !== "hosts";
    displayError();
  });
  input.addEventListener("input", () => displayError());
  dialog.addEventListener("cancel", (e) => { if (submit.disabled) e.preventDefault(); });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (submit.disabled || !current()) return;
    const mode = form.elements.mode.value;
    const parsed = mode === "hosts" ? webHosts(input.value, max) : { hosts: [] };
    if (parsed.error) return displayError(parsed.error);
    displayError();
    busy(true);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const r = await fetch("/api/session/public-web", {
        method: "POST", headers: headers(), signal: controller.signal,
        body: JSON.stringify({ project: project.id, mode, hosts: parsed.hosts }),
      });
      const result = await r.json();
      if (!current()) return;
      const next = r.ok && webPolicy(result.public_web);
      if (!next) return displayError(result.detail?.code === "invalid_web_policy" ? "invalid" : "error");
      dialog.close();
      saved(next);
    } catch {
      if (current()) displayError("error");
    } finally {
      clearTimeout(timeout);
      busy(false);
      if (!error.hidden && !list.hidden && input.getAttribute("aria-invalid") === "true") input.focus();
    }
  });
  dialog.append(form);
  panel.append(dialog);
  dialog.showModal();
  return dialog;
}
