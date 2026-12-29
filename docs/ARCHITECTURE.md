# Architecture and design

## Components

- Gateway: Discord WebSocket connection. Event callbacks turn Discord snowflakes into scoped API inputs, defer slow interactions, await backend results, and present user-friendly embeds. Persistent poll button IDs are parsed by a registered DynamicItem after restart. Panel/confirmation views are intentionally ephemeral and time-limited.
- API: a private versioned HTTP service, bearer authentication, validated schemas, structured errors, per-user rate limit, and live/readiness signals. Business logic does not depend on discord.py.
- Services: authorization rules for poll closure, channel-bound polls, vote upserts (unique poll/user), request receipts, conversation history isolation and expiration. Async DB transactions use SQLAlchemy.
- Provider: a self-contained local assistant and a configurable OpenAI-compatible adapter. No agent tools, remote actions, or privileged platform operations are available to the LLM.
- Database: migrations are a controlled deployment step, not an automatic public endpoint. SQLite is for local development; PostgreSQL for the separate service deployment.

## Example flow: /chat

1. Discord sends an interaction. Gateway immediately defers the response (private by default).
2. Gateway creates ChatRequest with verified Discord guild, channel, user and interaction IDs.
3. API authenticates the gateway, validates input and applies rate limits.
4. Service checks idempotency and reads only recent history for the user/channel/server. It invokes its configured provider, then persists the answer and returns it.
5. Gateway edits the original deferred response. Allowed mentions are disabled.

## Example flow: poll

Creator's command persists the poll. Gateway posts an embed and three persistent buttons. Every click sends a scoped backend request. The backend checks channel, poll open status, and creator ownership for closure; a unique primary key prevents duplicate votes. A new vote replaces that user's earlier choice. The response includes current counts. Gateway serializes edits per poll within one process. Restart restores dynamic interactions without needing to recreate a view per poll.

## Constraints and evolution

One bot gateway and one API worker are the supported topology. In-memory locks and the sliding-window limiter are explicitly process-local. Use shared rate limits (e.g. Redis), distributed locks/idempotency records and message-update coordination before horizontal scaling. Add a provider implementation for future integrations. Do not grant model-generated text access to arbitrary tools or secret values.

The application is intended to be operated on a trusted private service network; it is not an internet-facing identity provider. Discord's verified interaction identity is the gateway's authority. The API trusts that authenticated gateway to report identity accurately. Any external client needs a separate authentication/authorization design.
