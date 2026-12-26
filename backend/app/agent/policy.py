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
import unicodedata
from dataclasses import dataclass

_NEGATIONS = re.compile(
    r"\b(no|nope|not|don'?t|do not|wait|hold|stop|cancel|change|but|instead|remove|replace|"
    r"add|make|swap|less|more|without|another|different|later|never)\b")
_AFFIRM = re.compile(
    r"^(yes|yeah|yep|yup|yess+|y|sure|ok|okay|k|confirm|confirmed|i confirm|go ahead|go for it|"
    r"proceed|do it|please do|place it|place the order|place order|order it|book it|sounds good|"
    r"perfect|looks good|that'?s fine|fine|correct)\b")

# Hinglish. A message with any of these words must match _HINGLISH_YES completely: Hindi can turn a "yes"
# into an edit in ways a word list misses ("haan do kar do" = "yes, make it two"), so anything we don't
# fully recognise is NOT a confirmation and Genie asks again.
_HINGLISH = re.compile(
    r"\b(haa?n+|ha|haanji|hanji|ji|theek|thee?k|thik|sahi|bilkul|kar|karo|kardo|kr|krdo|karna|dijiye|dena|bhej|"
    r"bhejo|bhejdo|mangwa|mangwao|manga|mangao|hai|hain|nahi+n?|nhi|nai|na|mat|ruko|ruk|rukiye|lekin|magar|par|"
    r"aur|bhi|badal|badlo|hata|hatao|kam|zyada|jyada|ek|teen|chaar|paanch|baad|abhi|chahiye|wala|wali|bhai|yaar)\b")
_YES = r"(haa?n+|ha|haanji|hanji|ji|yes|ok|okay|sure|bilkul|(thee?k|thik|sahi)( hai)?)"
_DO_IT = (r"((isko|ise|yeh|ye|abhi|please) )*((order|place|confirm|book|order place|order confirm|order book) )?"
          r"(kar do|kardo|kr do|krdo|karo|kar dijiye|kar dena|bhej do|bhejdo|mangwa do|manga do)")
_FILLER = r"( (ji|bhai|yaar|please|abhi))*"
_HINGLISH_YES = re.compile(rf"({_YES}( {_YES})*( (bhai|yaar))?( {_DO_IT})?|{_DO_IT}){_FILLER}")
MAX_CONFIRM_CHARS = 80

# Hindi speech recognition returns Devanagari. Known words map onto the strict Hinglish check above;
# any other Devanagari word means "not a confirmation".
_DEVANAGARI = {
    "हाँ": "haan", "हां": "haan", "हा": "haan", "जी": "ji", "यस": "yes", "ओके": "ok", "ठीक": "theek", "सही": "sahi",
    "है": "hai", "बिल्कुल": "bilkul", "बिलकुल": "bilkul", "ऑर्डर": "order", "आर्डर": "order", "ऑडर": "order",
    "प्लेस": "place", "कन्फर्म": "confirm", "कंफर्म": "confirm", "कर": "kar", "दो": "do", "करो": "karo",
    "दीजिए": "dijiye", "दीजिये": "dijiye", "देना": "dena", "भेज": "bhej", "मंगवा": "mangwa", "मंगा": "manga",
    "इसे": "ise", "इसको": "isko", "ये": "ye", "यह": "yeh", "अभी": "abhi", "प्लीज": "please", "प्लीज़": "please",
    "भाई": "bhai", "यार": "yaar",
}
_DEVANAGARI = {unicodedata.normalize("NFC", k): v for k, v in _DEVANAGARI.items()}


def _romanise(text: str) -> str | None:
    """Replace known Hindi words; None if any Hindi word is unknown."""
    words = re.sub(r"[।,.!?]", " ", unicodedata.normalize("NFC", text)).split()
    out = [_DEVANAGARI.get(w, w) for w in words]
    return None if re.search(r"[\u0900-\u097F]", " ".join(out)) else " ".join(out)


def is_explicit_confirmation(text: str | None) -> bool:
    """A short, unambiguous yes. Anything hedged, negated or editing the order is NOT a confirmation."""
    text = _romanise(text) if text else None
    if not text:
        return False
    t = " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())
    if not t or len(t) > MAX_CONFIRM_CHARS:
        return False
    if _NEGATIONS.search(t):
        return False
    if _HINGLISH.search(t):
        return bool(_HINGLISH_YES.fullmatch(t))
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


def confirmation_hint(state: dict, turn: TurnContext) -> str | None:
    """Sent to the model with a confirming message, so it needn't copy a long id from history or preview
    again. Guidance only: check_place_order still decides."""
    pending = state.get("pending")
    if not pending or not turn.confirmed:
        return None
    if pending.get("requires_high_value_ack") and pending.get("confirmations", 0) < 2:
        return (f"[App note: this is the user's FIRST confirmation of a Rs {pending['total']} order, which needs two. "
                "Do not call any tool; ask them to confirm once more.]")
    ack = ", high_value_ack=true" if pending.get("requires_high_value_ack") else ""
    return (f"[App note: the user confirmed the current preview. Call place_order with "
            f"confirmation_id=\"{pending['confirmation_id']}\"{ack} now. Do not preview again.]")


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
