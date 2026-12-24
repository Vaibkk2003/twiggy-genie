# Requirements checklist

Legend: ✅ done and tested · 🟡 in progress · ⬜ not started · ❌ failing

| Stage | Item | Status | Evidence |
|---|---|---|---|
| 0 | Dataset downloaded and schema mapped | ✅ | docs/DATASET.md |
| 0 | Python 3.11 venv + backend deps | ✅ | `~/.venvs/twiggy-genie` |
| 0 | MCP SDK Streamable HTTP smoke test (typed I/O, legacy protocol) | ✅ | Stage 0 smoke test |
| 0 | Gemini API key | ⬜ | needed from user |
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
| M4 | Gemini tool-calling agent, multi-turn, clarifying questions | ⬜ | |
| M4 | Preview before place; explicit confirmation gate | ⬜ | |
| M5 | Diet/allergen revalidation at add/preview/place | ✅ REST + MCP | tests/test_stage2_api.py |
| M5 | >₹2000 second confirmation | ✅ REST + MCP | test_high_value_needs_second_confirmation |
| M5 | Confirmation IDs: expiring, single-use, cart- and address-bound, per-user | ✅ REST + MCP | tests/test_stage2_api.py |
| M5 | Prompt-injection resistance | 🟡 | server side ✅ (`description_flagged` on all 8 injected restaurants, 0 false positives; no tool can act on text); agent side in Stage 4 |
| M6 | Eval script on ≥25 (target 40) intents, real results | ⬜ | |
| UI | Chat, streaming, tool traces, cart, preview, confirm, tracking | ⬜ | |
| Deploy | Neon + Render + Vercel, verified live URLs | ⬜ | |
| Docs | README, ARCHITECTURE, AI usage log | 🟡 | drafts |
