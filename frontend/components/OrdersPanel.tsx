"use client";
import { useCallback, useEffect, useState } from "react";
import { ApiError, endpoints } from "@/lib/api";
import type { Order } from "@/lib/types";
import { STATUS_LABEL, rupees, timeOf } from "@/lib/format";
import { Spinner } from "./bits";

const ACTIVE = new Set(["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"]);

function OrderCard({ o, token, onChanged, onError }: {
  o: Order; token: string; onChanged: (o: Order) => void; onError: (e: unknown) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const active = ACTIVE.has(o.status);

  async function cancel() {
    setBusy(true);
    try { onChanged(await endpoints.cancelOrder(token, o.order_id)); }
    catch (e) { onError(e); }
    finally { setBusy(false); setConfirming(false); }
  }

  return (
    <article className={`order order-${o.status.toLowerCase()}`}>
      <div className="order-head">
        <div>
          <div className="order-title">#{o.order_id} · {o.restaurant.name}</div>
          <div className="muted small">Placed {timeOf(o.placed_at)} · {rupees(o.total)}</div>
        </div>
        <span className={`status status-${o.status.toLowerCase()}`}>{STATUS_LABEL[o.status] ?? o.status}</span>
      </div>
      <div className="small">{o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}</div>

      {o.status !== "CANCELLED" && (
        <ol className="timeline">
          {o.timeline.map((s) => (
            <li key={s.status} className={s.reached ? "reached" : ""}>
              <span className="dot" />
              <span className="grow">{STATUS_LABEL[s.status] ?? s.status}</span>
              <span className="muted tiny">{timeOf(s.at)}</span>
            </li>
          ))}
        </ol>
      )}
      {active && <div className="small"><b>~{o.minutes_remaining} min</b> to delivery (by {timeOf(o.estimated_delivery_at)})</div>}
      {o.status === "CANCELLED" && <div className="muted small">Cancelled{o.cancelled_at ? ` at ${timeOf(o.cancelled_at)}` : ""}.</div>}

      {o.cancellable && (
        confirming ? (
          <div className="order-actions">
            <span className="small">Cancel this order?</span>
            <button className="btn btn-sm btn-danger" onClick={cancel} disabled={busy}>{busy ? <Spinner /> : "Yes, cancel"}</button>
            <button className="btn btn-sm btn-ghost" onClick={() => setConfirming(false)} disabled={busy}>Keep it</button>
          </div>
        ) : (
          <div className="order-actions"><button className="link" onClick={() => setConfirming(true)}>Cancel order</button></div>
        )
      )}
    </article>
  );
}

export function OrdersPanel({ token, version, onError }: { token: string; version: number; onError: (e: unknown) => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => {
    endpoints.orders(token)
      .then((r) => { setOrders(r.orders); setFailed(false); })
      .catch((e) => { setFailed(true); if (e instanceof ApiError && e.status === 401) onError(e); });
  }, [token, onError]);

  useEffect(() => { load(); }, [load, version]);

  // Status is computed from elapsed time on the server: refresh while something is on its way.
  const hasActive = !!orders?.some((o) => ACTIVE.has(o.status));
  useEffect(() => {
    if (!hasActive) return;
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [hasActive, load]);

  if (orders === null) {
    return <div className="panel-empty">{failed ? <><p>Couldn&apos;t load orders.</p><button className="btn btn-sm" onClick={load}>Retry</button></> : <Spinner />}</div>;
  }
  if (!orders.length) {
    return (
      <div className="panel-empty">
        <div className="panel-empty-icon" aria-hidden>🧾</div>
        <p>No orders yet.</p>
      </div>
    );
  }
  return (
    <div className="orders">
      {orders.map((o) => (
        <OrderCard key={o.order_id} o={o} token={token} onError={onError}
          onChanged={(u) => setOrders((list) => list?.map((x) => (x.order_id === u.order_id ? u : x)) ?? null)} />
      ))}
    </div>
  );
}
