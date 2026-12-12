// The same sign-in routes and return handling as Bird chat. Academy never receives a provider token.
import { legalLinks, providerName, signInReturn, SSO_PROVIDERS, ssoHref } from "../../account-data.js";
import { providerMark } from "../../account-marks.js";
import { art } from "./art.js";
import { button, fill, h, icon, s } from "./dom.js";
import { clearAttempts } from "./quiz.js";
import { request } from "./sync.js";

const RETURN = "bird.academy.signin";
const profile = () => s("svg", { class: "ac-icon", viewBox: "0 0 20 20", "aria-hidden": "true" },
  s("circle", { cx: 10, cy: 6, r: 3.2 }), s("path", { d: "M3 17c0-7.5 14-7.5 14 0" }));

export function accountControls(sync, lang, t, program) {
  const text = (key) => t(`account.${key}`);
  const providers = () => SSO_PROVIDERS.filter((id) => sync.options.providers?.includes(id));
  const offered = () => sync.options.enabled && (sync.options.email_code || providers().length);
  const links = legalLinks("/a-propos/", lang);
  const legal = (key) => h("a", { href: links[key], target: "_blank", rel: "noopener", text: text(key) });
  const returned = signInReturn(location.search, location.pathname, location.hash);
  let dialog, companyCode;
  if (!returned) {
    try { sessionStorage.removeItem(RETURN); } catch { /* unavailable */ }
  } else {
    let url = returned.url;
    try {
      const back = JSON.parse(sessionStorage.getItem(RETURN));
      sessionStorage.removeItem(RETURN);
      if (back?.path === location.pathname && Date.now() - back.time < 900000) {
        if (/^#[a-z0-9-]+$/i.test(back.hash)) url += back.hash;
        companyCode = back.companyCode;
      }
    } catch { /* the server still brought us back to the right course or lesson */ }
    history.replaceState(null, "", url);
  }

  function remember() {
    try {
      sessionStorage.setItem(RETURN, JSON.stringify({ path: location.pathname, hash: location.hash, time: Date.now(), companyCode: program.pending }));
    } catch { /* optional */ }
  }

  function status() {
    if (sync.offline) return text(sync.session ? "paused" : "offline");
    if (sync.session) return text(sync.pending || sync.busy ? "saving" : "saved");
    return "";
  }

  function update() {
    for (const el of document.querySelectorAll(".ac-sync-status")) {
      const next = [status(), sync.localError ? text("localError") : ""].filter(Boolean).join(" ");
      if (el.textContent !== next) el.textContent = next;
    }
    const transfer = dialog?.querySelector(".ac-transfer button");
    if (transfer) transfer.disabled = sync.busy;
    const nav = document.getElementById("ac-account");
    if (nav) {
      nav.classList.toggle("is-warning", sync.offline || sync.localError);
      const label = text(sync.session ? "account" : "signin");
      const warning = sync.localError ? text("localError") : sync.offline ? status() : "";
      nav.setAttribute("aria-label", warning ? `${label}. ${warning}` : label);
      nav.title = warning || status() || label;
    }
  }

  function header() {
    if (!sync.session && !offered() && !sync.offline && !sync.localError) return null;
    const label = text(sync.session ? "account" : "signin");
    return button([profile(), h("span", { text: label })], () => open(), {
      class: `ac-btn ac-account ${sync.session ? "is-member" : ""} ${sync.offline || sync.localError ? "is-warning" : ""}`,
      id: "ac-account", "aria-label": label, "aria-haspopup": "dialog", title: status() || label,
    });
  }

  const note = () => h("p", { class: "ac-sync-status", role: "status", text: status() });

  function invitation() {
    if (sync.session || !offered()) return null;
    return h("aside", { class: "ac-invite", "aria-labelledby": "ac-invite-title" },
      art("oiseau-valises", { lang, sizes: "80px" }),
      h("div", {}, h("h3", { id: "ac-invite-title", text: text("invite") }), h("p", { text: text("same") })),
      button(text("join"), () => open(), { class: "ac-btn", "aria-haspopup": "dialog" }));
  }

  function emailForm() {
    const form = h("form", { class: "ac-form" });
    const error = h("p", { class: "ac-form-msg", role: "alert" });
    let email = "";
    function step(code) {
      const input = h("input", { id: "ac-login-field", class: "aw-input", required: true,
        type: code ? "text" : "email", autocomplete: code ? "one-time-code" : "email",
        maxlength: code ? "6" : "254", inputmode: code ? "numeric" : "email", pattern: code ? "[0-9]{6}" : null });
      const submit = h("button", { class: "ac-btn ac-btn-primary", type: "submit", text: text(code ? "signin" : "send") });
      const change = button(text("change"), () => step(false), { class: "ac-alt" });
      error.textContent = "";
      fill(form, h("label", { for: input.id, text: code ? `${text("code")} ${email}` : text("email") }),
        input, submit, code && change, error);
      if (form.isConnected) input.focus();
      form.onsubmit = async (event) => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = change.disabled = input.disabled = true;
        error.textContent = "";
        if (!code) email = input.value.trim();
        const result = await request(`/api/auth/${code ? "verify" : "start"}`, "POST", code ? { email, code: input.value } : { email });
        if (result.status === 200 && code) {
          const active = form.isConnected && dialog.open;
          await sync.refresh();
          if (active && !program.resume() && (!sync.session || sync.hasGuest)) open(sync.session ? "" : text("failed"));
          return;
        }
        if (!form.isConnected) return;
        if (result.status === 200) return step(true);
        submit.disabled = change.disabled = input.disabled = false;
        error.textContent = result.status === 429 ? t("err.rate") :
          code && [400, 401, 422].includes(result.status) ? text("invalid") : text("failed");
        input.select();
      };
    }
    step(false);
    return form;
  }

  function signIn() {
    if (!offered() || sync.offline) return null;
    // A public certificate address may contain a name in its signed token.
    const next = location.pathname.includes("/attestation/") ? location.pathname.split("/attestation/")[0] : location.pathname.replace(/\/(certificat|certificate)\/[^/]+\/?$/, "/$1");
    return [
      h("p", { class: "ac-muted", text: text("benefit") }),
      providers().map((provider) => h("a", {
        class: "ac-btn ac-sso", href: ssoHref(provider, next),
        on: { click: remember },
      }, providerMark(provider), `${text("sso")} ${providerName({ provider })}`)),
      sync.options.email_code ? emailForm() : null,
      h("p", { class: "ac-muted ac-small" }, text("termsLead"), " ", legal("terms"), " ", text("and"), " ", legal("privacy"), "."),
    ];
  }

  function open(error = "") {
    if (!dialog?.open) {
      dialog = h("dialog", { class: "ac-account-dialog", "aria-labelledby": "ac-account-title" });
      document.body.append(dialog);
      dialog.addEventListener("close", (e) => {
        if (!sync.session) program.cancel();
        e.target.remove();
      });
    }
    const member = !!sync.session;
    const close = () => dialog.close();
    const retry = async (e) => {
      e.currentTarget.disabled = true;
      await sync.refresh();
      if (dialog.open) open();
    };
    const transfer = async (e) => {
      e.currentTarget.disabled = true;
      const ok = await sync.importGuest();
      if (ok) { clearAttempts(""); close(); }
      else if (dialog.open) open(text("importFailed"));
    };
    fill(dialog, button([icon("cross"), h("span", { class: "ac-sr", text: text("close") })], close, { class: "ac-icon-btn" }),
      art("oiseau-academie", { lang, sizes: "82px" }),
      h("h2", { id: "ac-account-title", tabindex: "-1", text: text(member ? "account" : "welcome") }),
      note(), error ? h("p", { class: "ac-form-msg", role: "alert", text: error }) : null,
      sync.offline ? button(text("retry"), retry) : null,
      member ? [
        sync.hasGuest && !sync.offline ? h("div", { class: "ac-transfer" }, h("p", { text: text("transfer") }),
          button(text("import"), transfer, { class: "ac-btn ac-btn-primary" })) : null,
        h("p", { text: text("share") }), h("p", { class: "ac-muted", text: text("private") }),
        program.entry(close),
        h("a", { class: "ac-btn", href: "/#reglages-compte", text: text("manage") }),
      ] : [signIn(), button(text("anon"), close, { class: "ac-alt" })]);
    if (!dialog.open) dialog.showModal();
    update();
    dialog.querySelector("h2").focus();
  }

  function afterReturn() {
    if (!returned) return;
    if (returned.outcome !== "ok" || !sync.session) open(text(returned.outcome === "cancelled" ? "cancel" : "failed"));
    else if (!program.resume(companyCode) && sync.hasGuest) open();
  }

  return { header, invitation, update, afterReturn, note, open, close: () => dialog?.close() };
}
