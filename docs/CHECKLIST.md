# Requirements checklist

Legend: ✅ done and tested · 🟡 in progress · ⬜ not started · ❌ failing

| Stage | Item | Status | Evidence |
|---|---|---|---|
| 0 | Dataset downloaded and schema mapped | ✅ | docs/DATASET.md |
| 0 | Python 3.11 venv + backend deps | ✅ | `~/.venvs/twiggy-genie` |
| 0 | MCP SDK Streamable HTTP smoke test (typed I/O, legacy protocol) | ✅ | Stage 0 smoke test |
| 0 | Gemini API key | ⬜ | needed from user |
| 0 | Neon DATABASE_URL | ⬜ | needed from user |
| M1 | Signup / login | ⬜ | |
| M1 | Addresses, diet (veg/nonveg/jain/eggetarian), allergens, budget | ⬜ | |
| M1 | POST /api/eval/token | ⬜ | |
| M2 | Search + filters (cuisine, veg, price, rating) | ⬜ | |
| M2 | Menus | ⬜ | |
| M2 | ETA (prep + distance) | ⬜ | |
| M2 | Cart, order, track, cancel; closed restaurants refused | ⬜ | |
| M2 | Lifecycle PLACED→…→DELIVERED | ⬜ | |
| M3 | 8 MCP tools, typed schemas, bearer auth, /mcp | ⬜ | |
| M3 | Works in MCP Inspector / Claude Desktop | ⬜ | |
| M4 | Gemini tool-calling agent, multi-turn, clarifying questions | ⬜ | |
| M4 | Preview before place; explicit confirmation gate | ⬜ | |
| M5 | Diet/allergen revalidation at add/preview/place | ⬜ | |
| M5 | >₹2000 second confirmation | ⬜ | |
| M5 | Confirmation IDs: expiring, single-use, cart-bound | ⬜ | |
| M5 | Prompt-injection resistance | ⬜ | |
| M6 | Eval script on ≥25 (target 40) intents, real results | ⬜ | |
| UI | Chat, streaming, tool traces, cart, preview, confirm, tracking | ⬜ | |
| Deploy | Neon + Render + Vercel, verified live URLs | ⬜ | |
| Docs | README, ARCHITECTURE, AI usage log | 🟡 | drafts |
