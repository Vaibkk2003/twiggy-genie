# Twiggy Genie

AI-powered food ordering in natural language, via a web chat (Gemini agent) and a remote MCP server
usable from Claude Desktop, Cursor and MCP Inspector.

> 🚧 Work in progress. See [docs/CHECKLIST.md](docs/CHECKLIST.md) for honest feature status.

- Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)
- Dataset notes: [docs/DATASET.md](docs/DATASET.md)

## Local setup (Windows PowerShell)

```powershell
python -m venv $HOME\.venvs\twiggy-genie
& $HOME\.venvs\twiggy-genie\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Copy-Item .env.example backend\.env   # then fill in the values
```

Installation, MCP connection, test tokens and deployment sections are added as each stage is completed.
