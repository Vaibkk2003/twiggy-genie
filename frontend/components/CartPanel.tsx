"use client";
import type { Cart } from "@/lib/types";
import { rupees } from "@/lib/format";
import { DietMark, Spice, Spinner } from "./bits";
import { GroupBox } from "./GroupBox";
import { PreviewCard } from "./PreviewCard";
import { useActions } from "./actions";

export function CartPanel({ token, cart, loading, onQuantity, onClear, onCart, onError }: {
  token: string;
  onCart: (c: Cart) => void;
  onError: (e: unknown) => void;
  cart: Cart | null;
  loading: boolean;
  onQuantity: (dishId: string, qty: number) => void;
  onClear: () => void;
}) {
  const { preview, send, busy } = useActions();

  if (!cart) return <div className="panel-empty">{loading ? <Spinner /> : "Cart unavailable."}</div>;
  const group = <GroupBox token={token} canStart={cart.items.length > 0 && !!cart.restaurant?.is_open} onCart={onCart} onError={onError} />;
  if (!cart.items.length) {
    return (
      <div className="cart">
      <div className="panel-empty">
        <div className="panel-empty-icon" aria-hidden>🛒</div>
        <p>Your cart is empty.</p>
        <p className="muted small">Ask Genie for something, or tap <b>Add</b> on any dish.</p>
      </div>
      {group}
      </div>
    );
  }

  return (
    <div className="cart">
      <div className="cart-head">
        <div>
          <div className="eyebrow">From</div>
          <div className="cart-rest">{cart.restaurant?.name}</div>
        </div>
        <button className="link" onClick={onClear} disabled={busy}>Clear</button>
      </div>
      {cart.restaurant && !cart.restaurant.is_open && <div className="alert alert-error small">This restaurant is closed now.</div>}

      <ul className="cart-lines">
        {cart.items.map((i) => (
          <li key={i.dish_id} className={i.safe_for_you ? "" : "line-unsafe"}>
            <DietMark type={i.veg_type} size={12} />
            <div className="grow">
              <div className="line-name">{i.name}</div>
              <div className="line-meta"><Spice level={i.spice_level} /> · {rupees(i.price)}</div>
              {!i.safe_for_you && <div className="dish-why">{i.blocked_reasons.join("; ")}</div>}
            </div>
            <div className="stepper" aria-label={`Quantity of ${i.name}`}>
              <button onClick={() => onQuantity(i.dish_id, i.quantity - 1)} disabled={busy}
                aria-label={i.quantity === 1 ? `Remove ${i.name}` : "Decrease"}>{i.quantity === 1 ? "×" : "−"}</button>
              <span>{i.quantity}</span>
              <button onClick={() => onQuantity(i.dish_id, i.quantity + 1)} disabled={busy || i.quantity >= 50} aria-label="Increase">+</button>
            </div>
            <div className="line-total">{rupees(i.line_total)}</div>
          </li>
        ))}
      </ul>

      <div className="cart-sum">
        <div className="sum-row"><span>Total</span><b>{rupees(cart.total)}</b></div>
        {cart.eta_minutes != null && <div className="sum-row muted small"><span>Delivery</span><span>~{cart.eta_minutes} min</span></div>}
        {cart.delivery_address && (
          <div className="sum-row muted small"><span>To</span><span className="right">{cart.delivery_address.label}, {cart.delivery_address.city}</span></div>
        )}
        {cart.over_budget && cart.default_budget != null && (
          <div className="alert alert-warn small">Above your usual budget of {rupees(cart.default_budget)}.</div>
        )}
        {cart.notes.map((n) => <div key={n} className="muted small">{n}</div>)}
      </div>

      {preview ? (
        <PreviewCard p={preview} compact />
      ) : (
        <button className="btn btn-primary btn-block" disabled={busy} onClick={() => send("Please preview my order.")}>
          Review order with Genie
        </button>
      )}
      {group}
      <p className="muted tiny">Genie shows a final preview and places the order only after you confirm.</p>
    </div>
  );
}
