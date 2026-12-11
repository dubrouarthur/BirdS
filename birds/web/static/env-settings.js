// The environment's settings sheet (network level, variables, setup script): not built yet. This stub fixes the
// static import graph so the Session panel's gear has a module to load; ownership passes to the settings-sheet
// package (env-DECISION.md WP-E9), which fills it. A change will only ever go through a signed card
// (birds/envs/model.py prepare / accept), never from a model's text.

export const available = false;

/** Opens the sheet for ``project``; resolves false while there is nothing to open. */
export async function openEnvSettings(_project) {
  return false;
}
