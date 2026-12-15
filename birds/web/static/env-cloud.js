import { mountScripts } from "./env-startup.js";
import { h, icon } from "./core.js";
import { explainAccess } from "./sandbox-access.js";

const field = (label, input) => h("label", { class: "ec-field" }, label, input);
const note = text => h("p", { text });
const control = (type, maxlength, placeholder = "") => h("input", {
  type, maxlength, dir: "ltr", spellcheck: "false", autocapitalize: "none", placeholder,
  autocomplete: type === "password" ? "new-password" : "off",
});
const clear = root => root.querySelectorAll(".ec-field input").forEach(input => { input.value = ""; });
const namePattern = /^[A-Z][A-Z0-9_]{0,63}$/;
const endpoint = /^https:\/\/[a-z0-9.-]+\.[a-z]+(?:\/[a-zA-Z0-9_.~-]+)*\/?$/;

export function mount({ dialog, form, error, data, T }) {
  const t = (fr, en) => document.documentElement.lang === "en" ? en : fr;
  const empty = t("Aucun", "None");
  const errors = {
    conflict: t("Réglages modifiés ailleurs. Fermez puis rouvrez ce panneau.", "Settings changed elsewhere. Close and reopen this panel."),
    invalid_ports: t("Jusqu’à 5 ports distincts de 1024 à 65535, sauf 3128, 8080 et 47613.",
      "Use up to 5 different ports from 1024 to 65535, except 3128, 8080 and 47613."),
    invalid_variable: t("Nom en majuscules non réservé, valeur sans secret.",
      "Use a non-reserved uppercase name and no secrets."),
    invalid_secret: t("Nom en majuscules, URL HTTPS unique et clé sans espace.",
      "Use an uppercase name, unique HTTPS URL and key without spaces."),
    secret_storage: t("Le stockage sécurisé est indisponible.", "Secure storage is unavailable."),
  };
  function fail(code, input) {
    error.hidden = false;
    error.textContent = Object.hasOwn(errors, code) ? errors[code] : T("web.error");
    if (input) {
      input.closest("details").open = true;
      input.setAttribute("aria-invalid", "true");
      queueMicrotask(() => input.focus());
    }
    return null;
  }

  const body = h("div", { class: "ec-body" });
  function section(id, symbol, heading, ...children) {
    const status = h("span");
    const box = h("details", { class: "ec-box", id, name: "workshop-group" },
      h("summary", {}, icon(symbol), h("strong", { text: heading }), status, icon("chevron")),
      h("div", { class: "ec-edit" }, children));
    body.append(box);
    box.addEventListener("toggle", () => { if (box.open) body.scrollTop += box.offsetTop - body.offsetTop; });
    return status;
  }

  dialog.classList.add("ec-dialog");
  dialog.addEventListener("close", () => clear(body), { once: true });
  form.noValidate = true;
  form.autocomplete = "off";
  const heading = form.querySelector("h2");
  heading.textContent = T("web.manage");
  const header = form.querySelector("header");
  const project = header.querySelector(".sp-web-project");
  const close = h("button", { type:"button", class:"btn btn-quiet btn-icon", "aria-label":T("close"),
    onclick: () => dialog.close() }, icon("cross"));
  heading.parentElement.append(close);
  heading.parentElement.after(project);
  const terminal = form.querySelector(".sp-web-terminal");
  const packages = form.querySelector('input[type="checkbox"]');
  const toggle = form.querySelector('[role="switch"]');
  if (toggle) toggle.setAttribute("aria-labelledby", "ec-reader");
  const network = section("ec-network", "read_page", t("Accès au réseau", "Network access"),
    toggle && h("div", { class: "modal-head" }, h("strong", { id: "ec-reader", text: T("web.title") }), toggle),
    [...form.children].filter(el => el.matches("fieldset, p:not([role]), label")),
    h("div", {class:"ec-limit"}, h("strong", {}, t("Accès SSH", "SSH access")),
      h("span", {}, t("Indisponible", "Unavailable"))));
  if (terminal) header.append(terminal);
  function mode() {
    const reader = !toggle ? "" : toggle.getAttribute("aria-checked") === "false" ? T("web.off")
      : T(form.elements.mode.value === "hosts" ? "web.hosts.title" : "web." + form.elements.mode.value);
    network.textContent = [reader, packages?.checked && "npm + PyPI"].filter(Boolean).join(" · ") || T("web.off");
  }
  toggle?.addEventListener("click", () => queueMicrotask(mode));
  body.addEventListener("change", mode);

  const startup = mountScripts({ data, section, field, note, t, fail, errors, dialog });
  const ports = control("text", 60, "3000, 5173");
  ports.value = data.ports.join(", ");
  const portCount = section("ec-ports", "monitor", t("Aperçus HTTP", "HTTP previews"),
    note(t("Ports privés. Le premier définit PORT pour les prochaines commandes.",
      "Private ports. The first sets PORT for future commands.")),
    field(t("Ports séparés par des virgules", "Comma-separated ports"), ports));
  portCount.textContent = ports.value || empty;
  ports.addEventListener("input", () => { portCount.textContent = ports.value.trim() || empty; });

  function entries(secret) {
    const key = secret ? "secrets" : "variables";
    const max = secret ? 8 : 20;
    const available = !secret || data.secret_storage;
    const list = h("div", { class: "ec-list" });
    const add = h("button", { class: "btn ec-add", type: "button", onclick: () => row() },
      icon("plus"), secret ? t("Ajouter une clé", "Add key") : t("Ajouter une variable", "Add variable"));
    const count = section("ec-" + key, secret ? "shield" : "terminal",
      secret ? t("Clés d’API", "API keys") : t("Variables d’environnement", "Environment variables"),
      note(secret ? t("Sur demande, Bird joint la clé au GET autorisé sur cette URL exacte. Ni le chat ni la VM ne la reçoivent.",
        "Bird adds the key to an allowed GET at this exact URL on request. The key stays outside chat and VM.")
        : t("Visibles par les commandes du projet. N’y mettez aucune clé ni aucun mot de passe.",
          "Visible to project commands. Do not enter keys or passwords.")),
      secret && note(t("« Lis https://api.example.org/v1 avec le secret HTTP du projet »",
        "“Read https://api.example.org/v1 with the project HTTP secret”")),
      list, available ? add : note(errors.secret_storage));
    const rows = new Set();
    function sync() {
      const n = [...rows].filter(r => !r.deleted).length;
      add.disabled = n >= max;
      count.textContent = n + " / " + max;
    }
    function row(saved) {
      const name = saved && (secret ? saved.name : saved);
      const box = h("div", { class: "ec-row", "data-url":saved?.url });
      const entry = { name, saved };
      rows.add(entry);
      list.append(box);
      function show(edit = false, deleted = false) {
        clear(box);
        entry.deleted = deleted;
        entry.edit = edit;
        const buttons = h("div", { class: "ec-actions" });
        function button(label, fn) {
          buttons.append(h("button", { type: "button", class: "btn btn-quiet", text: label,
            "aria-label": name ? label + " " + name : label, onclick: fn }));
        }
        box.replaceChildren();
        box.classList.toggle("ec-deleted", deleted);
        if (saved) {
          const info = h("div", {}, h("bdi", { text: name }));
          if (secret && !edit) info.append(note(saved.url + " · " + (saved.auth === "bearer" ? "Bearer" : "X-API-Key")));
          box.append(info);
        }
        if (edit) {
          if (!name) {
            entry.key = control("text", 64, secret ? "MON_API" : "LOCALE");
            box.append(field(t("Nom", "Name"), entry.key));
          }
          if (secret) {
            entry.url = control("url", 400, "https://api.example.org/v1/data");
            entry.url.value = saved?.url || "";
            entry.auth = h("select", {}, h("option", { value: "bearer", text: "Authorization · Bearer" }),
              h("option", { value: "x-api-key", text: "X-API-Key" }));
            entry.auth.value = saved?.auth || "bearer";
            box.append(field(t("URL exacte, sans paramètres", "Exact URL without parameters"), entry.url),
              field(t("En-tête HTTP", "HTTP header"), entry.auth));
          }
          entry.value = control(secret ? "password" : "text", secret ? 1500 : 500);
          box.append(field(secret ? t("Clé", "Key") : t("Valeur", "Value"), entry.value));
          (entry.key || entry.value).focus();
        }
        if (edit || deleted) {
          button(t("Annuler", "Cancel"), () => {
            if (saved) { show(); box.querySelector("button").focus(); }
            else { clear(box); box.remove(); rows.delete(entry); sync(); add.focus(); }
          });
        } else {
          if (available) button(t("Remplacer", "Replace"), () => show(true));
          button(t("Supprimer", "Remove"), () => { show(false, true); box.querySelector("button").focus(); });
        }
        box.append(buttons);
        sync();
      }
      show(!saved);
    }
    data[key].forEach(row);
    sync();
    return patch => {
      const seen = new Set(), urls = new Set(), values = {};
      for (const r of rows) {
        if (r.deleted) { values[r.name] = null; continue; }
        const name = r.name || r.key.value.trim();
        const code = secret ? "invalid_secret" : "invalid_variable";
        if (!namePattern.test(name) || seen.has(name) || seen.size >= max || Object.hasOwn(values, name)) return fail(code, r.key);
        seen.add(name);
        if (secret) {
          const url = r.edit ? r.url.value : r.saved.url;
          if (!endpoint.test(url) || /\/\.{1,2}(\/|$)/.test(url) || urls.has(url)) return fail(code, r.url);
          urls.add(url);
        }
        if (!r.edit) continue;
        const value = r.value.value;
        if (secret) {
          if (!/^[!-~]{1,1500}$/.test(value) || r.url.value.includes(value) || name === value) return fail(code, r.value);
          values[name] = { url: r.url.value, auth: r.auth.value, value };
        } else {
          if (/^PORT$|KEY|TOKEN|SECRET|PASSWORD|PASS|AUTH|CREDENTIAL/.test(name)) return fail(code, r.key);
          values[name] = value;
        }
      }
      if (Object.keys(values).length) patch[key] = values;
      return true;
    };
  }
  const secrets = entries(true), variables = entries(false);
  form.insertBefore(body, error);
  explainAccess(form);
  if (matchMedia("(min-height: 680px) and (min-width: 650px)").matches) body.querySelector("#ec-network").open = true;
  mode();
  let conflict = false;
  body.addEventListener("input", e => {
    e.target.removeAttribute("aria-invalid");
    error.hidden = true;
  });
  return {
    body,
    get conflict() { return conflict; },
    changes() {
      const patch = {};
      const raw = ports.value.trim();
      const values = raw ? raw.split(",").map(s => /^\d+$/.test(s.trim()) ? Number(s) : 0) : [];
      if (values.length > 5 || new Set(values).size !== values.length ||
          values.some(v => v < 1024 || v > 65535 || [3128, 8080, 47613].includes(v))) return fail("invalid_ports", ports);
      if (values.join() !== data.ports.join()) patch.ports = values;
      if (!startup.changes(patch) || !variables(patch) || !secrets(patch)) return null;
      return { revision: data.revision, ...patch };
    },
    confirm(r, result, patch) {
      if (!r.ok) {
        conflict = r.status === 409;
        if (conflict) { clear(body); startup.clear(); }
        return startup.reject(result?.detail?.code) ?? fail(conflict ? "conflict" : result?.detail?.code);
      }
      if (!startup.confirm(result, patch) || !result?.revision || result.ports?.join() !== (patch.ports || data.ports).join()) return fail();
      for (const [name, value] of Object.entries(patch.variables || {})) {
        if (result.variables?.includes(name) !== (value !== null)) return fail();
      }
      for (const [name, value] of Object.entries(patch.secrets || {})) {
        const saved = result.secrets?.find(s => s.name === name);
        if (value ? saved?.url !== value.url || saved.auth !== value.auth : saved) return fail();
      }
      clear(body);
      return true;
    },
  };
}
