# Discord Assistant v2: visual interaction design and demo

## Research and product decisions

The upgrade uses proven Discord interaction patterns rather than copying other bots or requiring extra permissions.

| Reference | Pattern | Implemented here |
|---|---|---|
| [Discord component reference](https://docs.discord.com/developers/components/reference) | Embeds and legacy action rows, native buttons, select menus, modal text inputs | Rich embeds with titles, descriptions, thumbnail, fields and footer; native component views. Legacy embed-compatible components are used instead of Components V2 because those cannot coexist with embeds in a message. |
| [Carl-bot](https://docs.carl.gg/) | Reusable embeds, customization, suggestions and command discovery | Template gallery, private suggestions and announcement embed designer |
| [Ticket Tool panels](https://ticket-tool.app/docs/concepts/panels) | User opens category-specific intake flow from panel buttons or select menus | Support intake modal, editable preview, explicit confirmation and saved receipt |
| [EasyPoll](https://easypoll.com/docs/) | Slash command voting, result visibility and poll management | Modal-based two-option polls, live counts and percentage bars, owner-controlled closure; existing persistent vote IDs preserved |
| [sesh event manual](https://sesh.fyi/manual/) | Clear event details and interactive event creation | Private event-plan template collecting logistics and agenda; no actual event publication, RSVP or reminder |

## Demo in three minutes

1. Use /studio. Browse the compact template cards, select **Project brief** and click **Open form**. Fill the form, preview the fields, choose Edit or Confirm & save.
2. Use /submissions. Pick the newly saved record in the dropdown. Show its details, then use the two-step delete action if desired.
3. Ask /chat: Create a custom form with fields Name, Goal, Deadline. The bot constructs a form matching those explicit labels. If unspecified, the designer collects title and labels.
4. Ask /chat: Make an announcement card. Fill the modal, including an optional public HTTPS thumbnail. Select an accent color; review the card; click Publish to channel only when ready.
5. Ask /chat: Create a poll. Fill the three fields, submit to publish in the current server channel, vote, change your vote, and (as owner) close it. Results show percentages and counts.
6. For general AI questions, configure an authorized OpenAI-compatible provider; replies with short Markdown headings are displayed in native embed fields. Local default mode is offline command-aware chat and still supports every structured workflow.

## Architecture and safeguards

Gateway routing is deterministic; user-supplied field labels are validated and not executable. Custom forms support 1–5 fields. Chat/AI output is untrusted text, never an instruction to create arbitrary callbacks, make network calls or publish. Buttons use registered Python handlers. All ordinary views expire and are owner-bound; persistent poll callbacks are scoped and authorized by the backend. Embeds obey Discord limits. Form saves use a stable request identifier, private previews, user/channel/guild scope and explicit confirmation; delete requires confirmation. Form records persist until explicitly deleted. Operations require authenticated gateway transport and rate limiting. A form may contain private information: never include passwords or API keys.

V2 migration is additive and Phase 1 tables and endpoints remain intact. Polls are intentionally still two-choice; existing saved polls work. Event proposals do not actually schedule events; support submissions do not open staff ticket threads. No moderation permissions, role changes, external web dashboards, arbitrary AI-generated widgets, or Discord voice processing are implemented. UI callbacks and state transitions are tested with mocks, not a live Discord account in the build environment. Live user testing remains required.

## GitHub and cloud deployment

The code is ready to place in a private GitHub repository:
- Keep .env, database files, credentials and .venv out of Git. The included .gitignore and .dockerignore do that by default.
- Keep existing Discord token private. Use the cloud platform's secret manager to set DISCORD_TOKEN, BOT_API_KEY (same random value on both services), POSTGRES_PASSWORD or DATABASE_URL, and optional LLM credentials. Never commit these values.
- The CI workflow checks lint, runs tests and exercises the real backend via Uvicorn. Run CI before migration/deployment.
- The Discord gateway needs a **continuously running Python worker**, not a short-lived serverless request handler. Use a Docker-capable VM or container platform with an always-on worker and managed PostgreSQL or a durable database volume. Check plan/charges before provisioning.
- For one private Linux VM with Docker Compose, clone the repository, create .env privately, and execute `docker compose up --build -d`. The compose stack runs PostgreSQL, migration, API and worker (no public API or database port). Monitor `docker compose ps` and logs. Store credentials securely and set up database backups.
- For a managed multi-service platform, deploy the API as an internal service, run `alembic upgrade head` as the release/migration command, use managed PostgreSQL over a private encrypted connection, and configure the bot as exactly one persistent worker with `python -m discord_assistant.bot`. Set BACKEND_URL to the private API address and use /health/ready for readiness. Configure private networking rather than exposing the service unnecessarily.
- First stop a local bot using the same token; register commands on a test guild, then verify /studio, /chat, /submissions, poll voting and an explicit card publish. Enable public/global registration only when validated.

Nothing has been uploaded to GitHub or provisioned in a cloud account by these instructions. A repository, hosting provider and secret setup must be selected before live deployment.
