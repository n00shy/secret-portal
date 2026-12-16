export type User = { id: number; email: string; role: string; setup_required: boolean };
export type Account = User & { is_active: boolean };
export type Colleague = { id: number; email: string };
export type TokenRequest = {
  id: number;
  requester_email: string;
  owner_email: string;
  reason: string;
  status: "pending" | "sent" | "opened" | "revoked" | "expired";
  expires_at: string | null;
};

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

async function get<T>(path: string): Promise<T> {
  return (await request(path)).json();
}

function post(path: string, body?: object): Promise<Response> {
  return request(path, { method: "POST", body: body && JSON.stringify(body) });
}

export const acceptInvite = async (token: string): Promise<User> =>
  (await post("/auth/invite/accept", { token })).json();
export const resendInvite = async (id: number) => void (await post(`/admin/users/${id}/invite`));
export const completeSetup = async (new_password: string): Promise<User> =>
  (await post("/auth/setup/complete", { new_password })).json();

export const forgotPassword = async (email: string) => void (await post("/auth/password/forgot", { email }));
export const resetPassword = async (token: string, new_password: string) =>
  void (await post("/auth/password/reset", { token, new_password }));

export const listUsers = () => get<Account[]>("/admin/users");
export const createEmployee = async (email: string) => void (await post("/admin/users", { email }));
export const disableUser = async (id: number) => void (await post(`/admin/users/${id}/disable`));

export const listColleagues = () => get<Colleague[]>("/colleagues");
export const listRequests = () => get<{ incoming: TokenRequest[]; outgoing: TokenRequest[] }>("/requests");
export const createRequest = async (owner_id: number, reason: string) =>
  void (await post("/requests", { owner_id, reason }));
export const sendToken = async (id: number, token: string) => void (await post(`/requests/${id}/send`, { token }));
export const revokeToken = async (id: number) => void (await post(`/requests/${id}/revoke`));
export const openToken = async (id: number): Promise<{ token: string }> =>
  (await post(`/requests/${id}/open`)).json();
