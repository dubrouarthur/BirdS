// « Importer depuis ChatGPT ou Claude » (Réglages → Données): the preview dialog. The file is read on this device
// (history-import-data.js), the person sees what the file holds and ticks what to bring over; nothing is written
// before « Importer ». Loaded on the button's click only. Styles: history-import.css; strings: history-import-i18n.js.
import { h, icon, state, store, t, toast } from "./core.js";
import { STRINGS } from "./i18n.js";
import { dialogShell } from "./conversation.js";
import { HISTORY_IMPORT_STRINGS } from "./history-import-i18n.js";
import { importConvs, readExport, summary } from "./history-import-data.js";

for (const [lang, strings] of Object.entries(HISTORY_IMPORT_STRINGS)) Object.assign(STRINGS[lang], strings);

if (typeof document !== "undefined" && !document.querySelector('link[href$="/history-import.css"]'))
  document.head.append(h("link", { rel: "stylesheet", href: new URL("./history-import.css", import.meta.url).href }));

const SHOWN = 300; // rows drawn at once (a long history: the filter narrows it, « Tout cocher » covers the rest)

const day = (ts) => {
  try {
    return new Intl.DateTimeFormat(state.prefs?.lang === "en" ? "en-GB" : "fr-FR", { dateStyle: "medium" }).format(new Date(ts));
  } catch {
    return "";
  }
};
const num = (n) => n.toLocaleString(state.prefs?.lang === "en" ? "en-GB" : "fr-FR");

/** The chosen file → the preview, then the import. `onDone()` refreshes the sidebar. */
export async function importHistory(file, onDone) {
  let parsed;
  try {
    // a large export takes a moment: said only when it does
    const slow = setTimeout(() => toast(t("hi.reading"), "info", { ms: 2500 }), 600);
    parsed = await readExport(new Uint8Array(await file.arrayBuffer())).finally(() => clearTimeout(slow));
  } catch (e) {
    const code = ["format", "missing", "zip", "zip64", "big"].includes(e?.message) ? e.message : "format";
    toast(t(`hi.err.${code === "zip64" ? "big" : code}`), "error");
    return;
  }
  if (!parsed.convs.length) {
    toast(t("hi.err.empty"), "error");
    return;
  }
  return preview(parsed, onDone);
}

function preview({ source, convs }, onDone) {
  const title = t(`hi.title.${source}`);
  const dialog = dialogShell("hi-dialog", title);
  const chosen = new Set(convs.map((_, i) => i)); // all ticked: the person unticks what stays behind
  const sum = summary(convs);
  let query = "";

  const goBtn = h("button", { class: "btn btn-primary", type: "button", "data-act": "hi-go" });
  const list = h("ul", { class: "hi-list", "aria-label": t("hi.list") });
  const more = h("p", { class: "hi-more", "aria-live": "polite" });
  const matching = () => {
    const q = query.trim().toLocaleLowerCase();
    return convs.map((c, i) => [c, i]).filter(([c]) => !q || (c.title || "").toLocaleLowerCase().includes(q));
  };
  const sync = () => {
    goBtn.textContent = t("hi.go", { n: chosen.size });
    goBtn.disabled = !chosen.size;
  };
  const draw = () => {
    const rows = matching();
    list.replaceChildren(
      ...rows.slice(0, SHOWN).map(([c, i]) => {
        const box = h("input", { type: "checkbox", id: `hi-${i}`, "data-hi": String(i) });
        box.checked = chosen.has(i);
        box.addEventListener("change", () => {
          if (box.checked) chosen.add(i);
          else chosen.delete(i);
          sync();
        });
        return h(
          "li",
          { class: "hi-row" },
          box,
          h(
            "label",
            { for: `hi-${i}`, class: "hi-label" },
            h("span", { class: "hi-name", text: c.title || t("hi.untitled") }),
            h("span", { class: "hi-meta", text: `${day(c.updated || c.created)} · ${t("hi.msgs", { n: c.messages.length })}` }),
          ),
        );
      }),
    );
    more.textContent = rows.length > SHOWN ? t("hi.more", { n: rows.length - SHOWN }) : "";
    sync();
  };
  const tick = (on) => () => {
    for (const [, i] of matching()) on ? chosen.add(i) : chosen.delete(i);
    draw();
  };
  const filter = h("input", {
    type: "search",
    class: "hi-filter",
    placeholder: t("hi.filter"),
    "aria-label": t("hi.filter"),
    autocomplete: "off",
  });
  filter.addEventListener("input", () => {
    query = filter.value;
    draw();
  });
  goBtn.addEventListener("click", () => {
    const picked = convs.filter((_, i) => chosen.has(i));
    const got = importConvs(store, source, picked);
    dialog.close();
    onDone?.();
    const n = got.added + got.updated;
    if (got.full) toast(t("hi.full", { count: t("hi.convs", { n }) }), "error");
    else toast([t("hi.done", { n }), got.kept ? t("hi.kept", { n: got.kept }) : ""].filter(Boolean).join(" "), "ok");
  });
  const close = h(
    "button",
    { class: "btn btn-quiet btn-icon btn-small cx-dialog-x", type: "button", "aria-label": t("hi.cancel"), title: t("hi.cancel"), onclick: () => dialog.close() },
    icon("cross"),
  );
  dialog.append(
    h("header", { class: "cx-dialog-head" }, h("h2", { class: "cx-dialog-title", text: title }), close),
    h(
      "p",
      { class: "cx-dialog-sub hi-sum" },
      [t("hi.convs", { n: sum.convs }), t("hi.msgs", { n: sum.messages }), sum.from ? t("hi.range", { from: day(sum.from), to: day(sum.to) }) : ""]
        .filter(Boolean)
        .join(" · "),
    ),
    h("p", { class: "hi-note" }, icon("shield"), h("span", { text: t("hi.privacy") })),
    ...(sum.left ? [h("p", { class: "hi-note hi-left" }, icon("info"), h("span", { text: t("hi.left", { n: sum.left }) }))] : []),
    h(
      "div",
      { class: "hi-tools" },
      filter,
      h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "hi-all", text: t("hi.all"), onclick: tick(true) }),
      h("button", { class: "btn btn-quiet btn-small", type: "button", "data-act": "hi-none", text: t("hi.none"), onclick: tick(false) }),
    ),
    list,
    more,
    h("div", { class: "cx-dialog-acts" }, h("button", { class: "btn btn-outline", type: "button", text: t("hi.cancel"), onclick: () => dialog.close() }), goBtn),
  );
  draw();
  dialog.returnTo = document.activeElement;
  document.body.append(dialog);
  dialog.showModal();
  goBtn.focus();
  return dialog;
}
