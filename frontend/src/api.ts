export type User = { id: number; email: string; role: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

// Must match csrf_cookie_name in the backend settings.
const CSRF_COOKIE = "secret_portal_csrf";

function readCookie(name: string): string {
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : "";
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.method && init.method !== "GET") {
    headers.set("X-CSRF-Token", readCookie(CSRF_COOKIE));
  }
  if (init.body) headers.set("Content-Type", "application/json");

  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  if (response.ok) return response;

  const body = await response.json().catch(() => null);
  let message =
    typeof body?.detail === "string" ? body.detail : "Request failed. Check your input and try again.";
  const retryAfter = response.headers.get("Retry-After");
  if (response.status === 429 && retryAfter) {
    message += ` (wait ${Math.ceil(Number(retryAfter) / 60)} min)`;
  }
  throw new ApiError(message, response.status);
}

export async function getMe(): Promise<User> {
  return (await request("/auth/me")).json();
}

export async function login(email: string, password: string, totpCode: string): Promise<User> {
  const body = JSON.stringify({ email, password, totp_code: totpCode || null });
  return (await request("/auth/login", { method: "POST", body })).json();
}

export async function logout(): Promise<void> {
  await request("/auth/logout", { method: "POST" });
}
