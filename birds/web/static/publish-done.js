// The page of the tab that connected Vercel (docs/PUBLISH.md): it tells the Bird tab that asked (through storage:
// a time and an error word, never a token) and says this tab can be closed. No third party is contacted.
// It speaks the language and wears the theme chosen in Bird (the same browser storage), else the browser's.
const meta = document.querySelector('meta[name="bird-publish"]');
const error = meta?.dataset.error || "";
let prefs = {};
try { prefs = JSON.parse(localStorage.getItem("bird.prefs") || "{}") || {}; } catch { /* storage off or unreadable: the browser's own */ }
const fr = prefs.lang === "fr" || (prefs.lang !== "en" && !(navigator.language || "fr").toLowerCase().startsWith("en"));
if (prefs.theme === "light" || prefs.theme === "dark") document.documentElement.dataset.theme = prefs.theme;
const again = fr ? "Fermez cet onglet et réessayez depuis Bird." : "Close this tab and try again from Bird.";
const TEXT = {
  ok: fr ? ["Vercel est connecté.", "Vous pouvez fermer cet onglet et revenir à Bird."] : ["Vercel is connected.", "You can close this tab and go back to Bird."],
  declined: fr ? ["Connexion annulée.", `Rien n'a été modifié. ${again}`] : ["Connection cancelled.", `Nothing was changed. ${again}`],
  state: fr ? ["La demande de connexion a expiré.", `Rien n'a été modifié. ${again}`] : ["The connection request has expired.", `Nothing was changed. ${again}`],
  account: fr ? ["Connectez-vous à Bird d'abord.", "Votre session Bird est terminée. Fermez cet onglet, connectez-vous, puis réessayez."] : ["Sign in to Bird first.", "Your Bird session has ended. Close this tab, sign in, then try again."],
  origin: fr ? ["Cette page s'ouvre depuis Bird.", "Fermez cet onglet et utilisez le bouton « Connecter Vercel » dans Bird."] : ["This page opens from Bird.", "Close this tab and use the “Connect Vercel” button in Bird."],
  rate: fr ? ["Trop d'essais à la suite.", "Rien n'a été modifié. Fermez cet onglet et réessayez dans quelques minutes."] : ["Too many attempts in a row.", "Nothing was changed. Close this tab and try again in a few minutes."],
  failed: fr ? ["La connexion à Vercel n'a pas abouti.", `Rien n'a été modifié. ${again}`] : ["The connection to Vercel did not finish.", `Nothing was changed. ${again}`],
};
const kind = !meta ? "failed" : !error ? "ok" : TEXT[error] ? error : "failed";
document.documentElement.lang = fr ? "fr" : "en";
document.title = `${TEXT[kind][0]} · Bird`;
const main = document.querySelector(".pd");
main?.classList.add(kind === "ok" ? "is-ok" : "is-failed");
const title = document.querySelector(".pd-title");
if (title) {
  title.textContent = TEXT[kind][0];
  title.setAttribute("role", kind === "ok" ? "status" : "alert");
}
const text = document.querySelector(".pd-text");
if (text) text.textContent = TEXT[kind][1];
try {
  localStorage.setItem("bird.publish.vercel", JSON.stringify({ at: Date.now(), ...(error ? { error } : {}) }));
} catch { /* storage disabled: the Bird tab re-reads the server when the person comes back */ }
