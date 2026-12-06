import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { scopedCareUi } from "./scripts/care-ui-css";

export default defineConfig({
  plugins: [react(), scopedCareUi()],
  resolve: { alias: { "#transport": "/src/transport/session.ts" } },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": process.env.LABCONNECT_DEV_API || "http://127.0.0.1:3000",
    },
  },
  build: { target: "esnext", outDir: "dist-standalone" },
});
