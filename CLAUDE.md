# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Package Management

Always use `uv` — never `pip` or `poetry`:

```bash
uv add <package>        # Add a dependency
uv sync                 # Install all dependencies
uv run <command>        # Run a command in the virtual environment
```

## Running the Bot

```bash
# Copy and fill in environment variables
cp .env.example .env

# Install dependencies
uv sync

# Run database migrations
uv run alembic upgrade head

# Start the bot
uv run python main.py
```

## Database Migrations

```bash
uv run alembic upgrade head              # Apply all migrations
uv run alembic revision --autogenerate -m "description"  # Generate a new migration
uv run alembic downgrade -1              # Rollback one migration
```

## Architecture

The project is a Telegram bot with an AI agent that tracks gym workouts. Three layers:

1. **Bot layer** (`src/bot/handlers.py`) — Telegram handlers (async). All user messages are routed to the agent via `asyncio.to_thread` to bridge async Telegram with the synchronous agent.

2. **Agent layer** (`src/agent/`) — A LangGraph ReAct agent using `claude-sonnet-4-6`. Each user gets an isolated conversation thread (keyed by `telegram_id`) stored in `MemorySaver`. Tools are instantiated per-user with the user's DB `id` baked in (`src/agent/tools.py`).

3. **Data layer** (`src/db/`) — SQLAlchemy ORM over PostgreSQL. Models: `User`, `Routine`, `RoutineExercise`, `WorkoutSession`, `SessionSet`.

**Data flow:** Telegram message → `message_handler` → `run_agent(user_id, telegram_id, text)` → agent selects tools → tools query/write DB → agent returns Spanish response.

## Environment Variables

| Variable | Description |
|---|---|
| `TELEGRAM_BOT_TOKEN` | From BotFather on Telegram |
| `ANTHROPIC_API_KEY` | From Anthropic console |
| `DATABASE_URL` | PostgreSQL URL, e.g. `postgresql+psycopg2://user:pass@localhost:5432/gymbot` |

## Key Design Notes

- **Conversation memory** is in-memory (`MemorySaver`) and lost on restart. For persistence, swap to `PostgresSaver`.
- The agent responds in Spanish with a motivational fitness coaching tone (defined in the system prompt in `src/agent/agent.py`).
- The bot starts in polling mode and drops pending updates on startup (`main.py`).
- Alembic is configured but migration versions are empty — the initial schema migration needs to be created before first run.
