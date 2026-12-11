// The page GitHub sends the person back to after « Se connecter avec GitHub » (codegit_web.py, _oauth_page): it keeps
// the sealed value the server made (never the token: it never reaches this browser) where canvas-git.js reads it,
// then goes back to the conversation. On a refusal it says so, with a way back.

const meta = document.querySelector('meta[name="bird-github"]');
const sealed = meta?.getAttribute("content") || "";
const error = meta?.dataset.error || "";
let back = "/";
try {
  const want = sessionStorage.getItem("bird.github.back") || "/";
  const url = new URL(want, location.origin);
  if (url.origin === location.origin) back = url.pathname + url.search + url.hash; // never another site
  sessionStorage.removeItem("bird.github.back");
} catch {
  /* storage off: the home page */
}

if (sealed && /^[A-Za-z0-9_.~-]{20,4000}$/.test(sealed)) {
  try {
    localStorage.setItem("bird.github", JSON.stringify({ sealed, login: "" }));
    sessionStorage.setItem("bird.github.reopen", "1");
  } catch {
    /* private window: the person connects with a token instead */
  }
  location.replace(back);
} else {
  const fr = (document.documentElement.lang || navigator.language || "fr").startsWith("fr");
  const p = document.querySelector("p") || document.body.appendChild(document.createElement("p"));
  p.setAttribute("role", "alert");
  p.textContent = fr
    ? `La connexion à GitHub n'a pas abouti (${error || "refus"}). Vous pouvez réessayer, ou utiliser un jeton d'accès.`
    : `Connecting to GitHub did not work (${error || "refused"}). You can try again, or use an access token.`;
  const a = document.createElement("a");
  a.href = back;
  a.textContent = fr ? "Revenir à Bird" : "Back to Bird";
  p.after(a);
}
