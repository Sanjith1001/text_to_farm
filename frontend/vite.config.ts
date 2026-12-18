import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Backend address for the /api proxy. Override if port 8000 is busy:
//   PowerShell:  $env:API_TARGET="http://localhost:8010"; npm run dev
const apiTarget = process.env.API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: Number(process.env.PORT ?? 5173),
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
