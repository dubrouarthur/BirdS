// « Gérer » (docs/PUBLISH.md): what is online for one app. Two tabs: Versions (what is online, « Revenir à cette
// version », « Publier la nouvelle version ») and Réglages (the address, « Retirer du web », « Déconnecter »),
// each destructive action behind an inline confirmation; putting a version back online goes through the same
// signed card as a publication. Loaded on the first click on a chip that says « En ligne ».
import { announce, copyText, h, icon, state, t } from "./core.js";
import * as pd from "./canvas-publish-data.js";

const lang = () => (state.prefs?.lang === "en" ? "en" : "fr");

/** ``kit``: {api, tell, shell, openPublish} of canvas-publish.js (one dialog code, one way to call the server). */
export async function openManage(ctx, kit, { tab = "versions" } = {}) {
  const ui = kit.shell(t("pub.m.title"));
  const { dialog, body } = ui;
  dialog.classList.add("pb-manage");
  let status = null, shown = tab;
  const live = h("p", { class: "sr-only", role: "status", "aria-live": "polite" });
  const say = (text) => { live.textContent = text; announce(text); };
  const again = (opts) => { dialog.close(); kit.openPublish(ctx, { card: true, ...opts }); };

  function tabs() {
    const ids = ["versions", "settings"];
    const btn = (id) => h("button", {
      type: "button", role: "tab", id: `pb-tab-${id}`, class: "pb-tab", "data-k": `pub-tab-${id}`, "aria-selected": String(shown === id),
      "aria-controls": "pb-panel", tabindex: shown === id ? "0" : "-1", text: t(`pub.m.tab.${id}`),
      onclick: () => { shown = id; draw(); body.querySelector(`#pb-tab-${id}`)?.focus(); },
      onkeydown: (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        e.preventDefault();
        shown = ids[(ids.indexOf(id) + (e.key === "ArrowRight" ? 1 : ids.length - 1)) % ids.length];
        draw();
        body.querySelector(`#pb-tab-${shown}`)?.focus();
      },
    });
    return h("div", { class: "pb-tabs", role: "tablist", "aria-label": t("pub.m.title") }, ...ids.map(btn));
  }

  function head(pub) {
    const on = pub.state === "live", n = Number(status.behind) || 0;
    const word = pub.state === "offline" ? t("pub.m.offline") : pub.state === "pending" ? t("pub.failed") : !on ? t("pub.chip.unverified")
      : n ? t(n === 1 ? "pub.chip.behind.one" : "pub.chip.behind", { n }) : t("pub.chip.live");
    return h("div", { class: "pb-m-head" },
      h("span", { class: `cv-publed${on && !n ? "" : " pb-late"}`, "aria-hidden": "true" }),
      h("div", { class: "pb-m-id" },
        pub.url && pub.state !== "offline"
          ? h("a", { class: "pb-url", href: pub.url, target: "_blank", rel: "noopener noreferrer", "data-k": "pub-m-url", text: pub.host })
          : h("span", { class: "pb-url pb-gone", text: pub.host || ctx.name || "" }),
        h("p", { class: "pb-m-state", "data-k": "pub-m-state", text: word })));
  }

  function versions(pub) {
    const n = Number(status.behind) || 0, on = pub.state !== "offline";
    const list = h("ol", { class: "pb-vers", reversed: "" }, ...(pub.versions || []).map((v) => {
      const cur = on && v.n === pub.current;
      const when = Number.isFinite(v.at) ? pd.ago(v.at, Date.now() / 1000, lang()) : "";
      return h("li", { class: `pb-ver${cur ? " pb-now" : ""}`, "data-n": String(v.n) },
        h("div", { class: "pb-ver-text" },
          h("p", { class: "pb-ver-name" }, h("span", { text: t("pub.m.version", { n: v.n }) }),
            cur && h("span", { class: "pb-tag", text: t("pub.chip.live") }),
            Number.isInteger(v.of) && h("span", { class: "pb-opt", text: t("pub.m.copyof", { n: v.of }) })),
          h("p", { class: "pb-ver-meta", text: [v.subject, when].filter(Boolean).join(" · ") })),
        !cur && on && h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-m-back", "aria-label": `${t("pub.m.back")} : ${t("pub.m.version", { n: v.n })}`,
          text: t("pub.m.back"), onclick: () => again({ head: v.head }) }));
    }));
    const next = !on
      ? h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-m-again", onclick: () => again({}) }, icon("upload"), h("span", { text: t("pub.m.again") }))
      : n > 0 && h("button", { type: "button", class: "btn btn-primary", "data-k": "pub-m-new", onclick: () => again({}) }, icon("upload"), h("span", { text: t("pub.m.new") }));
    return [n > 0 && on && h("p", { class: "pb-note", text: t(n === 1 ? "pub.m.behind.one" : "pub.m.behind", { n }) }),
      next && h("div", { class: "pb-acts pb-lead pb-m-next" }, next), list];
  }

  /** One destructive action: its button, then the sentence and « Annuler » (focused) / the action. */
  function danger({ k, label, ask, run, doneText }) {
    const box = h("div", { class: "pb-danger", "data-k": k });
    const closed = () => {
      const b = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": `${k}-ask`, text: label, onclick: open });
      box.replaceChildren(b);
      return b;
    };
    function open() {
      const err = h("p", { class: "pb-note is-bad", role: "alert", hidden: true });
      const no = h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": `${k}-no`, text: t("pub.cancel"), onclick: () => closed().focus() });
      const yes = h("button", { type: "button", class: "btn btn-primary btn-small pb-btn-danger", "data-k": `${k}-yes`, text: label,
        onclick: async () => {
          yes.disabled = no.disabled = true;
          yes.setAttribute("aria-busy", "true");
          try {
            await run();
            say(doneText);
          } catch (e) {
            yes.disabled = no.disabled = false;
            yes.removeAttribute("aria-busy");
            err.textContent = e.detail?.message || t("pub.set.err");
            err.hidden = false;
          }
        } });
      box.replaceChildren(h("div", { class: "pb-confirm" }, h("p", { class: "pb-confirm-text", text: ask }), err, h("div", { class: "pb-confirm-acts" }, no, yes)));
      no.focus();
    }
    closed();
    return box;
  }

  function settings(pub) {
    const on = pub.state !== "offline";
    const row = (k, ...v) => h("div", { class: "pb-row" }, h("dt", { text: t(k) }), h("dd", null, ...v.filter(Boolean)));
    const rows = h("dl", { class: "pb-card" },
      row("pub.card.address", h("code", { text: pub.host || "" }), " ",
        on && pub.url && h("button", { type: "button", class: "pb-link", "data-k": "pub-m-copy", text: t("pub.copy"), onclick: (e) => copyText(pub.url, t("pub.copied"), { button: e.currentTarget }) })),
      row("pub.m.where", `Vercel${pub.team ? ` · ${t("pub.team", { team: pub.team })}` : ""}`),
      pub.github?.repo && row("pub.m.code", `GitHub · ${pub.github.repo}`, pub.github.commit && h("small", null, h("code", { text: pub.github.commit }))),
      pub.data?.used && row("pub.m.data", t("pub.m.data.v", { name: pub.data.name }), pub.data.tables?.length > 0 && h("small", null, h("code", { text: pub.data.tables.join(", ") }))),
      row("pub.card.cost", t("pub.card.cost.v"), " ", h("a", { class: "pb-link", href: pd.TERMS, target: "_blank", rel: "noopener noreferrer", text: t("pub.terms") })));
    const linked = !!status.vercel?.connected;
    const off = on && linked && danger({
      k: "pub-m-off", label: t("pub.m.off"), ask: t("pub.m.off.ask", { host: pub.host || "" }), doneText: t("pub.m.off.done"),
      run: async () => {
        const want = { project: ctx.project, action: "unpublish" };
        const card = await kit.api(ctx, "/api/publish/prepare", want);
        const got = await kit.api(ctx, "/api/publish/unpublish", { ...want, confirm: card.confirm });
        status = { ...status, publication: got.publication || { ...pub, state: "offline" }, behind: 0 };
        kit.tell(ctx.project, status);
        shown = "versions";
        draw();
        (body.querySelector('[data-k="pub-m-again"]') || body.querySelector("#pb-tab-versions"))?.focus();
      },
    });
    const dis = status.vercel?.connected && danger({
      k: "pub-m-dis", label: t("pub.m.dis"), ask: t("pub.set.disconnect.ask"), doneText: t("pub.set.disconnected"),
      run: async () => {
        await kit.api(ctx, "/api/publish/vercel/disconnect", { confirm: true });
        status = { ...status, vercel: { connected: false } };
        draw();
        body.querySelector('[data-k="pub-m-reconnect"]')?.focus();
      },
    });
    // disconnected: the way back is here, in one click (the checklist of « Publier », line 1)
    const back = !linked && h("button", { type: "button", class: "btn btn-outline btn-small", "data-k": "pub-m-reconnect", text: t("pub.m.reconnect"),
      onclick: () => { dialog.close(); kit.openPublish(ctx); } });
    return [rows,
      off && h("section", { class: "pb-m-zone" }, h("h3", { class: "pb-m-h", text: t("pub.m.off") }), h("p", { class: "pb-note", text: [t("pub.m.off.what"), pub.data?.used && t("pub.m.off.data")].filter(Boolean).join(" ") }), off),
      h("section", { class: "pb-m-zone" }, h("h3", { class: "pb-m-h", text: t("pub.m.account") }),
        h("p", { class: "pb-note", text: linked ? t("pub.m.dis.what") : t("pub.m.dis.gone") }), dis, back)];
  }

  function draw() {
    const pub = status?.publication;
    if (!pub) {
      body.replaceChildren(h("p", { class: "pb-note", text: t("pub.m.none") }), live);
      return;
    }
    const panel = h("div", { class: "pb-panel", id: "pb-panel", role: "tabpanel", "aria-labelledby": `pb-tab-${shown}`, tabindex: "-1" },
      ...(shown === "versions" ? versions(pub) : settings(pub)).flat().filter(Boolean));
    body.replaceChildren(head(pub), tabs(), panel, live);
  }

  body.replaceChildren(h("p", { class: "pb-note", role: "status", text: t("pub.loading") }));
  try {
    status = await kit.api(ctx, "/api/publish/status", { project: ctx.project });
  } catch (e) {
    body.replaceChildren(h("p", { class: "pb-note is-bad", role: "alert", text: e.detail?.message || t("pub.err") }));
    return dialog;
  }
  if (!dialog.open) return dialog;
  draw();
  body.querySelector(`#pb-tab-${shown}`)?.focus();
  return dialog;
}
