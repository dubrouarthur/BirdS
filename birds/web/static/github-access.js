// One GitHub connection for the catalogue, repository picker and publish dialog.
export const GITHUB = "https://api.githubcopilot.com/mcp/";
export const GH_ID = "c-ca602dd499edea08";

export async function githubAccess(headers) {
  const res = await fetch("/api/code/github/config", { headers, cache: "no-store" });
  if (!res.ok) throw new Error("HTTP " + res.status);
  const cfg = await res.json();
  const oauth = cfg.oauth === true;
  if (cfg.account === true) return { oauth, connection: { sealed: "account", login: "" } };
  if (cfg.signed) return { oauth, connection: null };
  const [{readLocal}, {githubOf}] = await Promise.all([import("./connectors-data.js"), import("./repo-picker-data.js")]);
  let connection = null;
  try {
    const saved = readLocal(localStorage).find(r =>
      r.id === GH_ID && r.url === GITHUB && r.auth.kind === "bearer");
    connection = githubOf(saved || localStorage.getItem("bird.github"));
  } catch { /* browser storage unavailable */ }
  return { oauth, connection };
}

export function startGithub(from) {
  const path = "/api/code/github/oauth/start";
  if (from === "publish") {
    // Keep unsaved work in the original tab. The callback announces success via storage.
    window.open(path, "_blank", "noopener");
    return;
  }
  sessionStorage.setItem("bird.github.from", from);
  sessionStorage.setItem("bird.github.back", location.href);
  location.assign(path);
}
