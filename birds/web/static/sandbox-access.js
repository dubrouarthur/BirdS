import { button, copyText, h } from "./core.js";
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

const request = (url,t) => t(`Lis ${url} avec la clé d’API du projet`, `Read ${url} with the project API key`);

export function keyHelp(t, count) {
  const help = t("Bird joint la clé au GET demandé sur cette URL exacte. Ni le chat ni la VM ne la reçoivent.",
    "Bird adds the key only to a requested GET at this exact URL. It stays outside chat and VM.");
  return count ? help : help + " " + t("Exemple", "Example") + " · " + request("https://api.example.org/v1", t);
}

// Copy a request, never a secret. Only a saved URL is eligible.
export function copyRequest({url, name}, t) {
  const title = request(url,t);
  const text = t("Copier la demande", "Copy request");
  return h("button", {type:"button", class:"btn btn-quiet ec-copy-request", text, title,
    "aria-label":text+" · "+name, onclick:e=>copyText(title,
      t("Demande copiée sans la clé", "Request copied without the key"), {button:e.currentTarget})});
}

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
    for (const row of box.querySelectorAll(".ec-row:not(.ec-deleted)")) {
      const url = row.querySelector('input[type="url"]')?.value ?? row.dataset.url;
      const match = /^https:\/\/([a-z0-9.-]+)\//.exec((url || "") + "/");
      const listed = form.elements.mode?.value !== "hosts" || (match && hosts.includes(match[1]));
      if (active && match && !listed) missing.add(match[1]);
      const copy = row.querySelector(".ec-copy-request");
      if (copy) copy.disabled = !active || !listed;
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
