// One optional employer programme per Bird account. Never put an invitation in a URL, a log or durable storage.
import { art } from "./art.js";
import { button, h, icon, tr } from "./dom.js";
import { courseStatus, peek, resumeLesson } from "./progress.js";
import { request } from "./sync.js";

const API = "/api/academy/program";
export function invitationCode(raw) {
  const clean = String(raw || "").replace(/[\s-]/g, "").toUpperCase();
  return /^[0-9A-HJKMNP-TV-Z]{16}$/.test(clean) ? clean.match(/.{4}/g).join("-") : "";
}

export const logoURL = (src) => typeof src === "string" && src.length <= 87406 &&
  /^data:image\/png;base64,iVBORw0KGgo[a-zA-Z0-9+/]*={0,2}$/.test(src) ? src : "";

// The page allows local blobs, never arbitrary data: or third-party image URLs. Accept bounded PNG bytes only.
export function partnerLogo(source) {
  const logo = logoURL(source);
  if (!logo) return null;
  try {
    const bytes = Uint8Array.from(atob(logo.split(",")[1]), c => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: "image/png" }));
    const img = h("img", { alt: "", class: "ac-partner-logo", src: url });
    img.onload = img.onerror = () => URL.revokeObjectURL(url);
    return img;
  } catch { return null; }
}

/** A guest receipt still counts towards the public certificate. Partner awards require the learner's own passes.
 *  This is a display hint only. The issuer verifies every signature, subject, course and score server-side. */
export function programmeSteps(program, catalog, progress, account) {
  return program.courses.map((id) => {
    const course = catalog.courses.find(c => c.id === id);
    if (!course?.published) return null;
    const status = courseStatus(progress, id, course.lessons.map(l => l.id));
    const pass = peek(progress.receipts[id]);
    const passed = !!account && pass?.u === account && pass?.c === id;
    const retake = !!pass && !passed;
    const next = resumeLesson(progress, { courses: [course] });
    const suffix = passed ? "" : retake || !next ? "#quiz" : status.seen ? `/${next.lesson}` : "";
    return { course, status, passed, retake, suffix };
  });
}

export function learnerProgram({ sync, t, lang, base, login, go, update }) {
  const copy = (fr, en) => lang === "en" ? en : fr;
  const title = copy("Mon programme", "My programme");
  const joinLabel = copy("J’ai un code entreprise", "I have a company code");
  const unavailable = copy("Programme indisponible pour le moment. Réessayez dans un instant.", "Programme unavailable. Try again shortly.");
  const inactive = copy("Ce programme est fermé. Les cours restent accessibles et les attestations déjà obtenues restent valables.",
    "This programme is closed. You can still take the courses. Existing awards remain valid.");
  const mismatch = copy("Le compte Bird a changé. Vérifiez votre connexion avant de réessayer.", "Your Bird account changed. Check your sign-in before trying again.");
  const enter = copy("Rejoindre le programme", "Join the programme");
  const issue = copy("Obtenir mon attestation", "Get my award");
  const allCourses = copy("Tous les parcours", "All courses");
  const anchor = (href, label, cls) => h("a", { href, data: { nav: "" }, class: cls }, label);
  const primary = { class: "ac-btn ac-btn-primary" };
  let current = null, failed = false, generation = 0, dialog, pending = "";

  function reset() {
    generation++;
    current = null;
    failed = false;
    dialog?.close();
  }

  async function refresh() {
    if (!sync.session) return;
    const account = sync.session.account, turn = ++generation;
    const { status, body } = await request(API);
    if (turn !== generation || sync.session?.account !== account) return;
    const error = status !== 200 || body?.account !== account;
    const next = !error ? body.program : null;
    const changed = failed !== error || current?.id !== next?.id || current?.active !== next?.active;
    failed = error;
    current = next;
    if (changed) update();
  }

  function modal(label, description, ...contents) {
    dialog?.close();
    dialog = h("dialog", { class: "ac-account-dialog ac-enrol", "aria-labelledby": "ac-enrol-heading" });
    const root = dialog;
    root.addEventListener("close", () => root.remove());
    root.append(button([icon("cross"), h("span", { class: "ac-sr", text: t("account.close") })],
      () => root.close(), { class: "ac-icon-btn" }),
    art("oiseau-valises", { lang, sizes: "100px" }), h("h2", { id: "ac-enrol-heading", text: label }),
    h("p", { class: "ac-muted", text: description }), ...contents);
    document.body.append(root);
    root.showModal();
    root.querySelector("input")?.focus();
    return root;
  }

  // A fresh click is required after authentication. A pending code is never itself an enrolment request.
  function join(value = "") {
    if (current) { go(base + "#programme"); return; }
    if (!sync.session && !sync.options.enabled) {
      modal(title, copy("La connexion à un compte Bird est nécessaire. Elle n’est pas disponible pour le moment.",
        "A Bird account is required. Sign-in is currently unavailable."));
      return;
    }
    const owner = sync.session?.account;
    const input = h("input", { id: "ac-company-code", class: "aw-input", type: "text", required: true,
      autocomplete: "off", autocapitalize: "characters", spellcheck: false, value, maxlength: "40",
      placeholder: "XXXX-XXXX-XXXX-XXXX", "aria-describedby": "ac-company-error" });
    const error = h("p", { class: "ac-form-msg", id: "ac-company-error", role: "alert" });
    const submit = h("button", { type: "submit", ...primary, text: owner ? enter : t("account.join") });
    const form = h("form", { class: "ac-form" },
      h("label", { for: input.id, text: copy("Code de l’entreprise", "Company code") }), input, submit, error);
    const root = modal(enter, owner
      ? copy("Ce code ajoute les parcours de votre entreprise à votre accueil. Vous gardez accès à toute l’Academy.",
        "This code adds your company’s courses to your home page. You still have access to the full Academy.")
      : copy("Saisissez le code reçu de votre entreprise. Connectez-vous avec votre compte Bird, puis confirmez votre inscription.",
        "Enter the code from your company. Sign in with your Bird account, then confirm your enrolment."), form);
    form.onsubmit = async ev => {
      ev.preventDefault();
      const code = invitationCode(input.value);
      if (!code) {
        error.textContent = copy("Vérifiez les 16 lettres et chiffres du code.", "Check the 16 letters and digits of your code.");
        input.focus();
        return;
      }
      input.value = code;
      if (!owner) {
        pending = code;
        root.close();
        login();
        return;
      }
      error.textContent = "";
      submit.disabled = true;
      const { status, body } = await request(API + "/join", "POST", { account: owner, code });
      if (!root.open || sync.session?.account !== owner) return;
      submit.disabled = false;
      if (status === 200 && body?.account === owner && body.program) {
        generation++;
        current = body.program;
        failed = false;
        root.close();
        go(base + "#programme");
        return;
      }
      if (status === 409) {
        await refresh();
        if (current) { root.close(); go(base + "#programme"); return; }
      }
      error.textContent = status === 400 ? copy("Code invalide ou expiré. Vérifiez le message de votre entreprise.", "Invalid or expired code. Check your company’s message.")
        : status === 429 ? t("err.rate") : [401, 403].includes(status) ? mismatch : unavailable;
      input.focus();
    };
  }

  function resume(stored) {
    const code = invitationCode(stored || pending);
    pending = "";
    if (!sync.session || !code) return false;
    join(code);
    return true;
  }

  function entry(close) {
    if (!sync.session && !sync.options.enabled) return null;
    return button([icon(current ? "book" : "link"), current ? title : joinLabel], () => {
      close?.();
      join();
    }, { class: "ac-company-entry", "aria-haspopup": current ? null : "dialog" });
  }

  function leave() {
    const owner = sync.session.account, id = current.id;
    const msg = copy("Votre progression dans Bird Academy reste enregistrée. Conservez le lien de votre attestation avant de partir. Il faudra un code valide pour revenir.",
      "Your Bird Academy progress is kept. Save your award link before leaving. You will need a valid code to rejoin.");
    const error = h("p", { class: "ac-form-msg", role: "alert" });
    const action = button(copy("Confirmer mon départ", "Confirm and leave"), async () => {
      action.disabled = true;
      const { status, body } = await request(API, "DELETE", { account: owner, id });
      if (!root.open || sync.session?.account !== owner) return;
      if (status === 200 && body?.account === owner && body.program === null) {
        reset();
        go(base);
        return;
      }
      action.disabled = false;
      error.textContent = [401, 403].includes(status) ? mismatch : unavailable;
    }, primary);
    const root = modal(copy("Quitter le programme ?", "Leave the programme?"), msg, action,
      button(copy("Rester inscrit", "Stay enrolled"), () => root.close(), { class: "ac-alt" }), error);
  }

  function award() {
    const owner = sync.session.account, course = current;
    const input = h("input", { id: "ac-award-name", class: "aw-input", autocomplete: "name", maxlength: "60", required: true });
    const error = h("p", { class: "ac-form-msg", role: "alert" });
    const submit = h("button", { type: "submit", ...primary, text: issue });
    const form = h("form", { class: "ac-form" }, h("label", { for: input.id, text: t("cert.name") }), input, submit, error);
    const root = modal(issue, copy("Toute personne disposant du lien ou du QR code pourra lire votre nom, le nom de l’entreprise et les parcours validés.",
      "Anyone with the link or QR code can see your name, the company and the courses you passed."), form);
    form.onsubmit = async ev => {
      ev.preventDefault();
      const name = input.value.trim().normalize("NFC").replace(/\s+/g, " ");
      if ([...name].length < 2 || !/\p{L}/u.test(name)) { error.textContent = t("cert.invalidName"); input.focus(); return; }
      error.textContent = "";
      submit.disabled = true;
      const { status, body } = await request(API + "/certificate", "POST", {
        name, lang, account: owner, program_id: course.id, receipts: course.courses.map(id => sync.progress.receipts[id]),
      });
      if (!root.open || sync.session?.account !== owner) return;
      submit.disabled = false;
      if (status === 200 && /^[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,64}$/.test(body?.token || "")) {
        sync.progress.award = body.token;
        sync.cache(); // like the full public certificate, the named link never enters the synced payload
        root.close();
        go(base + "/attestation/" + body.token);
        return;
      }
      error.textContent = status === 429 ? t("err.rate") : status === 409 ? inactive
        : status === 400 ? copy("Vérifiez votre nom et les quiz réussis avec ce compte.", "Check your name and that you passed the quizzes with this account.")
        : [401, 403].includes(status) ? mismatch : unavailable;
    };
  }

  function board(catalog, bar) {
    if (!current || !sync.session) return null;
    const steps = programmeSteps(current, catalog, sync.progress, sync.session.account);
    if (steps.some(s => !s) || !steps.length) return h("p", { role: "alert", text: unavailable });
    const passed = steps.filter(x => x.passed).length;
    const next = steps.find(s => !s.passed);
    const count = copy(`${passed} quiz réussi${passed > 1 ? "s" : ""} sur ${steps.length}`, `${passed} of ${steps.length} quizzes passed`);
    const url = step => `${base}/${step.course.id}${step.suffix}`;
    const action = step => step.suffix === "#quiz" ? t("lesson.toQuiz") : step.status.seen || step.passed ? copy("Reprendre", "Resume") : copy("Commencer", "Get started");
    const saved = peek(sync.progress.award)?.p === current.id;
    return h("section", { id: "programme", class: "ac-company", "aria-labelledby": "ac-company-name" },
      h("div", { class: "ac-company-cover" },
        h("div", {}, h("div", { class: "ac-company-id" }, partnerLogo(current.logo),
          h("div", {}, h("p", { class: "ac-kicker", text: title }), h("strong", { text: current.partner }))),
        h("h1", { id: "ac-company-name", tabindex: "-1", text: current.title }),
        h("p", { text: !current.active ? inactive : next
          ? copy("Réussissez le quiz de chaque parcours pour obtenir votre attestation. Aucun examen final n’est nécessaire.", "Pass each course quiz to earn your award. No final exam is required.")
          : copy("Bravo, tous vos quiz sont validés ! Votre attestation est prête.", "You passed every quiz! Your award is ready.") }),
        h("div", { class: "ac-actions" },
          next ? anchor(url(next), [action(next), icon("arrow")], "ac-btn ac-btn-primary") :
            current.active ? button(issue, award, primary) : null,
          saved ? anchor(base + "/attestation/" + sync.progress.award, copy("Voir mon attestation", "View my award"), "ac-btn") : null,
          anchor(base + "#parcours", allCourses, "ac-btn ac-btn-quiet"))),
        h("div", { class: "ac-company-result" }, art(next ? "oiseau-chevalet" : "oiseau-diplome", { lang, sizes: "210px", eager: true }),
          h("strong", { text: count }), bar(passed, steps.length, count))),
      h("ol", { class: "ac-company-steps" }, steps.map((step, index) => {
        const { course, status } = step;
        return h("li", {}, anchor(url(step), [
          h("span", { class: "ac-company-no" }, step.passed ? icon("check") : index + 1),
          art(course.hero, { lang, sizes: "68px" }),
          h("div", {}, h("h2", { text: tr(course.title, lang) }),
            h("small", { text: step.passed ? copy("Quiz réussi", "Quiz passed") :
              step.retake ? copy("Refaites le quiz avec ce compte pour valider ce parcours.", "Retake the quiz with this account for credit.") :
              `${t("course.done", status.done, status.total)} · ${t("course.minutes", course.minutes)}` })),
          h("span", { class: "ac-company-act" }, step.passed ? copy("Revoir", "Review") : action(step), icon("arrow")),
        ], `ac-company-step${step.passed ? " is-done" : step === next ? " is-next" : ""}`));
      })),
      h("footer", {}, button(copy("Quitter le programme", "Leave programme"), leave, { class: "ac-alt" })));
  }

  function back(id) {
    return current?.courses.includes(id) ? anchor(base + "#programme", [icon("back"), title], "ac-company-entry") : null;
  }

  return { refresh, reset, resume, entry, board, back,
    get pending() { return pending; }, cancel: () => { pending = ""; },
    notice: () => failed ? h("p", { class: "ac-banner", role: "alert" }, unavailable, button(t("account.retry"), refresh)) : null,
    onHash() {
      if (location.hash !== "#programme" || current) return;
      history.replaceState(null, "", location.pathname + location.search);
      join();
    },
  };
}
