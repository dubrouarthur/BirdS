// On the account service the server index is authoritative. Before auth,
// after sign-out and with sync disabled, there is no disk-backed fallback.
export const accountHistory = typeof document !== "undefined" &&
  !!document.documentElement?.hasAttribute?.("data-account-history");
export const sessionChats = new Map();
export const sessionFiles = new Map();
export const inTab = key => accountHistory && /^bird\.(?:conv\.|draft\.|convs$|current$|sync$)/.test(key);

export function clearHistory() {
  sessionChats.clear();
  sessionFiles.clear();
  for (const key of ["bird.reopen", "bird.resend", "bird.signin.draft"]) {
    try { sessionStorage.removeItem(key); } catch {}
  }
}
