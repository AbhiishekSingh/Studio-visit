/**
 * API client. The access token lives in memory only (never localStorage). The refresh token is an
 * httpOnly cookie the browser sends to /api/auth/refresh; on a 401 we refresh once and retry.
 */
export type ApiErrorBody = { code: string; messages: string[]; [k: string]: unknown };

export class ApiError extends Error {
  status: number;
  code: string;
  messages: string[];
  body: ApiErrorBody;
  constructor(status: number, body: ApiErrorBody) {
    super(body.messages?.join(" ") || `Request failed (${status})`);
    this.status = status;
    this.code = body.code;
    this.messages = body.messages || [this.message];
    this.body = body;
  }
}

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSessionEnd: ((reason: string, message: string) => void) | null = null;

export function setAccessToken(t: string | null) {
  accessToken = t;
}
export function onSessionEnded(fn: (reason: string, message: string) => void) {
  onSessionEnd = fn;
}

async function parse(res: Response): Promise<unknown> {
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) return res.json();
  return res.text();
}

function toError(status: number, data: unknown): ApiError {
  if (data && typeof data === "object" && "error" in data) return new ApiError(status, (data as { error: ApiErrorBody }).error);
  if (status === 0) return new ApiError(0, { code: "network", messages: ["Can’t reach the server. Check your connection and try again. Nothing was saved."] });
  return new ApiError(status, { code: "http_" + status, messages: [status >= 500 ? "The server had a problem. Nothing was saved. Try again." : `Request failed (${status}).`] });
}

export async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const res = await fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" });
        const data = await parse(res);
        if (!res.ok) {
          accessToken = null;
          const err = toError(res.status, data);
          if (onSessionEnd && err.code !== "no_session") onSessionEnd(err.code, err.messages[0]);
          return false;
        }
        accessToken = (data as { access_token: string }).access_token;
        return true;
      } catch {
        return false;
      } finally {
        setTimeout(() => (refreshing = null), 0);
      }
    })();
  }
  return refreshing;
}

type Opts = { method?: string; body?: unknown; form?: FormData; query?: Record<string, unknown>; raw?: boolean; retry?: boolean };

export function qs(query?: Record<string, unknown>): string {
  if (!query) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    p.set(k, String(v));
  }
  const s = p.toString();
  return s ? "?" + s : "";
}

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch("/api" + path + qs(opts.query), { method: opts.method || (body ? "POST" : "GET"), headers, body, credentials: "same-origin" });
  } catch {
    throw toError(0, null);
  }
  if (res.status === 401 && opts.retry !== false && !path.startsWith("/auth/login")) {
    if (await refreshSession()) return api<T>(path, { ...opts, retry: false });
  }
  if (opts.raw && res.ok) return res as unknown as T;
  const data = await parse(res);
  if (!res.ok) throw toError(res.status, data);
  return data as T;
}

/** Download a CSV (or any file) through the authenticated client. */
export async function download(path: string, query: Record<string, unknown>, filename: string) {
  const res = await api<Response>(path, { query, raw: true });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const get = <T = any>(path: string, query?: Record<string, unknown>) => api<T>(path, { query });
export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });
export const put = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "PUT", body });
export const del = <T = any>(path: string, query?: Record<string, unknown>) => api<T>(path, { method: "DELETE", query });
