// Access is scoped to one account and one plan revision. An absent key follows future
// plan changes. In particular false, zero and an empty model allowlist are explicit.
export function openAccess(user, {h, call, toast, failed, askConfirm, back, lang, plan, credits}) {
  const l = (fr, en) => lang === "en" ? en : fr;
  const path = "/api/admin/users/" + encodeURIComponent(user.id) + "/access";
  const btn = (text, onclick, cls = "btn-quiet") => h("button", {type:"button", class:"btn " + cls, text, onclick});
  const dlg = h("dialog", {class:"dialog account-sheet", "aria-labelledby":"access-title", "aria-describedby":"access-email"});
  const status = h("p", {role:"status", class:"access-status"});
  const close = btn(l("Fermer","Close"), async () => { if (await canLeave()) dlg.close(); });
  const title = h("header", {}, [
    h("div", {}, [h("h2", {id:"access-title", text:l("Accès du compte","Account access")}),
      h("p", {id:"access-email", text:user.email})]), close,
  ]);
  let data, draft, pending = false, stale = false, dirty = false;
  const valid = d => d?.ok === true && Number.isSafeInteger(d.version) && d.plan?.id && d.plan.access &&
    d.effective && d.overrides && typeof d.overrides === "object" && !Array.isArray(d.overrides) && Array.isArray(d.models);
  const same = (a,b) => JSON.stringify(Array.isArray(a) ? [...a].sort() : a) === JSON.stringify(Array.isArray(b) ? [...b].sort() : b);
  const changes = (a,b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(k => !same(a[k],b[k]));
  async function canLeave() {
    return !pending && (!dirty || await askConfirm({title:l("Abandonner les modifications ?","Discard changes?"),
      body:user.email, ok:l("Abandonner","Discard")}));
  }
  dlg.oncancel = e => { e.preventDefault(); close.click(); };
  dlg.onclose = () => { dlg.remove(); if (back.isConnected) back.focus(); };
  document.body.append(dlg);
  dlg.append(title, status);
  dlg.showModal();
  close.focus();

  async function load() {
    dirty = stale = false;
    status.textContent = l("Lecture des accès…","Loading access…");
    dlg.replaceChildren(title, status);
    const r = await call(path, {signal:AbortSignal.timeout(15000)});
    if (!dlg.open) return;
    if (r.status === 401) { dlg.close(); return failed(r); }
    if (!r.ok || !valid(r.data)) {
      status.textContent = l("Impossible de lire les accès de ce compte.","Could not load access for this account.");
      status.append(btn(l("Réessayer","Retry"), load, "btn-outline"));
      return;
    }
    data = r.data;
    render({...data.overrides});
  }

  function render(next) {
    draft = next;
    const defaults = data.plan.access;
    const paid = data.plan.id !== "free" && data.plan.price_cents > 0;
    const retiredLimits = data.monthly && ("daily_agent" in data.overrides || "daily_messages" in data.overrides);
    const fields = h("fieldset");
    const save = h("button", {id:"access-save",type:"submit",class:"btn btn-primary",text:l("Enregistrer","Save")});
    const reset = btn(l("Tout hériter","Reset to plan"), () => { render({}); dlg.querySelector("#access-reset").focus(); });
    reset.id = "access-reset";
    const note = (text) => h("p", {class:"access-note", text});
    const section = (text, children) => h("section", {}, [h("h3",{text}), ...children]);
    const choices = [[true,l("Autorisé","Allowed")],[false,l("Bloqué","Blocked")]];
    const inherit = l("Forfait","Plan");
    const choose = (key, label, options = choices, base = defaults[key], disabled = false) => {
      const current = options.find(([value]) => value === base)?.[1] || l("Auto","Auto");
      const select = h("select", {id:"access-" + key, disabled, onchange: () => {
        if (select.value === "") delete draft[key];
        else draft[key] = options[Number(select.value)][0];
        update();
      }}, [h("option", {value:"", text:inherit + " · " + current}),
        ...options.map(([value,text],i) => h("option", {value:i, text, selected:value === draft[key] ||
          (key === "images" && value === 1 && draft.images > 0)}))]);
      return h("label",{class:"access-field"}, [h("span",{text:label}), select]);
    };
    function amount(key, label, min, max, base) {
      const field = h("input", {id:"access-" + key, type:"number", min, max, step:1, inputmode:"numeric",
        value:draft[key], placeholder:inherit + " · " + (base ?? l("Auto","Auto")),
        oninput:() => {
          if (!field.value && !field.validity.badInput) delete draft[key];
          else draft[key] = field.valueAsNumber;
          update();
        }});
      return h("label",{class:"access-field"},[h("span",{text:label}),field]);
    }
    const grid = (...children) => h("div",{class:"access-grid"},children);
    const summary = h("div",{class:"access-plan"}, [
      h("strong",{text:inherit + " · " + (data.plan.name || data.plan.id)}),
      plan && !plan.disabled && user.plan_id === data.plan.id && btn(l("Forfait et usage","Plan and usage"),async () => {
        if (await canLeave() && plan.isConnected) { dlg.close(); plan.click(); }
      }, "btn-small btn-outline"),
    ]);
    const capacity = amount("sandbox_limit",l("Machines simultanées","Concurrent machines"),1,10,defaults.sandbox_limit);
    const limit = capacity.querySelector("input");
    const machines = section(l("Machines privées","Private machines"), [
      grid(choose("sandbox",l("Environnement","Environment"),[[true,l("Privé obligatoire","Private only")],[false,l("Partagé","Shared")]],
        paid ? defaults.sandbox : false, !paid), capacity),
      note(paid ? l("De 1 à 10 machines. Laissez le champ vide pour suivre le forfait.","1–10 machines. Leave blank to use the plan limit.") :
        l("Les machines privées nécessitent un forfait payant.","Private machines require a paid plan.")),
    ]);
    const labels = {chat:"Chat",agent:"Agent",files:l("Pièces jointes","Attachments"),studio:"Studio",
      office:l("Extension Office","Office add-in"),connectors:l("Connecteurs","Connectors")};
    const tools = section(l("Outils et limites","Tools and limits"), [
      grid(...Object.entries(labels).map(([key,label])=>choose(key,label)),
        choose("max_reflexion", l("Réflexion maximale","Maximum reasoning"),
          ["colibri","hirondelle","faucon","chouette","albatros"].map(id=>[id,id[0].toUpperCase()+id.slice(1)])),
        !paid ? note(l("Images réservées aux forfaits payants.","Images require a paid plan.")) :
          data.monthly ? choose("images",l("Création d’images","Image generation"),[[1,choices[0][1]],[0,choices[1][1]]],
            defaults.images == null ? null : Number(defaults.images > 0)) :
            amount("images",l("Images par jour","Images per day"),0,1000,defaults.images)),
      data.monthly ? note(l("Les images et les messages utilisent les mêmes crédits mensuels.","Images and messages share one monthly credit balance.")) :
        grid(amount("daily_messages",l("Messages par jour","Messages per day"),0,1000000,data.plan.messages),
          amount("daily_agent",l("Dont Agent","Of which Agent"),0,1000000,data.plan.agent)),
      !data.monthly && note(l("0 désactive les images et retire la limite pour les messages. Effacez une valeur pour hériter du forfait.",
        "0 turns off images and removes message limits. Clear a value to use the plan limit.")),
    ]);

    const inherited = data.models.filter(m=>m.included).map(m=>m.id);
    const custom = h("input",{id:"access-custom",type:"checkbox",checked:Array.isArray(draft.models),onchange:() => {
      if (custom.checked) draft.models = [...inherited];
      else delete draft.models;
      update();
    }});
    const modelList = h("div",{class:"access-models"});
    // An unpublished model may still have an explicit grant. Do not lose it when editing another model.
    const options = [...data.models];
    for (const id of draft.models || []) if (!options.some(m=>m.id===id)) options.push({id, unavailable:true,
      label:id + l(" · Indisponible, à retirer"," · Unavailable, remove before saving")});
    for (const {id,label,unavailable} of options) {
      const box = h("input",{type:"checkbox",value:id,onchange:() => {
        draft.models = [...modelList.querySelectorAll("input:checked")].map(el=>el.value);
        update();
      }});
      modelList.append(h("label",{class:unavailable && "error"},[box,h("span",{text:label || id})]));
    }
    const models = section(l("Modèles autorisés","Allowed models"),[
      note(l("Bird35B reste disponible. Les autres modèles suivent le forfait sauf si vous personnalisez la liste.",
        "Bird35B remains available. Other models follow the plan unless you customise the list.")),
      options.length && h("label",{class:"access-custom"},[custom,l("Personnaliser la liste","Customise the list")]) || null, modelList,
    ]);
    const error = h("p",{class:"error",role:"alert", hidden:true});
    const message = h("span",{"aria-live":"polite"});
    const retiredNote = retiredLimits && note(l("Les anciennes limites quotidiennes de messages seront retirées à l’enregistrement.",
      "Saving removes the previous daily message limits."));
    function update() {
      const privateVM = paid && (draft.sandbox ?? defaults.sandbox) !== false;
      limit.disabled = !privateVM;
      if (!privateVM) { delete draft.sandbox_limit; limit.value = ""; }
      for (const input of modelList.querySelectorAll("input")) {
        input.disabled = !custom.checked;
        input.checked = (draft.models || inherited).includes(input.value);
        input.setCustomValidity(input.checked && input.closest(".error") ?
          l("Décochez ce modèle indisponible.","Uncheck this unavailable model.") : "");
      }
      for (const el of fields.querySelectorAll(".access-field")) {
        const input = el.querySelector("input,select");
        el.classList.toggle("customised", Object.hasOwn(draft,input.id.slice(7)));
      }
      if (!data.monthly) {
        const total = draft.daily_messages ?? data.plan.messages, agent = draft.daily_agent ?? data.plan.agent;
        fields.querySelector("#access-daily_agent").setCustomValidity(total && agent > total ?
          l("La limite Agent ne peut pas dépasser le nombre total de messages.","Agent limit cannot exceed the total message limit.") : "");
      }
      const n = changes(data.overrides,draft).length;
      dirty = !!n;
      message.textContent = n ? l("Modifications en attente · ","Pending changes · ") + n :
        Object.keys(draft).length ? l("Réglages propres au compte","Account-specific settings") : l("Réglages du forfait","Plan defaults");
      reset.disabled = !Object.keys(draft).length || stale;
      save.disabled = !dirty || stale;
      if (!stale) error.hidden = true;
    }
    fields.append(summary, machines, models, tools);
    if (credits) fields.append(credits);
    const form = h("form",{onsubmit:async e => {
      e.preventDefault();
      if (!dirty || pending || stale) return;
      pending = fields.disabled = save.disabled = reset.disabled = close.disabled = true;
      error.hidden = true;
      message.textContent = l("Enregistrement…","Saving…");
      const overrides = {...draft};
      if (retiredLimits) { delete overrides.daily_messages; delete overrides.daily_agent; }
      const body = {version:data.version, plan_id:data.plan.id, overrides};
      const r = await call(path,{method:"POST",body,signal:AbortSignal.timeout(20000)});
      if (!dlg.open) return;
      pending = fields.disabled = close.disabled = false;
      if (r.status === 401) { dlg.close(); return failed(r); }
      if (r.ok && valid(r.data) && r.data.version === data.version + 1 && r.data.plan.id === data.plan.id && !changes(r.data.overrides,overrides).length) {
        dlg.close();
        toast(l("Accès enregistrés pour ","Access saved for ") + user.email);
        return;
      }
      stale = r.status !== 422;
      update();
      error.hidden = false;
      error.textContent = r.status === 409 ? l("Ce compte a changé. Rechargez ses accès avant de continuer.","Account changed. Reload access before continuing.") :
        stale ? l("Enregistrement non confirmé. Vérifiez la version du serveur.","Save not confirmed. Check the server version.") :
          l("Paramètres refusés. Vérifiez les limites et les accès.","Settings rejected. Check limits and permissions.");
      if (stale) error.append(btn(l("Recharger","Reload"),async () => { if (await canLeave()) load(); },"btn-outline btn-small"));
    }},[h("div",{class:"access-fields"},[fields]),h("footer",{},[error,retiredNote,message,reset,save])]);
    dlg.replaceChildren(title, form);
    update();
  }
  load();
}
