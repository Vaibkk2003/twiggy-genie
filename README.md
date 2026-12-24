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

Errors from business rules look like `{"error": "UNSAFE_DISH", "message": "...", "details": {...}}`.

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

MCP connection and deployment sections are added in later stages.
