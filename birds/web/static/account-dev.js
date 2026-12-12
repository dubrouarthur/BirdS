import { h, t } from "./core.js";
import { STRINGS } from "./i18n.js";
import { authError } from "./account-data.js";

Object.assign(STRINGS.fr, {
  "account.dev.label": "Compte de test · Développement",
  "account.dev.password": "Mot de passe",
  "account.dev.submit": "Se connecter",
  "account.dev.invalid": "Adresse ou mot de passe incorrect.",
});
Object.assign(STRINGS.en, {
  "account.dev.label": "Test account · Development",
  "account.dev.password": "Password",
  "account.dev.submit": "Sign in",
  "account.dev.invalid": "Incorrect email or password.",
});

// Local test builds only. The password stays in its input until submit, never in the shared draft.
export function devSignIn({ field, call, completeLogin }) {
  const email = field("dev-email", { type: "email", required: true, autocomplete: "username" });
  const password = field("dev-password", { type: "password", required: true, autocomplete: "current-password" });
  const submit = h("button", { class: "btn btn-primary acct-go", type: "submit", text: t("account.dev.submit") });
  const error = h("p", { class: "acct-error", role: "alert", hidden: true });
  const onsubmit = async (e) => {
    e.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    error.hidden = true;
    const pending = call("/api/auth/dev/password", { email: email.value.trim(), password: password.value });
    password.value = "";
    const { ok, status, data } = await pending;
    submit.disabled = false;
    if (ok && data?.account) return completeLogin(data);
    error.textContent = t(status === 401 ? "account.dev.invalid" : authError(status, data?.detail?.code));
    error.hidden = false;
    password.focus();
  };
  return h("details", {}, h("summary", { class: "acct-label", text: t("account.dev.label") }),
    h("form", { class: "acct-form", onsubmit },
      h("label", { class: "acct-label", for: email.id, text: t("account.email.label") }), email,
      h("label", { class: "acct-label", for: password.id, text: t("account.dev.password") }), password,
      submit, error));
}
