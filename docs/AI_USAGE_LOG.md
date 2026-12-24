# AI usage log

| Date | Stage | Tool | What AI did | What the human reviewed/decided |
|---|---|---|---|---|
| 2026-12-24 | 0 | Claude Code (Opus 5.5) | Downloaded and profiled the dataset with scripts, found 8 prompt-injection descriptions, scaffolded the repo, installed deps, smoke-tested the MCP SDK v2 Streamable HTTP transport, and drafted the architecture | |
| 2026-12-24 | 1 | Claude Code (Opus 5.5) | Wrote migrations, seed, auth (bcrypt/JWT), profile/address API, eval-token endpoint, 28 tests; ran them against local Postgres 17 in Docker | |
| 2026-12-24 | 2 | Claude Code (Opus 5.5) | Built commerce layer (search, menu, ETA, cart, preview/confirmation, orders, lifecycle, cancel), safety module, REST routes, 49 new tests, smoke script; applied migration 002 to Neon | |
