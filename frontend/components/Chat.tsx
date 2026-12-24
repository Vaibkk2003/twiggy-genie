"use client";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { ChatMessage, Order, Part, ToolCall, User } from "@/lib/types";
import { STATUS_LABEL, rupees } from "@/lib/format";
import { Markdown, Spinner } from "./bits";
import { MenuResults, SearchResults } from "./Results";
import { PreviewCard } from "./PreviewCard";
import { ToolChip } from "./ToolTrace";
import { useActions } from "./actions";

function suggestions(user: User): string[] {
  const veg = user.diet !== "nonveg";
  return [
    `Something spicy under ₹300 that arrives in 30 minutes`,
    veg ? "Paneer for two, mild, under ₹700" : "Chicken biryani for two under ₹700",
    user.diet === "jain" ? "A light Jain lunch under ₹250" : "Best-rated South Indian breakfast near me",
    "Something nice",
  ];
}

function lastOk(tools: ToolCall[], names: string[]) {
  for (let i = tools.length - 1; i >= 0; i--) if (names.includes(tools[i].name) && tools[i].ok) return tools[i];
  return undefined;
}

function OrderPlaced({ o }: { o: Order }) {
  const { showOrders } = useActions();
  return (
    <div className="order-inline">
      <span className="order-inline-badge">{o.status === "CANCELLED" ? "✕" : "✓"}</span>
      <div className="grow">
        <b>Order #{o.order_id} · {STATUS_LABEL[o.status] ?? o.status}</b>
        <div className="small muted">{o.restaurant.name} · {rupees(o.total)}{o.status !== "CANCELLED" && o.status !== "DELIVERED" ? ` · ~${o.minutes_remaining} min left` : ""}</div>
      </div>
      <button className="btn btn-sm" onClick={showOrders}>Track</button>
    </div>
  );
}

function AssistantMessage({ m, status }: { m: ChatMessage; status: string | null }) {
  const tools = m.parts.filter((p): p is Extract<Part, { kind: "tool" }> => p.kind === "tool").map((p) => p.tool);
  const hasText = m.parts.some((p) => p.kind === "text" && p.text.trim());
  const results = lastOk(tools, ["search_restaurants", "get_menu"]);
  const preview = lastOk(tools, ["preview_order"]);
  const order = lastOk(tools, ["place_order", "track_order", "cancel_order"]);
  return (
    <div className="msg msg-assistant">
      <div className="avatar" aria-hidden>✦</div>
      <div className="msg-body">
        {m.parts.map((p, i) =>
          p.kind === "tool" ? <ToolChip key={p.tool.id + i} t={p.tool} /> : <Markdown key={i} text={p.text} />)}
        {m.streaming && !hasText && (
          <div className="thinking"><Spinner /> {status ?? "Genie is thinking…"}</div>
        )}
        {results?.name === "search_restaurants" && <SearchResults data={results.data} />}
        {results?.name === "get_menu" && <MenuResults data={results.data} />}
        {preview && <PreviewCard p={preview.data} />}
        {order && <OrderPlaced o={order.data} />}
        {m.error && <div className="alert alert-error small" role="alert">{m.error}</div>}
        {m.metrics && !m.streaming && (
          <div className="metrics" title={`${m.metrics.model} · ${m.metrics.input_tokens} in / ${m.metrics.output_tokens + m.metrics.thinking_tokens} out tokens`}>
            {(m.metrics.latency_ms / 1000).toFixed(1)}s · {m.metrics.tool_calls} tool call{m.metrics.tool_calls === 1 ? "" : "s"}
          </div>
        )}
      </div>
    </div>
  );
}

export function Chat({ user, messages, status, onStop }: {
  user: User; messages: ChatMessage[]; status: string | null; onStop: () => void;
}) {
  const { send, busy } = useActions();
  const [draft, setDraft] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  useEffect(() => {
    const el = scroller.current;
    if (!el || !stick.current) return;
    el.scrollTop = el.scrollHeight;
    // once more after layout settles (fonts, restored history)
    const id = requestAnimationFrame(() => { el.scrollTop = el.scrollHeight; });
    return () => cancelAnimationFrame(id);
  }, [messages, status]);

  function submit() {
    const text = draft.trim();
    if (!text || busy) return;
    setDraft("");
    stick.current = true;
    send(text);
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <section className="chat" aria-label="Chat with Genie">
      <div className="chat-scroll" ref={scroller}
        onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        {messages.length === 0 ? (
          <div className="empty">
            <div className="empty-mark" aria-hidden>✦</div>
            <h2>Hi {user.name.split(" ")[0]}, what are you craving?</h2>
            <p className="muted">Describe it the way you would to a friend: dish, budget, how hungry, how fast.</p>
            <div className="suggestions">
              {suggestions(user).map((s) => (
                <button key={s} className="suggestion" onClick={() => send(s)} disabled={busy}>{s}</button>
              ))}
            </div>
          </div>
        ) : (
          <div className="messages" aria-live="polite">
            {messages.map((m) => m.role === "user"
              ? <div key={m.id} className="msg msg-user"><div className="bubble">{m.parts.map((p) => p.kind === "text" ? p.text : "").join("")}</div></div>
              : <AssistantMessage key={m.id} m={m} status={m.streaming ? status : null} />)}
          </div>
        )}
      </div>

      <form className="composer" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <textarea value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} rows={1} maxLength={2000}
          placeholder={busy ? "Genie is working…" : "Ask for food, edit your cart, or track an order"} aria-label="Message Genie" />
        {busy
          ? <button type="button" className="btn btn-ghost" onClick={onStop}>Stop</button>
          : <button type="submit" className="btn btn-primary" disabled={!draft.trim()}>Send</button>}
      </form>
    </section>
  );
}
