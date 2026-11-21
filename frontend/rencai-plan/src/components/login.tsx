import { useState } from "react";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "./ui";

export function Login() {
  const { signIn } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      toast.error("用户名和密码都要填");
      return;
    }
    setBusy(true);
    try {
      const user = await signIn(username.trim(), password);
      toast.success(`欢迎，${user.name}`);
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "登录失败，请重试");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto grid min-h-dvh max-w-5xl items-center gap-10 px-4 py-10 md:grid-cols-2 md:px-8">
      <div>
        <h1 className="font-serif text-4xl font-medium tracking-tight">人才培养方案</h1>
        <p className="mt-4 max-w-md text-sm text-muted">
          编制、校验、导出。公共课锁定，拦截项不能提交。导出的 Word 套学校模板，
          正文与附表数字同源。
        </p>
      </div>

      <form onSubmit={submit} className="space-y-4 rounded-lg border border-line bg-surface p-6">
        <div>
          <label className="mb-1 block text-sm" htmlFor="username">
            用户名
          </label>
          <input
            id="username"
            className="h-11 w-full rounded-md border border-line bg-paper px-3 text-sm"
            autoComplete="username"
            autoFocus
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </div>
        <div>
          <label className="mb-1 block text-sm" htmlFor="password">
            密码
          </label>
          <input
            id="password"
            type="password"
            className="h-11 w-full rounded-md border border-line bg-paper px-3 text-sm"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <Button tone="primary" type="submit" disabled={busy} className="w-full">
          {busy ? "登录中…" : "登录"}
        </Button>
        <p className="text-xs text-muted">忘记密码请联系教务处重置。</p>
      </form>
    </main>
  );
}
