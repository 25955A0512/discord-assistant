# Deployment, security and operational checklist

## Before go-live

- Use a private test server and token; confirm your seven slash commands and normal DM/mention interaction. Exercise panel buttons, dropdowns, modal validation, private replies, poll voting and closure, and restart behavior.
- Grant only required Discord channel permissions; don't use Administrator. Turn off privileged intents you don't need.
- Use unique high-entropy keys for Discord, backend and PostgreSQL. Rotate immediately if exposed. Restrict access to environment/config and database backups.
- Review dependency changes, lockfiles and security advisories before release; run CI against the exact build. The local checks are not a substitute for testing the real Discord gateway.
- Test the Compose deployment on a staging host with PostgreSQL. Verify schema upgrade, rollback/restore strategy, healthchecks, worker restart, and log retention.
- Keep API/DB private. If an external API endpoint is actually needed, add TLS, network policy and an appropriate external identity layer. Rate limiting is per user within one API worker and protects normal usage, not a public DDoS guarantee.
- Explain data handling to server participants. Local chat stores prompts and replies; older turns are deleted hourly after CHAT_RETENTION_DAYS (default 30). /reset deletes current user's conversation in this channel and server. Feedback and poll records are intentionally retained until operator deletion; define an operational retention policy. Do not solicit personal secrets. If LLM is enabled, prompts and scoped history are sent to the configured provider.

## Runbooks

- Inspect logs: `docker compose logs --tail=100 api bot`. Logs contain request IDs, route names, status and timings, never message bodies or tokens.
- Backend health: `docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read())"`.
- Gateway offline: check token (without printing it), network access, server install and service health. A process running is not proof of a connected gateway.
- Slash commands absent: configure DISCORD_GUILD_ID in development, ensure the right install scopes, and restart the bot to sync.
- Backend unavailable: check database service health, migration status and BOT_API_KEY consistency. For LLM failures, verify model identifier, endpoint and credentials at provider.
- Backup PostgreSQL before migrations: `docker compose exec -T db pg_dump -U assistant -d assistant -Fc > assistant-backup.dump`. Store backups encrypted and test restores in staging; never restore over production without a release plan. This backup command is for a POSIX shell; PowerShell users should use a binary-safe tool or command shell for the redirection.
- Upgrade: back up database and review migrations. Build new images, run `docker compose run --rm migrate`, then restart the API and bot. Do not blindly downgrade data-bearing migrations.
- Stop services without deleting persistent volumes: `docker compose down`. Do not add `-v` unless you intend to delete the database.
- Horizontal scaling requires shared rate-limits/coordination, DB-backed idempotency leases for the LLM, and Discord sharding; the delivered Compose setup deliberately supports one API worker and one bot instance.
