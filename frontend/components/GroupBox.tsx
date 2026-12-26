"use client";
import { useCallback, useEffect, useState } from "react";
import { endpoints } from "@/lib/api";
import type { Cart, GroupOrder, HostGroup } from "@/lib/types";
import { rupees, timeOf } from "@/lib/format";
import { useActions } from "./actions";

export function GroupPeople({ g, meId }: { g: GroupOrder; meId?: number }) {
  if (!g.members.length) return <p className="muted small">Nobody has joined yet.</p>;
  return (
    <ul className="people">
      {g.members.map((m) => (
        <li key={m.id}>
          <div className="sum-row small"><b>{m.name}{m.id === meId ? " (you)" : ""}</b><span>{rupees(m.subtotal)}</span></div>
          <div className="muted small">{m.items.length ? m.items.map((i) => `${i.quantity}× ${i.name}`).join(", ") : "Still choosing…"}</div>
        </li>
      ))}
    </ul>
  );
}

/** Host side of a group order: share the link, watch friends add dishes, bring them into the cart. */
export function GroupBox({ token, canStart, onCart, onError }: {
  token: string; canStart: boolean; onCart: (c: Cart) => void; onError: (e: unknown) => void;
}) {
  const { busy: chatBusy } = useActions();
  const [g, setG] = useState<HostGroup | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const open = g?.status === "open";

  const load = useCallback(() => { endpoints.myGroup(token).then(setG).catch(() => {}); }, [token]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!open) return;
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, [open, load]);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    try { await fn(); } catch (e) { onError(e); load(); } finally { setBusy(false); }
  }

  // After "#": browsers never send this part to any server, so the link token stays out of access logs.
  const link = g ? `${window.location.origin}/group#${g.token}` : "";

  if (!open) {
    return (
      <>
        {g && g.members.length > 0 && (
          <details className="group">
            <summary>Who ordered what ({g.restaurant_name})</summary>
            <GroupPeople g={g} />
          </details>
        )}
        {canStart && (
          <button className="btn btn-block" disabled={busy || chatBusy}
            onClick={() => run(async () => {
              setG(await endpoints.createGroup(token));
              onCart(await endpoints.cart(token)); // retires an earlier preview, so the host can't confirm it by accident
            })}>Order with friends</button>
        )}
      </>
    );
  }

  const hasItems = g.members.some((m) => m.items.length);
  return (
    <section className="group" aria-label="Group order">
      <div className="sum-row"><span className="eyebrow">Group order</span><span className="muted tiny">Link works until {timeOf(g.expires_at)}</span></div>
      <p className="small muted">Friends can add dishes from {g.restaurant_name}. No account needed, and only you can order. Their dishes join your cart when you close the group.</p>
      <div className="share">
        <input readOnly value={link} aria-label="Group order link" onFocus={(e) => e.currentTarget.select()} />
        <button className="btn btn-sm" onClick={() => navigator.clipboard.writeText(link).then(
          () => { setCopied(true); setTimeout(() => setCopied(false), 2000); }, onError)}>{copied ? "Copied" : "Copy"}</button>
      </div>
      <GroupPeople g={g} />
      <button className="btn btn-primary btn-block" disabled={busy || chatBusy || !hasItems}
        onClick={() => run(async () => { onCart(await endpoints.checkoutGroup(token)); load(); })}>
        {hasItems ? `Close group and add ${rupees(g.total)} to my cart` : "Waiting for dishes…"}
      </button>
      <button className="link" disabled={busy} onClick={() => run(async () => { await endpoints.cancelGroup(token); setG(null); })}>Cancel group order</button>
    </section>
  );
}
