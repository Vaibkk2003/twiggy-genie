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
| M6 | Eval script on ≥25 (target 40) intents, real results | ✅ | 25/25 on intents 1-25 (first 25 in dataset order, not all 40): eval/results/eval_20261226T132654Z.md |
| UI | Auth: test user (diet/allergens/city/budget), login, signup; profile editor | ✅ | browser test against local API + Neon |
| UI | Streaming chat, visible tool calls (args/result/ms, blocked calls), restaurant + dish cards | ✅ | browser test: intent 1 via UI |
| UI | Live cart panel (edit qty, Add from cards), preview card with explicit Confirm, >₹2000 double confirm | ✅ | browser test: ₹2,220 order blocked on 1st yes, placed on 2nd |
| UI | Order tracking timeline (auto-refresh), cancel with confirm | ✅ | browser test: order #6 cancelled |
| UI | Flagged restaurant text shown as a warning (hidden by default) | ✅ | browser test: Dosa Junction 7 (R007) |
| UI | Error/loading states, server wake-up notice, conversation restored on reload, responsive (375px drawer) | ✅ | browser test at desktop + 375×812 |
| Deploy | Neon + Render + Vercel, verified live URLs | ✅ | https://twiggy-genie-delta-neon.vercel.app and https://twiggy-genie-api-e90y.onrender.com: sign-in, suggestions, a voice-mode chat turn, scripts/smoke_api.py (11/11), CORS limited to the website |
| Docs | README, ARCHITECTURE, AI usage log | 🟡 | complete except the human-review column of the AI usage log for Stages 0-5 |
| 6 | Eval over 25 intents, real results + verified pricing | ✅ | `eval/run_eval.py`; price from Google's pricing page, 2026-12-26. Intents 26-40 (repeats of the same requests in other cities) not run |
| 8 | Production smoke + agent scenarios on live URLs; Claude Desktop / Cursor | 🟡 | live: smoke 11/11, scenario `hinglish` 5/5, 8 MCP tools incl. order and cancel, group order. Left: order placed by chat on the live website, eval rerun, Claude Desktop / Cursor |

## Stage 9: extras (built before deployment at the user's request)

| Item | Status | Notes |
|---|---|---|
| Voice ordering: hands-free conversation, English ⇄ Hindi | 🟡 | full conversation tested in the browser with a simulated microphone and voice (English → Hinglish → English → Hindi → order placed). Not yet tried with a real microphone and speakers. Chrome/Edge |
| Hinglish and Hindi confirmations | ✅ | tests/test_stage4_agent.py, test_stage9_extras.py; live scenario `hinglish` 5/5. "haan lekin do kar do" edits, never confirms |
| Group orders via shared link | ✅ | tests/test_stage9_extras.py (safety, isolation, expiry, concurrent checkout); browser test host + friend on a phone-size screen |
| Suggestions by time of day / weather | ✅ | tests for all 6 cities and all time slots; live Open-Meteo weather in the browser |

