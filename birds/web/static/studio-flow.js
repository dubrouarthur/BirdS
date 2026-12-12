// Studio has a single source of truth. Ordered blocks serialize to plain, portable agent instructions.
import { h, icon, t } from "./core.js";
import { sheet } from "./lazy.js";
import { enabledMcpTools } from "./studio-data.js";

const headings = { fr: "## Étapes de travail", en: "## Working steps" };
const maxSteps = 12;

export function readFlow(text, lang) {
  // Only reopen a complete, numbered suffix. Preserve unrelated lists and malformed or edited prose verbatim.
  const index = text.lastIndexOf("\n\n## ");
  const [title, ...lines] = text.slice(index < 0 ? 0 : index + 2).split("\n");
  if (Object.values(headings).includes(title) && lines.length && lines.length <= maxSteps &&
      lines.every((line, i) => line.startsWith(`${i + 1}. `) && line.slice(line.indexOf(" ") + 1).trim())) {
    return { title, goal: index < 0 ? "" : text.slice(0, index), steps: lines.map(line => line.slice(line.indexOf(" ") + 1)) };
  }
  return { title: headings[lang], goal: text, steps: [] };
}

export function instructions({ title, goal, steps }) {
  if (!steps.length) return goal;
  return (goal ? goal + "\n\n" : "") + title + "\n" + steps.map((step, i) => `${i + 1}. ${step}`).join("\n");
}

export function showFlow(field, open, control, host) {
  sheet("studio-flow.css");
  const fr = host.lang === "fr";
  const model = readFlow(control.value, host.lang);
  const { steps } = model;
  const hint = field.querySelector(".sd-hint");
  const btn = (label, glyph, onclick, props = {}) => h("button", {
    type: "button", title: label, "aria-label": label, onclick, ...props,
  }, icon(glyph));
  const text = fr ? "Texte" : "Text";
  const closeButton = h("button", { id: "sd-flow-close", type: "button", class: "btn btn-quiet btn-small", onclick: close },
    icon("edit"), text);
  const notice = h("div", { class: "sf-notice", role: "status" });
  const title = h("strong", { class: "sf-name" });
  const goal = h("textarea", { id: "sd-flow-goal", class: "sf-goal", rows: 3, placeholder: control.placeholder,
    "aria-label": fr ? "Mission de l’agent" : "Agent instructions" });
  goal.value = model.goal;
  const list = h("ol", { class: "sf-list" });
  const next = h("input", { id: "sd-flow-next", autocomplete: "off", placeholder: fr ? "Ajouter une étape…" : "Add a step…",
    "aria-label": fr ? "Nouvelle étape" : "New step" });
  const addButton = btn(fr ? "Ajouter l’étape" : "Add step", "plus", add, {id: "sd-flow-add"});
  const capabilities = [
    ["sources", "studio.src.title", a => a.knowledge.length],
    ["tools", "studio.f.tools", a => a.tools.length],
    ["skills", "studio.f.skills", a => a.skills.length],
    ["servers", "studio.f.servers", enabledMcpTools],
  ].map(([key, label, count]) => {
    const n = h("span");
    const el = h("button", { type: "button", onclick: () => host.jump("sd-s-" + key) }, t(label), n);
    return { el, count, n };
  });
  const root = h("section", { id: "sd-flow", class: "sf", "aria-label": fr ? "Parcours de l’agent" : "Agent flow" },
    h("div", { class: "sf-start" }, icon("chat"), fr ? "Demande" : "Request"),
    h("div", { class: "sf-node sf-agent" },
      h("div", { class: "sf-heading" }, icon("spark"), title), goal,
      h("div", { class: "sf-caps" }, capabilities.map(x => x.el))),
    list,
    h("div", { class: "sf-node sf-add" }, next, addButton),
    h("div", { class: "sf-node sf-end" }, icon("check"), fr ? "Réponse" : "Response",
      h("button", { id: "sd-flow-test", type: "button", onclick: host.test }, icon("play"), fr ? "Tester" : "Test")),
    notice, h("p", { class: "sd-hint", text: fr ? "Ces étapes guident l’agent. Il choisit les outils à utiliser."
      : "These steps guide the agent. It decides which tools to use." }));

  function close() {
    host.linkGoal(control.id);
    root.remove();
    closeButton.remove();
    open.hidden = control.hidden = hint.hidden = false;
    open.setAttribute("aria-expanded", "false");
    host.close();
    control.focus({ preventScroll: true });
  }
  function apply() {
    const value = instructions(model);
    if (value.length > control.maxLength) {
      notice.textContent = fr ? "Limite des consignes atteinte. Raccourcissez le texte." : "Instruction limit reached. Shorten the text.";
      return false;
    }
    notice.textContent = "";
    control.value = value;
    control.dispatchEvent(new Event("input", { bubbles: true }));
    return true;
  }
  function add() {
    const step = next.value.trim();
    if (!step || steps.length >= maxSteps) return next.focus();
    steps.push(step);
    if (!apply()) { steps.pop(); return; }
    next.value = "";
    redraw();
    (next.disabled ? list.lastChild.querySelector("input") : next).focus();
  }
  function move(i, by) {
    const [step] = steps.splice(i, 1);
    if (by) steps.splice(i + by, 0, step);
    apply();
    redraw();
    (list.children[Math.min(steps.length - 1, i + by)]?.querySelector("input") || next).focus();
  }
  let dragged = null;
  function row(step, i) {
    const label = (fr ? "Étape " : "Step ") + (i + 1);
    const edit = h("input", { "aria-label": label, title: step, autocomplete: "off" });
    edit.value = step;
    edit.addEventListener("input", () => {
      if (!edit.value.trim()) return;
      const old = steps[i];
      steps[i] = edit.value.trim();
      if (!apply()) edit.value = steps[i] = old;
      edit.title = steps[i];
    });
    edit.addEventListener("blur", () => { edit.value = steps[i]; });
    const handle = h("span", { class: "sf-number", draggable: "true", text: String(i + 1) });
    const item = h("li", { class: "sf-node sf-step" }, handle, edit,
      btn((fr ? "Monter" : "Move up") + " · " + label, "down", () => move(i, -1), { "data-move": "up", disabled: !i }),
      btn((fr ? "Descendre" : "Move down") + " · " + label, "down", () => move(i, 1), { "data-move": "down", disabled: i === steps.length - 1 }),
      btn((fr ? "Supprimer" : "Remove") + " · " + label, "trash", () => move(i, 0), { "data-remove": "" }));
    handle.ondragstart = e => { dragged = i; e.dataTransfer.setData("text/plain", String(i + 1)); };
    handle.ondragend = () => { dragged = null; };
    item.ondragover = e => { if (dragged !== null) e.preventDefault(); };
    item.ondrop = e => {
      if (dragged === null) return;
      e.preventDefault();
      if (i !== dragged) move(dragged, i - dragged);
      dragged = null;
    };
    return item;
  }
  function redraw() {
    list.replaceChildren(...steps.map(row));
    next.disabled = addButton.disabled = steps.length >= maxSteps;
    if (next.disabled) notice.textContent = fr ? "12 étapes maximum." : "12 steps maximum.";
  }
  next.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); add(); }
  });
  goal.oninput = () => {
    const old = model.goal;
    model.goal = goal.value;
    if (!apply()) goal.value = model.goal = old;
  };
  field.firstChild.append(closeButton);
  open.setAttribute("aria-expanded", "true");
  open.hidden = control.hidden = hint.hidden = true;
  control.after(root);
  host.linkGoal(goal.id);
  redraw();
  field.scrollIntoView({ block: "start" });
  closeButton.focus({ preventScroll: true });
  return { close, refresh(a) {
    title.textContent = a.name.trim() || t("studio.untitled");
    for (const { count, n } of capabilities) n.textContent = String(count(a));
  } };
}
