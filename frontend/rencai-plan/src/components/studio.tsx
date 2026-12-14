import { useEffect, useState } from "react";
import { Toaster } from "sonner";
import { ROLE_LABEL } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Badge, Button } from "./ui";
import { Login } from "./login";
import { Board } from "./board";
import { PlanList } from "./plans";
import { Editor } from "./editor";
import { BaseData } from "./base-data";
import { RulesPage } from "./rules-page";

type View = "board" | "plans" | "base" | "rules" | "editor";
export type EditorTab = "chapters" | "ability" | "table" | "desc" | "files" | "check" | "change" | "obe";

export function Studio() {
  const { user, loading } = useAuth();
  return (
    <>
      <Toaster position="top-center" richColors />
      {loading ? <Splash /> : user ? <Workspace /> : <Login />}
    </>
  );
}

function Splash() {
  return (
    <main className="grid min-h-dvh place-items-center">
      <p className="text-sm text-muted">正在确认登录状态…</p>
    </main>
  );
}

function Workspace() {
  const { user, signOut } = useAuth();
  const [view, setView] = useState<View>("board");
  const [planId, setPlanId] = useState<number | null>(null);
  const [tab, setTab] = useState<EditorTab>("chapters");

  // 角色变了（换账号）就回到看板，避免停在没权限的页面
  useEffect(() => {
    setView("board");
    setPlanId(null);
  }, [user?.id]);

  if (!user) return null;

  const openPlan = (id: number, next: EditorTab = "chapters") => {
    setPlanId(id);
    setTab(next);
    setView("editor");
  };

  const items: { id: View; label: string }[] = [
    { id: "board", label: "进度看板" },
    { id: "plans", label: "方案编制" },
    { id: "base", label: user.role === "major" ? "课程库" : "基础数据" },
  ];
  if (user.role === "admin") items.push({ id: "rules", label: "规则配置" });

  return (
    <div className="min-h-dvh bg-paper text-ink">
      <header className="border-b border-line bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 md:px-6">
          <div>
            <p className="font-serif text-lg font-medium">人才培养方案</p>
            <p className="text-sm text-muted">编制 · 校验 · 导出</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm">{user.name}</span>
            <Badge>{ROLE_LABEL[user.role]}</Badge>
            <Button tone="ghost" onClick={signOut}>
              退出
            </Button>
          </div>
        </div>
      </header>

      <div className="md:flex">
        <nav className="hidden w-52 shrink-0 border-r border-line md:block">
          <div className="flex flex-col gap-1 p-3">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setView(item.id)}
                className={
                  view === item.id
                    ? "h-11 rounded-md bg-accent px-3 text-left text-sm text-accent-fg"
                    : "h-11 rounded-md px-3 text-left text-sm text-ink hover:bg-inset"
                }
              >
                {item.label}
              </button>
            ))}
          </div>
        </nav>

        <main className="min-w-0 flex-1 p-4 md:p-6">
          {view !== "editor" ? (
            <label className="mb-4 block md:hidden">
              <span className="sr-only">栏目</span>
              <select
                className="h-11 w-full rounded-md border border-line bg-surface px-3 text-sm"
                value={view}
                onChange={(event) => setView(event.target.value as View)}
              >
                {items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
          ) : null}

          {view === "board" ? <Board onOpen={openPlan} /> : null}
          {view === "plans" ? <PlanList onOpen={openPlan} /> : null}
          {view === "base" ? <BaseData /> : null}
          {view === "rules" ? <RulesPage /> : null}
          {view === "editor" && planId !== null ? (
            <Editor
              planId={planId}
              tab={tab}
              onTab={setTab}
              onBack={() => setView("plans")}
            />
          ) : null}
        </main>
      </div>
    </div>
  );
}
