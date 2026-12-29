# Discord Assistant v2 — Interactive Discord Studio

An asynchronous Discord bot with a real, independently running FastAPI backend. Built as a standalone application; it does not depend on Adya. The Discord gateway communicates with the backend through an authenticated JSON API. PostgreSQL is supported through the container deployment, while SQLite gives you a convenient local development setup.

## Phase 2 — visual and interactive workflows

The existing Phase 1 commands, backend, and database remain compatible. Version 2 adds a reusable native Discord visual layer rather than a separate web app.

| Try this | Outcome |
|---|---|
| `/studio` | Rich template gallery with thumbnails, fields, menus and actions. |
| `/chat message: Create a project brief` | Contextual card opens a dedicated project intake modal. |
| `/chat message: Create a custom form with fields Name, Goal, Deadline` | Generates a private form directly from the supplied field labels. |
| `/chat message: Create a support request` | Structured issue intake; private preview, edit, confirm and saved receipt. |
| `/chat message: Make an announcement card` | Embed builder with title, description, optional field/thumbnail, accent selector and explicit publish button. |
| `/chat message: Create a poll` | Modal-based poll creation, live percentage bars and persistent voting buttons. |
| `/submissions` | Private scoped form history (latest ten), record details and confirmed deletion. |

The gallery includes project, support, event, task and suggestion forms plus the custom form designer. General AI answers are rendered as embed fields when they contain Markdown headings; every ordinary answer gets follow-up, visual-template and workspace buttons. All controls are bound to their initiating user except the public persistent poll controls. Forms are saved only on confirmation. Event plans are proposals, not scheduled calendar events; support forms are private intake records, not a staff ticket channel. No Adya integration is required.

### Upgrade from Phase 1

Stop the previous bot/API processes; make a backup of your current database and private .env. Use the new source folder, point DATABASE_URL to the same database (or use an empty database to run both versions separately), and copy your existing .env privately. **Run `alembic upgrade head` before starting either process.** Migration 0002 adds form submissions without altering the original tables. Do not run both bot processes using the same token. See [Phase 2 demo and deployment notes](docs/PHASE2.md).

## What you can do

| Feature | How to use it |
|---|---|
| Chat | `/chat message: hello`, DM the bot, or mention it in a server channel. Rich responses and contextual actions; slash responses private by default. |
| Visual Studio | `/studio`: gallery and contextual form, announcement and poll builders. |
| Submissions | `/submissions`: private saved form details and confirmed deletion. |
| Interactive control panel | `/panel`: buttons, a select menu, chat and feedback modals. |
| Persistent community polls | `/poll`: question + two options, vote buttons, changing a vote and creator-only closure. |
| Feedback | `/feedback`: bug, feature or general feedback form; returns a receipt. |
| Privacy | `/reset`: two-step confirmation to delete the user's conversation in the current channel. |
| Help/status | `/help`, `/status`: commands, gateway latency, backend connectivity and active chat mode. |

**Chat modes:** the default local mode offers simple command-aware conversational responses and memory without contacting any AI service. For genuine open-ended AI conversation, configure an OpenAI-compatible LLM endpoint. There's no API key included, no paid service required to start, and no Adya integration. Text only: voice channel calls/audio processing are not implemented.

## Architecture

```text
Discord user
    |  slash commands, messages, buttons, selects, modals
    v
discord.py gateway  (bot.py)
    |  async HTTP + bearer service token
    v
FastAPI backend  (api.py)
    |  validation · rate limiting · safe errors · request IDs
    v
Services  (services.py)  ------------> Chat provider
    |                                 local | configured LLM
    v
SQLAlchemy async ORM                  (provider.py)
    |
PostgreSQL (deployment) / SQLite (local)
    chat_turns · feedback · polls · votes · form_submissions
```

Discord-specific behavior is separate from business logic and persistence. Future integrations can implement the provider interface independently of Discord callbacks. See [architecture](docs/ARCHITECTURE.md), [API contract](docs/API.md), and [deployment and security](docs/OPERATIONS.md).

## 1. Create your Discord application

1. Open [Discord Developer Portal](https://discord.com/developers/applications).
2. Select **New Application**, name it e.g. **LaxBot**, and create it.
3. Open **Bot** and create/reset the bot token if needed. Treat it as a password and copy it straight to your local `.env` file. Never share it in chat or commit it.
4. Open **Installation**. Enable **Guild Install**. Under Guild Install scopes select `bot` and `applications.commands`. Grant **View Channels**, **Send Messages**, **Read Message History**, and **Embed Links**. No Administrator permission required. The bot is intended to support DMs and explicit mentions in servers with ordinary gateway intents; it does not require the privileged Message Content intent.
5. Copy the Discord-provided install link, open it and select a **test server you own or administer**. You can create a private test server in Discord.
6. Optional: enable Developer Mode in Discord (User Settings → Advanced), right-click the server and copy its ID. Put the ID in `DISCORD_GUILD_ID` for fast test-server command registration. Remove it when ready for global registration.

Reference: [Discord's official quick start](https://docs.discord.com/developers/quick-start/getting-started) and [discord.py documentation](https://discordpy.readthedocs.io/en/stable/).

## 2. Run locally on Windows (PowerShell + VS Code)

Use Python **3.12** (the tested interpreter). These commands avoid PowerShell activation scripts.

Open the extracted project folder in VS Code and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Open `.env` in your editor. Paste your Discord token into `DISCORD_TOKEN`, your generated random secret into `BOT_API_KEY`, and optionally your server ID into `DISCORD_GUILD_ID`. Leave `CHAT_MODE=local` to start free.

**Terminal 1 — migrate the database and start the backend**

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn discord_assistant.api:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

Open http://127.0.0.1:8000/health/ready in a browser. It should return `{"status":"ready"}`.

**Terminal 2 — start the Discord bot**

```powershell
.\.venv\Scripts\python.exe -m discord_assistant.bot
```

Look for `slash_commands_synced` and `discord_gateway_ready` logs, then go to Discord and type `/panel`. If global commands are not available immediately, use a test guild ID for development. The bot remains online while the gateway process runs.

For macOS/Linux use `python3.12 -m venv .venv` and replace `.\.venv\Scripts\python.exe` by `.venv/bin/python`; copy the example with `cp .env.example .env`.

## 3. Enable optional AI conversation

In the backend's environment, set these values for an API provider you have authorized:

```dotenv
CHAT_MODE=llm
LLM_BASE_URL=https://your-provider.example/v1
LLM_API_KEY=your-api-key
LLM_MODEL=your-provider-model-id
```

Restart the backend. The provider receives the current prompt and up to the configured number of recent turns from the same user/channel/server, so tell server participants before enabling it. API charges and content handling depend on your chosen provider. In local mode, nothing is sent to another AI service.

## 4. Container deployment with PostgreSQL

Install Docker Desktop or Docker Engine with Compose. Fill in `.env`, including `POSTGRES_PASSWORD` (use a URL-safe random value, such as another `secrets.token_urlsafe(32)` result).

```shell
docker compose up --build -d
docker compose ps
docker compose logs -f bot api
```

Compose starts the database, runs migrations once, waits for the healthy backend, and starts the bot. The API and DB are not published to the host. Store secrets in your deployment platform's secret manager, not the repository; use a single bot process and API worker with this configuration. See [operations](docs/OPERATIONS.md) for backups, upgrades, and scaling caveats.

## 5. Verify and inspect

In the running bot, test `/help`, `/panel`, submit a modal, create a poll, vote twice (only one current vote per person), close as the creator, and run `/reset`.

Run automated checks locally:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests migrations scripts
.\.venv\Scripts\python.exe scripts/smoke.py
```

To inspect feedback as an authorized operator, run:

```powershell
.\.venv\Scripts\python.exe -m discord_assistant.manage feedback --guild YOUR_NUMERIC_GUILD_ID
```

Under Compose: `docker compose exec api python -m discord_assistant.manage feedback --guild YOUR_NUMERIC_GUILD_ID`. Feedback is private to the operator, not posted publicly.

## Project layout

```text
src/discord_assistant/
  bot.py           Discord gateway and UI components
  visual.py        safe template routing, reusable card construction
  interactions.py  visual studio, dynamic forms, previews and actions
  client.py        authenticated asynchronous backend client
  api.py           FastAPI routes, health and request middleware
  services.py      chat, feedback and poll business logic
  db.py            SQLAlchemy models and async sessions
  schemas.py       typed validated API contracts
  provider.py      local and optional LLM adapters
  rate_limit.py    bounded per-user sliding-window limiter
  config.py        environment settings
  logging_config.py structured JSON logs
  manage.py        operator CLI
migrations/        Alembic schema revisions
tests/             API, Discord UI, transport and provider tests
scripts/smoke.py   real local HTTP smoke test
Dockerfile         non-root runtime image
compose.yaml       PostgreSQL, backend, migration and gateway services
.github/workflows/ci.yml
docs/              API, architecture, security and operations
```

## Verification and release boundary

Verified locally: Python 3.12, package imports, migration on SQLite, unit and integration tests, real Uvicorn HTTP smoke (auth, chat, poll), syntax and lint. Discord components are exercised through automated mocks and construction tests. A real Discord gateway login, real LLM call, Docker execution and live PostgreSQL have not been verified in the current environment. Those require your test server token and deployment infrastructure. The source is production-oriented, not a claim of independently certified production readiness. Follow the release checklist before deploying publicly.
