import path from "node:path";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import type { HtmlTagDescriptor } from "vite";
import { defineConfig } from "vitest/config";

// Vercel Web Analytics 給一般 HTML 網站的寫法（https://vercel.com/docs/analytics/quickstart）：不用 Cookie、不加套件。
// VERCEL_ENV 由 Vercel 在建置時設定，只有正式網站是 production；本機、測試、預覽網址都不會載入
const analytics: HtmlTagDescriptor[] =
  process.env.VERCEL_ENV === "production"
    ? [
        { tag: "script", children: "window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };" },
        { tag: "script", attrs: { defer: true, src: "/_vercel/insights/script.js" } },
      ]
    : [];

export default defineConfig({
  plugins: [react(), tailwindcss(), { name: "web-analytics", transformIndexHtml: () => analytics }],
  // @/ 代表 src/（shadcn 的元件用這個寫法 import）
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "./src") } },
  // 開發時把 /api 轉發到 FastAPI：瀏覽器看起來是同一個網址，不需要 CORS（ADR-072）
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  // 行為測試（npm test）：jsdom 是假的瀏覽器頁面，讓測試不用開真的瀏覽器就能畫出元件
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
