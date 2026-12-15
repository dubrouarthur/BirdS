// On the account service the server index is authoritative. Before auth,
// after sign-out and with sync disabled, there is no disk-backed fallback.
export const accountHistory = typeof document !== "undefined" &&
  !!document.documentElement?.hasAttribute?.("data-account-history");
// This dependency also runs before the app module graph finishes loading.
// No second session refresh in parallel. Discard a response in flight if
// another tab changes the account or revokes sync during startup.
let opening, closeWatch, session;
if (accountHistory && document.getElementById?.("chat-start")) {
  let mode;
  try { mode = JSON.parse(localStorage.getItem("bird.prefs"))?.mode; } catch {}
  if (mode !== "local" && mode !== "user") {
    const channels = [], keys = ["bird.account.changed", "bird.history.changed"];
    const drop = () => { opening = session = null; };
    const storage = e => { if (keys.includes(e.key) && e.newValue) drop(); };
    window.addEventListener("storage", storage);
    try {
      for (const key of keys) {
        const channel = new BroadcastChannel(key);
        channel.onmessage = drop;
        channels.push(channel);
      }
    } catch {}
    opening = fetch("/api/auth/me", { headers: { "X-Bird-Boot": "chat" },
      mode: "same-origin", cache: "no-store", redirect: "error", priority: "high" })
      .then(r => r.ok ? r.json() : null, () => null).catch(() => null);
    closeWatch = () => {
      for (const channel of channels) channel.close();
      window.removeEventListener("storage", storage);
    };
  }
}
export async function openingHealth() {
  const data = await opening;
  if (opening && data?.enabled === true) session = data;
  opening = null;
  if (!session) takeSession();
  return session?.health;
}

export function takeSession() {
  closeWatch?.();
  const data = session;
  session = closeWatch = opening = null;
  return data;
}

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

// A reload can recognise the selected row only after receiving this
// account's index again. Never save an ID, account or message on the device.
let selected, marker;
function writeMarker() {
  try {
    if (selected === undefined || history.state?.birdLayer) return;
    if (history.state?.birdRead || marker) {
      const { birdRead, ...rest } = history.state || {};
      history.replaceState(marker ? { ...rest, birdRead: marker } : rest, "");
    }
  } catch {} // No History API. The list still works.
}
// On phones the drawer owns a temporary entry until history.go(-1) lands.
if (accountHistory) window.addEventListener("popstate", writeMarker);
async function mark(row, at) {
  const bytes = new TextEncoder().encode([at, row.own, row.id].join("|"));
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return btoa(String.fromCharCode(...hash.subarray(0, 16)));
}

export async function selectionMark(row) {
  if (!accountHistory) return;
  const key = row ? row.own + "/" + row.id : "";
  if (key === selected) return;
  selected = key;
  marker = null;
  writeMarker();
  if (!row) return;
  try {
    const at = Date.now(), tag = await mark(row, at);
    if (selected !== key) return;
    marker = { at, tag };
    writeMarker();
  } catch {} // No Web Crypto. Keep the account list.
}

export async function selectedRow(rows, hint) {
  if (hint?.tag && Number.isSafeInteger(hint.at) && hint.at <= Date.now() && Date.now() - hint.at < 86400000) {
    for (let i = 0; i < rows.length; i += 64) {
      const batch = rows.slice(i, i + 64);
      const tags = await Promise.all(batch.map(row => mark(row, hint.at)));
      const hit = tags.indexOf(hint.tag);
      if (hit >= 0) return batch[hit];
    }
  }
}

export function clearHistory() {
  selectionMark();
  takeSession();
  sessionChats.clear();
  sessionFiles.clear();
  for (const key of ["bird.reopen", "bird.resend", "bird.signin.draft"]) {
    try { sessionStorage.removeItem(key); } catch {}
  }
}
