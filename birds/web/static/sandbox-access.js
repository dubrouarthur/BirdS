// Settings only. The project list comes from the authenticated account, never another tab's cache.
import { button, h } from "./core.js";
import { fromState } from "./repo-picker-data.js";
import { webHosts } from "./session-panel-data.js";

export function projectAccess({projects, selected, edit, post, l, lang, visible, refresh}) {
  const keys = [...projects.keys()];
  const shortcut = (id, icon, text) => button("btn-quiet", icon, text,
    ev => edit(selected(), id, ev.currentTarget), {"data-cloud":id,"aria-haspopup":"dialog"});
  const group = h("div", {class:"cl-access"},
    shortcut("network","read_page",l("Accès Web","Web access")),
    shortcut("secrets","key",l("Clés d’API","API keys")),
    shortcut("scripts","terminal",l("Démarrage","Startup")));
  const status = h("p", {class:"hint",role:"status"});
  // Don't select another project while the person is editing, or resurrect an item removed
  // by another action on this panel. The settings endpoint rechecks access on every read.
  async function load() {
    status.textContent = l("Lecture des projets du compte…","Loading account projects…");
    try {
      const {projects:rows,pending} = await post("/api/code/project/list",{lang,projects:keys.slice(0,100)});
      if (!visible()) return;
      if (!Array.isArray(rows)) throw Error();
      const current = selected();
      const old = new Set(keys);
      let missing = 0;
      for (const row of rows) {
        const p = fromState(row);
        if (!p) missing++;
        else if (!old.has(p.id) || projects.has(p.id)) {
          if (!projects.has(p.id)) projects.set(p.id,p);
          old.delete(p.id);
        }
      }
      if (!missing && !pending && !group.inert && !group.closest("section")?.querySelector("dialog[open]"))
        for (const id of old) projects.delete(id);
      refresh(current?.id);
      status.textContent = missing || pending ? l("Certains projets restent à identifier dans « Gérer mes dépôts Bird ».",
        "Identify remaining projects in “Manage Bird repositories”.") : "";
    } catch {
      if (visible()) status.replaceChildren(l("Liste du compte indisponible. ","Account list unavailable. "),
        button("btn-quiet","retry",l("Réessayer","Retry"), load));
    }
  }
  queueMicrotask(() => { if (visible()) { group.after(status); load(); } });
  return group;
}

// A key cannot grant network access. Explain a mismatch against the *draft* settings
// before saving, without silently changing the selected policy or reading a password.
export function explainAccess(form) {
  const box = form.querySelector("#ec-secrets .ec-edit");
  if (!box) return;
  const en = document.documentElement.lang === "en";
  const network = form.querySelector("#ec-network");
  const go = button("btn-quiet","read_page",en ? "Review web access" : "Vérifier l’accès Web", () => {
    network.open = true;
    network.querySelector("summary").focus();
  });
  const message = h("p",{role:"status"});
  const hint = h("div",{class:"ec-example"},message,go);
  box.prepend(hint);
  function update() {
    const sw = network.querySelector('[role="switch"]');
    const active = sw?.getAttribute("aria-checked")==="true";
    const hosts = webHosts(form.querySelector("#sp-web-hosts").value).hosts || [];
    const missing = new Set();
    if (active && form.elements.mode.value==="hosts") {
      for (const row of box.querySelectorAll(".ec-row:not(.ec-deleted)")) {
        const url = row.querySelector('input[type="url"]')?.value ?? row.dataset.url;
        const match = /^https:\/\/([a-z0-9.-]+)\//.exec((url || "") + "/");
        if (match && !hosts.includes(match[1])) missing.add(match[1]);
      }
    }
    hint.hidden = !!active && !missing.size;
    go.hidden = !sw;
    message.textContent = hint.hidden ? "" : active ?
      (en ? "Blocked by the domain list — " : "Domaines hors de la liste autorisée — ") + [...missing].join(", ") :
      (en ? "Web access is off. API keys are inactive." : "Accès Web désactivé. Les clés d’API sont inactives.");
  }
  for (const event of ["click","input","change"]) form.addEventListener(event, () => queueMicrotask(update));
  update();
}
