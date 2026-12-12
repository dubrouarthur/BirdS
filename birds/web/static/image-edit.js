// Only loaded for an explicit edit. Keep a pointer to a turn, never a copy of the pixels in a draft.
import { button, h, icon, state, toast } from "./core.js";

const generated = /^bird-image-([0-9a-f]{8})-v(\d{1,3})\.jpg$/;
const copy = (fr, en) => state.prefs.lang === "en" ? en : fr;
const missing = () => copy("Joignez de nouveau l’image d’origine pour la retoucher.", "Attach the original image again to edit it.");

// A version clicked in an older card must never resolve to the most recent file by accident.
export function locate(conv, { file, turn, index }) {
  const owner = file ? conv.turns.find(t => t.role === "assistant" && t.files?.includes(file)) : turn;
  const name = file ? file.name : turn?.images?.[index]?.name;
  if (!owner?.id || !name || owner.shared || owner.hidden || !conv.turns.includes(owner)) return null;
  return { kind: "photo", source: owner.id, name, index: file ? owner.files.indexOf(file) : index };
}

export function pixels(conv, scope, sent) {
  if (!scope?.source || !Number.isInteger(scope.index) || scope.index < 0) return null;
  const at = conv.turns.findIndex(t => t.id === scope.source && !t.shared && !t.hidden);
  const owner = conv.turns[at];
  if (!owner) return null;
  const { name, index } = scope;
  if (owner.role === "user") {
    const original = sent.get(owner)?.[index];
    return owner.images?.[index]?.name === name && original?.name === name &&
      /^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(original.url) ?
      { images: [{ name, url: original.url }] } : null;
  }
  const file = owner.files?.[index];
  if (owner.role !== "assistant" || file?.name !== name || !generated.test(name) ||
      !file.data || !/^[A-Za-z0-9+/]+={0,2}$/.test(file.data)) return null;
  // Continue the newest image in its own card. An earlier version starts a separate series.
  const newer = conv.turns.slice(at + 1).some(t =>
    !t.hidden && t.role === "assistant" && t.files?.some(f => generated.test(f.name)));
  return newer ? { images: [{ name, url: "data:image/jpeg;base64," + file.data }] } :
    { made: [{ name, content: file.data, turn: Math.min(at, 9998) }] };
}

export function editPayload(conv, user, sent) {
  const at = conv.turns.indexOf(user);
  if (at >= 0 && !conv.turns.slice(0, at).some(t => t.id === user.scope?.source)) return null;
  const ref = pixels(conv, user.scope, sent);
  if (!ref) return null;
  return { ...ref, agent: "auto", attachments: [], messages: [{ role: "user", content: user.content }] };
}

function presets() {
  const en = state.prefs.lang === "en";
  return [
    [en ? "Translate to English" : "En anglais",
      copy("Traduis toutes les inscriptions en anglais, en conservant la mise en page, les illustrations et les noms propres.",
        "Translate every inscription into English. Keep the layout, illustrations and proper names.")],
    [en ? "Cartoon" : "Dessin animé",
      copy("Transforme la photo en dessin animé. Garde les traits du visage, la pose, le cadrage et les couleurs.",
        "Turn the photo into a cartoon. Keep the facial features, pose, framing and colours.")],
    [en ? "Blur background" : "Flouter le fond",
      copy("Floute légèrement l’arrière-plan. Garde le sujet net et le cadrage intact.",
        "Gently blur the background. Keep the subject sharp and the framing intact.")],
  ];
}

function preview(ref) {
  const uri = ref.images?.[0].url;
  const bytes = atob(uri ? uri.split(",")[1] : ref.made[0].content);
  return URL.createObjectURL(new Blob([Uint8Array.from(bytes, c => c.charCodeAt(0))],
    { type: uri ? uri.slice(5, uri.indexOf(";")) : "image/jpeg" }));
}

export function openEdit(detail, sent, submit) {
  if (document.querySelector(".image-edit")) return;
  const conv = state.conv;
  const scope = locate(conv, detail);
  const ref = pixels(conv, scope, sent);
  if (!ref) return toast(missing(), "info");
  let url;
  try { url = preview(ref); } catch { return toast(missing(), "info"); }
  if (!document.getElementById("image-edit-css"))
    document.head.append(h("link", { id: "image-edit-css", rel: "stylesheet", href: new URL("./image-edit.css", import.meta.url).href }));
  const title = copy("Retoucher l’image", "Edit image");
  const field = h("textarea", { id: "edit-instructions", rows: 4, maxlength: 900, required: true,
    placeholder: copy("Ex. Remplace le ciel gris par un ciel de fin d’été.", "Try changing the grey sky to a late summer sunset.") });
  field.value = detail.prompt || "";
  const submitBtn = h("button", { class: "btn btn-primary", type: "submit", disabled: true, "data-act": "image-submit" },
    icon("spark"), copy("Créer une version", "Create a version"));
  const message = h("p", { class: "image-edit-error", role: "alert" });
  const image = h("img", { alt: detail.title || scope.name });
  let loaded = false;
  const update = () => { submitBtn.disabled = !(loaded && field.value.trim()); };
  image.onload = () => { loaded = true; update(); };
  image.onerror = () => { message.textContent = missing(); };
  image.src = url;
  const chips = h("div", { class: "image-presets", role: "group", "aria-label": copy("Idées de retouche", "Edit ideas") });
  for (const [label, text] of presets()) {
    chips.append(button("btn-outline btn-small", "", label, () => {
      field.value = text;
      update();
      field.focus();
    }));
  }
  const close = () => dlg.close();
  const version = generated.exec(scope.name)?.[2];
  const form = h("form", {},
    h("header", {}, h("h2", { id: "edit-title", text: title }),
      button("btn-icon btn-ghost", "cross", copy("Fermer", "Close"), close)),
    h("div", { class: "image-source" }, image,
      h("div", {}, h("strong", { text: detail.title || scope.name }),
        h("p", {}, version && `Version ${version} · `, copy("L’original reste intact.", "The original stays unchanged.")))),
    h("label", { for: field.id, text: copy("Que voulez-vous changer ?", "What would you like to change?") }),
    chips, field,
    h("p", { class: "image-edit-note" }, copy(
      "Seule cette image sera envoyée avec votre consigne. La retouche compte comme une image.",
      "Only this image goes with your instructions. The edit counts as one image.")),
    message,
    h("footer", {}, button("btn-ghost", "", copy("Annuler", "Cancel"), close), submitBtn));
  const dlg = h("dialog", { class: "image-edit", "aria-labelledby": "edit-title" }, form);
  field.addEventListener("input", update);
  field.addEventListener("keydown", e => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); form.requestSubmit(); }
  });
  form.addEventListener("submit", e => {
    e.preventDefault();
    if (submitBtn.disabled || !dlg.open || !field.value.trim()) return;
    if (state.conv !== conv || !pixels(conv, scope, sent)) return void (message.textContent = missing());
    const words = copy("Retouche cette image. ", "Edit this image. ") + field.value.trim();
    if (!submit(words, scope)) {
      message.textContent = state.online === false ? copy("Reconnectez-vous pour envoyer la demande.", "Reconnect to send your request.") :
        copy("Envoi indisponible. Vérifiez le chat avant de réessayer.", "Could not send. Check the chat and try again.");
      return;
    }
    close();
  });
  const back = document.activeElement;
  dlg.addEventListener("close", () => {
    URL.revokeObjectURL(url);
    dlg.remove();
    if (back?.isConnected) back.focus({ preventScroll: true });
  }, { once: true });
  document.body.append(dlg);
  dlg.showModal();
  if (!matchMedia("(pointer: coarse)").matches) field.focus();
}
