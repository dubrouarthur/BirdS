// One draft across a provider redirect. The hosted chat stores only a random
// nonce in this tab. The encrypted HTTP-only cookie expires in ten minutes.
import { $, state, t, toast } from "./core.js";
import { accountHistory } from "./chat-memory.js";

const TAB = "bird.signin.tab", LEGACY = "bird.signin.draft";
async function post(path, body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const r = await fetch("/api/auth/sso/draft" + path, {
      method: "POST", mode: "same-origin", redirect: "error", cache: "no-store",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: controller.signal,
    });
    return { status: r.status, data: r.ok ? await r.json() : null };
  } catch { return { status: 0 }; }
  finally { clearTimeout(timer); }
}

export async function leave(link, text, unchanged) {
  const href = link.href;
  if (!link.isConnected || !unchanged()) return "account.sso.err.changed";
  try {
    sessionStorage.removeItem(LEGACY);
    sessionStorage.removeItem(TAB);
    if (text && !accountHistory) sessionStorage.setItem(LEGACY, text);
    if (text && accountHistory) {
      const tab = crypto.randomUUID();
      const { status, data } = await post("", { text, tab });
      if ([413, 422].includes(status)) return "account.sso.err.long";
      if (data?.ok !== true) return "account.sso.err.save";
      if (!link.isConnected || !unchanged()) return "account.sso.err.changed";
      sessionStorage.setItem(TAB, tab);
    }
  } catch {
    if (text && accountHistory) return "account.sso.err.save";
  }
  if (link.dispatchEvent(new Event("bird:sso-ready", { bubbles:true, cancelable:true })))
    location.assign(href);
  return "";
}

async function take() {
  let tab;
  try {
    tab = sessionStorage.getItem(accountHistory ? TAB : LEGACY);
    sessionStorage.removeItem(accountHistory ? TAB : LEGACY);
  } catch { return ""; }
  if (!tab || !accountHistory) return tab || "";
  const result = await post("/take", { tab });
  // Only transient transport failures are retryable. The server consumes
  // the cookie, and only this invocation may populate the composer.
  const { data } = !result.status || result.status >= 500 ? await post("/take", { tab }) : result;
  if (typeof data?.text !== "string" || !data.text) throw Error();
  return data.text;
}

export async function restore(trip, hooks, chat, owner, valid) {
  if (trip.url === "/?office=1") return;
  const draft = await take();
  if (!valid()) return;
  const box = $("composer-input");
  const success = trip.outcome === "ok" && owner;
  if (success) hooks.refresh?.();
  if (draft) {
    // Refuse to replace newer input, merge a guest conversation or send
    // a different question if the user moved on during authentication.
    if (!box || (box.value && (accountHistory || box.value.trim() !== draft)) || trip.edited || chat !== state.conv || state.busy ||
        (accountHistory && (chat?.turns?.length || chat?.attachments?.length)))
      return toast(t("account.sso.err.changed"), "info");
    box.value = draft;
    box.dispatchEvent(new Event("input", { bubbles:true }));
    if (success && valid() && box.value === draft && state.conv === chat) hooks.send?.();
  }
  if (success) toast(t(draft ? "account.welcome.sent" : "account.welcome"), "ok");
}
