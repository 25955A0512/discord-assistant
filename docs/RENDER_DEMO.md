# Free Render demonstration

The Render Blueprint uses one free Docker web service, running the authenticated
FastAPI backend and Discord gateway as two supervised processes. It is separate
from the production Docker Compose configuration.

1. Create a Render Blueprint from this repository's main branch.
2. Confirm Free compute; do not add paid resources. Enter your Discord bot token
   in Render's secret environment field, never in GitHub or chat.
3. Stop any other instance using the same bot token before deploying. Optionally
   set DISCORD_GUILD_ID to a test server's ID for rapid slash-command registration.
4. Deploy, then open the service's /health/ready URL to wake it for your demo.
   A healthy API alone does not prove Discord is connected. Wait for
   discord_gateway_ready in Render logs and verify /status and /studio inside Discord.

**Limitations:** Render's free service spins down after 15 minutes without
inbound traffic; Discord gateway traffic alone does not keep it awake. Open the
health URL before a demonstration and allow time for it to start. SQLite lives
in /tmp; chat, polls, and forms can disappear on sleep, restart, or deploy.
Do not store real user records in this temporary demo. No AI provider is enabled.
Use a paid private backend, background worker, and persistent PostgreSQL for
always-on production operation. See https://render.com/docs/free.
