# Twiggy Genie: Architecture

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
    commerce/          search, menu, cart, orders, safety, eta, clock, schemas, groups, suggestions
    mcp_server/        server.py: the 8 tools + bearer-token verifier
    agent/             genie.py (Gemini loop), policy.py (confirmation gate), prompts.py, mcp_bridge.py
    api/               REST routes: auth, eval, commerce, agent, groups
  migrations/          001 users + catalog, 002 commerce, 003 conversations, 004 group orders
  tests/               pytest suites per stage
frontend/              Next.js 16 + TypeScript, client-rendered single page
  app/                 layout.tsx (fonts), page.tsx (token -> AuthScreen | Workspace), globals.css
  components/          AuthScreen, Workspace (state + SSE), Chat, ToolTrace, Results, PreviewCard,
                       CartPanel, OrdersPanel, ProfileMenu, VoiceMode, GroupBox; app/group/ is the friend page
  lib/                 api.ts (typed REST client + SSE reader), types.ts (mirrors backend schemas)
eval/                  run_eval.py + results/*.json|md (real runs only)
data/twiggy_genie_v1/  official dataset, unmodified
docs/                  DATASET.md, CHECKLIST.md, DEPLOYMENT.md, AI_USAGE_LOG.md
```

## Data model

```
users 1─* addresses            restaurants 1─* dishes
users 1─* cart_items *─1 dishes
users 1─* confirmations 1─0..1 orders *─1 restaurants
users 1─* conversations
users 1─* group_orders 1─* group_members 1─* group_items *─1 dishes
```

`users`(id, email, password_hash, name, diet, allergens text[], default_budget, is_eval)
`addresses`(id, user_id, label, line1, city, lat, lng, is_default)
`restaurants`(id 'R001', name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band)
`dishes`(id 'D0001', restaurant_id, name, veg_type, jain_friendly, spice_level, allergens text[], price, prep_minutes, rating)
`cart_items`(user_id, dish_id, quantity): a cart holds dishes from one restaurant
`confirmations`(id, user_id, cart_fingerprint, address_id, total, requires_high_value_ack, expires_at, used_at)
`orders`(id, user_id, restaurant_id, confirmation_id UNIQUE, items jsonb snapshot, delivery_address jsonb snapshot,
total, prep/travel/eta minutes, placed_at, cancelled_at)
`conversations`(id uuid, user_id, contents jsonb, transcript jsonb, state jsonb): what the model sees, what the UI shows, gate state
`group_orders`(id, token UNIQUE, host_user_id, restaurant_id, status, expires_at): one open group per host
`group_members`(id, group_id, name, diet, allergens, secret_hash) · `group_items`(member_id, dish_id, quantity)

**Stage 2 (implemented):** `migrations/002_commerce.sql`. Orders store *snapshots* of items and address, so later
price or address edits never rewrite history. `confirmations.address_id` is `ON DELETE SET NULL`, not CASCADE,
because placed orders reference their confirmation. A confirmation with a NULL address is unusable.
Pricing: total = sum of dish price × quantity. No delivery fee or tax, so budgets compare directly with the total.

Money is stored as integer rupees (the dataset prices are integers).

**Stage 1 (implemented):** `users`, `addresses`, `restaurants`, `dishes` in `migrations/001_users_and_catalog.sql`.
CHECK constraints enforce the diet vocabulary, veg_type values, spice 0–5, positive prices, and
"jain ⇒ veg". A partial unique index allows one default address per user.

**Auth (implemented):** bcrypt (cost 12) password hashes; HS256 JWT bearer tokens with `sub`, `exp`, `iat`,
`jti` and `typ`, verified with a pinned algorithm list (rejects `alg: none`). Login returns the same 401 for an
unknown email and a wrong password, and runs bcrypt in both cases so timing doesn't leak which emails exist.
Addresses must lie within 60 km of a served city's centre. Without coordinates they default to the centre.

## MCP server (implemented, Stage 3)

`app/mcp_server/server.py` uses the official MCP Python SDK v2 (`MCPServer`) and is mounted in the same
FastAPI process. `/mcp` is Streamable HTTP and `/.well-known/oauth-protected-resource/mcp` is RFC 9728 metadata.
- **Auth:** an SDK `TokenVerifier` checks our JWT and that the user exists. The user id goes into
  `AccessToken.subject`. The SDK answers 401 (with a `WWW-Authenticate` challenge) before any tool runs.
- **Thin tools:** each tool reads the caller with `get_access_token()`, opens a DB session in a worker thread, and
  calls the same `app.commerce` function the REST route calls. A `CommerceError` becomes a `ToolError` carrying the
  same JSON code.
- **Stateless + JSON responses:** no in-memory sessions, so restarts and proxies on Render are harmless.
- **DNS-rebinding protection:** the SDK allows only localhost by default. We add `PUBLIC_BASE_URL`'s host and the CORS origins.
- **Typed I/O:** inputs are `Annotated[..., Field(...)]` with bounds and descriptions. Outputs are the Pydantic models
  in `commerce/schemas.py`, so every tool publishes an `outputSchema` and returns `structuredContent`.
- **Untrusted text:** `description_flagged` (regex detector in `safety.py`) marks descriptions that address an AI
  agent. Server `instructions` and the field's schema description tell every client to treat them as data.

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
PLACED [0,1) → ACCEPTED [1,3) → PREPARING [3, 3+prep) → OUT_FOR_DELIVERY [3+prep, eta) → DELIVERED (minutes).
Cancellation is allowed only while PLACED/ACCEPTED/PREPARING. A cancelled order stays CANCELLED.
Time comes from `commerce/clock.py`, which tests can freeze or fast-forward.

**Open/closed:** the dataset's `is_open` flag is authoritative (as its README instructs). `open_hours` is shown but
not enforced, so results don't depend on the grader's time of day.

## ETA

`eta = 3 (handling) + max(prep_minutes in cart) + ceil(haversine_km × 2.5 min/km)` (about 24 km/h).
Delivery radius is 15 km, and the restaurant must be in the address's city. Every v1 restaurant is ≤12.1 km from its
city centre. Constants live in `commerce/eta.py`.

## Safety design (summary)

Diet and allergen filters run in SQL **and** in `commerce/safety.py`, at add-to-cart, preview and place.
`safety.py` layers: (1) diet vs veg_type/jain_friendly, (2) declared allergens, (3) name keywords
(paneer→dairy, prawn→shellfish, chicken→nonveg…; a test proves this agrees with all 3,000 dishes, so it only
protects against bad future data), (4) allergens outside the dataset's 7-value vocabulary make every dish
unverifiable, so the system fails closed. All refusals are `CommerceError(code, message, details)`, which REST
returns as JSON (e.g. 422 `UNSAFE_DISH`) and the MCP tools return as tool errors.
Unknown allergens fail closed. Restaurant text is untrusted (see docs/DATASET.md). Addresses can be
changed only through the authenticated profile API, never by tool arguments copied from data.

## Genie agent (implemented, Stage 4)

`app/agent/`: `mcp_bridge.py` (MCP client to our own `/mcp`, user's bearer token), `genie.py` (manual Gemini
function-calling loop, streamed), `policy.py` (confirmation gate), `prompts.py` (system prompt with the profile).

1. `POST /api/agent/chat` loads the user's conversation (Gemini `contents` stored as JSON, thought signatures
   kept), then `policy.start_turn` records whether this message explicitly confirms the pending preview.
2. Each model step: tool calls -> `place_order` is checked by `policy.check_place_order` (preview shown in an
   earlier turn, same confirmation_id, latest message confirmed **that** id, two confirmations if > Rs 2000);
   blocked calls never reach the server and come back to the model as `BLOCKED_BY_AGENT_POLICY`. Other calls go
   over MCP, so all server checks (safety, closed, fingerprint, expiry, single use) apply as for any client.
3. What the model sees of tool results is compacted: restaurant **descriptions are never sent to the model**
   (injection defence; the UI still gets them, flagged), and results from earlier turns are truncated.
4. Events stream to the browser; the transcript with tool traces and metrics is saved when the stream ends,
   even if the client disconnects.

## Frontend (implemented, Stage 5)

The browser talks only to the backend's REST + SSE endpoints (`NEXT_PUBLIC_API_BASE_URL`); it has no secrets.
`Workspace` owns the state: messages (built from SSE events, or from the stored transcript after a reload), the
cart (from `cart` events and `/api/cart`), the pending preview, and orders. The Confirm button sends
`action: {type: "confirm_order", confirmation_id}` for the preview it shows; previews are cleared when the cart
changes, so a stale preview can't be confirmed (and the server would reject it anyway). Tool results are shown
in full to the user, including flagged restaurant text behind a warning; the model never receives that text.
The bearer token is kept in `localStorage` (simple; the trade-off is exposure to XSS, mitigated by never
rendering HTML from data: replies go through a tiny Markdown renderer that only emits React elements).

## Trade-offs

| Decision | Why | Cost |
|---|---|---|
| The agent calls its own MCP server over HTTP | web chat and external clients share one code path and every guardrail | some latency per tool call |
| Confirmation gate in code (`policy.py`), strict about what counts as "yes" | a model can be talked into ordering; code can't | an unusual "yes" is sometimes asked for again |
| Order status derived from elapsed time | no background worker, survives restarts, testable with a fixed clock | not real restaurant updates |
| Unknown allergens fail closed | a wrong "safe" is worse than a missing dish | someone with an unlisted allergy sees no dishes |
| Restaurant descriptions never reach the model | removes the prompt-injection route found in 8 dataset rows | Genie can't use that text in answers |
| Stateless MCP with JSON responses | works across restarts and proxies | no server-pushed MCP notifications |
| Browser speech instead of a paid voice API | free, no audio passes through our server | Chrome/Edge only, voice quality depends on the device |
| Free hosting and Gemini free tier | no running cost | cold starts, 500 AI requests a day shared by all users |
| Bearer token in `localStorage` | simple across two domains | exposed if there were an XSS hole, so data is never rendered as HTML |

## Extras: group orders, suggestions, voice

- **Group orders** (`app/commerce/groups.py`, migration 004): friends write to `group_items`, never to the host's cart, so
  a friend cannot alter a previewed order. Checkout locks the group row, re-checks every dish against the host's profile,
  and copies all dishes in one transaction; the cart fingerprint then voids any earlier preview. The link token and the
  member tokens are random; member tokens are stored only as SHA-256. The link keeps its token after `#`, so it does not
  reach web-server logs when the page opens (API calls do carry it in the path). MCP still exposes exactly 8 tools.
- **Suggestions** (`app/commerce/suggestions.py`): rules, no model call. Built on `search_restaurants`, so the same safety
  filter applies. Weather is cached for 30 minutes per city and optional: a failure falls back to time of day.
- **Voice** (`frontend/lib/voice.ts`, `components/VoiceMode.tsx`): browser speech recognition and synthesis in a
  greet → listen → think → speak loop; the microphone is never open while Genie speaks. The server only sees text plus a
  `voice` flag, which adds spoken-style rules to the prompt. Tools, safety checks and the confirmation gate are the same.
- **Confirmation hint** (`policy.confirmation_hint`): on a confirmed turn, code tells the model which confirmation id to
  use, because it sometimes miscopied the long id. The gate still checks the call.
