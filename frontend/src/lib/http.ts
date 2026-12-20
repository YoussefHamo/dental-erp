export interface ApiErrorBody {
  code: string;
  message: string;
  field_errors: Record<string, string[]>;
  trace_id: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: Record<string, string[]>;
  readonly traceId: string;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.fieldErrors = body.field_errors;
    this.traceId = body.trace_id;
  }
}

function readCookie(name: string): string | null {
  const parts = document.cookie.split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(`${name}=`)) {
      return decodeURIComponent(trimmed.slice(name.length + 1));
    }
  }
  return null;
}

let csrfPromise: Promise<string | null> | null = null;

async function ensureCsrfToken(): Promise<string | null> {
  const existing = readCookie("csrftoken");
  if (existing) return existing;
  if (!csrfPromise) {
    csrfPromise = fetch("/api/v1/auth/csrf/", { credentials: "same-origin" })
      .then(async (res) => {
        if (!res.ok) return null;
        const data = (await res.json()) as { csrfToken?: string };
        return data.csrfToken ?? readCookie("csrftoken");
      })
      .finally(() => {
        csrfPromise = null;
      });
  }
  return csrfPromise;
}

export async function apiFetch<T>(
  path: string,
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json" };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = await ensureCsrfToken();
    if (token) headers["X-CSRFToken"] = token;
  }

  const res = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const rawText = await res.text();
  let parsed: unknown = null;
  if (rawText) {
    try {
      parsed = JSON.parse(rawText);
    } catch {
      parsed = null;
    }
  }

  if (!res.ok) {
    const traceHeader = res.headers.get("X-Trace-Id") ?? "";
    if (parsed && typeof parsed === "object" && "error" in parsed) {
      const errObj = (parsed as { error: Partial<ApiErrorBody> }).error;
      throw new ApiError(res.status, {
        code: typeof errObj.code === "string" ? errObj.code : "api_error",
        message: typeof errObj.message === "string" ? errObj.message : "تعذر تنفيذ الطلب",
        field_errors:
          errObj.field_errors && typeof errObj.field_errors === "object"
            ? errObj.field_errors
            : {},
        trace_id: typeof errObj.trace_id === "string" ? errObj.trace_id : traceHeader,
      });
    }
    throw new ApiError(res.status, {
      code: "http_error",
      message: "تعذر الاتصال بالخادم",
      field_errors: {},
      trace_id: traceHeader,
    });
  }

  return parsed as T;
}
