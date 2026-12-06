// 後端 API 的共用呼叫方式。錯誤格式見 docs/spec/api_spec.md 1.3。
// 預設連到真的後端（藍圖 P9：關閉模擬資料）；VITE_API_MODE=mock 時改用前端內建的模擬後端，
// 只在沒有後端時開發畫面用（pages.md 4.1）。

export interface ApiErrorBody {
  code: string;
  message: string;
  query_id: string | null;
  details: { field: string; message: string }[];
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly queryId: string | null;
  readonly details: ApiErrorBody["details"];

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.queryId = body.query_id;
    this.details = body.details;
  }
}

export const USE_MOCK = import.meta.env.VITE_API_MODE === "mock";

export type QueryValue = string | number | boolean | null | undefined | (string | number)[];

/** 組查詢字串；null、undefined、空字串都省略，陣列以同名參數重複（例如 tags） */
export function toQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) value.forEach((v) => search.append(key, String(v)));
    else search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

interface RawResponse {
  status: number;
  body: unknown;
}

async function send(method: string, path: string, body: unknown): Promise<RawResponse> {
  if (USE_MOCK) {
    const { handleMockRequest } = await import("../mock/server");
    return handleMockRequest(method, path, body);
  }
  const res = await fetch(`/api${path}`, {
    method,
    credentials: "same-origin",
    headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) {
    return { status: res.status, body: null };
  }
  let parsed: unknown = null;
  try {
    parsed = await res.json();
  } catch {
    // 回應不是 JSON（例如後端沒有啟動時 Vite 回的錯誤頁），保留 null。
  }
  return { status: res.status, body: parsed };
}

// 全站性的錯誤（401 導向登入、403 停權、A02 等待、500/503）在這裡統一通知，
// 不論請求來自 useQuery、useMutation，或對話框與後臺操作直接呼叫（pages.md 第 3 節、4.2）。
let globalErrorHandler: ((error: ApiError) => void) | null = null;

export function setGlobalErrorHandler(handler: ((error: ApiError) => void) | null): void {
  globalErrorHandler = handler;
}

export async function apiFetch<T>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  const { status, body } = await send(init?.method ?? "GET", path, init?.body);
  if (status >= 400) {
    const parsed = (body as { error?: ApiErrorBody } | null)?.error;
    const error = new ApiError(
      status,
      parsed ?? { code: status >= 500 ? "internal_error" : "unknown", message: `伺服器回應 ${status}`, query_id: null, details: [] },
    );
    globalErrorHandler?.(error);
    throw error;
  }
  return body as T;
}

export interface HealthStatus {
  postgres: "ok";
  mongodb: "ok" | "down";
}

export function getHealth(): Promise<HealthStatus> {
  return apiFetch<HealthStatus>("/health");
}
