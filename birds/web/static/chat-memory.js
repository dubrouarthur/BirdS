// On the account service the server index is authoritative. Before auth,
// after sign-out and with sync disabled, there is no disk-backed fallback.
export const accountHistory = typeof document !== "undefined" &&
  !!document.documentElement?.hasAttribute?.("data-account-history");
export const sessionChats = new Map();
export const sessionFiles = new Map();
export const inTab = key => accountHistory && /^bird\.(?:conv\.|draft\.|convs$|current$|sync$|requests(?:\.synced)?$|brief\.city$|ledger$|footprint\.totals$)/.test(key);

// Neither guest instructions nor the last account’s text belong to this browser.
export function browserPrefs(prefs) {
  if (!accountHistory || !prefs) return prefs;
  const { custom, voice, defaults, ...shared } = prefs;
  return shared;
}

export function forgetPersonalPrefs(prefs) {
  for (const key of ["custom", "voice", "defaults"]) delete prefs[key];
  for (const key of ["requests", "requests.synced", "brief.city", "ledger", "footprint.totals"])
    sessionChats.delete("bird." + key);
}

export function clearHistory() {
  sessionChats.clear();
  sessionFiles.clear();
  for (const key of ["bird.reopen", "bird.resend", "bird.signin.draft"]) {
    try { sessionStorage.removeItem(key); } catch {}
  }
}
