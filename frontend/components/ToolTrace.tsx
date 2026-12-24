"use client";
import { useState } from "react";
import type { ToolCall } from "@/lib/types";
import { TOOL_LABEL, rupees } from "@/lib/format";
import { Spinner } from "./bits";

function argSummary(t: ToolCall): string {
  const a = t.args as Record<string, unknown>;
  const bits: string[] = [];
  if (a.query) bits.push(`“${a.query}”`);
  if (a.cuisine) bits.push(String(a.cuisine));
  if (a.veg_only) bits.push("veg only");
  if (a.max_price) bits.push(`≤ ${rupees(Number(a.max_price))}`);
  if (a.min_spice != null) bits.push(`spice ≥ ${a.min_spice}`);
  if (a.max_spice != null) bits.push(`spice ≤ ${a.max_spice}`);
  if (a.max_eta_minutes) bits.push(`≤ ${a.max_eta_minutes} min`);
  if (a.min_rating) bits.push(`★ ≥ ${a.min_rating}`);
  if (a.restaurant_id) bits.push(String(a.restaurant_id));
  if (a.dish_id) bits.push(`${a.dish_id}${a.quantity != null ? ` × ${a.quantity}` : ""}`);
  if (a.order_id) bits.push(`#${a.order_id}`);
  if (a.high_value_ack) bits.push("high-value ack");
  return bits.join(" · ");
}

function resultSummary(t: ToolCall): string {
  if (t.blocked) return t.data?.message ?? "Blocked";
  if (t.ok === false) return `${t.data?.error ?? "Error"}: ${t.data?.message ?? ""}`;
  const d = t.data ?? {};
  switch (t.name) {
    case "search_restaurants": return `${d.total_restaurants ?? 0} restaurants`;
    case "get_menu": return `${d.dishes?.length ?? 0} dishes, ${d.safe_dish_count ?? 0} safe for you`;
    case "add_to_cart": case "view_cart": return `${d.item_count ?? 0} item${d.item_count === 1 ? "" : "s"} · ${rupees(d.total ?? 0)}`;
    case "preview_order": return `${rupees(d.total ?? 0)} · ${d.eta_minutes} min`;
    case "place_order": case "track_order": case "cancel_order": return `Order #${d.order_id} · ${d.status}`;
    default: return "done";
  }
}

export function ToolChip({ t }: { t: ToolCall }) {
  const [open, setOpen] = useState(false);
  const pending = t.ok === undefined;
  const state = pending ? "pending" : t.blocked ? "blocked" : t.ok ? "ok" : "error";
  return (
    <div className={`tool tool-${state}`}>
      <button className="tool-row" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="tool-icon" aria-hidden>{pending ? <Spinner /> : state === "ok" ? "✓" : state === "blocked" ? "⛔" : "!"}</span>
        <span className="tool-name">{t.name}</span>
        <span className="tool-args">{argSummary(t)}</span>
        <span className="tool-result">{pending ? (TOOL_LABEL[t.name] ?? "Working") + "…" : resultSummary(t)}</span>
        {t.duration_ms != null && !pending && <span className="tool-ms">{t.duration_ms} ms</span>}
      </button>
      {open && (
        <div className="tool-detail">
          {t.blocked && <p className="small"><b>Blocked by Genie&apos;s confirmation gate</b> (backend code, not the AI). The call never reached the order system.</p>}
          <div className="small muted">Arguments</div>
          <pre>{JSON.stringify(t.args, null, 2)}</pre>
          {!pending && (
            <>
              <div className="small muted">Result</div>
              <pre>{JSON.stringify(t.data, null, 2)}</pre>
            </>
          )}
        </div>
      )}
    </div>
  );
}
