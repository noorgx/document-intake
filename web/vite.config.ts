import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  // Local only: the emulator sends no CORS headers, so the dev server forwards /aws to it. The
  // presigned URL keeps its signed Host because changeOrigin sets Host to the emulator's.
  server: { port: 5191, strictPort: true, proxy: { "/aws": { target: "http://127.0.0.1:4566", changeOrigin: true, rewrite: (p) => p.replace(/^\/aws/, "") } } },
});
