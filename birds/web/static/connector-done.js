// The page a service's authorization comes back to (birds/web/studio/chat_connectors.py, _page): it keeps the new
// connector where the chat reads it (signed out: the record and its SEALED access, made by the server, never a token
// in clear; signed in: the account already has it), tells the chat's tab (a storage event) and says it is done.
// No inline script (the CSP); every word set with textContent.
import * as D from "./connectors-data.js";
import { CONNECTORS_STRINGS } from "./connectors-i18n.js";

const meta = document.querySelector('meta[name="bird-connector"]');
const lang = (document.documentElement.lang || "fr").startsWith("en") ? "en" : "fr";
const tr = (key, vars = {}) =>
  String(CONNECTORS_STRINGS[lang][key] || key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
const msg = document.getElementById("cn-done-msg") || document.body.appendChild(document.createElement("p"));
const rec = D.doneRecord(meta?.getAttribute("content"));
const error = meta?.dataset.error || "";
const label = (meta?.dataset.label || rec?.label || "").slice(0, 40);

document.body.classList.add("cn-done-page");
const title = document.createElement("h1");
title.textContent = `Bird · ${tr("cn.set.title")}`;
msg.before(title);
if (rec && !error) {
  let saved = !!rec.account;
  try {
    const st = window.localStorage;
    if (!rec.account) saved = !!D.writeLocal(st, D.upsert(D.readLocal(st), rec));
    if (saved) st.setItem(D.DONE_KEY, JSON.stringify({ id: rec.id, account: !!rec.account, at: Date.now() }));
  } catch {
    /* A browser may block storage. An account connection still exists on the server. */
  }
  if (!saved) msg.setAttribute("role", "alert");
  msg.textContent = saved ? tr("cn.done.ok", { name: label || "MCP" }) : tr("cn.storage.error");
} else {
  msg.setAttribute("role", "alert");
  msg.textContent = tr("cn.done.fail", { why: error || tr("cn.error") });
}
const back = document.createElement("a");
back.href = "/";
back.textContent = tr("cn.done.back");
msg.after(back);
