"""Single-instance, temporary Render demo; production Compose remains unchanged."""
import os
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from .config import Settings


def main():
    settings = Settings()
    if not settings.discord_token:
        raise SystemExit("Set DISCORD_TOKEN privately before deploying.")
    port = int(os.environ.get("PORT", "10000"))
    env = {**os.environ, "BACKEND_URL": f"http://127.0.0.1:{port}"}
    stopping = False
    children = []

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        migration = subprocess.Popen(
            [sys.executable, "-m", "alembic", "upgrade", "head"], env=env
        )
        children.append(migration)
        while migration.poll() is None and not stopping:
            time.sleep(0.2)
        if stopping:
            return
        if migration.returncode != 0:
            raise SystemExit("Database migration failed.")

        api = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "discord_assistant.api:create_app",
                "--factory", "--host", "0.0.0.0", "--port", str(port),
                "--workers", "1", "--no-access-log",
            ],
            env=env,
        )
        children.append(api)
        deadline = time.monotonic() + 60
        while not stopping:
            if api.poll() is not None or time.monotonic() >= deadline:
                raise SystemExit("Backend did not become ready.")
            try:
                with urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=2) as response:
                    if response.status == 200:
                        break
            except (URLError, TimeoutError):
                pass
            time.sleep(0.5)
        if stopping:
            return
        bot = subprocess.Popen([sys.executable, "-m", "discord_assistant.bot"], env=env)
        children.append(bot)
        while not stopping:
            if api.poll() is not None or bot.poll() is not None:
                raise SystemExit("A required demo process stopped.")
            time.sleep(0.5)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
