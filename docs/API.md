# Private Backend API v1

The gateway sends `Authorization: Bearer <BOT_API_KEY>`. Use HTTPS if the API crosses a network you do not control. Never embed the service key in browser/frontend code. Swagger UI is intentionally disabled on the running backend; the contracts are defined in `schemas.py`.

## Common context fields

All modifying endpoints take these JSON fields: `guild_id` (string, "0" for DM), `channel_id` (string), `user_id` (string). All values are decimal Discord snowflakes, supplied by the authenticated gateway. A request ID is an interaction or message ID (a string); retries must reuse the same ID and payload.

| Method and path | Extra input | Result |
|---|---|---|
| GET /health/live | none | alive |
| GET /health/ready | none | ready (database and schema), or 503 |
| GET /api/v1/status | none | version, chat_mode |
| POST /api/v1/chat | request_id, message up to 2000 chars | reply, mode |
| POST /api/v1/chat/reset | none | deleted |
| POST /api/v1/feedback | request_id, category (bug/feature/general), content up to 1500 chars | receipt id |
| POST /api/v1/polls | request_id, question, option_a, option_b | poll and counts |
| POST /api/v1/polls/{id}/vote | option ("a" or "b") | current counts |
| POST /api/v1/polls/{id}/close | none, creator context | closed poll |
| POST /api/v1/forms | request_id, template, title, values (1–5 unique label/value pairs) | receipt id |
| POST /api/v1/forms/list | scope context | latest 10 own submissions, values and timestamps |
| POST /api/v1/forms/{id}/delete | scope context | deleted (404 when missing or outside scope) |

A response includes `X-Request-ID`. Errors have `{"error":{"code":"...","message":"..."}}`: 400 invalid semantic request, 401 unauthorized, 403 forbidden, 404 poll not found, 409 conflicting ID/closed poll, 422 invalid body, 429 rate-limited, 503 provider/DB unavailable, 500 unexpected. The API never sends stack traces in HTTP responses.

Example (with backend running locally, using a **test** service token from the developer's own shell):

```json
{
  "guild_id": "1",
  "channel_id": "2",
  "user_id": "3",
  "request_id": "example-chat",
  "message": "hello"
}
```

Retried mutating requests should only repeat the same intended operation; poll vote is a current-state upsert. Discord callbacks never blindly retry after ambiguous failures.

Form records are separate from chat history: /reset does not delete forms. Use /submissions to delete them individually. Keep the API private, use database backups and restrict operator access. The service key authenticates the trusted gateway, not arbitrary Discord users.
