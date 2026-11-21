import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  // 相对路径：构建产物可以直接丢到任意目录或子路径下（/、/rencai/ 都行），
  // 不需要改配置重新构建。
  base: "./",
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  plugins: [tailwindcss(), react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    // 开发时 /api 转到后端，省得配 CORS。部署时由 nginx 做同样的转发。
    proxy: {
      "/api": {
        target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  build: {
    outDir: "dist",
    // recharts 体积较大，拆开便于浏览器缓存。导出走后端，前端不再打包 docx。
    rollupOptions: {
      output: {
        manualChunks: {
          query: ["@tanstack/react-query"],
          charts: ["recharts"],
        },
      },
    },
  },
});
