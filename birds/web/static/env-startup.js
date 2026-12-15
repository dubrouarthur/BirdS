// Lazy, owner-only project editor. Never put a command or instructions in browser storage.
import { h } from "./core.js";
import { sheet } from "./lazy.js";

export function mountScripts({ data, section, field, note, t, fail, errors, dialog }) {
  sheet("cloud-center.css", 1200);
  const fields = {};
  const write = ([key, label, rows, limit, placeholder, hint, invalid]) => {
    if (typeof data[key] !== "string") return; // during a rolling upgrade
    const input = h("textarea", { rows, maxlength:limit, placeholder, spellcheck:"false",
      autocapitalize:"none", autocomplete:"off", dir:key === "setup" ? "ltr" : "auto" });
    input.value = data[key];
    fields[key] = input;
    errors["invalid_" + key] = invalid;
    const count = h("span", { class:"ec-count", "aria-hidden":"true" });
    const help = note(hint);
    input.setAttribute("aria-describedby", help.id = "ec-help-" + key);
    count.textContent = input.value.length + " / " + limit;
    input.addEventListener("input", update);
    function update() {
      count.textContent = input.value.length + " / " + limit;
      status.textContent = Object.values(fields).some(el => el.value.trim()) ? t("Configuré", "Configured") : t("Non défini", "Not set");
    }
    const node = field(label, input);
    node.append(count);
    return h("div", { class:"ec-code" }, node, help);
  };
  const sets = [
    ["setup", t("Script d’installation", "Setup script"), 4, 4000, "npm ci",
      t("Exécuté avant la première commande de chaque session privée, puis après modification du script, des ports ou des variables. Utilisez des commandes répétables, sans clé ni mot de passe.",
        "Runs in the project before each private session’s first command and after changes to the script, ports or variables. Use repeatable commands without keys or passwords."),
      t("Vérifiez le script et retirez les clés et mots de passe.", "Check the script and remove any keys and passwords.")],
    ["instructions", t("Instructions de démarrage", "Startup instructions"), 3, 2000,
      t("Lance les tests avec npm test avant de livrer.", "Run npm test before delivery."),
      t("Bird lit ces consignes au démarrage du projet. Elles ne donnent aucun accès supplémentaire.",
        "Bird reads these instructions when starting the project. They grant no additional access."),
      t("Vérifiez les instructions et retirez les informations sensibles.", "Check instructions and remove sensitive information.")]
  ];
  const nodes = sets.map(write).filter(Boolean);
  const status = nodes.length && section("ec-scripts", "terminal", t("Scripts et instructions", "Scripts and instructions"), ...nodes);
  const entries = Object.entries(fields);
  if (status) {
    status.textContent = entries.some(([, el]) => el.value.trim()) ? t("Configuré", "Configured") : t("Non défini", "Not set");
  }
  function clear() { for (const [, input] of entries) input.value = ""; }
  dialog.addEventListener("close", clear, {once:true});
  return {
    clear,
    changes(patch) {
      for (const [k, el] of entries) {
        const value = el.value.trim() ? el.value : "";
        if (value !== data[k]) patch[k] = value;
      }
      return true;
    },
    reject(code) {
      const match = entries.find(([k]) => code === "invalid_" + k);
      if (match) { fail(code, match[1]); return false; }
    },
    confirm(result, patch) {
      return entries.every(([k]) => !(k in patch) || result?.[k]?.trim() === patch[k].trim());
    },
  };
}
