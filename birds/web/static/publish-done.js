// The page of the tab that connected Vercel (docs/PUBLISH.md): it tells the Bird tab that asked (through storage:
// a time and an error word, never a token) and says this tab can be closed. No third party is contacted.
const meta = document.querySelector('meta[name="bird-publish"]');
const error = meta?.dataset.error || "";
const fr = !(navigator.language || "fr").toLowerCase().startsWith("en");
const TEXT = {
  ok: fr ? ["Vercel est connecté.", "Vous pouvez fermer cet onglet et revenir à Bird."] : ["Vercel is connected.", "You can close this tab and go back to Bird."],
  declined: fr ? ["Connexion annulée.", "Rien n'a été modifié. Vous pouvez fermer cet onglet et réessayer depuis Bird."] : ["Connection cancelled.", "Nothing was changed. You can close this tab and try again from Bird."],
  failed: fr ? ["La connexion à Vercel n'a pas abouti.", "Rien n'a été modifié. Fermez cet onglet et réessayez depuis Bird."] : ["The connection to Vercel did not finish.", "Nothing was changed. Close this tab and try again from Bird."],
};
const kind = !meta ? "failed" : !error ? "ok" : error === "declined" ? "declined" : "failed";
document.documentElement.lang = fr ? "fr" : "en";
document.title = `${TEXT[kind][0]} · Bird`;
const main = document.querySelector(".pd");
main?.classList.add(`is-${kind}`);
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
