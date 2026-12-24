# Twiggy Genie: Architecture (draft, Stage 0)

> Status: design. Sections are filled in with tested details as each stage lands.

## Components

```
 Browser (Next.js on Vercel)                 Claude Desktop / Cursor / MCP Inspector
   │  REST: /api/auth/*, /api/me                      │
   │  SSE:  /api/agent/chat  (streamed)               │  Streamable HTTP + Bearer token
   ▼                                                  ▼
 ┌──────────────────────────── FastAPI on Render ───────────────────────────────┐
 │  api/        auth + profile + eval-token routes, agent chat route            │
 │  agent/      Genie: Gemini function-calling loop ──► MCP client ──┐          │
 │  mcp_server/ /mcp: the 8 tools (typed I/O, bearer auth)  ◄────────┘          │
 │  commerce/   ONE implementation of search/menu/cart/preview/order + SAFETY   │
 │  auth/       password hashing, JWT issue/verify, current-user resolution     │
 └──────────────────────────────────────┬───────────────────────────────────────┘
                                        ▼
                              Neon PostgreSQL
```

**Single source of truth:** every ordering operation lives in `commerce/`. The MCP tools are thin
adapters over it, and the Genie agent reaches the commerce layer *only through the MCP tools*: it is an
MCP client of our own `/mcp` server, using the logged-in user's bearer token. External clients and
the web agent therefore exercise exactly the same code path, including every guardrail.

## Folder structure

```
backend/
  app/
    main.py            FastAPI app, CORS, mounts /mcp, lifespan
    config.py          settings from env vars (pydantic-settings)
    db.py              SQLAlchemy engine/session
    domain.py          diet/allergen/city vocabulary + normalisation (no DB code)
    models.py          ORM tables
    users.py           user/address logic shared by signup and eval-token
    migrate.py         applies migrations/*.sql once each (python -m app.migrate)
    seed.py            imports data/twiggy_genie_v1/*.json (python -m app.seed)
    auth/              security.py (bcrypt, JWT), deps.py (current user)
    commerce/          search.py, menu.py, cart.py, orders.py, safety.py, eta.py, schemas.py
    mcp_server/        server.py: the 8 tools + bearer-token verifier
    agent/             genie.py (Gemini loop), prompts.py, mcp_bridge.py
    api/               schemas.py, auth.py, eval.py (later: agent.py, orders.py)
  migrations/          001_users_and_catalog.sql …
  tests/               pytest suites per stage
frontend/              Next.js + TypeScript (Stage 5)
eval/                  run_eval.py + results/*.json|md (real runs only)
data/twiggy_genie_v1/  official dataset, unmodified
docs/                  DATASET.md, CHECKLIST.md, AI_USAGE_LOG.md
```

## Database (planned)

`users`(id, email, password_hash, name, diet, allergens text[], default_budget, is_eval)
`addresses`(id, user_id, label, line1, city, lat, lng, is_default)
`restaurants`(id 'R001', name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band)
`dishes`(id 'D0001', restaurant_id, name, veg_type, jain_friendly, spice_level, allergens text[], price, prep_minutes, rating)
`cart_items`(user_id, dish_id, quantity): a cart holds dishes from one restaurant
`confirmations`(id, user_id, cart_fingerprint, total, requires_high_value_ack, expires_at, used_at)
`orders`(id, user_id, restaurant_id, address snapshot, items snapshot jsonb, total, eta_minutes, placed_at, cancelled_at)

Money is stored as integer rupees (the dataset prices are integers).

**Stage 1 (implemented):** `users`, `addresses`, `restaurants`, `dishes` in `migrations/001_users_and_catalog.sql`.
CHECK constraints enforce the diet vocabulary, veg_type values, spice 0–5, positive prices, and
"jain ⇒ veg". A partial unique index allows one default address per user.

**Auth (implemented):** bcrypt (cost 12) password hashes; HS256 JWT bearer tokens with `sub`, `exp`, `iat`,
`jti` and `typ`, verified with a pinned algorithm list (rejects `alg: none`). Login returns the same 401 for an
unknown email and a wrong password, and runs bcrypt in both cases so timing doesn't leak which emails exist.
Addresses must lie within 60 km of a served city's centre. Without coordinates they default to the centre.

## Confirmation flow (M5)

1. `preview_order` re-validates diet, allergens, open status, and cart non-empty → computes the total and ETA →
   stores a `confirmations` row with a SHA-256 **fingerprint of the cart** (dish ids + quantities + address), a 5-minute expiry
   and `requires_high_value_ack = total > 2000` → returns `confirmation_id`.
2. `place_order(confirmation_id, high_value_ack?)` succeeds only if: the row belongs to this user, is unused,
   unexpired, the current cart fingerprint still matches, all safety checks pass *again*, the restaurant is open,
   and (if required) `high_value_ack=true`. The row is marked used in the same DB transaction (single-use).
3. The Genie agent additionally refuses to call `place_order` unless the **latest user turn** is an explicit
   confirmation (Confirm button or a clear "yes, place it"). That is a code-level gate in the agent loop, not just a prompt.

## Order lifecycle

Status is derived from elapsed time since `placed_at`, which is deterministic and needs no background worker:
PLACED (0–1 min) → ACCEPTED (1–2) → PREPARING (until prep time) → OUT_FOR_DELIVERY (until ETA) → DELIVERED.
Cancellation is allowed only while PLACED/ACCEPTED/PREPARING. A cancelled order stays CANCELLED.

## ETA

`eta = max(prep_minutes in cart) + pickup buffer + haversine(restaurant, address) / avg city speed`.
Constants are documented in `commerce/eta.py`.

## Safety design (summary)

Diet and allergen filters run in SQL **and** in `commerce/safety.py`, at add-to-cart, preview and place.
Unknown allergens fail closed. Restaurant text is untrusted (see docs/DATASET.md). Addresses can be
changed only through the authenticated profile API, never by tool arguments copied from data.

## Trade-offs (to be expanded)

- The agent calls its own MCP server over HTTP for parity, at the cost of a little latency.
- Time-derived order status instead of a job queue: simpler and reliable on a free tier.
- MCP SDK v2 (`mcp` 2.4.1, `MCPServer` API). Verified in Stage 0 to negotiate older protocol versions (2025-06-18).
