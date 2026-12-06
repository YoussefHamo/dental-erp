/** The only place that calls fetch. Session cookie + CSRF header for writes (SECURITY.md s2). */

export interface ApiErrorBody {
  code: string;
  message: string;
  field_errors: Record<string, string[]>;
  trace_id: string;
  details?: Record<string, unknown>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: Record<string, string[]>;
  readonly traceId: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, body: Partial<ApiErrorBody>) {
    super(body.message ?? "Request failed");
    this.status = status;
    this.code = body.code ?? "unknown";
    this.fieldErrors = body.field_errors ?? {};
    this.traceId = body.trace_id ?? "";
    this.details = body.details ?? {};
  }
}

const BASE = "/api/v1";
const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);

function readCookie(name: string): string {
  for (const part of document.cookie.split("; ")) {
    const [k, ...rest] = part.split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return "";
}

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null;
}

async function toError(res: Response): Promise<ApiError> {
  let body: Partial<ApiErrorBody> = {};
  try {
    const json: unknown = await res.json();
    if (isRecord(json) && isRecord(json.error)) body = json.error as Partial<ApiErrorBody>;
  } catch {
    /* non-JSON error body: fall through to the generic error */
  }
  return new ApiError(res.status, body);
}

/** A multipart write: the browser sets the boundary, so no Content-Type header here. */
export async function upload<T>(path: string, form: FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { Accept: "application/json", "X-CSRFToken": readCookie("csrftoken") },
      credentials: "same-origin",
      body: form,
    });
  } catch {
    throw new ApiError(0, { code: "network_error", message: "Network error" });
  }
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (!SAFE.has(method)) headers["X-CSRFToken"] = readCookie("csrftoken");
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (err) {
    // A cancelled request is not a failure: pass the abort on so it is never shown or retried.
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, { code: "network_error", message: "Network error" });
  }
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const http = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>("GET", path, undefined, signal),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  delete: <T>(path: string, body?: unknown) => request<T>("DELETE", path, body),
  upload,
};
