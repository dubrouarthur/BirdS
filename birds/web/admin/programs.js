// Academy administration is loaded only when the owner opens its tab.
// The invitation is a one-time display. Never put it in storage or an invitation URL.
const MAX_FILE = 1024 * 1024;
const fileTypes = ["image/png", "image/jpeg", "image/webp"];
export function moveCourse(ids, id, by) {
  const pos = ids.indexOf(id);
  if (pos < 0 || ![-1, 1].includes(by) || pos + by < 0 || pos + by >= ids.length) return ids;
  const reordered = [...ids];
  reordered.splice(pos, 1);
  reordered.splice(pos + by, 0, id);
  return reordered;
}

export function invite(lang, origin, program, code) {
  const link = origin + (lang === "en" ? "/en/academy" : "/academie") + "#programme";
  if (program.self_service) return [program.title, program.partner, "",
    lang === "en" ? "Open your learning path without signing up." : "Ouvrez votre parcours sans inscription.",
    link + "=" + encodeURIComponent(code)].join("\n");
  const name = "Bird Academy × " + program.partner;
  return [name, program.title, "", lang === "en"
    ? "Open the link, sign in with your Bird account and enter the code."
    : "Ouvrez le lien, connectez-vous avec votre compte Bird et saisissez le code.", link, code].join("\n");
}

// Only use same-origin blobs for the preview. The server decodes and normalises each uploaded image.
function showLogo(image, file) {
  const url = URL.createObjectURL(file);
  image.src = url;
  // decode also rejects if the user replaces a logo while it is still loading.
  image.decode().catch(() => {}).finally(() => URL.revokeObjectURL(url));
}
function encoded(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reader.onabort = reject;
    reader.readAsDataURL(file);
  });
}

export function programs(data, { h, call, url, askConfirm, toast, failed, refresh, pages, lang }) {
  if (!document.getElementById("academy-style")) {
    document.head.append(h("link", { id: "academy-style", rel: "stylesheet", href: "/admin/assets/programs.css" }));
  }
  const msg = (fr, en) => lang === "en" ? en : fr;
  const courseTitle = id => data.courses.find(c => c.id === id)?.title[lang] || id;
  const btn = (label, run, cls = "btn-outline", attrs = {}) =>
    h("button", { type: "button", class: "btn " + cls, text: label, onclick: run, ...attrs });
  const errors = {
    bad_partner: msg("Vérifiez le nom du partenaire.", "Check the partner name."),
    bad_title: msg("Vérifiez l’intitulé du parcours.", "Check the programme title."),
    bad_courses: msg("Choisissez au moins un cours disponible.", "Select at least one available course."),
    bad_logo: msg("Choisissez un logo PNG, JPG ou WebP fixe de 1 Mo maximum.", "Choose a still PNG, JPG or WebP logo up to 1 MB."),
    too_large: msg("Le logo dépasse 1 Mo.", "The logo is larger than 1 MB."),
  };
  const labels = {
    revoke: msg("Révoquer le code", "Revoke code"),
    rotate: msg("Nouveau code", "New code"),
    pause: msg("Suspendre", "Pause"),
    resume: msg("Réactiver", "Resume"),
  };
  const notes = {
    revoke: msg("Les inscriptions seront fermées. Les personnes déjà inscrites garderont leur accès.",
      "New enrolments will close. Current learners will keep their access."),
    rotate: msg("Le nouveau code remplacera immédiatement l’ancien. Les personnes déjà inscrites garderont leur accès.",
      "The new code immediately replaces the old one. Current learners will keep their access."),
    pause: msg("Les inscriptions et la délivrance d’attestations seront suspendues. Les attestations émises resteront vérifiables.",
      "Enrolments and new awards will pause. Previously issued awards will remain verifiable."),
    resume: msg("Les personnes inscrites pourront à nouveau obtenir leur attestation. Seul un code valide permettra de nouvelles inscriptions.",
      "Current learners can earn awards again. New enrolments require a valid code."),
  };
  const root = h("section", { class: "pr-root", "aria-labelledby": "pr-heading" });
  const subtitle = h("span", { class: "pr-kicker", text: "Bird Academy" });
  const heading = h("h2", { id: "pr-heading", tabindex: "-1" });
  const head = h("div", { class: "pr-head" }, [h("div", {}, [subtitle, heading])]);
  const cover = h("img", { alt: "", width: 124, height: 124, src: "/static/academy/img/oiseau-academie-480.webp" });
  const newLabel = msg("Configurer un partenaire", "Configure partner");
  const addButton = btn(newLabel, () => compose(), "btn-primary", { id: "pr-new" });
  const report = h("p", { class: "error", role: "alert", hidden: true });
  const failure = (r) => {
    if (r.status === 401) return failed(r);
    report.hidden = false;
    report.textContent = errors[r.code] || (r.status === 0 ?
      msg("Réponse interrompue. Vérifiez la liste avant de réessayer.", "Lost connection. Check the list before trying again.") :
      msg("Modification non confirmée. Actualisez la liste.", "Change not confirmed. Refresh the list."));
    report.scrollIntoView({ block: "nearest" });
  };

  function showInvitation(result) {
    if (!root.isConnected) return;
    const { program, code } = result;
    heading.textContent = msg("Votre invitation est prête", "Your invitation is ready");
    addButton.remove();
    const card = h("div", { class: "pr-result" });
    const body = invite(lang, location.origin, program, code);
    const shared = program.self_service;
    const value = shared ? body.split("\n").at(-1) : code;
    const output = h("code", { id: "pr-code", text: value, tabindex: "0" });
    const copy = async (value) => {
      try {
        await navigator.clipboard.writeText(value);
        toast(msg("Copié dans le presse-papiers.", "Copied to clipboard."));
      } catch {
        const area = h("textarea", { class: "pr-manual", readonly: true,
          "aria-label": msg("Texte à copier", "Text to copy"), rows: 6 });
        card.querySelector("textarea")?.remove();
        area.value = value;
        card.append(area);
        area.focus();
        area.select();
      }
    };
    card.append(
      h("p", { class: "pr-kicker", text: program.partner }),
      h("h3", { text: program.title }), output,
      h("p", { class: "muted", text: shared ? msg(
        "Copiez le lien maintenant. L’ancien lien ne permet plus d’ouvrir le parcours.",
        "Copy the link now. The previous link no longer opens this learning path.") :
        msg("Ce code ne s’affiche qu’une fois. L’invitation contient le lien et le code à transmettre à l’équipe.",
        "This code is shown only once. The invitation includes the link and code to share with your team.") }),
      h("div", { class: "pr-actions" }, [
        btn(msg("Copier l’invitation", "Copy invitation"), () => copy(body), "btn-primary", { id: "pr-copy" }),
        btn(shared ? msg("Copier le lien", "Copy link") : msg("Copier le code", "Copy code"), () => copy(value)),
      ]),
      btn(msg("Retour aux parcours", "Back to programmes"), () => refresh(true), "btn-quiet", { id: "pr-back" })
    );
    root.replaceChildren(head, card);
    output.focus();
  }

  function row(p) {
    const icon = h("img", { alt: "", width: 68, height: 48, class: "pr-mark" });
    if (/^data:image\/png;base64,iVBORw0KGgo[a-zA-Z0-9+/]*={0,2}$/.test(p.logo)) {
      showLogo(icon, new Blob([Uint8Array.from(atob(p.logo.split(",")[1]), ch => ch.charCodeAt(0))], { type: "image/png" }));
    }
    const status = !p.active ? msg("Suspendu", "Paused") : p.self_service ?
      (p.has_code ? msg("Lien actif", "Active link") : msg("Lien révoqué", "Revoked link")) : p.has_code ?
      msg("Inscriptions ouvertes", "Enrolment open") : msg("Inscriptions fermées", "Enrolment closed");
    const count = lang === "en" ? p.enrolled + " enrolled" : p.enrolled + (p.enrolled === 1 ? " inscrit" : " inscrits");
    const actions = h("div", { class: "pr-actions" });
    const actionNames = p.self_service ? { ...labels, rotate: msg("Nouveau lien", "New link"),
      revoke: msg("Révoquer le lien", "Revoke link") } : labels;
    const hints = p.self_service ? {
      rotate: msg("Le nouveau lien remplacera immédiatement l’ancien.", "The new link immediately replaces the old link."),
      revoke: msg("L’équipe ne pourra plus utiliser ce lien.", "The team will no longer be able to use this link."),
      pause: msg("L’accès et les nouvelles attestations seront suspendus.", "Access and new awards will be paused."),
      resume: msg("L’équipe pourra reprendre avec un lien actif.", "The team can resume with an active link."),
    } : notes;
    const change = async action => {
      if (!(await askConfirm({ title: actionNames[action] + " · " + p.partner, body: hints[action], ok: actionNames[action] }))) return;
      if (!root.isConnected) return;
      root.inert = true;
      const r = await call(url + "/" + encodeURIComponent(p.id) + "/" + action, { method: "POST", body: {} });
      root.inert = false;
      if (!root.isConnected) return;
      if (!r.ok) return failure(r);
      if (r.data.code) return showInvitation(r.data);
      toast(msg("Parcours mis à jour.", "Programme updated."));
      refresh(false);
    };
    const options = [p.active ? "pause" : "resume"];
    if (p.active) options.push("rotate");
    if (p.has_code) options.push("revoke");
    for (const action of options)
      actions.append(btn(actionNames[action], () => change(action), action === "revoke" ? "btn-danger-quiet" : "btn-outline", { "data-action": action }));
    return h("article", { class: "pr-item" }, [
      h("div", { class: "pr-summary" }, [p.logo ? icon : null,
        h("div", { class: "pr-name" }, [h("span", { class: "muted", text: p.partner }), h("h3", { text: p.title })]),
        h("span", { class: "pr-state" + (p.active && p.has_code ? " pr-open" : ""), text: status }),
      ]),
      h("details", {}, [
        h("summary", { text: p.courses.length + msg(" cours · ", p.courses.length === 1 ? " course · " : " courses · ") +
          (p.self_service ? msg("Créé sans compte", "Created without an account") : count) }),
        p.self_service && p.contact_email ? h("p", { class: "pr-contact" }, [
          h("strong", { text: msg("Contact déclaré", "Submitted contact") }),
          h("span", { text: [p.contact_first, p.contact_last, p.contact_email].filter(Boolean).join(" ") }),
        ]) : null,
        h("ol", {}, p.courses.map(id => h("li", { text: courseTitle(id) }))),
      ]), actions,
    ]);
  }

  function list() {
    heading.textContent = msg("Parcours personnalisés", "Custom learning paths");
    head.append(addButton);
    root.replaceChildren(head, report);
    if (!data.programs.length) {
      root.append(h("div", { class: "pr-empty" }, [
        cover, h("div", {}, [
          h("h3", { text: msg("Une formation aux couleurs de votre partenaire", "An AI course in your partner’s colours") }),
          h("p", { class: "muted", text: msg("Choisissez les cours et leur ordre. Les participants rejoignent le parcours par code et obtiennent une attestation avec le logo de l’entreprise après les quiz.",
            "Choose the courses and their order. Participants join by code and earn an award with the company logo when they pass the quizzes.") }),
        ]),
      ]));
    } else {
      root.append(...data.programs.map(row));
    }
    if (pages) root.append(pages);
  }

  function compose() {
    addButton.remove();
    report.hidden = true;
    heading.textContent = newLabel;
    const field = (label, input) => h("label", { class: "field" }, [label, input]);
    const input = (id, maxlength, placeholder) => h("input", { id, placeholder, maxlength,
      minlength: 2, required: true, autocomplete: "off", oninput: () => drawPreview() });
    const partner = input("pr-partner", 80, msg("Nom de l’organisation", "Organisation name"));
    const title = input("pr-title", 120, msg("Ex. L’IA au quotidien", "e.g. Everyday AI"));
    const logo = h("input", { type: "file", required: true, accept: fileTypes.join(","), id: "pr-logo" });
    const image = h("img", { alt: "", class: "pr-mark", hidden: true });
    const pick = h("span", { class: "pr-pick", text: msg("Votre logo", "Your logo") });
    const partnerLabel = h("strong");
    const titleLabel = h("h3");
    const preview = h("div", { class: "pr-award" }, [
      h("div", { class: "pr-logos" }, [h("strong", { text: "Bird Academy" }), "×", pick, image]),
      h("div", { class: "pr-kicker", text: msg("Attestation de réussite", "Award of completion") }),
      titleLabel, partnerLabel,
    ]);
    const drawPreview = () => {
      partnerLabel.textContent = partner.value.trim() || msg("Partenaire", "Partner");
      titleLabel.textContent = title.value.trim() || msg("Intitulé du parcours", "Programme title");
    };
    drawPreview();
    logo.onchange = () => {
      const file = logo.files[0];
      const invalid = file && (!fileTypes.includes(file.type) || file.size > MAX_FILE);
      logo.setCustomValidity(invalid ? errors.bad_logo : "");
      image.hidden = !file || !!invalid;
      pick.hidden = !image.hidden;
      if (!image.hidden) showLogo(image, file);
      if (invalid) logo.reportValidity();
    };

    let selected = [];
    const sequence = h("ol", { class: "pr-sequence", "aria-label": msg("Ordre des cours", "Course order") });
    const count = h("p", { class: "muted", role: "status" });
    const order = (focusId, by) => {
      count.textContent = selected.length ? selected.length + msg(" cours sélectionnés sur ", " selected out of ") + data.courses.length :
        msg("Cochez des cours pour composer le parcours.", "Select courses to build the programme.");
      if (selected.length === 1 && lang === "fr") count.textContent = "1 cours sélectionné sur " + data.courses.length;
      sequence.replaceChildren(...selected.map((id, i) => {
        const name = courseTitle(id);
        const arrow = (by, disabled) => btn(by < 0 ? "↑" : "↓", () => {
          selected = moveCourse(selected, id, by);
          order(id, by);
        }, "btn-quiet", { disabled, id: "pr-" + by + "-" + id,
          "aria-label": (by < 0 ? msg("Monter", "Move up") : msg("Descendre", "Move down")) + " · " + name });
        return h("li", {}, [h("strong", { text: String(i + 1) }), h("span", { text: name }),
          arrow(-1, !i), arrow(1, i === selected.length - 1)]);
      }));
      if (focusId) {
        const next = document.getElementById("pr-" + by + "-" + focusId);
        (next.disabled ? document.getElementById("pr-" + (-by) + "-" + focusId) : next).focus();
      }
    };
    const choices = data.courses.map(({ id }) => {
      const box = h("input", { type: "checkbox", value: id });
      box.onchange = () => {
        report.hidden = true;
        selected = box.checked ? [...selected, id] : selected.filter(c => c !== id);
        order();
      };
      return h("label", {}, [box, courseTitle(id)]);
    });
    order();
    const create = h("button", { id: "pr-create", type: "submit", class: "btn btn-primary",
      text: msg("Créer et obtenir le code", "Create and get code") });
    const cancel = btn(msg("Annuler", "Cancel"), () => { report.hidden = true; list(); addButton.focus(); }, "btn-quiet");
    const form = h("form", { class: "pr-builder" }, [
      h("div", { class: "pr-fields" }, [
        field(msg("Partenaire", "Partner"), partner),
        field(msg("Intitulé du parcours", "Programme title"), title),
        field(msg("Logo du partenaire · PNG, JPG ou WebP, 1 Mo maximum", "Partner logo · PNG, JPG or WebP up to 1 MB"), logo),
        h("fieldset", { class: "pr-options" }, [h("legend", { text: msg("Cours à valider", "Required courses") }), ...choices]),
      ]),
      h("aside", { class: "pr-preview" }, [
        h("p", { class: "pr-kicker", text: msg("Aperçu de la personnalisation", "Brand preview") }),
        preview, count, sequence,
      ]),
      h("div", { class: "pr-submit" }, [
        h("p", { class: "muted", text: msg("Vérifiez le logo, le titre et les cours. Une fois le parcours créé, ils sont fixes pour garantir la validité des attestations.",
          "Check the logo, title and courses. These are fixed once you create the programme so issued awards stay valid.") }),
        h("div", { class: "pr-actions" }, [cancel, create]),
      ]),
    ]);
    form.onsubmit = async e => {
      e.preventDefault();
      if (create.disabled) return;
      if (!selected.length) {
        failure({ code: "bad_courses" });
        choices[0]?.querySelector("input").focus();
        return;
      }
      report.hidden = true;
      create.disabled = true;
      form.inert = true;
      try {
        const logoData = await encoded(logo.files[0]);
        const body = { partner: partner.value.trim(), title: title.value.trim(), courses: selected, logo: logoData };
        if (!form.isConnected) return;
        const r = await call(url, { method: "POST", body });
        if (!form.isConnected) return;
        if (!r.ok) return failure(r);
        showInvitation(r.data);
      } catch {
        failure({ code: "bad_logo" });
      } finally {
        form.inert = false;
        create.disabled = false;
      }
    };
    root.replaceChildren(head, report, form);
    partner.focus();
  }
  list();
  return root;
}
