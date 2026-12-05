import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// 設定讀專案根目錄的 .env（與後端共用一份）。
// 前端一律以相對路徑 /api 呼叫後端，開發時由 Vite 轉送，cookie 才會是同源。
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "VITE_");
  return {
    plugins: [react()],
    envDir: "..",
    // CURRENT_ 開頭的是與後端共用的目前學期設定（不是機密），前端用來預設學期
    envPrefix: ["VITE_", "CURRENT_"],
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target: env.VITE_API_PROXY_TARGET || "http://localhost:8000",
          changeOrigin: false,
        },
      },
    },
  };
});
