/** 登录状态。token 存 localStorage，用户信息靠 /me 拉。 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { auth, getToken, setToken, setUnauthorizedHandler, type User } from "./api";

type AuthState = {
  user: User | null;
  /** 还在确认登录状态，别急着跳登录页 */
  loading: boolean;
  signIn: (username: string, password: string) => Promise<User>;
  signOut: () => void;
};

const Context = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(Boolean(getToken()));

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  // token 过期时客户端会回调这里，统一退回登录页
  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    return () => setUnauthorizedHandler(null);
  }, []);

  // 刷新页面后用存着的 token 换回用户信息
  useEffect(() => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    auth
      .me()
      .then((me) => {
        if (!cancelled) setUser(me);
      })
      .catch(() => {
        if (!cancelled) setToken(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(async (username: string, password: string) => {
    const result = await auth.login(username, password);
    setToken(result.token);
    setUser(result.user);
    return result.user;
  }, []);

  const value = useMemo(
    () => ({ user, loading, signIn, signOut }),
    [user, loading, signIn, signOut],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useAuth() {
  const value = useContext(Context);
  if (!value) throw new Error("useAuth 必须在 AuthProvider 里用");
  return value;
}

/** 当前用户，确定已登录的地方用，省掉到处判空。 */
export function useCurrentUser(): User {
  const { user } = useAuth();
  if (!user) throw new Error("还没登录");
  return user;
}

export const can = {
  admin: (user: User) => user.role === "admin",
  college: (user: User) => user.role === "college",
  major: (user: User) => user.role === "major",
  /** 能不能改这份方案：已提交之后谁都不能直接改 */
  editPlan: (user: User, plan: { status: string; major_id: number }) => {
    if (["submitted", "published", "archived"].includes(plan.status)) return false;
    if (user.role === "admin") return true;
    return user.role === "major" && user.major_id === plan.major_id;
  },
};
