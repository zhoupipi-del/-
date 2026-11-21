import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "@/lib/auth";
import { Studio } from "@/components/studio";
import "./styles.css";

const client = new QueryClient({
  defaultOptions: {
    queries: {
      // 教务处的页面开着一整天，窗口切回来不该重新拉一遍；
      // 需要新数据的地方（看板、核查）自己 invalidate。
      refetchOnWindowFocus: false,
      staleTime: 30_000,
      retry: (count, error) => {
        // 401/403/404 重试没意义
        const status = (error as { status?: number }).status;
        if (status && status < 500) return false;
        return count < 2;
      },
    },
  },
});

const root = document.getElementById("root");
if (!root) throw new Error("#root 不存在，检查 index.html");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <AuthProvider>
        <Studio />
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
