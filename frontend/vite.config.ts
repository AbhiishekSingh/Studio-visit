import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the API runs on :8000; Vite forwards /api and /media so cookies stay same-origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: process.env.VITE_API_TARGET || "http://localhost:8000", changeOrigin: false },
      "/media": { target: process.env.VITE_API_TARGET || "http://localhost:8000", changeOrigin: false },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      "/api": { target: process.env.VITE_API_TARGET || "http://localhost:8000" },
      "/media": { target: process.env.VITE_API_TARGET || "http://localhost:8000" },
    },
  },
});
