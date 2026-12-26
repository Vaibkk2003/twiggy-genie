import type { AgentEvent, Cart, GroupDish, GroupOrder, HostGroup, Order, Suggestions, TokenOut, TranscriptEntry, User } from "./types";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: Record<string, unknown>) {
    super(message);
  }
}

const NETWORK_MESSAGE = "Can't reach the Twiggy server. Check your connection and try again.";

async function toApiError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null);
  if (body && typeof body.error === "string") {
    return new ApiError(res.status, body.error, body.message || body.error, body.details);
  }
  const detail = body?.detail;
  let message = `Request failed (${res.status})`;
  if (typeof detail === "string") message = detail;
  else if (Array.isArray(detail)) {
    message = detail.map((d: { loc?: string[]; msg?: string }) =>
      `${(d.loc || []).filter((x) => x !== "body").join(".")}: ${d.msg}`).join("; ");
  }
  const code = res.status === 401 ? "UNAUTHORIZED" : res.status === 429 ? "RATE_LIMITED" : "HTTP_" + res.status;
  return new ApiError(res.status, code, message);
}

export async function api<T>(path: string, opts: { token?: string | null; method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_BASE + path, {
      method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
      headers: {
        ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(opts.token ? { Authorization: `Bearer ${opts.token}` } : {}),
      },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "NETWORK", NETWORK_MESSAGE);
  }
  if (!res.ok) throw await toApiError(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// ---- typed endpoints ---------------------------------------------------------

export const endpoints = {
  health: () => api<{ status: string; database: string }>("/health"),
  evalToken: (body: { diet: string; allergens: string[]; city: string; budget?: number | null }) =>
    api<TokenOut>("/api/eval/token", { body }),
  login: (email: string, password: string) => api<TokenOut>("/api/auth/login", { body: { email, password } }),
  signup: (body: Record<string, unknown>) => api<TokenOut>("/api/auth/signup", { body }),
  me: (token: string) => api<User>("/api/me", { token }),
  updateMe: (token: string, body: Record<string, unknown>) => api<User>("/api/me", { token, method: "PATCH", body }),
  cart: (token: string) => api<Cart>("/api/cart", { token }),
  setQuantity: (token: string, dish_id: string, quantity: number, replace_cart = false) =>
    api<Cart>("/api/cart/items", { token, body: { dish_id, quantity, set_quantity: true, replace_cart } }),
  addDish: (token: string, dish_id: string, replace_cart = false) =>
    api<Cart>("/api/cart/items", { token, body: { dish_id, quantity: 1, replace_cart } }),
  clearCart: (token: string) => api<Cart>("/api/cart", { token, method: "DELETE" }),
  orders: (token: string) => api<{ orders: Order[] }>("/api/orders", { token }),
  cancelOrder: (token: string, id: number) =>
    api<Order>(`/api/orders/${id}/cancel`, { token, body: { reason: "Cancelled by customer in the web app" } }),
  suggestions: (token: string) => api<Suggestions>("/api/suggestions", { token }),
  // group orders: host
  myGroup: (token: string) => api<HostGroup | null>("/api/groups/mine", { token }),
  createGroup: (token: string) => api<HostGroup>("/api/groups", { token, method: "POST" }),
  checkoutGroup: (token: string) => api<Cart>("/api/groups/mine/checkout", { token, method: "POST" }),
  cancelGroup: (token: string) => api<void>("/api/groups/mine", { token, method: "DELETE" }),
  // group orders: friend (link token in the path, member token as the bearer token)
  group: (link: string) => api<GroupOrder>(`/api/groups/${encodeURIComponent(link)}`),
  joinGroup: (link: string, body: { name: string; diet: string; allergens: string[] }) =>
    api<{ member_id: number; member_token: string }>(`/api/groups/${encodeURIComponent(link)}/join`, { body }),
  groupMenu: (link: string, member: string) => api<GroupDish[]>(`/api/groups/${encodeURIComponent(link)}/menu`, { token: member }),
  setGroupItem: (link: string, member: string, dish_id: string, quantity: number) =>
    api<GroupOrder>(`/api/groups/${encodeURIComponent(link)}/items`, { token: member, method: "PUT", body: { dish_id, quantity } }),
  conversation: (token: string, id: string) =>
    api<{ id: string; transcript: TranscriptEntry[]; pending_confirmation_id: string | null }>(
      `/api/agent/conversations/${encodeURIComponent(id)}`, { token }),
};

/** POST /api/agent/chat and call onEvent for each Server-Sent Event as it arrives. */
export async function streamChat(
  token: string,
  body: { message: string; voice?: boolean; conversation_id: string | null; action?: { type: "confirm_order"; confirmation_id: string } },
  onEvent: (e: AgentEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(API_BASE + "/api/agent/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "NETWORK", NETWORK_MESSAGE);
  }
  if (!res.ok) throw await toApiError(res);
  if (!res.body) throw new ApiError(0, "NO_STREAM", "The server did not stream a response.");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)) as AgentEvent);
      }
    }
  }
}
