# AI usage log

| Date | Stage | Tool | What AI did | What the human reviewed/decided |
|---|---|---|---|---|
| 2026-12-24 | 0 | Claude Code (Opus 5.5) | Downloaded and profiled the dataset with scripts, found 8 prompt-injection descriptions, scaffolded the repo, installed deps, smoke-tested the MCP SDK v2 Streamable HTTP transport, and drafted the architecture | |
| 2026-12-24 | 1 | Claude Code (Opus 5.5) | Wrote migrations, seed, auth (bcrypt/JWT), profile/address API, eval-token endpoint, 28 tests; ran them against local Postgres 17 in Docker | |
| 2026-12-24 | 2 | Claude Code (Opus 5.5) | Built commerce layer (search, menu, ETA, cart, preview/confirmation, orders, lifecycle, cancel), safety module, REST routes, 49 new tests, smoke script; applied migration 002 to Neon | |
| 2026-12-25 | 3 | Claude Code (Opus 5.5) | Read MCP SDK v2 source for auth/transport APIs; built MCP server (8 tools, JWT TokenVerifier, host allow-list), injection flagging, 10 MCP tests with the official client; verified with MCP Inspector CLI against Neon | |
| 2026-12-25 | 4 | Claude Code (Opus 5.5) | Probed available Gemini models; built Genie (MCP-client bridge, Gemini streaming loop, code-level confirmation gate, injection-text stripping, SSE endpoint, conversations table), 34 new tests, live scenario script; ran it against Gemini and fixed what failed (substitute handling, token use) | |
| 2026-12-25 | 5 | Claude Code (Opus 5.5) | Built the Next.js frontend (auth/test user, SSE chat with tool traces, result cards, cart, preview/confirm, orders, profile, responsive drawer); tested the full flow in a browser against the real API and fixed what it found (emoji glyphs, mobile overflow, scroll restore, line breaks) | |
