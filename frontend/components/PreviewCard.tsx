"use client";
import { useEffect, useState } from "react";
import type { Preview } from "@/lib/types";
import { rupees } from "@/lib/format";
import { DietMark } from "./bits";
import { useActions } from "./actions";

function useSecondsLeft(iso: string) {
  const calc = () => Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 1000));
  const [left, setLeft] = useState(calc);
  useEffect(() => {
    const t = setInterval(() => setLeft(calc()), 1000);
    return () => clearInterval(t);
  }, [iso]); // eslint-disable-line react-hooks/exhaustive-deps
  return left;
}

/** Order summary with the explicit Confirm button. Only the CURRENT preview can be confirmed. */
export function PreviewCard({ p, compact = false }: { p: Preview; compact?: boolean }) {
  const { preview, confirmClicks, confirm, send, busy } = useActions();
  const secondsLeft = useSecondsLeft(p.expires_at);
  const isCurrent = preview?.confirmation_id === p.confirmation_id;
  const expired = secondsLeft === 0;
  const secondStep = p.requires_high_value_ack && confirmClicks >= 1;

  return (
    <section className={`preview ${isCurrent && !expired ? "preview-live" : "preview-stale"} ${compact ? "preview-compact" : ""}`}
      aria-label="Order preview">
      <div className="preview-head">
        <span className="eyebrow">Order preview</span>
        <span className="preview-rest">{p.restaurant.name}</span>
      </div>
      <ul className="preview-items">
        {p.items.map((i) => (
          <li key={i.dish_id}>
            <DietMark type={i.veg_type} size={12} />
            <span className="qty">{i.quantity}×</span>
            <span className="grow">{i.name}</span>
            <span>{rupees(i.line_total)}</span>
          </li>
        ))}
      </ul>
      <div className="preview-total"><span>Total</span><span>{rupees(p.total)}</span></div>
      <div className="preview-meta">
        <span>Arrives in ~{p.eta_minutes} min</span>
        <span>To {p.delivery_address.label}: {p.delivery_address.line1}
          {p.delivery_address.line1.includes(p.delivery_address.city) ? "" : `, ${p.delivery_address.city}`}</span>
        {p.over_budget && p.default_budget != null && (
          <span className="warn-text">Above your usual budget of {rupees(p.default_budget)}</span>
        )}
      </div>

      {isCurrent && !expired && (
        <>
          {p.requires_high_value_ack && (
            <div className="alert alert-warn small">
              {secondStep
                ? <>Second confirmation: this order is above {rupees(p.high_value_threshold)}.</>
                : <>Orders above {rupees(p.high_value_threshold)} need two confirmations.</>}
            </div>
          )}
          <div className="preview-actions">
            <button className="btn btn-primary" disabled={busy} onClick={confirm}>
              {secondStep ? `Yes, I confirm ${rupees(p.total)}` : `Confirm order · ${rupees(p.total)}`}
            </button>
            <span className="muted small">Valid for {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, "0")}</span>
          </div>
        </>
      )}
      {isCurrent && expired && (
        <div className="preview-actions">
          <span className="muted small">This preview expired.</span>
          <button className="btn btn-sm" disabled={busy} onClick={() => send("Please preview my order again.")}>Preview again</button>
        </div>
      )}
      {!isCurrent && !compact && <div className="muted small">Superseded: the cart changed or the order was placed.</div>}
    </section>
  );
}
