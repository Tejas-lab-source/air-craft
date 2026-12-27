import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // The same address every time, because the server accepts only this one.
  server: { host: "127.0.0.1", port: 5173, strictPort: true, fs: { allow: [".."] } },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true },
  worker: { format: "es" },
  build: { chunkSizeWarningLimit: 3000 }, // MapLibre and Three.js are about 1 MB each
  test: { environment: "jsdom", restoreMocks: true, unstubGlobals: true },
});
