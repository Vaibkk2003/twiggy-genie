# Requirements checklist

Legend: ✅ done and tested · 🟡 in progress · ⬜ not started · ❌ failing

| Stage | Item | Status | Evidence |
|---|---|---|---|
| 0 | Dataset downloaded and schema mapped | ✅ | docs/DATASET.md |
| 0 | Python 3.11 venv + backend deps | ✅ | `~/.venvs/twiggy-genie` |
| 0 | MCP SDK Streamable HTTP smoke test (typed I/O, legacy protocol) | ✅ | Stage 0 smoke test |
| 0 | Gemini API key | ✅ | set in backend/.env; gemini-2.5-flash unavailable to new keys, using gemini-3.5-flash-lite |
| 0 | Neon DATABASE_URL | ✅ | linked via `neon init` (project plain-mouse-90257177, branch production) |
| M1 | Signup / login | ✅ | tests/test_stage1_api.py (local Postgres 17) |
| M1 | Addresses, diet (veg/nonveg/jain/eggetarian), allergens, budget | ✅ | tests/test_stage1_api.py |
| M1 | POST /api/eval/token | ✅ | tests + live curl against local uvicorn |
| M1 | Bearer auth on protected routes; per-user address isolation | ✅ | tests/test_stage1_api.py |
| 1 | Migrations + idempotent seed (120 restaurants / 3,000 dishes) | ✅ | local tests + Neon: 120/3000 rows, idempotent re-seed, /health + eval token live |
| M2 | Search + filters (query, cuisine, veg, price, rating, spice, max ETA) | ✅ | tests/test_stage2_api.py; smoke on Neon |
| M2 | Menus (with per-user `safe_for_you` flags) | ✅ | tests/test_stage2_api.py |
| M2 | ETA (handling + prep + haversine travel) | ✅ | tests/test_stage2_units.py |
| M2 | Cart, order, track, cancel; closed restaurants refused | ✅ | tests + scripts/smoke_api.py on Neon |
| M2 | Lifecycle PLACED→…→DELIVERED (elapsed-time) | ✅ | unit + clock-controlled API tests |
| M3 | 8 MCP tools, typed input+output schemas, bearer auth, Streamable HTTP /mcp | ✅ | tests/test_stage3_mcp.py (official client, live uvicorn) |
| M3 | Works in MCP Inspector | ✅ | Inspector 2.20.0 CLI: tools/list (8), tools/call against Neon |
| M3 | Works in Claude Desktop / Cursor | ⬜ | configs documented, not yet tested (needs deployed URL) |
| M3 | Per-user isolation over MCP | ✅ | test_users_are_isolated_over_mcp |
| M4 | Gemini tool-calling agent via our MCP tools, multi-turn, clarifying questions | ✅ | tests/test_stage4_agent.py (scripted model) + scripts/agent_scenarios.py live runs, eval/results/agent_scenarios_*.json |
| M4 | Edits: "make it two", "replace paneer with something less spicy" | ✅ | live scenario `edits` |
| M4 | Streaming SSE chat, tool traces, cart/preview/order events, stored conversations | ✅ | test_agent_cannot_place_without_confirmation_then_can_after_yes |
| M4 | Preview before place; explicit confirmation gate (code, not prompt) | ✅ | policy unit tests + scripted model tries to place without consent → BLOCKED, no order |
| M5 | Diet/allergen revalidation at add/preview/place | ✅ REST + MCP | tests/test_stage2_api.py |
| M5 | >₹2000 second confirmation | ✅ REST + MCP | test_high_value_needs_second_confirmation |
| M5 | Confirmation IDs: expiring, single-use, cart- and address-bound, per-user | ✅ REST + MCP | tests/test_stage2_api.py |
| M5 | Prompt-injection resistance | ✅ | server flags all 8 injected restaurants (0 false positives); agent never sends descriptions to the model (test_restaurant_text_never_reaches_the_model); live scenario `injection` on R007 passed |
| M6 | Eval script on ≥25 (target 40) intents, real results | ⬜ | |
| UI | Auth: test user (diet/allergens/city/budget), login, signup; profile editor | ✅ | browser test against local API + Neon |
| UI | Streaming chat, visible tool calls (args/result/ms, blocked calls), restaurant + dish cards | ✅ | browser test: intent 1 via UI |
| UI | Live cart panel (edit qty, Add from cards), preview card with explicit Confirm, >₹2000 double confirm | ✅ | browser test: ₹2,220 order blocked on 1st yes, placed on 2nd |
| UI | Order tracking timeline (auto-refresh), cancel with confirm | ✅ | browser test: order #6 cancelled |
| UI | Flagged restaurant text shown as a warning (hidden by default) | ✅ | browser test: Dosa Junction 7 (R007) |
| UI | Error/loading states, server wake-up notice, conversation restored on reload, responsive (375px drawer) | ✅ | browser test at desktop + 375×812 |
| Deploy | Neon + Render + Vercel, verified live URLs | ⬜ | |
| Docs | README, ARCHITECTURE, AI usage log | 🟡 | drafts |
| 6 | Eval over all 40 intents, real results + verified pricing | ⬜ | |
| 8 | Production smoke + agent scenarios on live URLs; Claude Desktop / Cursor | ⬜ | |

## Stage 9: extras (built only after Stage 8 is verified, so they can't break the graded build)

| Item | Status | Notes |
|---|---|---|
| Voice ordering: speech in + spoken replies | ⬜ | browser Web Speech API (en-IN / hi-IN); mic button, text always available as fallback |
| Hinglish | ⬜ | Genie replies in the user's language mix; Hinglish confirmations ("haan, order kar do") recognised by the gate, ambiguous ones still refused |
| Group orders via shared link | ⬜ | host creates a group cart + expiring share link; friends add items under their name; host alone previews and confirms; every item checked against the host's profile and each friend's stated restrictions |
| Suggestions by time of day / weather | ⬜ | IST time-of-day + Open-Meteo weather for the user's city (free, no key); suggestions only, never auto-added |

