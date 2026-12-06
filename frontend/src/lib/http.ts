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

/** Read a successful body, and treat an empty one as the answer it is.
 *
 *  `/api/v1/shifts/current/` says "no shift is open" by answering 200 with nothing in the body.
 *  `res.json()` threw on that empty string, the query went to error, and the guard then hid the
 *  open-shift form behind a load failure - a legitimate "nothing open" read as a broken read (deploy
 *  rollback, 7 Dec). A 204 has no body by definition; an empty 200 is the same answer in a sloppier
 *  envelope, so both come back as null and no screen has to know which one it got.
 *
 *  Null and not `undefined`: React Query refuses `undefined` as query data and turns the query into
 *  an error, so returning `undefined` here would move the same bug one layer down (measured, 7 Dec).
 */
async function readBody<T>(res: Response): Promise<T> {
  const text = await res.text();
  if (text.trim() === "") return null as T;
  return JSON.parse(text) as T;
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
  return readBody<T>(res);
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
  if (res.status === 204) return null as T;
  return readBody<T>(res);
}

export const http = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>("GET", path, undefined, signal),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  delete: <T>(path: string, body?: unknown) => request<T>("DELETE", path, body),
  upload,
};
