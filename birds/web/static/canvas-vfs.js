// The in-memory file system that will show a project's real build (dist/) in Bird's sandboxed preview frame,
// without any network: not built yet. This stub fixes the static import graph; ownership passes to the
// built-previews package (env-DECISION.md WP-E10), which fills it after the canvas rebuild lands.

export const available = false;

/** A file system over ``files`` ({path: bytes}); null while built previews are not here. */
export function mountBuild(_files) {
  return null;
}
