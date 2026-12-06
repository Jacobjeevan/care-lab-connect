import federation from "@originjs/vite-plugin-federation";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { sharedReactStore } from "./scripts/shared-react";
import { scopedCareUi } from "./scripts/care-ui-css";

export default defineConfig({
  resolve: { alias: { "#transport": "/src/transport/federated.ts" } },
  base: "/plugs/labconnect/",
  plugins: [
    sharedReactStore(),
    federation({
      name: "labconnect",
      filename: "remoteEntry.js",
      exposes: { "./manifest": "./src/manifest.tsx" },
      shared: {
        react: { import: false, generate: false },
        "react-dom": { import: false, generate: false },
      },
    }),
    react(),
    scopedCareUi(),
  ],
  build: {
    target: "esnext",
    cssCodeSplit: false,
    rollupOptions: { input: {} },
  },
});
