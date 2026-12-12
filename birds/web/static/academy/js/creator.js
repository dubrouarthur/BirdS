// Self-service programme builder. Keep the draft and the invitation in this page only.
import { art } from "./art.js";
import { h, fill, icon, button, tr, live } from "./dom.js";
import { invitationCode } from "./program.js";
import { request } from "./sync.js";

function readLogo(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reader.onabort = reject;
    reader.readAsDataURL(file);
  });
}

export function creator({ main, lang, catalog }) {
  const en = lang === "en";
  const t = (fr, eng) => en ? eng : fr;
  const base = t("/academie", "/en/academy");
  const courses = catalog.courses.filter(c => c.published && c.quiz).slice(0, 8);
  const titleOf = c => tr(c.title, lang);
  const duration = minutes => minutes < 60 ? minutes + " min" :
    Math.floor(minutes / 60) + " h" + (minutes % 60 ? " " + String(minutes % 60).padStart(2, "0") : "");
  const small = text => h("p", { class: "ac-build-note", text });
  const primary = "ac-btn ac-build-primary";
  const titles = [t("Parcours", "Programme"), "Modules", "Contact"];
  const heading = t("Créez un parcours personnalisé", "Create a custom learning path");
  document.title = heading + " · Bird Academy";
  const root = h("article", { class: "ac-build" });
  const announce = live(root);
  let page = 0, pending = false, reading = false, selection = [], logo = "";
  const form = h("form", { class: "ac-build-editor", noValidate: true, method: "post" });
  const controls = h("fieldset");
  const alert = h("p", { class: "ac-build-error", role: "alert", tabindex: "-1", hidden: true });
  const actions = h("div", { class: "ac-build-actions" });
  const steps = h("ol", { class: "ac-build-steps", "aria-label": t("Étapes de création", "Creation steps") });
  const parts = [];
  const preview = h("aside", { class: "ac-build-preview", "aria-label": t("Aperçu du parcours", "Programme preview") });
  const logoBox = h("div", { class: "ac-build-mark", hidden: true });
  const fields = {};
  const errors = {};
  const byPage = {};
  function clearError() {
    alert.hidden = true;
    alert.textContent = "";
  }
  function warn(message, target = alert) {
    alert.textContent = message;
    alert.hidden = false;
    target.focus();
  }
  function field(step, name, label, placeholder, autocomplete, max = 80, min = 1) {
    const id = "build-" + name;
    const err = errors[name] = h("span", { class: "ac-build-invalid", id: id + "-error", hidden: true });
    const input = fields[name] = h("input", { id, name, type: name === "contact_email" ? "email" : "text",
      placeholder, autocomplete, maxLength: max, minLength: min, required: true, "aria-describedby": err.id });
    byPage[name] = step;
    input.addEventListener("input", () => {
      clearError();
      err.hidden = true;
      input.removeAttribute("aria-invalid");
      if (step === 0) previewTitle();
    });
    return h("label", { class: "ac-build-field" }, label, input, err);
  }
  function invalid(name, message) {
    errors[name].textContent = message;
    errors[name].hidden = false;
    fields[name].setAttribute("aria-invalid", "true");
  }
  const emailError = t("Saisissez une adresse e-mail professionnelle valide.", "Enter a valid work email address.");
  const textError = t("Indiquez au moins deux caractères, dont une lettre ou un chiffre.", "Use at least two characters and include a letter or number.");
  const contactError = t("Indiquez un nom valide.", "Enter a valid name.");
  const modulesError = t("Choisissez au moins un module pour continuer.", "Select at least one module to continue.");
  const logoError = t("Choisissez une image fixe PNG, JPEG ou WebP de 1 Mo maximum.", "Choose a still PNG, JPEG or WebP up to 1 MB.");
  function validate() {
    clearError();
    const bad = [];
    for (const [name, input] of Object.entries(fields)) {
      if (byPage[name] !== page) continue;
      const value = input.value.trim().replace(/\s+/gu, " ");
      let message;
      if (input.type === "email") {
        if (!input.validity.valid || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value)) message = emailError;
      } else if (page === 2 && (!/\p{L}/u.test(value) || value.includes("@"))) {
        message = contactError;
      } else if (value.length < input.minLength || !/[\p{L}\p{N}]/u.test(value) || /[<>\p{C}]/u.test(value)) {
        message = page === 0 ? textError : contactError;
      }
      if (message) {
        invalid(name, message);
        bad.push(input);
      }
    }
    if (bad.length) {
      bad[0].focus();
      return false;
    }
    if (page === 0 && logo && !consent.checked) {
      warn(t("Confirmez votre droit d’utiliser le logo ou retirez-le.", "Confirm that you can use the logo or remove it."), consent);
      return false;
    }
    if (page === 1 && !selection.length) {
      warn(modulesError);
      return false;
    }
    return true;
  }

  // A local blob works with Bird's CSP. No third-party URLs or SVGs are accepted.
  const upload = h("input", { type: "file", name: "logo", id: "build-logo", accept: "image/png,image/jpeg,image/webp",
    "aria-label": t("Choisir un logo", "Choose a logo"), "aria-describedby": "build-logo-note" });
  const consent = h("input", { type: "checkbox", on: { change: clearError } });
  const rights = h("label", { class: "ac-build-rights", hidden: true }, consent,
    t("Je confirme avoir le droit d’afficher ce logo sur le parcours et les attestations.", "I have permission to display this logo on the programme and awards."));
  const filename = h("span");
  const remove = button(t("Retirer", "Remove"), () => {
    upload.value = "";
    resetLogo();
    clearError();
    upload.focus();
  }, { hidden: true, class: "ac-btn ac-btn-small" });
  function resetLogo() {
    logo = "";
    filename.textContent = t("Ajouter un logo", "Add a logo");
    logoBox.replaceChildren();
    rights.hidden = remove.hidden = logoBox.hidden = true;
    consent.checked = false;
  }
  resetLogo();
  upload.addEventListener("change", async () => {
    const file = upload.files[0];
    if (!file) return;
    clearError();
    resetLogo();
    reading = upload.disabled = next.disabled = true;
    try {
      if (file.size > 1048576 || !["image/png", "image/jpeg", "image/webp"].includes(file.type)) throw Error();
      const image = h("img", { alt: "", src: URL.createObjectURL(file) });
      try { await image.decode(); } finally { URL.revokeObjectURL(image.src); }
      const w = image.naturalWidth, hgt = image.naturalHeight;
      if (!w || !hgt || Math.max(w, hgt) > 4096 || w * hgt > 8000000) throw Error();
      logo = await readLogo(file);
      logoBox.append(image);
      rights.hidden = remove.hidden = logoBox.hidden = false;
      filename.textContent = file.name;
    } catch {
      upload.value = "";
      warn(logoError);
    } finally {
      reading = upload.disabled = next.disabled = false;
    }
  });
  const intro = h("div", { class: "ac-build-fields" },
    field(0, "title", t("Titre du parcours", "Programme title"), t("Ex. L’IA au quotidien", "e.g. Everyday AI"), "off", 120, 2),
    field(0, "partner", t("Entreprise", "Company"), t("Ex. Atelier Horizon", "e.g. Horizon Studio"), "organization", 80, 2),
    h("div", { class: "ac-build-upload" },
      h("div", {}, t("Logo de l’entreprise ", "Company logo "), h("span", { class: "ac-muted", text: t("(facultatif)", "(optional)") })),
      h("div", { class: "ac-build-file" },
        h("label", {}, h("span", { class: "ac-build-add", "aria-hidden": "true", text: "+" }), filename, upload), remove),
      h("p", { class: "ac-build-note", id: "build-logo-note", text: t("PNG, JPEG ou WebP · 1 Mo maximum", "PNG, JPEG or WebP · Up to 1 MB") }), rights));

  const previewName = h("h3");
  const previewCompany = h("p", { class: "ac-build-org" });
  const previewList = h("ol");
  const previewInfo = h("div", { class: "ac-build-meta" });
  preview.append(h("div", { class: "ac-build-scene" },
    h("p", { text: t("Aperçu", "Preview") }), art("chemin-drapeaux", { eager: true, sizes: "(max-width: 760px) 65vw, 320px" })),
    h("div", { class: "ac-build-summary" }, logoBox, previewCompany, previewName, previewInfo, previewList));
  function previewTitle() {
    previewCompany.textContent = fields.partner.value.trim() || t("Votre entreprise", "Your company");
    previewName.textContent = fields.title.value.trim() || t("Votre parcours", "Your programme");
  }
  const totalTime = () => duration(selection.reduce((sum, c) => sum + c.minutes, 0));
  function updatePreview() {
    previewTitle();
    const n = selection.length;
    fill(previewInfo, n ? [icon("book"), n + (n > 1 ? " modules" : " module"), icon("clock"), totalTime()]
      : t("Choisissez les modules à l’étape suivante.", "Choose the modules in the next step."));
    previewInfo.hidden = !n && page === 1;
    fill(previewList, selection.map(c => h("li", {}, titleOf(c))));
    previewList.hidden = !n;
  }

  const choices = h("div", { class: "ac-build-choices" });
  const stats = h("strong");
  const all = button("", () => {
    selection = selection.length === courses.length ? [] : [...selection, ...courses.filter(c => !selection.includes(c))];
    updateCourses();
    announce(stats.textContent);
  }, { class: "ac-build-all" });
  const modules = h("div", {}, small(t("Sélectionnez un module pour l’ajouter ou le retirer. Utilisez les flèches pour changer l’ordre.", "Select a module to add or remove it. Use the arrows to change the order.")),
    h("div", { class: "ac-build-tally" }, stats, all), choices);
  function updateCourses(focusId, direction = 0) {
    clearError();
    const count = selection.length;
    stats.textContent = count + " / " + courses.length + " modules" + (count ? " · " + totalTime() : "");
    all.textContent = count === courses.length ? t("Tout retirer", "Clear all") : t("Tout ajouter", "Add all");
    const rows = [...selection, ...courses.filter(c => !selection.includes(c))];
    fill(choices, rows.map(c => {
      const index = selection.indexOf(c), active = index >= 0;
      const name = titleOf(c);
      const toggle = button([
        h("span", { class: "ac-build-index", "aria-hidden": "true", text: active ? index + 1 : "+" }),
        h("span", {}, h("strong", { text: name }), h("small", { text: duration(c.minutes) + " · " + c.lessons.length + t(" leçons", " lessons") })),
      ], () => {
        selection = active ? selection.filter(x => x !== c) : [...selection, c];
        updateCourses(c.id);
        announce(stats.textContent);
      }, { class: "ac-build-toggle", "aria-pressed": String(active), id: "module-" + c.id });
      const move = delta => {
        const label = (delta < 0 ? t("Monter ", "Move up ") : t("Descendre ", "Move down ")) + name;
        return button(icon("arrow"), () => {
          const to = index + delta;
          [selection[index], selection[to]] = [selection[to], selection[index]];
          updateCourses(c.id, delta);
          announce(name + " · " + (to + 1) + " / " + count);
        }, { class: "ac-icon-btn", id: "move-" + (delta < 0 ? "up-" : "down-") + c.id,
          title: label, "aria-label": label, disabled: delta < 0 ? index === 0 : index === count - 1 });
      };
      return h("div", { class: active ? "ac-build-option is-chosen" : "ac-build-option" },
        toggle, active && count > 1 && [move(-1), move(1)]);
    }));
    updatePreview();
    if (focusId) {
      const target = direction && choices.querySelector("#move-" + (direction < 0 ? "up-" : "down-") + focusId);
      const current = target && !target.disabled ? target : choices.querySelector("#module-" + focusId);
      current.focus({ preventScroll: true });
      current.scrollIntoView({ block: "nearest" });
    }
  }

  const trap = h("input", { type: "text", name: "website", autocomplete: "off", tabindex: "-1", hidden: true });
  const contact = h("div", { class: "ac-build-fields" },
    h("div", { class: "ac-build-names" },
      field(2, "contact_first", t("Prénom", "First name"), "", "given-name"),
      field(2, "contact_last", t("Nom", "Last name"), "", "family-name")),
    field(2, "contact_email", t("E-mail professionnel", "Work email"), t("vous@entreprise.fr", "you@company.com"), "email", 254),
    trap, h("div", { class: "ac-build-disclosure" }, icon("lock"),
      h("div", {}, small(t("Vos coordonnées sont réservées à l’équipe Bird. Toute personne ayant le lien voit le titre, l’entreprise, le logo éventuel et les modules.", "Only the Bird team receives your contact details. Anyone with the link can see the title, company, optional logo and modules.")),
        h("a", { href: t("/a-propos/confidentialite", "/a-propos/en/privacy"), target: "_blank", rel: "noopener noreferrer",
          text: t("Politique de confidentialité", "Privacy policy") }))));

  const next = h("button", { class: primary, type: "submit" });
  const review = button(t("Aperçu", "Preview"), () => {
    preview.focus({ preventScroll: true });
    preview.scrollIntoView({ block: "start" });
  }, { class: "ac-build-review" });
  preview.tabIndex = -1;
  const previous = button([icon("back"), t("Retour", "Back")], () => draw(page - 1), { class: "ac-btn ac-btn-quiet" });
  const prompts = [
    [t("Votre parcours", "Your programme"), intro],
    [t("Choisissez vos modules", "Choose your modules"), modules],
    [t("Vos coordonnées", "Your contact details"), contact],
  ];
  for (const [title, content] of prompts) {
    const part = h("div", { class: "ac-build-part" }, h("h2", { tabindex: "-1", text: title }), content);
    parts.push(part);
    controls.append(part);
  }
  controls.append(alert, actions);
  form.append(steps, controls);
  function draw(index, focus = true) {
    page = index;
    form.dataset.step = String(index + 1);
    parts.forEach((p, i) => { p.hidden = i !== index; });
    fill(steps, titles.map((name, i) => h("li", { "aria-current": i === page ? "step" : null },
      h("span", {}, i < page ? icon("check") : String(i + 1)), name)));
    previous.hidden = !page;
    fill(next, page === 2 ? t("Créer le lien", "Create link") : t("Continuer", "Continue"), icon(page === 2 ? "link" : "arrow"));
    review.hidden = page === 1;
    fill(actions, previous, review, next);
    if (page === 1) updateCourses();
    else updatePreview();
    clearError();
    if (focus) {
      parts[page].querySelector("h2").focus({ preventScroll: true });
      form.scrollIntoView({ block: "start" });
    }
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (pending || reading || !validate()) return;
    if (page < 2) { draw(page + 1); return; }
    pending = controls.disabled = true;
    next.textContent = t("Création…", "Creating…");
    const details = Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.value.trim()]));
    const { status, body } = await request("/api/academy/program/create", "POST", {
      ...details, courses: selection.map(c => c.id), logo, lang, website: trap.value,
    });
    if (!root.isConnected) return;
    pending = controls.disabled = false;
    const prefix = base + "#programme=";
    const code = typeof body?.url === "string" && body.url.startsWith(prefix) ? invitationCode(body.url.slice(prefix.length)) : "";
    if (status >= 200 && status < 300 && code) {
      complete(location.origin + base + "#programme=" + code);
      return;
    }
    draw(2, false);
    const reason = body?.detail?.code || body?.error?.code || body?.error;
    const name = typeof reason === "string" ? reason.replace(/^bad_/, "") : "";
    if (Object.hasOwn(fields, name)) {
      draw(byPage[name]);
      invalid(name, name === "contact_email" ? emailError : byPage[name] === 0 ? textError : contactError);
      fields[name].focus();
    } else if (reason === "bad_logo" || reason === "too_large" || status === 413) {
      draw(0);
      warn(logoError);
    } else if (reason === "bad_courses" || reason === "courses_missing") {
      draw(1);
      warn(t("Vérifiez les modules sélectionnés.", "Review your selected modules."));
    } else {
      warn(status === 429 || reason === "rate_limited" ?
        t("Trop de tentatives. Patientez avant de réessayer.", "Too many attempts. Please wait before trying again.") :
        t("Impossible de créer le lien pour le moment. Réessayez dans quelques instants.", "We couldn’t create the link. Please try again shortly."));
    }
  });

  function complete(url) {
    const field = h("input", { type: "url", readOnly: true, value: url, "aria-label": t("Lien du parcours", "Programme link"),
      on: { click: e => e.target.select() } });
    const copied = h("p", { class: "ac-build-note", role: "status" });
    const copy = button([icon("link"), t("Copier le lien", "Copy link")], async () => {
      try {
        await navigator.clipboard.writeText(url);
        fill(copy, icon("check"), t("Lien copié", "Link copied"));
        announce(copy.textContent);
      } catch {
        field.focus();
        field.select();
        copied.textContent = t("Le lien est sélectionné. Copiez-le avec votre appareil.", "The link is selected. Use your device’s copy command.");
      }
    }, { class: primary });
    const title = h("h2", { tabindex: "-1", text: t("Votre lien est prêt", "Your link is ready") });
    fill(form, h("div", { class: "ac-build-done" }, art("oiseau-content", { eager: true }), title,
      small(t("Conservez ce lien et envoyez-le aux membres de votre équipe. Ils peuvent commencer sans créer de compte.", "Save this link and send it to your team. They can start without an account.")),
      field, h("div", { class: "ac-build-actions" }, copy,
        h("a", { class: "ac-btn", href: url, target: "_blank", rel: "noreferrer noopener" }, t("Ouvrir le parcours", "Open programme"), icon("external"))), copied));
    title.focus({ preventScroll: true });
    form.scrollIntoView({ block: "start" });
  }
  root.append(h("div", { class: "ac-build-banner" },
      h("a", { href: base, class: "ac-build-back", data: { nav: "" } }, icon("back"), "Bird Academy"),
      art("oiseau-tailleur", { cls: "ac-build-bird" })),
    h("h1", { tabindex: "-1", text: heading }),
    h("p", { class: "ac-build-lead", text: t("Composez une formation à l’IA pour votre équipe et partagez-la par lien, sans inscription.", "Build an AI course for your team and share it with a link. No account needed.") }),
    h("div", { class: "ac-build-grid" }, form, preview));
  fill(main, root);
  draw(0, false);
}
