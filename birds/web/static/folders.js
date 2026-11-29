// « Mon ordinateur · bêta »: the folders Bird local may read (read only, nothing leaves the computer). The panel in
// Réglages and the discreet chip above the message box (« 2 dossiers »). Only when the chat is linked to Bird local
// or on the page Bird local serves: the hosted chat alone draws nothing and calls nothing. Logic: folders-data.js.
import {
  $,
  activeMode,
  button,
  h,
  icon,
  onLocalOrigin,
  state,
  t,
  toast,
} from "./core.js";
import * as F from "./folders-data.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");
export const foldersShown = () =>
  F.foldersShown({ mode: activeMode(), onLocal: onLocalOrigin() });

// state.localFolders: undefined (not asked yet), {loading}, {data}, {unsupported}, {down}
let asking = null;
/** Ask Bird local for its folders (once per link; ``force`` asks again). Quiet: the panel says what it got. */
export async function loadFolders({ force = false } = {}) {
  if (!foldersShown()) {
    state.localFolders = undefined;
    return null;
  }
  if (asking) return asking;
  if (!force && state.localFolders?.data) return state.localFolders;
  state.localFolders = { loading: true };
  asking = F.callFolders(globalThis.fetch, "GET", null, lang()).then((r) => {
    asking = null;
    state.localFolders = r.ok
      ? { data: r.data }
      : r.status === "unsupported"
        ? { unsupported: true }
        : { down: true };
    return state.localFolders;
  });
  return asking;
}

// ------------------------------------------------------------------ the chip above the message box

/** « 2 dossiers »: Bird can read two folders of this computer; a click opens Réglages → Mon ordinateur. */
export function renderFoldersChip({ onOpen } = {}) {
  const el = $("local-folders");
  if (!el) return;
  const data = foldersShown() ? state.localFolders?.data : null;
  const n = F.usableCount(data);
  const key = F.chipKey(n);
  if (!key) {
    el.hidden = true;
    el.replaceChildren();
    return;
  }
  const label = t(key, { n });
  el.hidden = false;
  el.replaceChildren(
    h(
      "button",
      {
        class: "lf-chip",
        type: "button",
        "data-act": "folders-chip",
        "aria-label": t("local.fold.chip.aria", { label }),
        title: data.folders
          .filter((f) => f.available !== false)
          .map((f) => f.label)
          .join("\n"),
        onclick: () => onOpen?.(),
      },
      icon("folder"),
      h("span", { text: label }),
    ),
  );
}

// ------------------------------------------------------------------ Réglages → Mon ordinateur · bêta

/** The panel, or null where Bird local is not linked. It fills itself in once Bird local answered. */
export function foldersPanel({ onChange } = {}) {
  if (!foldersShown()) return null;
  const section = h("section", {
    class: "panel lf-panel",
    id: "settings-computer",
    "aria-labelledby": "set-computer-title",
    "data-local": "folders",
  });
  const changed = () => {
    draw();
    onChange?.();
  };
  const draw = () => {
    const st = state.localFolders;
    if (st?.unsupported) {
      section.hidden = true; // an older Bird local without folders: nothing to show
      return;
    }
    section.hidden = false;
    const head = [
      h(
        "h3",
        { id: "set-computer-title", tabindex: "-1" },
        h("span", { text: t("local.fold.title") }),
        " ",
        h("span", { class: "tag lf-beta", text: t("local.fold.beta") }),
      ),
      h("p", { class: "hint lf-lead", text: t("local.fold.lead") }),
    ];
    if (!st || st.loading) {
      section.replaceChildren(
        ...head,
        h(
          "p",
          { class: "local-searching", role: "status" },
          h("span", { class: "spinner", "aria-hidden": "true" }),
          t("local.fold.loading"),
        ),
      );
      return;
    }
    if (st.down) {
      section.replaceChildren(
        ...head,
        h("p", {
          class: "lf-down",
          role: "status",
          text: t("local.fold.down"),
        }),
        h(
          "div",
          { class: "local-actions" },
          button("btn-outline btn-small", "retry", t("local.fold.retry"), () =>
            loadFolders({ force: true }).then(changed),
          ),
        ),
      );
      return;
    }
    section.replaceChildren(...[
      ...head,
      list(st.data),
      suggestion(st.data),
      addForm(st.data),
      h(
        "p",
        { class: "tradeoff lf-never" },
        icon("shield"),
        h("span", { text: t("local.fold.never") }),
      ),
    ].filter(Boolean)); // replaceChildren prints null as text: only nodes
  };

  const apply = (r, okKey, name) => {
    if (!r.ok) return r;
    state.localFolders = { data: r.data };
    toast(t(okKey, { name }), "ok");
    changed();
    return r;
  };

  const list = (data) => {
    if (!data.folders.length)
      return h("p", {
        class: "lf-none",
        "data-local": "folders-none",
        text: t("local.fold.none"),
      });
    return h(
      "ul",
      { class: "lf-list", "aria-label": t("local.fold.list") },
      data.folders.map((f) =>
        h(
          "li",
          {
            class: `lf-item${f.available === false ? " is-missing" : ""}`,
            "data-path": f.path,
          },
          h(
            "span",
            { class: "lf-icon", "aria-hidden": "true" },
            icon("folder"),
          ),
          h(
            "span",
            { class: "lf-text" },
            h(
              "span",
              { class: "lf-name" },
              h("span", { text: f.name }),
              f.available === false &&
                h("span", {
                  class: "tag tag-unavailable",
                  text: t("local.fold.missing"),
                }),
            ),
            h("span", { class: "lf-path", text: f.label, translate: "no" }),
          ),
          button(
            "btn-quiet btn-small lf-remove",
            "trash",
            t("local.fold.remove"),
            async (e) => {
              const btn = e.currentTarget;
              btn.disabled = true;
              const r = await F.callFolders(
                globalThis.fetch,
                "DELETE",
                f.path,
                lang(),
              );
              if (!r.ok) {
                btn.disabled = false;
                toast(r.message || t("local.fold.down"), "error");
                return;
              }
              apply(r, "local.fold.removed", f.name);
              document
                .getElementById("lf-path")
                ?.focus({ preventScroll: true });
            },
            {
              "aria-label": t("local.fold.remove.aria", { name: f.name }),
              "data-act": "folder-remove",
            },
          ),
        ),
      ),
    );
  };

  const suggestion = (data) => {
    const s = data.suggestion;
    if (!s) return null;
    return h(
      "div",
      { class: "lf-suggest", "data-local": "folder-suggest" },
      h("span", { class: "lf-icon", "aria-hidden": "true" }, icon("folder")),
      h(
        "span",
        { class: "lf-text" },
        h("span", {
          class: "lf-name",
          text: t("local.fold.suggest", { name: s.name }),
        }),
        h("span", { class: "lf-path", text: s.label, translate: "no" }),
      ),
      button(
        "btn-outline btn-small",
        "plus",
        t("local.fold.suggest.go"),
        async (e) => {
          e.currentTarget.disabled = true;
          const r = await F.callFolders(
            globalThis.fetch,
            "POST",
            s.path,
            lang(),
          );
          if (!r.ok) {
            e.currentTarget.disabled = false;
            toast(r.message || t("local.fold.down"), "error");
            return;
          }
          apply(r, "local.fold.added", s.name);
        },
        {
          "aria-label": t("local.fold.suggest.aria", { path: s.label }),
          "data-act": "folder-suggest",
        },
      ),
    );
  };

  const addForm = (data) => {
    const example = F.examplePath(data);
    const err = h("p", {
      class: "local-err",
      id: "lf-path-err",
      role: "alert",
    });
    const input = h("input", {
      id: "lf-path",
      class: "lf-input",
      type: "text",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: example,
      maxlength: "1024",
      translate: "no",
      "aria-describedby": "lf-path-hint lf-path-err",
    });
    input.addEventListener("input", () => {
      err.textContent = "";
      input.removeAttribute("aria-invalid");
    });
    const go = h(
      "button",
      {
        class: "btn btn-primary btn-small",
        type: "submit",
        "data-act": "folder-add",
      },
      icon("plus"),
      h("span", { class: "btn-label", text: t("local.fold.add.go") }),
    );
    const form = h(
      "form",
      { class: "lf-add", novalidate: true },
      h("h4", { class: "lf-add-title", text: t("local.fold.add") }),
      h(
        "div",
        { class: "field" },
        h("label", { for: "lf-path", text: t("local.fold.path") }),
        h("div", { class: "input-row" }, input, go),
        h("p", {
          class: "hint",
          id: "lf-path-hint",
          text: t("local.fold.path.hint", { example }),
        }),
        err,
      ),
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      go.disabled = true;
      go.querySelector(".btn-label").textContent = t("local.fold.adding");
      const r = await F.callFolders(
        globalThis.fetch,
        "POST",
        input.value,
        lang(),
      );
      if (!r.ok) {
        go.disabled = false;
        go.querySelector(".btn-label").textContent = t("local.fold.add.go");
        err.textContent = r.message || t("local.fold.down");
        input.setAttribute("aria-invalid", "true");
        input.focus();
        return;
      }
      apply(r, "local.fold.added", r.data.added?.name || input.value);
      document.getElementById("lf-path")?.focus({ preventScroll: true });
    });
    return form;
  };

  draw();
  if (!state.localFolders?.data)
    loadFolders({ force: true }).then(() => section.isConnected && changed());
  return section;
}
