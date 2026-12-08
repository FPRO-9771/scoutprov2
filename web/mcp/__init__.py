"""ScoutPro for Claude: the Model Context Protocol endpoint at /mcp.

- `protocol.py` — the few JSON-RPC messages a tools-only server answers
- `tools.py` — what Claude can do, each a thin wrapper over the services
- `answers.py` — scouting answers arriving as JSON, checked against the game's fields

Signing in is `web/routes/oauth.py`; the endpoint itself is `web/routes/mcp.py`.
"""
