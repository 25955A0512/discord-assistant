"""Discord gateway's typed transport to its own backend."""

import httpx

from .errors import ServiceError


class BackendClient:
    def __init__(self, settings, transport=None):
        self.http = httpx.AsyncClient(
            base_url=settings.backend_url.rstrip("/"),
            headers={"Authorization": f"Bearer {settings.bot_api_key.get_secret_value()}"},
            timeout=httpx.Timeout(settings.http_timeout_seconds + 5, connect=5.0),
            transport=transport,
            follow_redirects=False,
            trust_env=False,  # internal service connection; never forward service credentials to proxies
        )

    async def request(self, method, path, data=None):
        try:
            response = await self.http.request(method, "/api/v1" + path, json=data)
            if response.is_error:
                try:
                    err = response.json()["error"]
                    raise ServiceError(response.status_code, err["code"], err["message"])
                except (ValueError, KeyError, TypeError):
                    raise ServiceError(
                        response.status_code,
                        "backend_error",
                        "The backend could not process that request.",
                    ) from None
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            raise ServiceError(
                503,
                "backend_unavailable",
                "The assistant backend is unavailable. Try again shortly.",
            ) from None

    async def close(self):
        await self.http.aclose()
