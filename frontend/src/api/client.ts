// 後端 API 的共用呼叫方式。錯誤格式見 docs/spec/api_spec.md 1.3。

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

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let body: ApiErrorBody = {
      code: "internal_error",
      message: `伺服器回應 ${res.status}`,
      query_id: null,
      details: [],
    };
    try {
      const parsed = (await res.json()) as { error?: ApiErrorBody };
      if (parsed.error) body = parsed.error;
    } catch {
      // 回應不是 JSON（例如後端沒有啟動時 Vite 回的錯誤頁），保留預設訊息。
    }
    throw new ApiError(res.status, body);
  }
  return (await res.json()) as T;
}

export interface HealthStatus {
  postgres: "ok";
  mongodb: "ok" | "down";
}

export function getHealth(): Promise<HealthStatus> {
  return apiFetch<HealthStatus>("/health");
}
