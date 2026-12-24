"""The agent's confirmation gate, enforced in code rather than in the prompt.

The model may *ask* to call place_order whenever it likes; this module decides whether the call
is allowed to reach the server. It is allowed only when:
  1. a preview was produced in an EARLIER turn (so the user has seen it),
  2. the call uses that preview's confirmation_id,
  3. the user's LATEST message explicitly confirms (a Confirm button action or a clear "yes"),
  4. for orders over the high-value threshold, with high_value_ack=true, the user has confirmed
     at least twice since the preview.
The server then applies its own checks (expiry, single use, cart fingerprint, safety).

State lives in conversation.state["pending"] (a plain dict so it can be stored as JSON).
"""
import re
from dataclasses import dataclass

_NEGATIONS = re.compile(
    r"\b(no|nope|not|don'?t|do not|wait|hold|stop|cancel|change|but|instead|remove|replace|"
    r"add|make|swap|less|more|without|another|different|later|never)\b")
_AFFIRM = re.compile(
    r"^(yes|yeah|yep|yup|yess+|y|sure|ok|okay|k|confirm|confirmed|i confirm|go ahead|go for it|"
    r"proceed|do it|please do|place it|place the order|place order|order it|book it|sounds good|"
    r"perfect|looks good|that'?s fine|fine|correct|haan|ha|han|theek hai|thik hai)\b")
MAX_CONFIRM_CHARS = 80


def is_explicit_confirmation(text: str | None) -> bool:
    """A short, unambiguous yes. Anything hedged, negated or editing the order is NOT a confirmation."""
    if not text:
        return False
    t = " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())
    if not t or len(t) > MAX_CONFIRM_CHARS:
        return False
    if _NEGATIONS.search(t):
        return False
    return bool(_AFFIRM.match(t))


@dataclass
class TurnContext:
    # The confirmation_id the user's latest message explicitly confirmed (None = no confirmation).
    # Bound to a specific id so a preview created later in the same turn cannot ride on this "yes".
    confirmed_id: str | None

    @property
    def confirmed(self) -> bool:
        return self.confirmed_id is not None


def start_turn(state: dict, message: str | None, action: dict | None) -> TurnContext:
    """Call once per user message, before the model runs."""
    pending = state.get("pending")
    confirmed = False
    if pending:
        if action and action.get("type") == "confirm_order":
            confirmed = action.get("confirmation_id") == pending["confirmation_id"]
        elif is_explicit_confirmation(message):
            confirmed = True
        if confirmed:
            pending["confirmations"] = pending.get("confirmations", 0) + 1
            return TurnContext(confirmed_id=pending["confirmation_id"])
    return TurnContext(confirmed_id=None)


def check_place_order(state: dict, args: dict, turn: TurnContext) -> str | None:
    """None = allowed. Otherwise the reason it is blocked (returned to the model as a tool error)."""
    pending = state.get("pending")
    if not pending:
        return ("No order preview has been shown to the user. Call preview_order, show the summary, "
                "and wait for the user's explicit confirmation in their next message.")
    if args.get("confirmation_id") != pending["confirmation_id"]:
        return "That confirmation_id is not the preview the user was shown. Use the latest preview_order result."
    if turn.confirmed_id != pending["confirmation_id"]:
        return ("The user has not explicitly confirmed this order in their latest message. "
                "Show the preview (items, total, ETA, address) and ask them to confirm.")
    if args.get("high_value_ack") and pending.get("requires_high_value_ack") and pending.get("confirmations", 0) < 2:
        return (f"This order is above Rs {pending.get('threshold', 2000)} and needs a SECOND explicit confirmation. "
                f"Tell the user the total (Rs {pending.get('total')}) and ask them to confirm once more.")
    return None


def after_tool(state: dict, name: str, ok: bool, data: dict | None) -> None:
    """Update the gate state from a tool outcome."""
    if name == "preview_order" and ok and data:
        state["pending"] = {
            "confirmation_id": data["confirmation_id"], "total": data["total"],
            "requires_high_value_ack": data["requires_high_value_ack"],
            "threshold": data.get("high_value_threshold", 2000), "confirmations": 0,
        }
    elif name == "add_to_cart" and ok:
        state.pop("pending", None)  # cart changed: the old preview is void (server agrees)
    elif name == "place_order":
        code = (data or {}).get("error")
        if ok or code in ("CART_CHANGED", "CONFIRMATION_EXPIRED", "CONFIRMATION_USED", "CONFIRMATION_INVALID"):
            state.pop("pending", None)
