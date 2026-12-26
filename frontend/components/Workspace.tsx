"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, endpoints, streamChat } from "@/lib/api";
import type { AgentEvent, Cart, ChatMessage, Dish, Preview, ToolCall, TranscriptEntry, User } from "@/lib/types";
import { TOOL_LABEL, uid } from "@/lib/format";
import { ActionsContext, type Actions } from "./actions";
import { CartPanel } from "./CartPanel";
import { Chat } from "./Chat";
import { OrdersPanel } from "./OrdersPanel";
import { ProfileMenu } from "./ProfileMenu";

const CONFIRM_TEXT = "Yes, place the order.";
// place_order failures after which the shown preview can no longer be confirmed
const PREVIEW_DEAD = new Set(["CART_CHANGED", "CONFIRMATION_EXPIRED", "CONFIRMATION_USED", "CONFIRMATION_INVALID"]);

interface Toast { id: string; kind: "info" | "error"; text: string; action?: { label: string; run: () => void } }

function fromTranscript(t: TranscriptEntry[]): ChatMessage[] {
  return t.map((e) => ({
    id: uid(),
    role: e.role,
    parts: [
      ...(e.tools ?? []).map((tool) => ({ kind: "tool" as const, tool })),
      ...(e.text ? [{ kind: "text" as const, text: e.text }] : []),
    ],
    metrics: e.metrics ?? undefined,
    error: e.error ?? undefined,
  }));
}

export function Workspace({ token, user, onUser, onLogout, onExpired }: {
  token: string; user: User; onUser: (u: User) => void; onLogout: () => void; onExpired: () => void;
}) {
  const convKey = `tg.conv.${user.id}`;
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const conversationId = useRef<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [cart, setCart] = useState<Cart | null>(null);
  const [cartLoading, setCartLoading] = useState(true);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirmClicks, setConfirmClicks] = useState(0);
  const [ordersVersion, setOrdersVersion] = useState(0);
  const [panel, setPanel] = useState<"cart" | "orders">("cart");
  const [drawer, setDrawer] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const abort = useRef<AbortController | null>(null);

  const toast = useCallback((t: Omit<Toast, "id">) => {
    const id = uid();
    setToasts((ts) => [...ts.slice(-2), { ...t, id }]);
    setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), t.action ? 9000 : 5000);
  }, []);

  const handleError = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.status === 401) return onExpired();
    toast({ kind: "error", text: e instanceof ApiError ? e.message : "Something went wrong." });
  }, [onExpired, toast]);

  const refreshCart = useCallback(() => {
    endpoints.cart(token).then(setCart).catch(handleError).finally(() => setCartLoading(false));
  }, [token, handleError]);

  // Initial load: cart + the last conversation (with its pending preview, if still confirmable).
  useEffect(() => {
    const saved = localStorage.getItem(convKey);
    if (!saved) return;
    endpoints.conversation(token, saved).then((c) => {
      conversationId.current = c.id;
      setMessages(fromTranscript(c.transcript));
      if (c.pending_confirmation_id) {
        const tools = c.transcript.flatMap((e) => e.tools ?? []);
        const p = tools.reverse().find((t) => t.name === "preview_order" && t.ok && t.data?.confirmation_id === c.pending_confirmation_id);
        if (p) setPreview(p.data as Preview);
      }
    }).catch(() => localStorage.removeItem(convKey));
  }, [token, convKey, refreshCart]);

  // Diet/allergen edits change which cart lines are safe: re-read the cart.
  useEffect(() => { refreshCart(); }, [user.diet, user.allergens, refreshCart]);

  const send = useCallback(async (message: string, action?: { type: "confirm_order"; confirmation_id: string }, voice = false) => {
    if (busy) return;
    const asstId = uid();
    setMessages((m) => [
      ...m,
      { id: uid(), role: "user", parts: [{ kind: "text", text: message || CONFIRM_TEXT }] },
      { id: asstId, role: "assistant", parts: [], streaming: true },
    ]);
    setBusy(true);
    setStatus("Genie is thinking…");
    const ctrl = new AbortController();
    abort.current = ctrl;
    const update = (fn: (m: ChatMessage) => ChatMessage) =>
      setMessages((ms) => ms.map((x) => (x.id === asstId ? fn(x) : x)));
    const patchTool = (id: string, patch: Partial<ToolCall>) => update((m) => ({
      ...m, parts: m.parts.map((p) => (p.kind === "tool" && p.tool.id === id ? { kind: "tool", tool: { ...p.tool, ...patch } } : p)),
    }));

    const onEvent = (ev: AgentEvent) => {
      switch (ev.type) {
        case "start":
          conversationId.current = ev.conversation_id;
          localStorage.setItem(convKey, ev.conversation_id);
          break;
        case "text":
          setStatus(null);
          update((m) => {
            const last = m.parts[m.parts.length - 1];
            const parts = last?.kind === "text"
              ? [...m.parts.slice(0, -1), { kind: "text" as const, text: last.text + ev.delta }]
              : [...m.parts, { kind: "text" as const, text: ev.delta }];
            return { ...m, parts };
          });
          break;
        case "tool_call":
          setStatus((TOOL_LABEL[ev.name] ?? "Working") + "…");
          update((m) => ({ ...m, parts: [...m.parts, { kind: "tool", tool: { id: ev.id, name: ev.name, args: ev.args } }] }));
          break;
        case "tool_result":
          setStatus("Genie is thinking…");
          patchTool(ev.id, { ok: ev.ok, data: ev.data, duration_ms: ev.duration_ms, blocked: ev.blocked });
          if (ev.name === "add_to_cart" && ev.ok) setPreview(null);
          if (ev.name === "place_order" && ev.ok) { setPreview(null); setPanel("orders"); }
          if (ev.name === "place_order" && !ev.ok && PREVIEW_DEAD.has(ev.data?.error)) setPreview(null);
          break;
        case "cart":
          if (ev.cart) setCart(ev.cart); else refreshCart();
          break;
        case "preview":
          setPreview(ev.preview);
          setConfirmClicks(0);
          setPanel("cart");
          break;
        case "order":
          setOrdersVersion((v) => v + 1);
          break;
        case "done":
          update((m) => ({ ...m, metrics: ev.metrics }));
          break;
        case "error":
          update((m) => ({ ...m, error: ev.message }));
          break;
      }
    };

    try {
      await streamChat(token, { message, voice, conversation_id: conversationId.current, ...(action ? { action } : {}) }, onEvent, ctrl.signal);
    } catch (e) {
      if ((e as Error).name === "AbortError") update((m) => ({ ...m, error: "Stopped. Anything Genie already did (like cart changes) still applies." }));
      else if (e instanceof ApiError && e.status === 401) onExpired();
      else update((m) => ({ ...m, error: e instanceof ApiError ? e.message : "The connection dropped. Please try again." }));
    } finally {
      update((m) => ({ ...m, streaming: false }));
      abort.current = null;
      setBusy(false);
      setStatus(null);
      refreshCart();
    }
  }, [busy, token, convKey, refreshCart, onExpired]);

  const addDish = useCallback(async (dish: Pick<Dish, "id" | "name">, replace = false) => {
    try {
      setCart(await endpoints.addDish(token, dish.id, replace));
      setPreview(null);
      toast({ kind: "info", text: `Added ${dish.name}` });
    } catch (e) {
      if (e instanceof ApiError && e.code === "DIFFERENT_RESTAURANT") {
        toast({ kind: "error", text: "Your cart has dishes from another restaurant.", action: { label: "Start a new cart", run: () => addDish(dish, true) } });
      } else handleError(e);
    }
  }, [token, toast, handleError]);

  const setQuantity = useCallback(async (dishId: string, qty: number) => {
    try { setCart(await endpoints.setQuantity(token, dishId, Math.max(0, qty))); setPreview(null); }
    catch (e) { handleError(e); }
  }, [token, handleError]);

  const clearCart = useCallback(async () => {
    try { setCart(await endpoints.clearCart(token)); setPreview(null); }
    catch (e) { handleError(e); }
  }, [token, handleError]);

  const actions: Actions = useMemo(() => ({
    busy, preview, confirmClicks,
    send: (m: string, voice?: boolean) => {
      // A typed "yes" also counts as a confirmation on the server (agent/policy.py); mirror it for the button label.
      if (preview && /^(yes|yeah|yep|yup|ok|okay|sure|confirm|go ahead|proceed|place it|do it)\b/i.test(m.trim())) setConfirmClicks((c) => c + 1);
      setDrawer(false);
      void send(m, undefined, voice);
    },
    confirm: () => {
      if (!preview) return;
      setConfirmClicks((c) => c + 1);
      setDrawer(false);
      void send("", { type: "confirm_order", confirmation_id: preview.confirmation_id });
    },
    addDish: (d) => void addDish(d),
    showOrders: () => { setPanel("orders"); setDrawer(true); },
  }), [busy, preview, confirmClicks, send, addDish]);

  function newChat() {
    if (busy) return;
    localStorage.removeItem(convKey);
    conversationId.current = null;
    setMessages([]);
    setPreview(null);
  }

  const count = cart?.item_count ?? 0;

  return (
    <ActionsContext.Provider value={actions}>
      <div className="app">
        <header className="topbar">
          <div className="brand"><span className="brand-mark">✦</span> Twiggy Genie</div>
          <div className="topbar-right">
            <button className="fab" onClick={() => { if (preview) setPanel("cart"); setDrawer(true); }}
              aria-label={`Open cart, ${count} item${count === 1 ? "" : "s"}${preview ? ", order waiting for confirmation" : ""}`}>
              Cart {count ? <span className="badge">{count}</span> : null}{preview ? <span className="fab-dot" aria-hidden /> : null}
            </button>
            <button className="btn btn-ghost btn-sm" onClick={newChat} disabled={busy || messages.length === 0}>New chat</button>
            <ProfileMenu token={token} user={user} onUser={onUser} onLogout={onLogout} onError={handleError} />
          </div>
        </header>

        <main className="layout">
          <Chat token={token} user={user} messages={messages} status={status} onStop={() => abort.current?.abort()} />

          <aside className={drawer ? "side open" : "side"} aria-label="Cart and orders">
            <div className="side-tabs" role="tablist">
              <button role="tab" aria-selected={panel === "cart"} className={panel === "cart" ? "tab active" : "tab"} onClick={() => setPanel("cart")}>
                Cart{count ? <span className="badge">{count}</span> : null}
              </button>
              <button role="tab" aria-selected={panel === "orders"} className={panel === "orders" ? "tab active" : "tab"} onClick={() => setPanel("orders")}>Orders</button>
              <button className="side-close" onClick={() => setDrawer(false)} aria-label="Close">×</button>
            </div>
            <div className="side-body">
              {panel === "cart"
                ? <CartPanel token={token} cart={cart} loading={cartLoading} onQuantity={setQuantity} onClear={clearCart}
                    onCart={(c) => { setCart(c); setPreview(null); }} onError={handleError} />
                : <OrdersPanel token={token} version={ordersVersion} onError={handleError} />}
            </div>
          </aside>
          {drawer && <div className="scrim" onClick={() => setDrawer(false)} />}
        </main>

        <div className="toasts" aria-live="polite">
          {toasts.map((t) => (
            <div key={t.id} className={`toast toast-${t.kind}`}>
              <span>{t.text}</span>
              {t.action && (
                <button className="link" onClick={() => { t.action!.run(); setToasts((ts) => ts.filter((x) => x.id !== t.id)); }}>{t.action.label}</button>
              )}
            </div>
          ))}
        </div>
      </div>
    </ActionsContext.Provider>
  );
}
