"""Exercise the actual migration + Uvicorn server + backend HTTP client end-to-end."""

import asyncio
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def verify(base, key):
    from discord_assistant.client import BackendClient
    from discord_assistant.config import Settings

    async with httpx.AsyncClient(base_url=base, trust_env=False) as health:
        for _ in range(50):
            try:
                r = await health.get("/health/ready")
                if r.status_code == 200:
                    break
            except httpx.TransportError:
                pass
            await asyncio.sleep(0.2)
        else:
            raise RuntimeError("Backend readiness did not pass")
        assert (await health.get("/api/v1/status")).status_code == 401

    client = BackendClient(Settings(bot_api_key=key, backend_url=base))
    try:
        assert (await client.request("GET", "/status"))["chat_mode"] == "local"
        ctx = {"guild_id": "1", "channel_id": "2", "user_id": "3"}
        result = await client.request(
            "POST",
            "/chat",
            {
                **ctx,
                "request_id": "smoke-chat",
                "message": "hello",
            },
        )
        assert "Hello" in result["reply"]
        poll = await client.request(
            "POST",
            "/polls",
            {
                **ctx,
                "request_id": "smoke-poll",
                "question": "Which?",
                "option_a": "A",
                "option_b": "B",
            },
        )
        assert poll["votes_a"] == 0
        poll = await client.request("POST", "/polls/smoke-poll/vote", {**ctx, "option": "a"})
        assert poll["votes_a"] == 1
        form = await client.request(
            "POST",
            "/forms",
            {
                **ctx,
                "request_id": "smoke-form",
                "template": "custom",
                "title": "Intake",
                "values": [{"label": "Goal", "value": "Live demo"}],
            },
        )
        assert form["id"] == "smoke-form"
        rows = await client.request("POST", "/forms/list", ctx)
        assert rows["submissions"][0]["values"][0]["value"] == "Live demo"
        assert (await client.request("POST", "/forms/smoke-form/delete", ctx))["deleted"]
        print("PASS: migration, live HTTP server, auth, chat, poll vote, form save/list/delete")
    finally:
        await client.close()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        key = secrets.token_urlsafe(32)
        port = available_port()
        db = Path(tmp) / "smoke.db"
        env = {
            **os.environ,
            "BOT_API_KEY": key,
            "CHAT_MODE": "local",
            "DATABASE_URL": f"sqlite+aiosqlite:///{db.as_posix()}",
            "PYTHONPATH": str(Path("src").resolve()),
        }
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
        log = Path(tmp) / "server.log"
        with log.open("w+") as stream:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "discord_assistant.api:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--no-access-log",
                ],
                env=env,
                stdout=stream,
                stderr=stream,
            )
            try:
                asyncio.run(verify(f"http://127.0.0.1:{port}", key))
            except Exception:
                stream.seek(0)
                print(stream.read(), file=sys.stderr)
                raise
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    main()
