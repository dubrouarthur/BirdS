// Optional consent and Studio transfer UI. Only loaded for a signed-in account on demand.
import { $, button, h, icon, state, t } from "./core.js";
import { skillText } from "./studio-data.js";
import { load as loadStudio } from "./studio-lib.js";
import { legalLinks } from "./account-data.js";

export function makeSheet({
  ws, adoptProviders, syncOn, adopt, api, resetConsent, adoptPending, historyOnly, historyOffer,
  firstOpen, answer, questionsLeft, laterBoth,
}) {
  // Copy only the agents shown at consent and their linked skills. Never include
  // credentials, server definitions, local sources, drafts or history.
  async function copyStudio(signal) {
    const lib = ws.studio;
    const agents = lib.agents.map(a => {
      const spec = { mcp: [], knowledge: [] };
      for (const key of ["id", "name", "description", "instructions", "color", "reflexion", "starters", "tools", "skills"]) {
        const value = a[key];
        if (value === undefined) continue;
        if (typeof value !== "string" && !(Array.isArray(value) && value.every(v => typeof v === "string"))) throw Error();
        spec[key] = value;
      }
      return spec;
    });
    const needed = new Set(agents.flatMap(a => a.skills));
    const skills = (lib.skills || []).filter(s => needed.has(s.id)).map(s => ({ id: s.id, text: skillText(s) }));
    const body = { owner: ws.owner, agents, skills };
    const { ok, data, status } = await api("/api/studio/import", { method: "POST", body, signal });
    if (ok && data?.ok === true && ["agents", "skills"].every(k => Array.isArray(data[k]) &&
        data[k].length === body[k].length && data[k].every((id, i) => id === body[k][i].id))) return;
    if (data?.detail?.code === "import_conflict") return "ws.step2.conflict";
    return status === 409 || status === 422 ? "ws.step2.review" : "ws.step2.failed";
  }

  function openConsent({ step = 1 } = {}) {
    ws.sheetShown = true;
    let dlg = $("ws-consent");
    if (!dlg) {
      dlg = h("dialog", { id: "ws-consent", class: "ws-sheet", "aria-labelledby": "ws-consent-title", "aria-modal": "true" });
      dlg.addEventListener("cancel", (e) => {
        e.preventDefault();
        ws.transfer?.abort();
        laterBoth();
        dlg.close();
      });
      dlg.addEventListener("close", () => {
        if ($("ws-studio-import")?.offsetWidth) $("ws-studio-import").focus({ preventScroll: true });
        else if (!document.querySelector("dialog[open]")) $("composer-input")?.focus({ preventScroll: true });
      });
      document.body.append(dlg);
    }
    paintConsent(step);
    if (!dlg.open) dlg.showModal();
    dlg.querySelector("[data-ws-focus]")?.focus();
  }

  function adoptionCard(dlg) {
    const list = ws.adopt, n = list.length, k = ws.studio?.agents?.length;
    const extra = [...adoptProviders].filter(p => p.count());
    const label = n ? t(n === 1 ? "ws.step2.add.one" : "ws.step2.add", { n }) : extra[0]?.add(n);
    const agents = k && t(k === 1 ? "ws.step2.agent" : "ws.step2.agents", { k, name: ws.studio.agents[0]?.name });
    const pick = k && label ? h("input", { type: "checkbox", id: "ws-studio-add", "aria-describedby": "ws-scope" }) : null;
    const error = h("p", { class: "ws-error", role: "alert", hidden: true });
    const submit = button("btn-primary", "", label || t("ws.step2.copy"), accept, { "data-ws-focus": "", "data-act": "ws-adopt" });
    const keep = button("btn-outline", "", t("ws.step2.keep"), () => (adopt(false), dlg.close()), { "data-act": "ws-keep" });
    if (pick) pick.onchange = () => {
      error.hidden = true;
      submit.textContent = pick.checked ? t("ws.step2.copy") : label;
    };
    async function accept() {
      if (list !== ws.adopt || !syncOn() || ws.transfer) return;
      if (k && (!pick || pick.checked)) {
        submit.textContent = t("ws.step2.busy");
        keep.textContent = t("ws.close");
        const ctrl = ws.transfer = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 20000);
        error.hidden = true;
        submit.disabled = keep.disabled = true;
        if (pick) pick.disabled = true;
        const failed = await copyStudio(ctrl.signal).catch(() => "ws.step2.review");
        clearTimeout(timer);
        ws.transfer = null;
        if (list !== ws.adopt || !dlg.open) return;
        if (!syncOn()) return resetConsent();
        if (failed) {
          error.textContent = t(failed);
          error.hidden = false;
          submit.disabled = keep.disabled = false;
          if (failed === "ws.step2.failed") {
            if (pick) pick.disabled = false;
            submit.textContent = t("turn.retry");
          } else if (pick) {
            pick.checked = false;
            submit.textContent = label;
          } else {
            const view = button("btn-primary", "", t("ws.step2.open"), () => {
              adopt(false);
              dlg.close();
              loadStudio({ force: true });
              $("nav-studio").click();
            });
            submit.replaceWith(view);
            view.focus();
            return;
          }
          submit.focus();
          return;
        }
        ws.st.studioMoved = true;
        loadStudio({ force: true }).catch(() => {});
      }
      adopt(true);
      dlg.close();
    }
    dlg.replaceChildren(h("div", { class: "ws-card" },
      h("div", { class: "ws-grip", "aria-hidden": "true" }),
      h("h2", { id: "ws-consent-title", class: "ws-title", text: n ? t("ws.step2.title") : extra.length ? t("ws.step2.title.other") : agents }),
      n ? h("p", { class: "ws-body", text: t(n === 1 ? "ws.step2.body.one" : "ws.step2.body", { n }) }) : null,
      ...extra.map(p => h("p", { class: "ws-body", "data-adopt": "extra", text: p.note(n) })),
      pick && h("label", { class: "check" }, pick, h("span", { class: "check-title", text: agents })),
      k && h("p", { class: "ws-body", id: "ws-scope", text: t("ws.step2.scope") }),
      k > 1 && h("details", { class: "ws-more" }, h("summary", { text: t("ws.step2.list") }),
        h("ul", { class: "ws-examples" }, ws.studio.agents.map(a => h("li", { text: a?.name })))),
      error, h("div", { class: "ws-actions ws-actions-col" }, submit, keep)));
  }

  function paintConsent(step) {
    const dlg = $("ws-consent");
    if (!dlg) return;
    if (step === 2 && adoptPending()) return adoptionCard(dlg);
    const info = ws.info || {};
    const history = historyOffer(info) || !!ws.answers.history;
    const extra = (kind) =>
      kind === "memory"
        ? [
            h("ul", { class: "ws-examples", "aria-label": t("ws.mem.examples") }, ["ws.mem.ex1", "ws.mem.ex2", "ws.mem.ex3"].map((k) => h("li", { text: t(k) }))),
            h("p", { class: "ws-trust" }, icon("shield"), h("span", { text: t("ws.mem.trust") })),
          ]
        : [h("details", { class: "ws-more" }, h("summary", { text: t("ws.sync.never") }), h("p", { class: "ws-body", text: t("ws.sync.never.body") }))]; // prettier-ignore
    const row = (kind, q, body, available) => {
      if (!available) return null;
      const chosen = ws.changing === kind ? null : ws.answers[kind];
      return h(
        "section",
        { class: `ws-q${chosen ? " is-done" : ""}`, "aria-labelledby": `ws-q-${kind}` },
        h("div", { class: "ws-q-icon", "aria-hidden": "true" }, icon(kind === "memory" ? "spark" : "monitor")),
        h(
          "div",
          { class: "ws-q-text" },
          h("h3", { id: `ws-q-${kind}`, class: "ws-q-title", text: t(q) }),
          h("p", { class: "ws-body", text: t(body) }),
          ...extra(kind),
          chosen
            ? h(
                "div",
                { class: "ws-chosen-row" },
                h("p", { class: `ws-chosen ws-chosen-${chosen}`, role: "status" }, icon(chosen === "yes" ? "check" : "minus"), h("span", { text: t(`ws.chosen.${chosen}`) })),
                kind !== "history" && h("button", { class: "link ws-change", type: "button", text: t("ws.change"), "aria-label": t("ws.change.aria", { q: t(q) }), "data-act": `ws-${kind}-change`, onclick: () => ((ws.changing = kind), paintConsent(1), $("ws-consent")?.querySelector(`[data-act="ws-${kind}-yes"]`)?.focus()) }),
              )
            : h(
                "div",
                { class: "ws-actions" },
                button("btn-primary", "", t("ws.yes"), () => answer(kind, true), { "data-act": `ws-${kind}-yes`, "data-ws-focus": kind === firstOpen() ? "" : null }),
                button("btn-outline", "", t("ws.no"), () => answer(kind, false), { "data-act": `ws-${kind}-no` }),
              ),
        ),
      ); // prettier-ignore
    };
    const legal = legalLinks(state.health?.site_url, state.prefs.lang);
    const left = questionsLeft();
    dlg.replaceChildren(
      h(
        "div",
        { class: "ws-card" },
        h("div", { class: "ws-grip", "aria-hidden": "true" }),
        h("div", { class: "ws-head" }, h("h2", { id: "ws-consent-title", class: "ws-title", text: t("ws.title") }), button("btn-quiet btn-icon ws-x", "cross", t("ws.close"), () => (laterBoth(), dlg.close()))),
        h("p", { class: "ws-lead", text: t(historyOnly(info) ? "ws.history.lead" : history ? "ws.history.choose" : "ws.lead") }),
        row("history", "ws.history.q", "ws.history.body", history),
        row("sync", "ws.sync.q", "ws.sync.body", !history && !historyOnly(info) && info.sync?.available && (!info.sync?.decided || ws.answers.sync)),
        row("memory", "ws.mem.q", "ws.mem.body", info.memory?.available && (!info.memory?.decided || ws.answers.memory)),
        h(
          "div",
          { class: "ws-foot" },
          h("p", null, h("span", { text: `${t("ws.foot")} ` }), legal && h("a", { href: `${legal.privacy}#d-sync`, target: "_blank", rel: "noopener", text: t("ws.privacy") })),
          left
            ? h(
                "div",
                { class: "ws-later" },
                button("btn-outline", "", t("ws.later.both"), () => (laterBoth(), dlg.close()), { "data-act": "ws-later-both", "aria-describedby": "ws-again" }),
                h("p", { id: "ws-again", class: "ws-again", text: t(history || historyOnly(info) ? "ws.history.memory" : "ws.again") }),
              )
            : button("btn-primary", "", t("ws.done"), () => dlg.close(), { "data-act": "ws-done" }),
        ),
      ),
    ); // prettier-ignore
  }

  return { openConsent, paintConsent };
}
