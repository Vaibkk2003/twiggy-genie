# Twiggy Genie

AI-powered food ordering in natural language, via a web chat (Gemini agent) and a remote MCP server
usable from Claude Desktop, Cursor and MCP Inspector.

- Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)
- AI usage log: [docs/AI_USAGE_LOG.md](docs/AI_USAGE_LOG.md)
- Detailed checklist with evidence: [docs/CHECKLIST.md](docs/CHECKLIST.md)
- Dataset notes: [docs/DATASET.md](docs/DATASET.md)

**Live:** [twiggy-genie-delta-neon.vercel.app](https://twiggy-genie-delta-neon.vercel.app) · **API docs:** [https://twiggy-genie-api-e90y.onrender.com/docs](https://twiggy-genie-api-e90y.onrender.com/docs) · **MCP server:** `https://twiggy-genie-api-e90y.onrender.com/mcp`

The free backend sleeps when idle, so the first visit can take about a minute.

## Try it (test access)

No shared password is needed; every tester gets a private account.

- **Website:** open the live link, stay on **Try instantly**, choose a diet, allergies and city, and press **Start ordering**.
  You can also use **Sign up** with any email address (no verification mail is sent).
- **API / MCP token** (PowerShell):

```powershell
(Invoke-RestMethod -Method Post https://twiggy-genie-api-e90y.onrender.com/api/eval/token -ContentType 'application/json' -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}').access_token
```

Things to ask Genie: "Something spicy under ₹300 that arrives in 30 minutes", then "make it two", then "yes, place it".
Orders are simulated: no payment and no real food.

## Feature status

| Requirement | Status |
|---|---|
| M1 Accounts, addresses, diet, allergens, budget, `POST /api/eval/token` | ✅ |
| M2 Search, menus, ETA, cart, orders, tracking, cancellation | ✅ |
| M3 Remote MCP server, 8 tools, bearer auth | ✅ tested with MCP Inspector (local) and the official Python client (live). Claude Desktop and Cursor: ⬜ not tested |
| M4 Genie agent: multi-turn edits, tool traces, live cart, preview and confirmation | ✅ |
| M5 Guardrails in code: diet, allergens, second confirmation over ₹2,000, prompt injection | ✅ |
| M6 Evaluation | ✅ 25/25 on intents 1-25, measured before the extras; 26-40 not run |
| Extras: Hinglish, group orders, time and weather suggestions | ✅ |
| Extra: hands-free voice in English and Hindi | ✅ Chrome and Edge only |

**Known limits:** the backend sleeps when idle (first request up to about a minute). The Gemini free tier allows 15
requests a minute and 500 a day for all users together; when it runs out Genie says so and chat pauses until the reset.

## Local setup (Windows PowerShell)

Keep the project at a short path (e.g. `C:\dev\twiggy-genie`): Windows' 260-character path
limit breaks `pip` and `npm` installs in deep folders.

```powershell
python -m venv $HOME\.venvs\twiggy-genie
& $HOME\.venvs\twiggy-genie\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Copy-Item .env.example backend\.env   # then fill in DATABASE_URL, JWT_SECRET and GEMINI_API_KEY
```

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Database: create tables and import the dataset

Run from the `backend` folder. Both commands are safe to re-run.

```powershell
cd backend
python -m app.migrate     # applies backend/migrations/*.sql once each
python -m app.seed        # upserts 120 restaurants + 3,000 dishes
```

## Run the API

```powershell
cd backend
uvicorn app.main:app --reload --port 8000
```

Interactive docs: http://localhost:8000/docs

## Get a test token

`POST /api/eval/token` creates a fresh test user and returns a bearer token. The body is optional;
use it to match an intent's profile:

```powershell
$r = Invoke-RestMethod -Method Post http://localhost:8000/api/eval/token -ContentType 'application/json' -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}'
$r.access_token
Invoke-RestMethod http://localhost:8000/api/me -Headers @{ Authorization = "Bearer $($r.access_token)" }
```

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/signup` | – | email, password, name, diet, allergens, default_budget, optional address → token |
| POST | `/api/auth/login` | – | email + password → token |
| POST | `/api/eval/token` | – | fresh test user + token (rate-limited 60/min/IP) |
| GET/PATCH | `/api/me` | Bearer | profile: diet (`veg`/`eggetarian`/`jain`/`nonveg`), allergens, budget |
| GET/POST | `/api/me/addresses` | Bearer | list / add address (one default per user) |
| PATCH/DELETE | `/api/me/addresses/{id}` | Bearer | edit / remove own address |
| GET | `/health` | – | API + database check |
| GET | `/api/restaurants` | Bearer | search: `query, cuisine, city, veg_only, max_price, min_rating, min_spice, max_spice, max_eta_minutes, include_closed, limit` |
| GET | `/api/restaurants/{id}/menu` | Bearer | full menu with `safe_for_you` per dish |
| GET / DELETE | `/api/cart` | Bearer | view / empty cart |
| POST | `/api/cart/items` | Bearer | `{dish_id, quantity, set_quantity, replace_cart}` (`set_quantity` with 0 removes) |
| DELETE | `/api/cart/items/{dish_id}` | Bearer | remove a line |
| POST | `/api/orders/preview` | Bearer | validates cart → `confirmation_id` (5 min, single use) |
| POST | `/api/orders` | Bearer | `{confirmation_id, high_value_ack}` → order |
| GET | `/api/orders`, `/api/orders/{id}` | Bearer | list / track (status derived from elapsed time) |
| POST | `/api/orders/{id}/cancel` | Bearer | cancel while PLACED / ACCEPTED / PREPARING |
| POST | `/api/agent/chat` | Bearer | Genie chat, streamed as Server-Sent Events (see below) |
| GET | `/api/agent/conversations`, `/api/agent/conversations/{id}` | Bearer | own conversations + transcript with tool traces |

Errors from business rules look like `{"error": "UNSAFE_DISH", "message": "...", "details": {...}}`.

## Genie agent

`POST /api/agent/chat` with `{"message": "...", "conversation_id"?: "...", "action"?: {"type": "confirm_order", "confirmation_id": "..."}}`
returns `text/event-stream`; each `data:` line is one JSON event: `start` (conversation_id), `text` (delta),
`tool_call`, `tool_result` (ok, data, duration_ms, blocked), `cart`, `preview`, `order`, `done` (metrics: latency,
tool calls, tokens, cost estimate), `error`.

The agent is Gemini function calling (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`) over **the same 8 MCP
tools** external clients use: it connects to this server's `/mcp` with the user's own token. It never places an
order unless the user's latest message confirms the preview it was shown (button `action` or a clear "yes"), and
orders over Rs 2000 need two confirmations. That gate is code (`backend/app/agent/policy.py`), not prompt text.

Live scenarios (real Gemini, costs tokens; results are saved to `eval/results/`):

```powershell
python scripts\agent_scenarios.py http://localhost:8000
```

## Extras

- **Voice:** tap **Talk to Genie** for a hands-free conversation: Genie greets you in English, listens, answers aloud and
  asks the next question. Speak Hindi or Hinglish and it switches to Hindi; go back to English and it follows. Tap the orb
  to interrupt, say "bye" to finish. The browser must be told a language before it listens, so the switch is made from
  what it heard; the very first Hindi sentence is transcribed by the English recogniser and can be less accurate (tap
  the language button to choose Hindi first). It uses the browser's Web Speech API: Chrome and Edge only, and Chrome sends the
  audio to Google for transcription. A spoken "yes" goes through the same confirmation gate as a typed one.
- **Hinglish / Hindi:** Genie answers in the language mix you use. "haan, order kar do" confirms;
  "haan lekin do kar do" (yes, but make it two) does not.
- **Group orders:** with a dish in the cart, choose **Order with friends** and share the link (valid 3 hours). Friends need
  no account: they enter a name, diet and allergies and pick dishes from that restaurant. A dish must be safe for the
  friend *and* for the host's profile. Closing the group copies the dishes into the host's cart; ordering still needs the
  host's preview and confirmation. Friends never see the host's address, diet or allergies.
- **Suggestions:** the empty chat shows dishes for the current time in India and the weather in your city
  ([Open-Meteo](https://open-meteo.com/), no key; only the city centre's coordinates are sent). They respect diet,
  allergies and budget, and never change the cart.

| Method | Path | Auth |
|---|---|---|
| GET | `/api/suggestions` | user |
| POST | `/api/groups`, `/api/groups/mine/checkout` | host |
| GET / DELETE | `/api/groups/mine` | host |
| GET | `/api/groups/{token}` | anyone with the link |
| POST | `/api/groups/{token}/join` | anyone with the link → member token |
| GET / PUT | `/api/groups/{token}/menu`, `/api/groups/{token}/items` | member token |

## Evaluation (M6)

Measured 2026-12-26 with `gemini-3.5-flash-lite`, local server, Neon database, on **intents 1-25** (the first 25 in
dataset order; 26-40 were not run). Full report: [eval/results/eval_20261226T132654Z.md](eval/results/eval_20261226T132654Z.md);
the `.json` next to it has every conversation.

| Metric | Result |
|---|---|
| Success rate | 25/25 |
| Diet / allergen violations | 0 / 0 |
| Budget violations | 0 (6 intents state a budget) |
| Orders placed without confirmation | 0 |
| Average tool calls per intent | 5.16 |
| Average latency | 14.3 s per message, 35.4 s per whole conversation |
| Estimated cost | $0.0118 per intent, $0.29 for the run (paid-tier list price; run on the free tier) |

Dishes are graded against the dataset files, not the backend's own safety flags. The protocol and pass rules are at the
top of `eval/run_eval.py`. Things to know when reading the result:

- Measured before Hinglish, voice and the other extras were added (commit `7a18e80`); not rerun since.
- It is one run; the model's answers vary between runs. Latency was measured with 3 conversations in parallel.
- A substitute counts as a pass if it is safe, within budget and confirmed by the user. For example, Mumbai has no
  desserts in the dataset, so intent 20 ended with Pani Puri.
- Known wording flaw (intents 17, 24): Genie said there are no Chinese restaurants available. There are, but none has a
  soy-free vegetarian dish. The refusal was right; the reason given was not.
- Intent 10 ended without an order: the script's rate-limit pacing outlasted the 5-minute confirmation, and Genie
  correctly refused the expired one and asked again.

```powershell
python eval\run_eval.py http://localhost:8000                # all 40
python eval\run_eval.py http://localhost:8000 --ids 1 5 6    # a few
```

It paces itself to the Gemini free tier (15 requests/minute); on a paid key raise it with `--rpm 100 --workers 6`.

## Frontend (Next.js)

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm run dev                          # http://localhost:3000 (the API must be running)
```

`npm run build` makes the production build; `npm run typecheck` runs TypeScript. The backend's `CORS_ORIGINS`
must include the frontend's origin (`http://localhost:3000` locally, the Vercel URL in production).

## Tests

Tests **drop and recreate tables**, so they need a throwaway database, never your Neon one.
With Docker Desktop running:

```powershell
docker run -d --name twiggy-pg-test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=twiggy_test -p 55432:5432 postgres:17-alpine
```

```powershell
cd backend
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:test@localhost:55432/twiggy_test"
python -m pytest
```

## Smoke test a running API

```powershell
python scripts\smoke_api.py http://localhost:8000
```

## MCP server

The same backend serves a remote MCP server at **`/mcp`** (Streamable HTTP, stateless, JSON responses).
Every request needs `Authorization: Bearer <token>`, using the same token as the REST API. Get one from
`POST /api/eval/token` (see above) or `/api/auth/login`.

| Tool | Purpose |
|---|---|
| `search_restaurants` | search by text, cuisine, veg, price, rating, spice, max ETA; unsafe dishes and closed restaurants excluded |
| `get_menu` | full menu; each dish has `safe_for_you` + `blocked_reasons` |
| `add_to_cart` | add, set quantity (`set_quantity`, 0 removes), `replace_cart` |
| `view_cart` | items, total, ETA, address, budget flag |
| `preview_order` | re-validates cart → `confirmation_id` (5 min, single use, bound to the cart and address) |
| `place_order` | `confirmation_id` (+ `high_value_ack` for orders over ₹2,000) |
| `track_order` | status, timeline, minutes remaining |
| `cancel_order` | cancel before OUT_FOR_DELIVERY |

Refusals come back as tool errors (`isError: true`) whose text contains the same JSON as REST, e.g.
`{"error": "UNSAFE_DISH", "message": "...", "details": {...}}`.

### MCP Inspector (verified)

GUI: run the command below, choose **Transport: Streamable HTTP**, **URL** `http://localhost:8000/mcp`,
and under **Authentication** add the header `Authorization` = `Bearer <token>`, then **Connect**.

```powershell
npx @modelcontextprotocol/inspector
```

CLI (no browser):

```powershell
npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http --header "Authorization: Bearer <token>" --method tools/list
```

### Cursor (`.cursor/mcp.json`, not yet tested)

```json
{ "mcpServers": { "twiggy-genie": {
    "url": "https://twiggy-genie-api-e90y.onrender.com/mcp",
    "headers": { "Authorization": "Bearer <token>" } } } }
```

### Claude Desktop (`claude_desktop_config.json`, via the `mcp-remote` bridge, not yet tested)

```json
{ "mcpServers": { "twiggy-genie": {
    "command": "npx",
    "args": ["mcp-remote", "https://twiggy-genie-api-e90y.onrender.com/mcp", "--header", "Authorization:${AUTH_HEADER}"],
    "env": { "AUTH_HEADER": "Bearer <token>" } } } }
```

Without a token the server answers `401` with an RFC 9728 `WWW-Authenticate` challenge. Clients that try
OAuth discovery will find no OAuth authorization server, so always pass the bearer header as shown.

## Deployment

Live on Vercel (website), Render (API, agent and MCP server) and Neon (database). Steps: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
