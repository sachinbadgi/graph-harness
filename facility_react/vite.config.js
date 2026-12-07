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
      "/facilities": "http://127.0.0.1:8020",
      "/limits": "http://127.0.0.1:8020",
      "/collateral": "http://127.0.0.1:8020",
      "/api": "http://127.0.0.1:8020",
      "/reset": "http://127.0.0.1:8020",
      "/openapi.json": "http://127.0.0.1:8020",
    },
  },
});
