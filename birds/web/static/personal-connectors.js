// Fixed, read-only sources. The catalogue sees only availability and preferences.
import { button, h, icon, state, t } from "./core.js";
import { rank } from "./connector-discovery.js";
import { personalChanged, personalOwner, personalRequest } from "./personal-api.js";

const sources = ["gmail", "calendar"];
const words = {
  fr: {
    title: "Brief du matin",
    calendar: "Google Agenda",
    mail: "Messages non lus",
    events: "Rendez-vous du jour",
    gmailRead: "Bird affiche l’expéditeur, l’objet et la date de cinq messages non lus au maximum. Le texte et les pièces jointes restent dans Gmail.",
    calendarRead: "Bird affiche le titre et les horaires de huit événements au maximum, pour la journée du brief dans votre agenda principal.",
    privacy: "Autoriser la connexion ajoute cette source au brief. Son contenu reste privé et n’est pas transmis au modèle.",
    guest: "Connectez-vous à votre compte Bird pour personnaliser votre brief.",
    login: "Se connecter à Bird",
    off: "La connexion à Google n’est pas encore disponible sur ce serveur.",
    waiting: "Autorisez l’accès dans la fenêtre Google, puis revenez ici.",
    verify: "Vérifier",
    blocked: "Autorisez les fenêtres contextuelles pour Bird et réessayez.",
    denied: "Autorisation refusée. Vos réglages restent inchangés.",
    expired: "L’autorisation a expiré. Reconnectez-vous.",
    error: "Impossible de vérifier la connexion. Réessayez.",
    limit: "Retirez un connecteur avant d’en ajouter un autre.",
    show: "Afficher dans le brief",
    enabled: "Dans le brief",
    hidden: "Masqué du brief",
    disconnect: "Déconnecter",
    remove: "Bird supprimera son accès à cette source. Si vous retirez aussi l’autorisation dans votre compte Google, les deux sources peuvent être déconnectées.",
    manage: "Gérer les accès Google",
    done: "Accès supprimé de Bird.",
  },
  en: {
    title: "Morning brief",
    calendar: "Google Calendar",
    mail: "Unread messages",
    events: "Today’s events",
    gmailRead: "Bird shows the sender, subject and date of up to five unread inbox messages. The body and attachments stay in Gmail.",
    calendarRead: "Bird shows the titles and times of up to eight events from your primary calendar for the day of the brief.",
    privacy: "Granting access adds this source to your brief. Its contents stay private and are never sent to the model.",
    guest: "Sign in to your Bird account to personalise your brief.",
    login: "Sign in to Bird",
    off: "Google connections aren’t available on this server yet.",
    waiting: "Grant access in the Google window, then return here.",
    verify: "Check connection",
    blocked: "Allow pop-ups for Bird and try again.",
    denied: "Permission declined. Your settings haven’t changed.",
    expired: "Authorisation expired. Connect again.",
    error: "Couldn’t verify the connection. Please try again.",
    limit: "Remove a connector before adding another one.",
    show: "Show in my brief",
    enabled: "In your brief",
    hidden: "Hidden from brief",
    disconnect: "Disconnect",
    remove: "Bird will remove access to this source. Removing permission in your Google account may also disconnect the other source.",
    manage: "Manage Google access",
    done: "Access removed from Bird.",
  },
};

export function briefCatalog(dialog, main, changed) {
  const lang = state.prefs.lang === "en" ? "en" : "fr", w = words[lang];
  const owner = personalOwner();
  const current = () => personalOwner() === owner;
  const checkOwner = () => { if (!current()) dialog.close(); };
  document.addEventListener("bird:account", checkOwner);
  dialog.addEventListener("close", () => document.removeEventListener("bird:account", checkOwner), { once: true });
  const name = s => s === "gmail" ? "Gmail" : w.calendar;
  const mark = s => h("span", { class: "cn-mono" }, icon(s === "gmail" ? "draft_email" : "calendar"));
  let data, pending;
  // Only a successful status response for this account can advertise Google services.
  const available = () => !!owner && current() && data?.available === true;
  const has = s => available() && sources.includes(s) && typeof data.sources?.[s]?.connected === "boolean";
  const connected = s => current() && data?.sources?.[s]?.connected === true;
  const expired = s => connected(s) && data.sources[s].expired;
  const enabled = s => connected(s) && !expired(s) && data.sources[s].enabled === true;
  const statusOf = s => expired(s) ? t("cn.reconnect") : enabled(s) ? w.enabled : w.hidden;
  const count = () => sources.filter(s => has(s) && connected(s)).length;

  async function load() {
    if (!owner || !current()) return;
    try {
      const result = await personalRequest("", { signal: AbortSignal.timeout(6000) });
      if (current()) data = result;
      if (available()) {
        const href = new URL("./personal-connectors.css", import.meta.url).href;
        if (!document.querySelector(`link[href="${href}"]`))
          document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href }));
      }
    } catch { data = null; }
  }

  function filter(query, category, onlyMine) {
    if (!["", "@brief", "@oauth", "@read"].includes(category)) return [];
    return sources.filter(s => {
      if (!has(s) || (onlyMine && !connected(s))) return false;
      const tags = s === "gmail" ? "email messagerie courriel inbox" : "calendar agenda calendrier rendezvous réunion events";
      const search = [name(s), w.title, w[s === "gmail" ? "mail" : "events"], tags, "Google OAuth", t("cn.read")].join(" ");
      return rank({ name: name(s), search }, query) >= 0;
    });
  }

  function append(grid, list, previous, select) {
    grid.append(h("li", { class: "cn-group", role: "presentation" },
      h("h3", null, w.title, h("span", { class: "muted", text: t("cn.read") }))));
    for (const s of list) {
      const label = connected(s) ? statusOf(s) : s === "gmail" ? w.mail : w.events;
      const tile = h("button", { class: "cn-personal", type: "button", "data-personal": s,
        "data-previous": previous === s ? "1" : null, onclick: () => select(s) },
        mark(s), h("span", { class: "cn-id" }, h("strong", { text: name(s) }),
          h("span", { class: "cn-category " + (enabled(s) ? "cn-linked" : "muted"), text: label })),
        icon(enabled(s) ? "check" : "chevron"));
      grid.append(h("li", null, tile));
    }
  }

  function detail(source) {
    const title = h("h3", { class: "cn-name", tabindex: "-1", text: name(source) });
    const pane = h("div", { class: "cn-detail cn-personal-detail" },
      h("div", { class: "cn-head" }, mark(source), h("div", { class: "cn-id" }, title,
        h("span", { class: "cn-category muted", text: w.title + " · " + t("cn.read") }))),
      h("p", { class: "cn-desc", text: w[source + "Read"] }),
      h("p", { class: "cn-policy muted" }, icon("shield"), h("span", { text: w.privacy })));
    const settings = h("div");
    const status = h("p", { class: "cn-personal-status", role: "status", tabindex: "-1" });
    pane.append(settings, status);
    const actions = h("div", { class: "cn-actions" });
    const live = () => pane.isConnected && dialog.open && current();
    const action = (act, label, fn, cls = "btn-primary") =>
      button(cls, null, label, fn, { "data-act": "personal-" + act });
    function update(message = "", focus = false) {
      if (!live()) return;
      actions.replaceChildren();
      settings.replaceChildren();
      status.textContent = message;
      if (!owner) {
        status.textContent = w.guest;
        const login = document.getElementById("nav-account");
        if (login) actions.append(action("login", w.login, () => { dialog.close(); login.click(); }));
      } else if (!data) {
        status.textContent = w.error;
        actions.append(action("retry", t("cn.retry"), () => run(load)));
      } else if (pending) {
        status.textContent = w.waiting;
        actions.append(action("cancel", t("cn.sheet.cancel"), pending.cancel, "btn-outline"),
          action("verify", w.verify, pending.check));
      } else {
        const linked = connected(source);
        if (linked && !expired(source)) {
          const toggle = action("toggle", w.show, toggleBrief, "btn-outline cn-personal-toggle");
          toggle.setAttribute("aria-pressed", String(enabled(source)));
          settings.append(toggle);
        }
        if (linked) actions.append(action("disconnect", w.disconnect, confirm, "btn-outline btn-danger"));
        if (!message && expired(source)) status.textContent = w.expired;
        if (data.available) actions.append(action("connect", t(linked ? "cn.reconnect" : "cn.connect"), authorize));
        else if (!message) status.textContent = w.off;
      }
      if (focus) (settings.querySelector("button") || actions.lastElementChild || title).focus();
    }
    function confirm() {
      settings.replaceChildren(h("p", { class: "cn-desc", text: w.remove }),
        h("a", { class: "link", href: "https://myaccount.google.com/connections", target: "_blank",
          rel: "noopener noreferrer", text: w.manage }));
      status.textContent = "";
      const cancel = action("cancel", t("cn.sheet.cancel"), () => update("", true), "btn-outline");
      actions.replaceChildren(cancel, action("confirm", w.disconnect, remove, "btn-danger-solid"));
      cancel.focus();
    }
    async function run(work) {
      if (!live()) return;
      main.querySelectorAll("button").forEach(el => { el.disabled = true; });
      status.textContent = t("cn.set.loading");
      let message;
      try { message = await work(); }
      catch { message = w.error; await load(); }
      update(message, true);
      changed();
    }
    async function save(path, options) {
      if (!(await personalRequest(path, options)).ok || !current()) throw new Error();
      personalChanged();
      await load();
    }
    function toggleBrief() {
      const next = !enabled(source);
      run(async () => {
        await save("/preferences", { method: "POST", body: { source, enabled: next } });
        return enabled(source) === next ? statusOf(source) : w.error;
      });
    }
    function remove() {
      run(async () => {
        await save("/" + source, { method: "DELETE" });
        return connected(source) ? w.error : w.done;
      });
    }
    async function authorize() {
      if (!live() || pending) return;
      const popup = window.open("about:blank", "_blank", "popup,width=560,height=720");
      if (!popup) return update(w.blocked, true);
      let channel, timer, flow;
      function stop() {
        clearTimeout(timer);
        window.removeEventListener("message", receive);
        channel?.close();
        dialog.removeEventListener("close", cancel);
        pending = null;
        try { popup.close(); } catch {}
      }
      function cancel() {
        stop();
        update("", true);
      }
      async function finish(result) {
        if (pending?.cancel !== cancel) return;
        stop();
        if (!current()) return;
        if (result === "denied" || result === "expired") return update(w[result], true);
        await run(async () => {
          await load();
          if (result === "limit_connectors") return w.limit;
          if ((result === "connected" || result === "check") && connected(source) && !expired(source)) {
            personalChanged();
            return result === "connected" ? t("cn.connected") : statusOf(source);
          }
          return w.error;
        });
      }
      function receive(e) {
        if (e.origin !== location.origin || (e.target === window && e.source !== popup)) return;
        const d = e.data;
        if (d?.type !== "bird:personal" || !flow) return;
        // A missing state cannot identify its tab on a shared channel. Only the exact opener can report it.
        if (e.target === window && d.flow === "" && d.status === "denied") return finish("denied");
        if (d.flow !== flow) return;
        if (d.source === source || (d.source === "" && ["expired", "denied", "unavailable"].includes(d.status)))
          finish(d.status);
      }
      pending = { cancel, check: () => finish("check") };
      window.addEventListener("message", receive);
      dialog.addEventListener("close", cancel, { once: true });
      try {
        channel = new BroadcastChannel("bird.personal.oauth");
        channel.onmessage = receive;
      } catch {}
      timer = setTimeout(() => finish("expired"), 600000);
      update("", true);
      try {
        const res = await personalRequest("/authorize", { method: "POST", body: { source, lang } });
        const url = new URL(res.url);
        if (pending?.cancel !== cancel) return;
        if (!/^[0-9a-f]{32}$/.test(res.flow) || url.origin !== "https://accounts.google.com" || url.username || url.password ||
            url.pathname !== "/o/oauth2/v2/auth" || !live() || popup.closed) throw new Error();
        flow = res.flow;
        popup.location.replace(url.href);
      } catch (e) { finish(e.message); }
    }
    main.replaceChildren(pane, actions);
    update();
    title.focus({ preventScroll: true });
  }
  return { title: w.title, has, filter, append, load, count, detail, leave: () => pending?.cancel() };
}
