import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// En dev, /api est relayé vers l'API FastAPI : aucune requête ne quitte la machine.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      "/api": {
        target: process.env.API_URL ?? "http://localhost:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: { environment: "node" },
});
