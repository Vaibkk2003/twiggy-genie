# Twiggy Genie

AI-powered food ordering in natural language, via a web chat (Gemini agent) and a remote MCP server
usable from Claude Desktop, Cursor and MCP Inspector.

> 🚧 Work in progress. See [docs/CHECKLIST.md](docs/CHECKLIST.md) for honest feature status.

- Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)
- Dataset notes: [docs/DATASET.md](docs/DATASET.md)

## Local setup (Windows PowerShell)

Keep the project at a short path (e.g. `C:\dev\twiggy-genie`): Windows' 260-character path
limit breaks `pip` and `npm` installs in deep folders.

```powershell
python -m venv $HOME\.venvs\twiggy-genie
& $HOME\.venvs\twiggy-genie\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Copy-Item .env.example backend\.env   # then fill in DATABASE_URL and JWT_SECRET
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

## API (so far)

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
    "url": "https://<your-backend>/mcp",
    "headers": { "Authorization": "Bearer <token>" } } } }
```

### Claude Desktop (`claude_desktop_config.json`, via the `mcp-remote` bridge, not yet tested)

```json
{ "mcpServers": { "twiggy-genie": {
    "command": "npx",
    "args": ["mcp-remote", "https://<your-backend>/mcp", "--header", "Authorization:${AUTH_HEADER}"],
    "env": { "AUTH_HEADER": "Bearer <token>" } } } }
```

Without a token the server answers `401` with an RFC 9728 `WWW-Authenticate` challenge. Clients that try
OAuth discovery will find no OAuth authorization server, so always pass the bearer header as shown.

Deployment sections are added in a later stage.
