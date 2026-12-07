/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND = "http://127.0.0.1:8000";

// CSP do servidor: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:.
// Por isso: nenhum asset em data: (fontes cairiam em default-src), nenhum script/style inline no index.html,
// nenhum polyfill de modulepreload injetado e CSS sempre extraído para arquivo.
export default defineConfig({
  base: "/estatico/app/",
  plugins: [react()],
  build: {
    outDir: "../src/painel/web/estatico/app",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    modulePreload: { polyfill: false },
    sourcemap: false,
  },
  server: {
    proxy: {
      "/api": BACKEND,
      "/entrar": BACKEND,
      "/sair": BACKEND,
      "/estatico": BACKEND,
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/testes/preparar.ts"],
    css: false,
    restoreMocks: true,
  },
});
