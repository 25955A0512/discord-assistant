import pytest

from discord_assistant import render_demo


def test_missing_token_stops_before_starting_processes(monkeypatch):
    monkeypatch.setenv("BOT_API_KEY", "test-only-not-a-production-secret")
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="Set DISCORD_TOKEN"):
        render_demo.main()


def test_demo_migrates_then_starts_api_and_gateway(monkeypatch):
    monkeypatch.setenv("BOT_API_KEY", "test-only-not-a-production-secret")
    monkeypatch.setenv("DISCORD_TOKEN", "not-a-real-token")
    monkeypatch.setenv("PORT", "12345")
    commands = []
    stopped = []

    class Process:
        def __init__(self, command, env):
            self.module = command[2]
            self.returncode = 0 if self.module == "alembic" else None
            commands.append((self.module, env["BACKEND_URL"]))

        def poll(self):
            return 1 if self.module == "discord_assistant.bot" else self.returncode

        def terminate(self):
            stopped.append(self.module)
            self.returncode = -15

        def wait(self, timeout=None):
            return self.returncode

    class Healthy:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

    monkeypatch.setattr(render_demo.subprocess, "Popen", Process)
    monkeypatch.setattr(render_demo.signal, "signal", lambda *_args: None)
    monkeypatch.setattr(render_demo, "urlopen", lambda *args, **kwargs: Healthy())
    with pytest.raises(SystemExit, match="required demo process stopped"):
        render_demo.main()
    assert [name for name, _ in commands] == ["alembic", "uvicorn", "discord_assistant.bot"]
    assert all(url == "http://127.0.0.1:12345" for _, url in commands)
    assert stopped == ["uvicorn"]
