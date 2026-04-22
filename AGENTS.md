# AGENTS.md

## Setup Commands

```bash
cp .env.example .env                    # Configure env vars
uv sync                                # Install deps
uv run alembic revision --autogenerate   # Create initial migration
uv run alembic upgrade head             # Apply migrations
uv run python main.py                  # Start bot
```

## Testing

No tests exist in this repo.

## Key Quirks

- **Package manager**: Use `uv` — never `pip` or `poetry`
- **Model**: Uses `gpt-4o-mini` via OpenAI
- **Memory**: In-memory (`MemorySaver`) — lost on bot restart
- **Response format**: HTML only (`<b>`, `<i>`, `<code>`) — no markdown, no asterisks
- **Migrations**: Empty initially — must generate initial migration before first run
- **Thread key**: `main-{date.today()}` — each day is a new conversation thread