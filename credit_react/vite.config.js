import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
  },
  server: {
    proxy: {
      "/credit": "http://127.0.0.1:8010",
      "/api": "http://127.0.0.1:8010",
      "/reset": "http://127.0.0.1:8010",
      "/openapi.json": "http://127.0.0.1:8010",
    },
  },
});
