// « Mon ordinateur · bêta »: the folders Bird local may read (read only, nothing leaves the computer). The panel in
// Réglages and the discreet chip above the message box (« 2 dossiers »). Only when the chat is linked to Bird local
// or on the page Bird local serves: the hosted chat alone draws nothing and calls nothing. Logic: folders-data.js.
//
// Nobody types a path: « Choisir un dossier… » opens the system's own folder chooser on the person's computer, the
// shortcuts (Documents, Bureau, Téléchargements) open a native « Autoriser Bird à lire ce dossier ? »; typing a path
// stays possible behind « Saisir un chemin ». « Retirer » takes the folder away at once, « Annuler » for 5 seconds.
import {
  $,
  activeMode,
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

// folders on their way out: id → {timer, name}; they leave Bird local once « Annuler » is no longer offered
const pending = new Map();
const pendingIds = () => new Set(pending.keys());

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

// a removal still waiting for its undo delay is sent when the page goes away (keepalive): « Retirer » holds
function flushRemovals() {
  for (const [id, p] of pending) {
    clearTimeout(p.timer);
    F.callFolders(globalThis.fetch, "DELETE", { id }, lang(), {
      keepalive: true,
    });
  }
  pending.clear();
}
globalThis.addEventListener?.("pagehide", flushRemovals);

// ------------------------------------------------------------------ the chip above the message box

let chipHook = null;
/**
 * « 2 dossiers · Bientôt : Bird cherchera dans ces dossiers »: two folders are prepared on this computer; nothing
 * reads them until Bird local has its file search. A click opens Réglages → Mode sécurisé.
 */
export function renderFoldersChip({ onOpen } = {}) {
  chipHook = () => renderFoldersChip({ onOpen });
  const el = $("local-folders");
  if (!el) return;
  const data = foldersShown() ? state.localFolders?.data : null;
  const n = F.usableCount(data, pendingIds());
  const key = F.chipKey(n);
  if (!key) {
    el.hidden = true;
    el.replaceChildren();
    return;
  }
  const label = t(key, { n });
  const soon = F.searchReady(data) ? "" : t("local.fold.soon");
  el.hidden = false;
  el.replaceChildren(
    h(
      "button",
      {
        class: "lf-chip",
        type: "button",
        "data-act": "folders-chip",
        "aria-label": soon
          ? t("local.fold.chip.aria", { label, soon })
          : t("local.fold.chip.aria.ready", { label }),
        title: F.visibleFolders(data, pendingIds())
          .filter((f) => f.available !== false)
          .map((f) => f.label)
          .join("\n"),
        onclick: () => onOpen?.(),
      },
      icon("folder"),
      h("span", { class: "lf-chip-n", text: label }),
      soon ? h("span", { class: "lf-chip-soon", text: soon }) : null,
    ),
  );
}

// ------------------------------------------------------------------ Réglages → Mode sécurisé · en préparation

/** The panel, or null where Bird local is not linked. It fills itself in once Bird local answered. */
export function foldersPanel({ onChange } = {}) {
  if (!foldersShown()) return null;
  const section = h("section", {
    class: "panel lf-panel",
    id: "settings-computer",
    "aria-labelledby": "set-computer-title",
    "data-local": "folders",
  });
  // what the panel is doing: "" | "pick" | "confirm" | "terminal" (a native window is open on the computer)
  let waiting = "";
  let note = null; // {text, kind: "error" | "info"} under the buttons
  let manualOpen = false;
  let manualError = "";
  let manualValue = "";
  let moreOpen = false;
  let justAdded = null;
  let focusAfter = null; // a selector to focus once the panel is drawn again

  const changed = () => {
    draw();
    onChange?.();
    chipHook?.();
  };

  const title = () =>
    h(
      "h3",
      { id: "set-computer-title", tabindex: "-1" },
      h("span", { text: t("local.fold.title") }),
      " ",
      h("span", { class: "tag lf-beta", text: t("local.fold.beta") }),
    );

  const draw = () => {
    const st = state.localFolders;
    if (st?.unsupported) {
      section.hidden = true; // an older Bird local without folders: nothing to show
      return;
    }
    section.hidden = false;
    if (!st || st.loading) {
      section.replaceChildren(
        title(),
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
        title(),
        h("p", {
          class: "lf-down",
          role: "status",
          text: t("local.fold.down"),
        }),
        h(
          "div",
          { class: "local-actions" },
          h(
            "button",
            {
              class: "btn btn-outline btn-small",
              type: "button",
              onclick: () => loadFolders({ force: true }).then(changed),
            },
            icon("retry"),
            h("span", { class: "btn-label", text: t("local.fold.retry") }),
          ),
        ),
      );
      return;
    }
    const data = st.data;
    const shown = F.visibleFolders(data, pendingIds());
    const can = F.offers(data);
    section.replaceChildren(
      ...[
        title(),
        shown.length
          ? list(shown)
          : h("p", {
              class: "lf-lead",
              "data-local": "folders-none",
              text: t("local.fold.lead"),
            }),
        // folders are listed, nothing reads them yet: said plainly, next to the list
        shown.length > 0 &&
          !F.searchReady(data) &&
          h(
            "p",
            { class: "lf-soon", "data-local": "folders-soon" },
            icon("info"),
            h("span", {
              text: `${t("local.fold.soon")}. ${t("local.fold.soon.now")}`,
            }),
          ),
        can.none ? noWindow() : actions(data, can, shown.length > 0),
        h("p", {
          class: `lf-note${note?.kind === "error" ? " is-error" : ""}`,
          id: "lf-note",
          role: note?.kind === "error" ? "alert" : "status",
          "aria-live": "polite",
          "data-local": "folders-note",
          text: waitingText() || note?.text || "",
        }),
        can.manual && !can.none && manualForm(data),
        safety(),
      ].filter(Boolean),
    ); // replaceChildren prints null as text: only nodes
    if (focusAfter) {
      section.querySelector(focusAfter)?.focus({ preventScroll: true });
      focusAfter = null;
    }
  };

  const waitingText = () =>
    waiting === "pick"
      ? t("local.fold.wait.pick")
      : waiting === "confirm"
        ? t("local.fold.wait.confirm")
        : waiting === "terminal"
          ? t("local.fold.wait.terminal")
          : "";

  // ---------------------------------------------------------------- what Bird local answered

  const settle = (r, { manual = false } = {}) => {
    waiting = "";
    note = null;
    manualError = "";
    if (r.ok) {
      state.localFolders = { data: r.data };
      justAdded = r.added?.id || null;
      manualOpen = false;
      manualValue = "";
      toast(t("local.fold.added", { name: r.added?.name || "" }), "ok");
      focusAfter = '[data-act="folder-pick"], [data-act="folder-manual"]';
    } else if (r.status === "cancelled" || r.status === "denied") {
      if (r.data) state.localFolders = { data: r.data };
      if (r.status === "denied")
        note = { text: t("local.fold.denied"), kind: "info" };
      focusAfter = manual ? "#lf-path" : '[data-act="folder-pick"]';
    } else if (r.status === "refused") {
      if (manual) {
        manualError = r.message;
        focusAfter = "#lf-path";
      } else note = { text: r.message, kind: "error" };
    } else if (r.status === "down") {
      note = { text: t("local.fold.down"), kind: "error" };
    }
    changed();
  };

  const ask = async (kind, run, opts) => {
    if (waiting) return;
    waiting = kind;
    note = null;
    draw();
    settle(await run(), opts);
  };

  const pick = () =>
    ask("pick", () =>
      F.callFolders(globalThis.fetch, "POST", {}, lang(), { pick: true }),
    );
  const confirmKind = () =>
    F.offers(state.localFolders?.data).confirm === "terminal"
      ? "terminal"
      : "confirm";
  const shortcut = (key) =>
    ask(confirmKind(), () =>
      F.callFolders(globalThis.fetch, "POST", { shortcut: key }, lang()),
    );
  const typed = (value) =>
    ask(
      confirmKind(),
      () => F.callFolders(globalThis.fetch, "POST", { path: value }, lang()),
      { manual: true },
    );

  const remove = (f) => {
    const timer = setTimeout(async () => {
      pending.delete(f.id);
      const r = await F.callFolders(
        globalThis.fetch,
        "DELETE",
        { id: f.id },
        lang(),
      );
      if (r.ok) state.localFolders = { data: r.data };
      else if (!(r.status === "refused" && r.code === "not_found"))
        toast(r.message || t("local.fold.down"), "error");
      changed();
    }, F.UNDO_MS);
    pending.set(f.id, { timer, name: f.name });
    focusAfter = '[data-act="folder-pick"], [data-act="folder-manual"]';
    changed();
    toast(t("local.fold.removed", { name: f.name }), "info", {
      ms: F.UNDO_MS,
      action: {
        label: t("local.fold.undo"),
        run: () => {
          const p = pending.get(f.id);
          if (!p) return;
          clearTimeout(p.timer);
          pending.delete(f.id);
          focusAfter = `[data-id="${CSS.escape(f.id)}"] .lf-remove`;
          changed();
        },
      },
    });
  };

  // ---------------------------------------------------------------- the pieces

  const list = (folders) =>
    h(
      "ul",
      { class: "lf-list", "aria-label": t("local.fold.list") },
      folders.map((f) => {
        const files = F.filesText(f.files, lang());
        return h(
          "li",
          {
            class: `lf-item${f.available === false ? " is-missing" : ""}${f.id === justAdded ? " is-new" : ""}`,
            "data-id": f.id,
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
              h("span", { text: f.name, translate: "no" }),
              f.available === false &&
                h("span", {
                  class: "tag tag-unavailable",
                  text: t("local.fold.missing"),
                }),
            ),
            h(
              "span",
              { class: "lf-meta" },
              h("span", { class: "lf-path", text: f.label, translate: "no" }),
              files &&
                h("span", {
                  class: "lf-files",
                  text: t(files.key, { n: files.n }),
                }),
            ),
          ),
          h(
            "button",
            {
              class: "btn btn-quiet btn-small lf-remove",
              type: "button",
              "data-act": "folder-remove",
              "aria-label": t("local.fold.remove.aria", { name: f.name }),
              onclick: () => remove(f),
            },
            icon("trash"),
            h("span", { class: "btn-label", text: t("local.fold.remove") }),
          ),
        );
      }),
    );

  const actions = (data, can, hasFolders) => {
    const busy = !!waiting;
    const shortcuts = data.shortcuts || [];
    return h(
      "div",
      { class: "lf-actions" },
      can.picker &&
        h(
          "button",
          {
            class: `btn ${hasFolders ? "btn-outline" : "btn-primary"} lf-pick`,
            type: "button",
            "data-act": "folder-pick",
            "aria-describedby": "lf-note",
            "aria-busy": waiting === "pick" ? "true" : null,
            disabled: busy,
            onclick: pick,
          },
          waiting === "pick"
            ? h("span", { class: "spinner lf-pick-spin", "aria-hidden": "true" })
            : icon("folder"),
          h("span", { class: "btn-label", text: t("local.fold.pick") }),
        ),
      shortcuts.length > 0 &&
        h(
          "div",
          {
            class: "lf-shortcuts",
            role: "group",
            "aria-label": t("local.fold.shortcuts"),
          },
          shortcuts.map((s) =>
            h(
              "button",
              {
                class: "lf-shortcut",
                type: "button",
                "data-act": "folder-shortcut",
                "data-key": s.key,
                "aria-label": t("local.fold.shortcut.aria", s),
                title: s.label,
                disabled: busy,
                onclick: () => shortcut(s.key),
              },
              icon("plus"),
              h("span", { text: s.name }),
            ),
          ),
        ),
    );
  };

  const noWindow = () =>
    h(
      "div",
      { class: "lf-nowindow", "data-local": "folders-nowindow" },
      h("p", { text: t("local.fold.nowindow") }),
      h("code", {
        class: "local-cmd",
        translate: "no",
        text: "python scripts/bird_local.py --folder ~/Documents",
      }),
    );

  const manualForm = (data) => {
    const toggle = h(
      "button",
      {
        class: "lf-link",
        type: "button",
        "data-act": "folder-manual",
        "aria-expanded": manualOpen ? "true" : "false",
        "aria-controls": "lf-manual",
        onclick: () => {
          manualOpen = !manualOpen;
          manualError = "";
          focusAfter = manualOpen ? "#lf-path" : '[data-act="folder-manual"]';
          draw();
        },
      },
      h("span", { text: t("local.fold.manual") }),
      icon("chevron", manualOpen ? "is-open" : ""),
    );
    const input = h("input", {
      id: "lf-path",
      class: "lf-input",
      type: "text",
      autocomplete: "off",
      autocapitalize: "off",
      spellcheck: "false",
      placeholder: F.examplePath(data),
      maxlength: "1024",
      translate: "no",
      value: manualValue,
      "aria-invalid": manualError ? "true" : null,
      "aria-describedby": manualError ? "lf-path-err" : null,
    });
    input.addEventListener("input", () => {
      manualValue = input.value;
    });
    const form = h(
      "form",
      {
        class: "lf-manual",
        id: "lf-manual",
        novalidate: true,
        hidden: !manualOpen,
      },
      h("label", {
        class: "sr-only",
        for: "lf-path",
        text: t("local.fold.path"),
      }),
      h(
        "div",
        { class: "input-row" },
        input,
        h(
          "button",
          {
            class: "btn btn-outline btn-small",
            type: "submit",
            "data-act": "folder-add",
            disabled: !!waiting,
          },
          h("span", { class: "btn-label", text: t("local.fold.add.go") }),
        ),
      ),
      manualError &&
        h("p", {
          class: "local-err",
          id: "lf-path-err",
          role: "alert",
          text: manualError,
        }),
    );
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      manualValue = input.value;
      typed(input.value);
    });
    return h("div", { class: "lf-manual-wrap" }, toggle, form);
  };

  const safety = () =>
    h(
      "div",
      { class: "lf-safety" },
      h(
        "p",
        { class: "lf-safety-line" },
        icon("shield"),
        h("span", { text: t("local.fold.safety") }),
        " ",
        h("button", {
          class: "lf-link",
          type: "button",
          "data-act": "folder-more",
          "aria-expanded": moreOpen ? "true" : "false",
          "aria-controls": "lf-more",
          text: t("local.fold.more"),
          onclick: () => {
            moreOpen = !moreOpen;
            focusAfter = '[data-act="folder-more"]';
            draw();
          },
        }),
      ),
      h(
        "ul",
        { class: "lf-more", id: "lf-more", hidden: !moreOpen },
        ["read", "local", "confirm", "never"].map((k) =>
          h("li", { text: t(`local.fold.more.${k}`) }),
        ),
      ),
    );

  draw();
  if (!state.localFolders?.data)
    loadFolders({ force: true }).then(() => section.isConnected && changed());
  return section;
}
