# Deployment (Neon + Render + Vercel)

Status: **live since 2026-12-27**. Website: https://twiggy-genie-delta-neon.vercel.app · Backend: https://twiggy-genie-api-e90y.onrender.com

The steps below are how it was set up. `twiggy-genie.vercel.app` belongs to someone else.

## 1. GitHub
Create an empty repository named `twiggy-genie` (no README, no .gitignore), then push `main` to it.
`backend/.env` is git-ignored: never upload it.

## 2. Render (backend, agent and MCP server)
1. https://dashboard.render.com -> **New** -> **Blueprint** -> connect GitHub -> pick `twiggy-genie`.
   Render reads `render.yaml`.
2. Fill in the values it asks for:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | copy from `backend/.env` |
   | `GEMINI_API_KEY` | copy from `backend/.env` |
   | `CORS_ORIGINS` | `http://localhost:3000` for now; corrected in step 4 |

3. **Apply**, wait for **Live**, then open `https://<your-service>.onrender.com/health`.
   Expected: `{"status":"ok","database":"ok"}`.

## 3. Vercel (frontend)
1. https://vercel.com/new -> import `twiggy-genie`.
2. **Root Directory**: `frontend` (important). Framework: Next.js.
3. Environment variable `NEXT_PUBLIC_API_BASE_URL` = your Render URL, with no trailing slash.
4. **Deploy**, and note the production URL.

## 4. Connect the two
Render -> service -> **Environment** -> set `CORS_ORIGINS` to the exact Vercel URL (no trailing slash) -> save.
If the Render URL ever changes, update `NEXT_PUBLIC_API_BASE_URL` in Vercel and redeploy (it is compiled in).

## 5. Verify
```powershell
python scripts\smoke_api.py https://<your-service>.onrender.com
python scripts\agent_scenarios.py https://<your-service>.onrender.com
```

## Limits of the free plans
- Render's free service sleeps after about 15 minutes idle; the next request then takes around a minute.
- The Gemini free tier allows 15 requests/minute and **500 requests/day** per project (resets at midnight Pacific time,
  1:30 pm in India during winter). One chat message uses 2-5, so a few people chatting
  at once will see errors. Enabling billing on the Gemini project raises the limit.
