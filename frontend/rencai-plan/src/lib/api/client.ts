/**
 * 后端 API 客户端。
 *
 * 所有请求都从这里走，token 和错误处理只在一处实现。
 * 后端地址用 VITE_API_BASE 配，默认同源的 /api（nginx 反代到 FastAPI）。
 */

const BASE = (import.meta.env.VITE_API_BASE ?? "/api").replace(/\/$/, "");

const TOKEN_KEY = "rencai-token";

/** 401 时通知应用层退回登录页。 */
type UnauthorizedHandler = () => void;
let onUnauthorized: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null) {
  onUnauthorized = handler;
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    // 隐私模式下 localStorage 会抛，当作没登录
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* 存不了就只在内存里活一会儿，不影响当前会话 */
  }
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly detail?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** 业务冲突（状态不对、重名、被引用），界面上按提示展示即可。 */
  get isConflict() {
    return this.status === 409 || this.status === 422;
  }

  get isForbidden() {
    return this.status === 403;
  }
}

type Options = {
  method?: string;
  body?: unknown;
  /** multipart 上传时直接传 FormData */
  form?: FormData;
  query?: Record<string, string | number | boolean | undefined | null>;
  /** 下载场景拿原始响应 */
  raw?: boolean;
  signal?: AbortSignal;
};

function buildUrl(path: string, query?: Options["query"]) {
  const url = `${BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function readError(response: Response): Promise<string> {
  try {
    const data = await response.json();
    const detail = (data as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI 的校验错误是数组，拼成人能看懂的一句
      return detail
        .map((item: { loc?: unknown[]; msg?: string }) => {
          const field = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
          return field ? `${field}：${item.msg ?? ""}` : (item.msg ?? "");
        })
        .filter(Boolean)
        .join("；");
    }
    if (detail) return JSON.stringify(detail);
  } catch {
    /* 不是 JSON 就按状态码给个兜底文案 */
  }
  return STATUS_TEXT[response.status] ?? `请求失败（${response.status}）`;
}

const STATUS_TEXT: Record<number, string> = {
  400: "请求有误",
  401: "登录已过期，请重新登录",
  403: "没有权限做这个操作",
  404: "找不到对应的数据",
  409: "当前状态不允许这个操作",
  422: "填写的内容不符合要求",
  500: "服务出错了，请稍后再试",
  503: "服务暂时不可用",
};

export async function request<T = unknown>(path: string, options: Options = {}): Promise<T> {
  const { method = "GET", body, form, query, raw, signal } = options;
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
      signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, "连不上服务器，请检查网络或稍后再试");
  }

  if (response.status === 401) {
    setToken(null);
    onUnauthorized?.();
    throw new ApiError(401, STATUS_TEXT[401]);
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readError(response));
  }
  if (raw) return response as unknown as T;
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string, query?: Options["query"], signal?: AbortSignal) =>
    request<T>(path, { query, signal }),
  post: <T>(path: string, body?: unknown, query?: Options["query"]) =>
    request<T>(path, { method: "POST", body, query }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  del: (path: string) => request<void>(path, { method: "DELETE" }),
  upload: <T>(path: string, form: FormData, query?: Options["query"]) =>
    request<T>(path, { method: "POST", form, query }),
};

/**
 * 下载文件。后端用 RFC 5987 带中文文件名，这里解出来再交给浏览器。
 */
export async function download(path: string, query?: Options["query"], fallback = "下载.docx") {
  const response = await request<Response>(path, { query, raw: true });
  const disposition = response.headers.get("content-disposition") ?? "";
  const matched = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  const name = matched ? decodeURIComponent(matched[1]) : fallback;

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
  return name;
}
