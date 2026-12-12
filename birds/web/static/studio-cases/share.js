// Bird AI Studio « Cas d'usage », sharing a trial version (docs/STUDIO_WORKFLOWS.md § 12): a dialog in two steps
// (what goes with the link, ticked by the person: the agent's documents unticked by default, the read-only MCP servers
// without a key; the server's preview says line by line what stays with the person and why → the link, its copy,
// its expiry, its daily cap), then the case's links with their counters, the visitors' feedback and « Révoquer ».
// The server builds the snapshot from the stored agent (the allowlist): nothing here can widen it.

import { button, h, icon, t } from "../core.js";
import * as L from "../studio-lib.js";

const DAYS = [7, 30, 90];

export function mount(box, uc, deps) {
  const { ctx } = deps;
  const list = h("div", { class: "uc-links", id: "uc-links" });
  const agent = () => (uc.agent_id ? L.findAgent(uc.agent_id) : null);
  const fmtDate = (s) => (s ? new Date(s * 1000).toLocaleDateString(deps.locale(), { day: "numeric", month: "long", year: "numeric" }) : "");

  function draw() {
    const signed = L.lib.storage === "account";
    const why = !deps.shareOn() ? t("case.share.off") : !signed ? t("case.share.account") : !agent() ? t("case.eval.need_agent") : null;
    const go = button("btn-outline", "send", t("case.share.go"), (e) => openDialog(e.currentTarget), { id: "uc-share-go", "aria-disabled": why ? "true" : null });
    box.replaceChildren(h("h3", { class: "uc-sub", text: t("case.share.title") }), h("p", { class: "uc-hint", text: t("case.share.lead") }),
      h("div", { class: "uc-row" }, go, why ? h("span", { class: "uc-hint", text: why }) : null), list);
    if (deps.shareOn() && signed) loadLinks();
  }

  async function loadLinks() {
    try {
      const got = await deps.api(`/api/studio/poc/shares?case_id=${encodeURIComponent(uc.id)}`);
      uc.shared = got.items.some((x) => x.state === "live");
      list.replaceChildren(h("h4", { class: "uc-sub", text: t("case.share.links") }),
        got.items.length ? h("ul", { class: "uc-link-rows" }, ...got.items.map(linkRow)) : h("p", { class: "uc-hint", text: t("case.share.links.none") }));
    } catch {
      list.replaceChildren();
    }
  }

  function linkRow(x) {
    const st = x.state === "live" ? "live" : x.state === "expired" ? "expired" : "revoked";
    const fb = h("div", { class: "uc-fb" });
    const comments = h("details", { class: "uc-fb-fold", ontoggle: (e) => e.target.open && loadFeedback(x.id, fb) }, h("summary", { text: t("case.share.comments") }), fb);
    return h("li", { class: `uc-link is-${st}` },
      h("div", { class: "uc-link-head" },
        h("span", { class: `uc-pill is-${st === "live" ? "pass" : "unverified"}`, text: t(`case.share.state.${st}`) }),
        st === "live" ? h("a", { class: "uc-link-url", href: x.url, target: "_blank", rel: "noopener noreferrer", text: x.url.replace(/^https?:\/\//, "") }) : h("span", { class: "uc-hint", text: x.title || x.id }),
        st === "live" ? copyBtn(x.url) : null,
        st === "live" ? button("btn-quiet btn-small uc-revoke", "ban", t("case.share.revoke"), (e) => revoke(e.currentTarget, x.id)) : null),
      h("p", { class: "uc-hint num", text: [t("case.share.counts", { views: x.views, runs: x.runs_total, today: `${x.runs_today}/${x.max_day}` }), t("case.share.feedback", { up: x.up, down: x.down }), x.expires && st === "live" ? t("case.share.until", { date: fmtDate(x.expires) }) : ""].filter(Boolean).join(" · ") }),
      comments);
  }

  async function loadFeedback(id, el) {
    try {
      const got = await deps.api(`/api/studio/poc/share/${encodeURIComponent(id)}/feedback`);
      const written = got.items.filter((f) => f.comment);
      el.replaceChildren(written.length ? h("ul", { class: "uc-fb-list" }, ...written.map((f) => h("li", {}, icon(f.thumb === "up" ? "up" : "thumbdown"), h("span", { text: f.comment })))) : h("p", { class: "uc-hint", text: t("case.share.comments.none") }));
    } catch (e) {
      el.replaceChildren(h("p", { class: "uc-hint", text: deps.errText(e) }));
    }
  }

  function copyBtn(url) {
    return button("btn-quiet btn-small", "copy", t("case.share.copy"), async () => {
      try {
        await navigator.clipboard.writeText(url);
        ctx.note(t("case.share.copied"), "ok");
      } catch {
        ctx.note(url, "info");
      }
    });
  }

  async function revoke(btn, id) {
    if (!window.confirm(t("case.share.revoke.ask"))) return;
    await ctx.busy(btn, async () => {
      try {
        await deps.api(`/api/studio/poc/share/${encodeURIComponent(id)}`, { method: "DELETE" });
        ctx.note(t("case.share.revoked"), "ok");
        loadLinks();
      } catch (e) {
        ctx.note(deps.errText(e), "error");
      }
    });
  }

  /** The agent's documents on this device (its knowledge sources): {key, base, doc}. */
  async function agentDocs(a) {
    const ids = new Set((a.knowledge || []).map((r) => r.id));
    if (!ids.size) return [];
    const kb = await import("../knowledge.js");
    return kb.deviceBases().filter((b) => ids.has(b.id)).flatMap((b) => b.docs.map((d) => ({ key: `${b.id}/${d.id}`, base: b, doc: d })));
  }

  async function docsBody(picked) {
    if (!picked.length) return [];
    const kb = await import("../knowledge.js");
    const out = [];
    for (const x of picked.slice(0, 5)) {
      const ps = (await kb.basePassages([{ ...x.base, docs: [x.doc] }]).catch(() => [])).filter((p) => /^\d{1,5}\.\d{1,4}$/.test(String(p.id || "")));
      out.push({ doc: String(x.doc.id).slice(0, 40), name: String(x.doc.name || "document").slice(0, 160), kind: ["pdf", "docx", "xlsx", "csv", "md", "txt"].includes(x.doc.kind) ? x.doc.kind : "txt",
        passages: ps.slice(0, 4000).map((p) => ({ id: p.id, part: Number(p.part) || 0, label: String(p.label || "").slice(0, 120), head: String(p.head || "").slice(0, 240), at: Number(p.at) || 0, text: String(p.text || "").slice(0, 2000) })).filter((p) => p.text) });
    }
    return out;
  }

  async function openDialog(trigger) {
    const a = agent();
    if (!a || !deps.shareOn() || L.lib.storage !== "account") return;
    await deps.flush();
    const docs = await agentDocs(a);
    const servers = (L.lib.data.servers || []).filter((s) => (a.mcp || []).some((m) => m.server === s.id) && (s.auth?.kind || "none") === "none");
    const form = { docs: new Set(), servers: new Set(), days: 30, max_day: 20, intro: "", author: "" };
    const report = h("div", { class: "uc-report", role: "status", "aria-live": "polite" });
    const result = h("div", { class: "uc-made" });
    const check = (id, label, on) => {
      const input = h("input", { type: "checkbox", id, onchange: (e) => on(e.target.checked) });
      return h("div", { class: "uc-check" }, input, h("label", { for: id, text: label }));
    };
    const docsBox = h("fieldset", { class: "uc-fs" }, h("legend", { text: t("case.share.docs") }),
      ...(docs.length ? docs.map((x, i) => check(`uc-sh-d${i}`, x.doc.name, (v) => (v ? form.docs.add(x.key) : form.docs.delete(x.key)))) : [h("p", { class: "uc-hint", text: t("case.share.docs.none") })]));
    const srvBox = servers.length ? h("fieldset", { class: "uc-fs" }, h("legend", { text: t("case.share.servers") }),
      ...servers.map((s, i) => check(`uc-sh-s${i}`, s.label || s.name || s.id, (v) => (v ? form.servers.add(s.id) : form.servers.delete(s.id))))) : null;
    const days = h("fieldset", { class: "uc-fs uc-days" }, h("legend", { text: t("case.share.days") }),
      ...DAYS.map((d) => h("div", { class: "uc-check" }, h("input", { type: "radio", name: "uc-days", id: `uc-sh-days-${d}`, value: String(d), checked: d === 30 ? true : null, onchange: () => (form.days = d) }), h("label", { for: `uc-sh-days-${d}`, text: t("case.share.days.n", { n: d }) }))));
    const cap = h("input", { id: "uc-sh-cap", class: "uc-input uc-num", type: "number", min: "1", max: "200", step: "1", value: "20", oninput: (e) => (form.max_day = Math.max(1, Math.min(200, Number(e.target.value) || 20))) });
    const intro = h("textarea", { id: "uc-sh-intro", class: "uc-input", rows: "2", maxlength: "300", oninput: (e) => (form.intro = e.target.value) });
    const author = h("input", { id: "uc-sh-author", class: "uc-input", type: "text", maxlength: "40", oninput: (e) => (form.author = e.target.value) });
    const body = async () => {
      const picked = docs.filter((x) => form.docs.has(x.key));
      return { case_id: uc.id, agent_id: a.id, docs: await docsBody(picked), servers: [...form.servers], days: form.days, max_day: form.max_day, intro: form.intro, author: form.author, lang: document.documentElement.lang === "en" ? "en" : "fr" };
    };
    const preview = button("btn-outline", "eye", t("case.share.preview"), (e) => ctx.busy(e.currentTarget, async () => {
      try {
        const got = await deps.api("/api/studio/poc/share/preview", { method: "POST", body: await body() });
        report.replaceChildren(...reportLines(got.report));
      } catch (err) {
        report.replaceChildren(h("p", { class: "uc-hint", text: deps.errText(err) }));
      }
    }), { id: "uc-sh-preview" });
    const create = button("btn-primary", "send", t("case.share.create"), (e) => ctx.busy(e.currentTarget, async () => {
      try {
        const got = await deps.api("/api/studio/poc/share", { method: "POST", body: await body() });
        const url = h("input", { class: "uc-input uc-url", type: "text", readonly: true, value: got.url, "aria-label": t("case.share.step2") });
        result.replaceChildren(h("h3", { class: "uc-sub", text: t("case.share.step2") }), h("div", { class: "uc-row" }, url, copyBtn(got.url)), h("p", { class: "uc-hint", text: t("case.share.made", { date: fmtDate(got.expires) }) }));
        step1.hidden = true;
        url.focus();
        url.select();
        loadLinks();
      } catch (err) {
        ctx.note(deps.errText(err), "error");
      }
    }), { id: "uc-sh-create" });
    const step1 = h("div", { class: "uc-sh-step" }, h("h3", { class: "uc-sub", text: t("case.share.step1") }), docsBox, srvBox, days,
      h("div", { class: "uc-field is-num" }, h("label", { for: "uc-sh-cap", class: "uc-flabel", text: t("case.share.cap") }), cap),
      h("div", { class: "uc-field" }, h("label", { for: "uc-sh-intro", class: "uc-flabel", text: t("case.share.intro") }), intro),
      h("div", { class: "uc-field" }, h("label", { for: "uc-sh-author", class: "uc-flabel", text: t("case.share.author") }), author),
      report, h("div", { class: "uc-row" }, preview, create));
    const close = button("btn-quiet btn-icon btn-small uc-dlg-x", "cross", t("case.share.close"), () => dlg.close());
    const dlg = h("dialog", { class: "uc-dialog", "aria-labelledby": "uc-sh-title" },
      h("header", { class: "uc-dlg-head" }, h("h2", { id: "uc-sh-title", text: t("case.share.title") }), close),
      h("p", { class: "uc-hint", text: t("case.share.lead") }), step1, result);
    dlg.addEventListener("close", () => (dlg.remove(), trigger?.focus()));
    document.body.append(dlg);
    dlg.showModal();
  }

  function reportLines(r) {
    const why = (x) => t(`case.share.ex.${x.what === "source" ? "source" : x.why === "never" ? "never" : x.why === "write" ? "write" : x.why === "auth" ? "auth" : x.why === "unticked" ? "unticked" : "other"}`, { name: x.name });
    return [
      h("p", { class: "uc-rep-name", text: r.name }),
      h("p", { class: "uc-hint", text: [r.workflow?.steps ? t("case.share.rep.wf", { n: r.workflow.steps }) : "", ...(r.docs || []).map((d) => d.name), ...(r.servers || []).map((s) => s.label)].filter(Boolean).join(" · ") }),
      r.excluded?.length ? h("div", { class: "uc-rep-ex" }, h("p", { class: "uc-flabel", text: t("case.share.excluded") }), h("ul", {}, ...r.excluded.map((x) => h("li", {}, icon("shield"), h("span", { text: why(x) }))))) : null,
    ].filter(Boolean); // replaceChildren writes « null » for a null child
  }

  draw();
  return { refresh: draw };
}
