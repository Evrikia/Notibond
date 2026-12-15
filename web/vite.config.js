import { defineConfig } from "vite";
export default defineConfig({
  server: {
    proxy: {
      "/api": "http://localhost:3000",
      "/photo": "http://localhost:3000",
    },
  },
  build: { assetsInlineLimit: 0 },
});
