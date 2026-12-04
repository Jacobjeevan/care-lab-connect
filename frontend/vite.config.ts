import federation from "@originjs/vite-plugin-federation";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/plugs/labconnect/",
  plugins: [
    federation({
      name: "labconnect",
      filename: "remoteEntry.js",
      exposes: { "./manifest": "./src/manifest.tsx" },
      shared: ["react", "react-dom", "react-i18next"],
    }),
    react(),
  ],
  build: {
    target: "esnext",
    cssCodeSplit: false,
    rollupOptions: { input: {} },
  },
});
