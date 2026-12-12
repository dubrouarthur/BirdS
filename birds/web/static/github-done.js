// OAuth returns to the same origin. Only the server sees the raw GitHub token.
import { GITHUB, GH_ID } from "./github-access.js";
import { MAX, readLocal, upsert, writeLocal } from "./connectors-data.js";

const meta = document.querySelector('meta[name="bird-github"]');
const sealed = meta?.content || "";
let back = "/", from = "";
try {
  const url = new URL(sessionStorage.getItem("bird.github.back") || "/", location.origin);
  if (url.origin === location.origin && !url.pathname.startsWith("//")) back = url.pathname + url.search + url.hash;
  from = sessionStorage.getItem("bird.github.from") || "";
  sessionStorage.removeItem("bird.github.from");
  sessionStorage.removeItem("bird.github.back");
  sessionStorage.removeItem("bird.repo.reopen");
} catch { /* use home */ }

function finish() {
  if (meta?.dataset.error || meta?.dataset.connector !== GH_ID) return false;
  const account = sealed === "account";
  if (!account) {
    if (!/^[A-Za-z0-9_.~-]{20,10000}$/.test(sealed)) return false;
    const record = { id: GH_ID, label: "GitHub", url: GITHUB, auth: {kind: "bearer"},
      about: { publisher: "GitHub", source: "bird" }, sealed };
    const list = readLocal(localStorage);
    if (!list.some(r => r.id === GH_ID) && list.length >= MAX) return false;
    if (!writeLocal(localStorage, upsert(list, record))) return false;
  }
  localStorage.removeItem("bird.github");
  if (account) localStorage.setItem("bird.github.sync", "1");
  localStorage.setItem("bird.github.connected", String(Date.now()));
  if (from === "project") sessionStorage.setItem("bird.repo.reopen", "1");
  if (from === "catalog") back = "/?connecteurs=1";
  if (!from) window.close();
  location.replace(back);
  return true;
}

let ok = false;
try { ok = finish(); } catch { /* storage disabled */ }
if (!ok) {
  const fr = (navigator.language || "fr").startsWith("fr");
  const p = document.querySelector("p") || document.body.appendChild(document.createElement("p"));
  p.setAttribute("role", "alert");
  p.textContent = fr ? "La connexion à GitHub n’a pas abouti. Réessayez depuis Bird."
    : "GitHub sign-in did not finish. Please try again from Bird.";
  const a = document.createElement("a");
  a.href = back;
  a.textContent = fr ? "Revenir à Bird" : "Back to Bird";
  p.after(a);
}
