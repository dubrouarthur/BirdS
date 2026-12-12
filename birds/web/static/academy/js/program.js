// One optional account enrolment. An invitation link opens a separate programme for this tab only.
import { art } from "./art.js";
import { button, h, icon, tr } from "./dom.js";
import { courseStatus, peek, resumeLesson } from "./progress.js";
import { request } from "./sync.js";

const API = "/api/academy/program";
const INVITE = "bird.academy.invitation";
const AWARD = INVITE + ".award";
const TOKEN = /^[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,64}$/;
export function invitationCode(raw) {
  if (typeof raw !== "string" || raw.length > 48 || !/^[a-zA-Z0-9\s-]+$/.test(raw)) return "";
  const clean = raw.replace(/[\s-]/g, "").toUpperCase();
  return /^[0-9A-HJKMNP-TV-Z]{16}$/.test(clean) ? clean.match(/.{4}/g).join("-") : "";
}

function read(key) {
  try { return sessionStorage.getItem(key) || ""; } catch { return ""; }
}

function store(key, value) {
  try {
    if (value) sessionStorage.setItem(key, value);
    else sessionStorage.removeItem(key);
  } catch { /* private browsing: the current page can still complete the programme */ }
}

// Consume the fragment before rendering links or handling an optional sign-in. Never forward it to a new URL.
function takeInvitation(base) {
  if (!location.hash.startsWith("#programme=") || location.pathname.replace(/\/+$/, "") !== base) return null;
  const raw = location.hash.slice("#programme=".length);
  history.replaceState(history.state, "", location.pathname + location.search);
  return invitationCode(raw);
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

/** Only shared programmes accept guest passes. Signatures, subject, course and score are verified by the issuer. */
export function programmeSteps(program, catalog, progress, account, byLink = false) {
  return program.courses.map((id) => {
    const course = catalog.courses.find(c => c.id === id);
    if (!course?.published) return null;
    const status = courseStatus(progress, id, course.lessons.map(l => l.id));
    const pass = peek(progress.receipts[id]);
    const guest = byLink && program.self_service === true && pass?.k === "course" && pass.u === undefined;
    const passed = pass?.c === id && (guest || (!!account && pass.u === account));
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
  const invalid = copy("Ce lien est invalide ou a expiré. Demandez un nouveau lien à votre entreprise.",
    "This link is invalid or has expired. Ask your company for a new link.");
  const closeShared = copy("Fermer ce programme", "Close this programme");
  const inactive = copy("Ce programme est fermé. Les cours restent accessibles et les attestations déjà obtenues restent valables.",
    "This programme is closed. You can still take the courses. Existing awards remain valid.");
  const mismatch = copy("Le compte Bird a changé. Vérifiez votre connexion avant de réessayer.", "Your Bird account changed. Check your sign-in before trying again.");
  const enter = copy("Rejoindre le programme", "Join the programme");
  const issue = copy("Obtenir mon attestation", "Get my award");
  const allCourses = copy("Tous les parcours", "All courses");
  const anchor = (href, label, cls) => h("a", { href, data: { nav: "" }, class: cls }, label);
  const primary = { class: "ac-btn ac-btn-primary" };
  let current = null, failed = "", generation = 0, dialog, pending = "";
  let shared = invitationCode(read(INVITE)), sharedAward = "", checked = 0;
  const initial = takeInvitation(base);
  if (initial !== null) setShared(initial);

  function setShared(code) {
    if (shared !== code) {
      sharedAward = "";
      store(AWARD, "");
    }
    shared = code;
    checked = 0;
    pending = "";
    store(INVITE, code);
    failed = code ? "" : invalid;
  }

  function reset() {
    generation++;
    current = null;
    failed = "";
    sharedAward = "";
    checked = 0;
    dialog?.close();
  }

  async function refresh() {
    if (failed === invalid) return;
    if (shared) {
      if (current && !failed && Date.now() - checked < 30000) return;
      const turn = ++generation;
      const { status, body } = await request(API + "/preview", "POST", { code: shared });
      if (turn !== generation) return;
      const next = status === 200 && body?.program?.self_service === true && body.program.active ? body.program : null;
      const error = next ? "" : [400, 404, 409].includes(status) ? invalid : status === 429 ? t("err.rate") : unavailable;
      const changed = failed !== error || current?.id !== next?.id;
      current = next;
      failed = error;
      checked = Date.now();
      if (next) {
        try {
          const saved = JSON.parse(read(AWARD) || "null");
          if (saved?.scope === sync.scope && TOKEN.test(saved.token)) sharedAward = saved.token;
        } catch { /* ignore an invalid local cache */ }
      }
      if (changed) update();
      return;
    }
    if (!sync.session) return;
    const account = sync.session.account, turn = ++generation;
    const { status, body } = await request(API);
    if (turn !== generation || sync.session?.account !== account) return;
    const error = status !== 200 || body?.account !== account ? unavailable : "";
    const next = !error ? body.program : null;
    const changed = failed !== error || current?.id !== next?.id || current?.active !== next?.active;
    failed = error;
    current = next;
    if (changed) update();
  }

  function dismiss() {
    setShared("");
    reset();
    go(base);
    refresh();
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
    const owner = sync.session?.account;
    const input = h("input", { id: "ac-company-code", class: "aw-input", type: "text", required: true,
      autocomplete: "off", autocapitalize: "characters", spellcheck: false, value, maxlength: "40",
      placeholder: "XXXX-XXXX-XXXX-XXXX", "aria-describedby": "ac-company-error" });
    const error = h("p", { class: "ac-form-msg", id: "ac-company-error", role: "alert" });
    const submit = h("button", { type: "submit", ...primary, text: owner ? enter : copy("Continuer", "Continue") });
    const form = h("form", { class: "ac-form" },
      h("label", { for: input.id, text: copy("Code de l’entreprise", "Company code") }), input, submit, error);
    const root = modal(enter, owner
      ? copy("Un code partagé ouvre le programme dans cet onglet. Un code d’inscription ajoute le programme à votre compte.",
        "A shared code opens the programme in this tab. An enrolment code adds it to your account.")
      : copy("Avec un code partagé, vous pouvez commencer sans compte. Seuls les programmes avec inscription demandent une connexion.",
        "Start without an account using a shared code. Only programmes with enrolment require sign-in."), form);
    form.onsubmit = async ev => {
      ev.preventDefault();
      if (submit.disabled) return;
      const code = invitationCode(input.value);
      if (!code) {
        error.textContent = copy("Vérifiez les 16 lettres et chiffres du code.", "Check the 16 letters and digits of your code.");
        input.focus();
        return;
      }
      input.value = code;
      error.textContent = "";
      submit.disabled = true;
      input.disabled = true;
      // Check a manually entered code before invoking the older account-based invitation flow.
      if (!value || value !== code) {
        const { status, body } = await request(API + "/preview", "POST", { code });
        if (!root.open || sync.session?.account !== owner) return;
        if (status === 200 && body?.program?.self_service === true && body.program.active) {
          generation++;
          setShared(code);
          current = body.program;
          checked = Date.now();
          root.close();
          go(base + "#programme");
          return;
        }
        if (![400, 404].includes(status) || (!owner && !sync.options.enabled)) {
          submit.disabled = input.disabled = false;
          error.textContent = status === 429 ? t("err.rate") : [400, 404].includes(status) ? invalid : unavailable;
          return;
        }
      }
      if (!owner) {
        pending = code;
        root.close();
        login();
        return;
      }
      const { status, body } = await request(API + "/join", "POST", { account: owner, code });
      if (!root.open || sync.session?.account !== owner) return;
      submit.disabled = input.disabled = false;
      if (status === 200 && body?.account === owner && body.program) {
        generation++;
        setShared("");
        current = body.program;
        failed = "";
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
    const owner = sync.session?.account, course = current, code = shared;
    const input = h("input", { id: "ac-award-name", class: "aw-input", autocomplete: "name", maxlength: "60", required: true });
    const error = h("p", { class: "ac-form-msg", role: "alert" });
    const submit = h("button", { type: "submit", ...primary, text: issue });
    const form = h("form", { class: "ac-form" }, h("label", { for: input.id, text: t("cert.name") }), input, submit, error);
    const root = modal(issue, copy("Toute personne disposant du lien ou du QR code pourra lire votre nom, le nom de l’entreprise et les parcours validés.",
      "Anyone with the link or QR code can see your name, the company and the courses you passed."), form);
    form.onsubmit = async ev => {
      ev.preventDefault();
      if (submit.disabled) return;
      const name = input.value.trim().normalize("NFC").replace(/\s+/g, " ");
      if ([...name].length < 2 || !/\p{L}/u.test(name)) { error.textContent = t("cert.invalidName"); input.focus(); return; }
      error.textContent = "";
      submit.disabled = true;
      const { status, body } = await request(API + "/certificate", "POST", {
        name, lang, ...(code ? { code } : { account: owner }), program_id: course.id,
        receipts: course.courses.map(id => sync.progress.receipts[id]),
      });
      if (!root.open || sync.session?.account !== owner || shared !== code) return;
      submit.disabled = false;
      if (status === 200 && TOKEN.test(body?.token || "")) {
        if (code) {
          sharedAward = body.token;
          store(AWARD, JSON.stringify({ scope: sync.scope, token: sharedAward }));
        } else {
          sync.progress.award = body.token;
          sync.cache(); // the named link never enters the synced payload
        }
        root.close();
        go(base + "/attestation/" + body.token);
        return;
      }
      error.textContent = status === 429 ? t("err.rate") : status === 409 ? inactive
        : code && body?.detail?.code === "invalid_code" ? invalid
        : code && status === 400 ? copy("Vérifiez votre nom et les quiz réussis dans ce navigateur.", "Check your name and that you passed the quizzes in this browser.")
        : status === 400 ? copy("Vérifiez votre nom et les quiz réussis avec ce compte.", "Check your name and that you passed the quizzes with this account.")
        : [401, 403].includes(status) ? mismatch : unavailable;
    };
  }

  function board(catalog, bar) {
    if (!current || (!sync.session && !shared)) return null;
    const steps = programmeSteps(current, catalog, sync.progress, sync.session?.account, !!shared);
    if (steps.some(s => !s) || !steps.length) return h("p", { role: "alert", text: unavailable });
    const passed = steps.filter(x => x.passed).length;
    const next = steps.find(s => !s.passed);
    const count = copy(`${passed} quiz réussi${passed > 1 ? "s" : ""} sur ${steps.length}`,
      `${passed} of ${steps.length} ${steps.length === 1 ? "quiz" : "quizzes"} passed`);
    const url = step => `${base}/${step.course.id}${step.suffix}`;
    const action = step => step.suffix === "#quiz" ? t("lesson.toQuiz") : step.status.seen || step.passed ? copy("Reprendre", "Resume") : copy("Commencer", "Get started");
    const token = shared ? sharedAward : sync.progress.award;
    const saved = peek(token)?.p === current.id && (!shared || !next);
    return h("section", { id: "programme", class: "ac-company", "aria-labelledby": "ac-company-name" },
      h("div", { class: "ac-company-cover" },
        h("div", {}, h("div", { class: "ac-company-id" }, partnerLogo(current.logo),
          h("div", {}, h("p", { class: "ac-kicker", text: shared ? copy("Programme partagé", "Shared programme") : title }),
            h("strong", { text: current.partner }))),
        h("h1", { id: "ac-company-name", tabindex: "-1", text: current.title }),
        shared ? h("p", { class: "ac-muted", text: sync.session
          ? copy("Vos progrès sont liés à votre compte Bird. Ce programme reste ouvert dans cet onglet.",
            "Your progress is linked to your Bird account. This programme stays open in this tab.")
          : copy("Aucun compte requis. Pour reprendre, rouvrez ce lien dans le même navigateur.",
            "No account needed. Reopen the link in this browser to continue where you left off.") }) : null,
        h("p", { text: !current.active ? inactive : next
          ? copy("Réussissez le quiz de chaque parcours pour obtenir votre attestation.", "Pass each course quiz to earn your award.")
          : copy("Bravo, tous vos quiz sont validés ! Votre attestation est prête.", "You passed every quiz! Your award is ready.") }),
        h("div", { class: "ac-actions" },
          next ? anchor(url(next), [action(next), icon("arrow")], "ac-btn ac-btn-primary") :
            current.active && !saved ? button(issue, award, primary) : null,
          saved ? anchor(base + "/attestation/" + token, copy("Voir mon attestation", "View my award"), next ? "ac-btn" : primary.class) : null,
          saved && !next && current.active ? button(t("cert.change"), award, { class: "ac-btn" }) : null,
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
              step.retake && shared ? copy("Refaites le quiz pour valider ce parcours.", "Retake the quiz for credit.") :
              step.retake ? copy("Refaites le quiz avec ce compte pour valider ce parcours.", "Retake the quiz with this account for credit.") :
              `${status.done}/${status.total} ${copy("leçons vérifiées", "lessons checked")} · ${t("course.minutes", course.minutes)}` })),
          h("span", { class: "ac-company-act" }, step.passed ? copy("Revoir", "Review") : action(step), icon("arrow")),
        ], `ac-company-step${step.passed ? " is-done" : step === next ? " is-next" : ""}`));
      })),
      h("footer", {}, shared ? button(closeShared, dismiss, { class: "ac-alt" })
        : button(copy("Quitter le programme", "Leave programme"), leave, { class: "ac-alt" })));
  }

  function back(id) {
    return current?.courses.includes(id) ? anchor(base + "#programme", [icon("back"), title], "ac-company-entry") : null;
  }

  return { refresh, reset, resume, entry, board, back,
    get pending() { return pending; }, cancel: () => { pending = ""; },
    get shared() { return !!shared; },
    notice: () => failed ? h("p", { class: "ac-banner", role: "alert" }, failed,
      failed !== invalid ? button(t("account.retry"), refresh) : null,
      shared || failed === invalid ? button(t("account.close"), dismiss) : null) : null,
    onHash() {
      const code = takeInvitation(base);
      if (code !== null) {
        reset();
        setShared(code);
        update();
        if (code) refresh();
        return;
      }
      if (location.hash !== "#programme" || current) return;
      history.replaceState(null, "", location.pathname + location.search);
      join();
    },
  };
}
