// The morning brief's place, privacy first (brief.js, birds/harness/tools/opendata/brief.py; also the centre of a
// kind of place asked with no place, « Où chercher ? » in tooldown.js, places.py home_centre). Two things only, both
// chosen by the person:
// - « Ma ville »: a town name saved on purpose (« Retenir Lyon comme ma ville »), sent with the messages so the next
//   « brief du matin » needs no town; forgotten on « Oublier ma ville »;
// - a position: only after a tap on « Utiliser ma position », rounded HERE to 2 decimals (≈ 1 km), sent with the
//   next message only, then dropped. Never stored, never sent again. No IP lookup anywhere.
// The same account-scoped store is used by workspace sync and chat.
import { prefsListeners, store } from "./core.js";
import { accountHistory } from "./chat-memory.js";
const KEY = "bird.brief.city";
let once = null; // the rounded position for the next message only

if (accountHistory) document.addEventListener("bird:account", () => { once = null; });

/** « Ma ville », as saved (or ""). */
export const savedCity = () => (store.get(KEY) || "").slice(0, 80);

/** Save (or with "" forget) « Ma ville ». Returns false when the browser keeps nothing (private mode). */
export function saveCity(name) {
  const clean = String(name || "")
    .replace(/[<>{}[\]\\|"\n\r\t]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 80);
  if (!store.set(KEY, clean || null)) return false;
  for (const fn of prefsListeners) fn();
  return true;
}

/** Coordinates rounded to 2 decimals (≈ 1.1 km in latitude): the only precision that ever leaves the page. */
export const roundCoord = (v) => Math.round(Number(v) * 100) / 100;

/** Keep a position for the next message only (already rounded here, whatever the caller passes). */
export function usePositionOnce(lat, lon) {
  const la = roundCoord(lat);
  const lo = roundCoord(lon);
  once =
    Number.isFinite(la) && Number.isFinite(lo) && Math.abs(la) <= 90 && Math.abs(lo) <= 180
      ? { lat: la, lon: lo }
      : null;
  return once;
}

/** What the chat request carries for the brief: the one-shot position (then dropped), else « Ma ville », else nothing. */
export function placePayload() {
  if (once) {
    const home = once;
    once = null;
    return { home };
  }
  const name = savedCity();
  return name ? { home: { name } } : {};
}
