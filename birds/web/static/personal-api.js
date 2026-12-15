// Private brief requests use only the signed-in Bird session. Never send a personal model key.
import { accountEmail } from "./account.js";
import { state } from "./core.js";
import { hooks } from "./connectors-data.js";

export const personalOwner = () => accountEmail() || null;

export async function personalRequest(path = "", { method = "GET", body, signal } = {}) {
  const who = personalOwner();
  if (!who) throw new Error("signed_out");
  const bytes = new TextEncoder().encode(who.trim().toLowerCase());
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const headers = { "X-Bird-Personal": Array.from(digest, n => n.toString(16).padStart(2, "0")).join("") };
  if (state.prefs.access) headers["X-Bird-Access"] = state.prefs.access;
  if (body) headers["Content-Type"] = "application/json";
  if (who !== personalOwner()) throw new Error("account_changed");
  const res = await fetch("/api/personal" + path, {
    method, headers, credentials: "same-origin", mode: "same-origin", redirect: "error", cache: "no-store",
    signal: signal || AbortSignal.timeout(24000), body: body ? JSON.stringify(body) : undefined,
  });
  const reply = await res.json();
  if (who !== personalOwner()) throw new Error("account_changed");
  if (!res.ok) throw new Error(reply?.detail?.code || "unavailable");
  return reply;
}

const changed = () => document.dispatchEvent(new Event("bird:personal-changed"));
let channel;
try {
  channel = new BroadcastChannel("bird.personal.changes");
  channel.onmessage = changed;
} catch { /* Single tab */ }

export function personalChanged() {
  changed();
  channel?.postMessage("refresh");
}

export async function openPersonal(trigger, source = "brief") {
  const who = personalOwner();
  const ui = await import("./connectors.js");
  if (!who || who !== personalOwner() || !trigger.isConnected) return;
  // A restored brief can be the first interaction, before the tools menu has loaded.
  if (!hooks.owner()) hooks.owner = accountEmail;
  return ui.openConnectorCatalog(trigger, source);
}
