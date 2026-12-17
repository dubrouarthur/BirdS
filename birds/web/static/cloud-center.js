// The account machine is independent from code projects. No environment value is cached.
import { activeMode, button, h, icon, state, store, toast } from "./core.js";
import { sheet } from "./lazy.js";
import { tr } from "./session-panel-i18n.js";
import { networkPolicy } from "./session-panel-data.js";
import { ownedRepos, REG_KEY, fromState } from "./repo-picker-data.js";
import { sessionChats } from "./chat-memory.js";
import { ownerOf } from "./sync-data.js";
import { projectAccess } from "./sandbox-access.js";
import { upgradeButton } from "./account.js";

const recent = () => sessionChats.get("cloud-project");
let generation = 0;
document.addEventListener("bird:account", ({detail}) => {
  if (!detail) return;
  generation++;
  if (recent()?.email !== detail.email) sessionChats.delete("cloud-project");
  const panel = document.getElementById("cloud-settings");
  if (!panel) return;
  panel.querySelector("dialog")?.close();
  panel.replaceChildren();
  if (state.view === "settings") import("./views.js").then(m => {
    if (panel.isConnected && state.view === "settings") m.renderSettings();
  });
});

export async function mount(root, options) {
  const {signIn, email} = options;
  const owner = generation;
  const tag = await ownerOf(email);
  const visible = () => owner === generation && options.visible() && activeMode() === "server";
  const headers = () => {
    if (!visible()) throw Error();
    const h = new Headers(options.headers());
    if (tag) h.set("X-Bird-Workspace",tag);
    for (const k of ["X-Bird-Token","X-Bird-Endpoint","X-Bird-Model"]) h.delete(k);
    return h;
  };
  const lang = state.prefs.lang === "en" ? "en" : "fr";
  const l = (fr, en) => lang === "en" ? en : fr;
  const T = (k, vars) => tr(lang,k,vars);
  const title = text => h("h3",{text});
  const hint = text => h("p",{class:"hint",text});
  const info = text => h("div",{class:"cl-note"}, icon("shield"), hint(text));
  const pending = l("Lecture des réglages…","Reading settings…");
  const shared = l("Sandbox publique","Public sandbox");
  const isolated = l("Le service est partagé. Chaque session est isolée et son terminal fonctionne hors ligne.",
    "The service is shared. Each session is isolated and its terminal runs offline.");
  sheet("cloud-center.css", 1200);
  root.classList.add("cl-root");
  if (activeMode() !== "server") return root.replaceChildren(title(T("web.manage")),
    hint(l("Sélectionnez le modèle hébergé par Bird pour gérer l’environnement cloud.","Select Bird’s hosted model to manage the cloud environment.")));
  if (!email) return root.replaceChildren(title(shared), info(isolated),
    button("btn-outline","",l("Se connecter","Sign in"), () => signIn()));
  const live = h("p",{role:"status",class:"cl-live",text:pending});
  root.replaceChildren(live);
  const post = async (path, data) => {
    const response = await fetch(path,{method:"POST", headers:headers(), body:JSON.stringify(data),
      signal:AbortSignal.timeout(15000),redirect:"error",cache:"no-store"});
    const result = await response.json();
    if (!response.ok) throw Object.assign(new Error(),{status:response.status,code:result?.detail?.code});
    return result;
  };
  const path = "/api/session/cloud";
  const retry = button("btn-outline","retry",l("Réessayer","Retry"),() => mount(root,options));
  let account;
  try {
    account = await post(path,{});
    if (typeof account.projects !== "boolean" || typeof account.private_chat !== "boolean" ||
        account.private_chat && typeof account.packages !== "boolean") throw Error();
  } catch {
    if (visible()) root.replaceChildren(hint(l("Impossible de lire les accès de votre compte.","Account permissions could not be loaded.")),retry);
    return;
  }
  if (!visible()) return;
  root.replaceChildren(title(account.private_chat ? l("Sandbox privée","Private sandbox") : shared));
  live.textContent = "";
  if (account.private_chat) {
    const toggle = h("button",{type:"button",role:"switch",class:"switch","aria-checked":String(account.packages),
      "aria-labelledby":"cl-packages","aria-describedby":"cl-effect"},
      h("span",{class:"switch-track","aria-hidden":"true"}, h("span",{class:"switch-thumb"})));
    const notify = h("p",{role:"status",class:"cl-live"});
    // aria-disabled while it saves, not disabled: that would drop the focus to <body> and lose the person's place
    toggle.onclick = async () => {
      if (toggle.getAttribute("aria-disabled") || !visible()) return;
      toggle.setAttribute("aria-disabled","true");
      notify.textContent = T("web.saving");
      try {
        const updated = await post(path,{packages:!account.packages,previous:account.packages});
        if (!visible()) return;
        if (updated.private_chat !== true || updated.packages !== !account.packages) throw Error();
        account = updated;
        retry.remove();
        toggle.setAttribute("aria-checked",String(account.packages));
        notify.textContent = T("web.saved");
        document.dispatchEvent(new Event("bird:cloud-settings"));
      } catch {
        if (!visible()) return;
        notify.textContent = l("Enregistrement non confirmé. Rechargez les réglages.","Save not confirmed. Reload the settings.");
        notify.after(retry);
      } finally { toggle.removeAttribute("aria-disabled"); }
    };
    root.append(info(l("Chat et documents utilisent une VM à la demande. L’accès Web de Bird se règle par projet, séparément du terminal.",
      "Chat and documents use an on-demand VM. Configure Bird’s web access per project, separately from the terminal.")),
      h("div",{class:"cl-setting"}, h("div",{}, h("strong",{id:"cl-packages",text:T("web.packages")}),
        h("p",{id:"cl-effect",class:"hint",text:l("Permet d’installer des dépendances hors projet. Après un changement, les prochaines tâches utilisent une autre machine. Les tâches en cours gardent leurs accès.",
          "Allow package installs outside projects. A change moves future tasks to a different machine. Running tasks keep their permissions.")})),toggle),notify);
  } else root.append(info(isolated), // what a person without a private VM can do about it
    hint(l("Une VM privée, réservée à votre compte, dépend de votre offre.","A private VM, reserved for your account, depends on your plan.")),
    upgradeButton("btn btn-outline"));
  root.append(button("btn-outline","branch",l("Gérer mes dépôts Bird","Manage Bird repositories"),async()=>{
    try {
      const m=await import("./repo-picker.js");
      if(visible()) m.manageRepos({headers,visible,configure:account.projects?p=>{
        projects.set(p.id,p);
        refresh(p.id);
        edit(p);
      }:null,changed:(id,p)=>{
        if(!account.projects) return;
        if(p) projects.set(id,p); else projects.delete(id);
        refresh();
      }});
    } catch {live.textContent=l("Gestion des dépôts indisponible.","Repository manager unavailable.");}
  },{id:"cl-repos"}));
  if (!account.projects) return;
  const projects = new Map();
  const add = p => { if (p && !projects.has(p.id)) projects.set(p.id,p); };
  if (recent()?.email === email) add(recent().project);
  for (const p of sessionChats.get(REG_KEY) || []) add(p);
  for (const p of ownedRepos(state,store.get,sessionChats.get("repo-removed"))) add(p);
  const select = h("select",{id:"cl-project","aria-label":l("Projet de code","Code project")});
  const refresh = (id) => {
    select.replaceChildren(...[...projects.values()].map((p,i) =>
      h("option",{value:String(i),text:[p.github||p.full||p.name,p.branch].filter(Boolean).join(" · "),selected:p.id===id})));
    existing.hidden = links.hidden = !projects.size;
  };
  let busy = false;
  function working(value) {
    busy = select.disabled = configure.disabled = create.disabled = links.inert = value;
  }
  const selected = () => [...projects.values()][select.selectedIndex];
  const configure = button("btn-outline","gear",T("env.configure"),()=>edit(selected()));
  const existing = h("div",{class:"cl-row"},select,configure);
  const links = projectAccess({projects, selected, edit, post, l, lang, visible, refresh});
  const name = h("input",{maxlength:64,required:true,autocomplete:"off",placeholder:l("Nom du projet","Project name"),
    "aria-label":l("Nom du projet","Project name")});
  const create = button("btn-primary","plus",l("Créer et configurer","Create and configure"),null);
  create.type = "submit";
  const form = h("form",{class:"cl-row"}, name,create);
  const start = h("details",{class:"cl-create"},h("summary",{},l("Nouveau projet sans GitHub","New project without GitHub"),icon("chevron")),form);
  root.append(h("div",{class:"cl-divider"}),title(l("Accès par projet","Project access")),
    hint(l("Choisissez ou créez un projet pour régler le Web, les clés d’API, les scripts et les ports. GitHub est facultatif.",
      "Choose or create a project to configure web access, API keys, scripts and ports. GitHub is optional.")),existing,links,start,live);
  start.open = projects.size === 0;
  refresh();
  async function edit(project, section, trigger=configure) {
    if (!visible() || busy || !project) return;
    working(true);
    live.textContent = pending;
    const current = () => visible() && projects.has(project.id);
    try {
      const [m] = await Promise.all([import("./env-settings.js"),sheet("env-settings.css",1200)]);
      const extra = await m.environment(project.id,headers);
      if (!current()) return;
      const policy = networkPolicy(extra?.data);
      if (!policy) throw Error();
      const dlg = m.openEnvSettings({panel:root,project:{...project,github:project.github||project.full},policy,terminal:T("web.isolated"),
        T,extra,headers,current,saved() {
          document.dispatchEvent(new Event("bird:cloud-settings"));
          toast(T("web.saved"),"ok");
        }});
      const target = section && dlg.querySelector("#ec-"+section);
      if (target) {
        target.open = true;
        target.querySelector("summary").focus();
      }
      dlg.addEventListener("close",()=>{
        dlg.remove();
        if (current()) trigger.focus({preventScroll:true});
      },{once:true});
      live.textContent = "";
    } catch { live.textContent = l("Impossible d’ouvrir ce projet privé. Vérifiez vos accès ou réessayez.","Could not open this private project. Check access or try again."); }
    finally {working(false);}
  }
  form.onsubmit = async ev => {
    ev.preventDefault();
    const label=name.value.trim();
    if (busy || !visible()) return;
    if (!label) {
      live.textContent=l("Indiquez le nom du projet.","Enter a project name.");
      return name.focus();
    }
    working(true);
    live.textContent=l("Création du projet…","Creating project…");
    try {
      const st=await post("/api/code/project/new",{lang,name:label,files:[{path:"README.md",text:"# "+label+"\n"}]});
      if (owner !== generation) return;
      const p=fromState(st);
      if (!p) throw Error();
      sessionChats.set("cloud-project",{email,project:{...p,at:Date.now()}});
      if (!visible()) return;
      add(p);
      refresh(p.id);
      name.value="";
      start.open=false;
      working(false);
      await edit(p);
      if (visible() && !live.textContent) live.textContent=l("Projet créé. Sélectionnez-le dans le menu des dépôts du chat.",
        "Project created. Select it from the chat repository menu.");
    } catch (e) {
      live.textContent=e.code==="quota" ? l("Limite de projets atteinte. Choisissez un projet existant.","Project limit reached. Choose an existing project.")
        : l("Création non confirmée. Vérifiez vos projets avant de réessayer.","Creation not confirmed. Check your projects before retrying.");
    } finally { working(false); }
  };
}
