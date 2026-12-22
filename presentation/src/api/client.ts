export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
let marker = "";
export function bindSession(value: string) {
  marker = value;
}
export async function request(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  signal?: AbortSignal,
) {
  const active = marker;
  const response = await fetch("/api" + path, {
    method,
    signal,
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      ...(active ? { "X-Twiggy-Session": active } : {}),
      ...(method === "GET"
        ? {}
        : { "Content-Type": "application/json", "X-Twiggy-CSRF": "1" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (active !== marker) throw new Error("Session changed");
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    if (response.status === 401 && active)
      window.dispatchEvent(new Event("session-ended"));
    throw new ApiError(
      response.status,
      err.detail || "Unable to complete this request.",
    );
  }
  return response;
}
export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<T> {
  const r = await request(path, body, method, signal);
  return r.status === 204 ? (undefined as T) : await r.json();
}
export function errorText(e: unknown) {
  return e instanceof ApiError
    ? e.message
    : "Connection interrupted. Check your connection and refresh.";
}
