import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Bird Atelier starter: the dev server answers on the machine's own loopback (run it in the background,
// then check it with curl or bird-shot from a command that shares its machine).
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
});
