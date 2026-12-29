import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from discord_assistant.api import create_app
from discord_assistant.config import Settings

KEY = "test-key-for-local-automated-tests-only"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    db = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", db)
    monkeypatch.setenv("BOT_API_KEY", KEY)
    monkeypatch.setenv("CHAT_MODE", "local")
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    return Settings(database_url=db, bot_api_key=KEY, rate_limit_per_minute=100)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        client.headers.update({"Authorization": f"Bearer {KEY}"})
        yield client
