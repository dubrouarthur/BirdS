// « Service unavailable » card under an answer: a data tool's provider timed out, refused (429), broke (5xx) or sent
// garbage, and no card of that tool came back (birds/harness/toolerrors.py, birds/web/widgets.py unavailable_card).
// One calm sentence from the harness (never the model's text), and « Réessayer » sends the person's own words again.
// Built with h() only (text nodes); the look is the chat's calm notice (app.css .notice, .notice-calm).
import { button, h, icon, state } from "./core.js";
import { usePositionOnce } from "./brief-place.js";

const lang = () => (state.prefs.lang === "en" ? "en" : "fr");

export const TOOLDOWN_STRINGS = {
  fr: { title: "Source momentanément indisponible", retry: "Réessayer", note: "Rien n'a été inventé à sa place." },
  en: { title: "Source temporarily unavailable", retry: "Try again", note: "Nothing was made up in its place." },
};
const tt = (k) => TOOLDOWN_STRINGS[lang()][k];

export function renderUnavailable(w) {
  if (!w || !w.summary) return null;
  const ask = String(w.ask || "").trim();
  return h(
    "div",
    { class: "notice notice-calm", role: "status", "data-widget": "unavailable", "data-code": String(w.code || "") },
    icon("info"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { text: tt("title") }),
      h("p", { text: `${String(w.summary)} ${tt("note")}` }),
    ),
    w.retry && ask
      ? h(
          "div",
          { class: "notice-actions" },
          button("btn-outline btn-small", "retry", tt("retry"), () =>
            document.dispatchEvent(new CustomEvent("bird:ask", { detail: ask })),
          ),
        )
      : null,
  );
}

/** Nothing of that kind around the town understood, and other towns bear the name: each one a ready ask, written by
 * the server in the conversation's language (« Pizzerias à Boulogne-sur-Mer »). */
export function renderPlaceAlts(w) {
  const alts = (w?.alternatives || []).filter((a) => a && a.ask);
  if (!alts.length) return null;
  return h(
    "div",
    { class: "notice notice-calm", role: "status", "data-widget": "place_alts" },
    icon("search"),
    h(
      "div",
      { class: "notice-text" },
      w.lead && h("strong", { text: String(w.lead) }),
      w.text && h("p", { text: String(w.text) }),
    ),
    h(
      "div",
      { class: "notice-actions" },
      alts.map((a) =>
        button("btn-outline btn-small", "search", String(a.name || a.ask), () =>
          document.dispatchEvent(new CustomEvent("bird:ask", { detail: String(a.ask) })),
        ),
      ),
    ),
  );
}

// « Où chercher ? »: a kind of place asked with no place (« il me faut une pizza ») is never searched across the
// world (birds/harness/tools/places.py needs_centre): the card asks for a town, or for the person's position on a
// tap, rounded to ≈ 1 km and sent with that one message only (brief-place.js). Every word is the server's or ours.
export const ASK_PLACE_STRINGS = {
  fr: {
    title: "Où chercher des {kinds} ?",
    any: "Où chercher ?",
    label: "Ville, quartier ou adresse",
    placeholder: "Ville ou adresse",
    go: "Chercher",
    pos: "Utiliser ma position",
    asking: "Demande d'accès à votre position…",
    denied: "Position non partagée : indiquez une ville ou une adresse.",
    unsupported: "Ce navigateur ne donne pas de position : indiquez une ville ou une adresse.",
    privacy: "Position arrondie à environ 1 km, envoyée avec ce seul message.",
    near: "{kinds} à {place}",
    around: "{kinds} autour de ma position",
  },
  en: {
    title: "Where should I look for {kinds}?",
    any: "Where should I look?",
    label: "Town, area or address",
    placeholder: "Town or address",
    go: "Search",
    pos: "Use my location",
    asking: "Asking for your location…",
    denied: "Location not shared: type a town or an address.",
    unsupported: "This browser gives no location: type a town or an address.",
    privacy: "Location rounded to about 1 km, sent with this one message only.",
    near: "{kinds} in {place}",
    around: "{kinds} near my location",
  },
};
const fill = (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? "");

/** The ask a tap or the field sends (the person's own words when the kind has no plural to write one with). */
export function askPlacePrompt(w, place) {
  const L = ASK_PLACE_STRINGS[w?.lang === "en" ? "en" : "fr"];
  const kinds = String(w?.kinds || "");
  const own = String(w?.ask || "").trim();
  if (place) return kinds ? fill(L.near, { kinds, place }) : own ? `${own} (${place})` : place;
  return kinds ? fill(L.around, { kinds }) : own;
}

export function renderAskPlace(w) {
  if (!w) return null;
  const L = ASK_PLACE_STRINGS[w.lang === "en" || (!w.lang && lang() === "en") ? "en" : "fr"];
  const kinds = String(w.kinds || "");
  const send = (q) => q && document.dispatchEvent(new CustomEvent("bird:ask", { detail: q }));
  const id = `askp-${Math.random().toString(36).slice(2, 8)}`;
  const input = h("input", {
    id,
    type: "text",
    name: "place",
    autocomplete: "address-level2",
    maxlength: "80",
    placeholder: L.placeholder,
  });
  const status = h("p", { class: "askp-status", role: "status", "aria-live": "polite" });
  const form = h(
    "form",
    {
      class: "askp-form field",
      onsubmit: (e) => {
        e.preventDefault();
        const place = input.value.replace(/\s+/g, " ").trim().slice(0, 80);
        if (!place) return input.focus();
        send(askPlacePrompt(w, place));
      },
    },
    h("label", { class: "sr-only", for: id, text: L.label }),
    h("div", { class: "input-row" }, input, h("button", { class: "btn btn-outline", type: "submit", text: L.go })),
  );
  const geo = typeof navigator !== "undefined" && navigator.geolocation && askPlacePrompt(w, "");
  const pos = geo
    ? h(
        "button",
        {
          type: "button",
          class: "askp-pos",
          onclick: () => {
            status.textContent = L.asking;
            navigator.geolocation.getCurrentPosition(
              (p) => {
                usePositionOnce(p.coords.latitude, p.coords.longitude); // rounded to ≈ 1 km, sent once
                status.textContent = "";
                send(askPlacePrompt(w, ""));
              },
              () => (status.textContent = L.denied),
              { enableHighAccuracy: false, maximumAge: 600000, timeout: 12000 },
            );
          },
        },
        icon("find_places"),
        h("span", { text: L.pos }),
      )
    : null;
  return h(
    "div",
    { class: "notice notice-calm askp", role: "group", "aria-labelledby": `${id}-t`, "data-widget": "ask_place" },
    icon("find_places"),
    h(
      "div",
      { class: "notice-text" },
      h("strong", { id: `${id}-t`, text: kinds ? fill(L.title, { kinds: kinds.toLowerCase() }) : L.any }),
      form,
      pos,
      h("p", { class: "askp-note", text: pos ? L.privacy : L.unsupported }),
      status,
    ),
  );
}

/** The card as plain text (copy, export). */
export function unavailableText(w) {
  if (w?.type === "place_alts") return [w.text, w.lead, ...(w.alternatives || []).map((a) => a.name)].filter(Boolean).join(" ");
  return w?.summary ? String(w.summary) : "";
}

export const TOOLDOWN_RENDER = { unavailable: renderUnavailable, place_alts: renderPlaceAlts, ask_place: renderAskPlace };
