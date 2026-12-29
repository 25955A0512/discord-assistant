from fastapi.testclient import TestClient

from discord_assistant.api import create_app

CTX = {"guild_id": "100", "channel_id": "200", "user_id": "300"}


def post(client, path, body):
    return client.post("/api/v1" + path, json=body)


def test_health_and_auth(client):
    assert client.get("/health/live").json() == {"status": "alive"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get("/api/v1/status").json()["chat_mode"] == "local"
    assert (
        client.get("/api/v1/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    )
    assert "X-Request-ID" in client.get("/health/live").headers


def test_chat_reset_scope_and_idempotency(client):
    a = {**CTX, "request_id": "one", "message": "hello"}
    r = post(client, "/chat", a)
    assert r.status_code == 200 and "Hello" in r.json()["reply"]
    assert post(client, "/chat", a).json() == r.json()
    assert post(client, "/chat", {**a, "message": "changed"}).status_code == 409
    mem = {**CTX, "request_id": "two", "message": "memory"}
    assert "1 previous turns" in post(client, "/chat", mem).json()["reply"]
    another = {**mem, "user_id": "400", "request_id": "three"}
    assert "0 previous" in post(client, "/chat", another).json()["reply"]
    assert post(client, "/chat/reset", CTX).status_code == 200
    assert "0 previous" in post(client, "/chat", {**mem, "request_id": "four"}).json()["reply"]


def test_invalid_request(client):
    assert post(client, "/chat", {**CTX, "request_id": "x", "message": " "}).status_code == 422
    assert (
        post(client, "/chat", {**CTX, "request_id": "x", "message": "x" * 2001}).status_code == 422
    )
    assert (
        post(
            client, "/chat", {**CTX, "guild_id": "bad", "request_id": "x", "message": "hello"}
        ).json()["error"]["code"]
        == "invalid_request"
    )


def test_feedback_receipt_and_retry(client):
    req = {**CTX, "request_id": "report1", "category": "bug", "content": "test issue"}
    assert post(client, "/feedback", req).json() == {"id": "report1"}
    assert post(client, "/feedback", req).status_code == 200
    assert post(client, "/feedback", {**req, "content": "changed"}).status_code == 409


def test_poll_permissions_votes_and_closure(client):
    req = {
        **CTX,
        "request_id": "poll1",
        "question": "Which?",
        "option_a": "Python",
        "option_b": "Java",
    }
    r = post(client, "/polls", req)
    assert r.status_code == 200 and r.json()["votes_a"] == 0
    assert post(client, "/polls", req).status_code == 200
    assert post(client, "/polls", {**req, "question": "changed"}).status_code == 409
    assert post(client, "/polls/poll1/vote", {**CTX, "option": "a"}).json()["votes_a"] == 1
    assert post(client, "/polls/poll1/vote", {**CTX, "option": "a"}).json()["votes_a"] == 1
    v = post(client, "/polls/poll1/vote", {**CTX, "option": "b"}).json()
    assert v["votes_a"] == 0 and v["votes_b"] == 1
    assert (
        post(client, "/polls/poll1/vote", {**CTX, "channel_id": "999", "option": "a"}).status_code
        == 404
    )
    assert post(client, "/polls/poll1/close", {**CTX, "user_id": "700"}).status_code == 403
    assert post(client, "/polls/poll1/close", CTX).json()["closed"] is True
    assert post(client, "/polls/poll1/vote", {**CTX, "option": "a"}).status_code == 409


def test_poll_rejects_invalid_options_and_dm(client):
    req = {
        **CTX,
        "request_id": "poll2",
        "question": "Which?",
        "option_a": "Python",
        "option_b": "python",
    }
    assert post(client, "/polls", req).status_code == 400
    assert post(client, "/polls", {**req, "guild_id": "0", "option_b": "Java"}).status_code == 400


def test_rate_limit(settings):
    settings.rate_limit_per_minute = 2
    with TestClient(create_app(settings)) as client:
        client.headers["Authorization"] = f"Bearer {settings.bot_api_key.get_secret_value()}"
        for i in range(2):
            assert (
                post(client, "/chat", {**CTX, "request_id": f"r{i}", "message": "hi"}).status_code
                == 200
            )
        assert (
            post(client, "/chat", {**CTX, "request_id": "r2", "message": "hi"}).status_code == 429
        )
        assert (
            post(
                client, "/chat", {**CTX, "user_id": "301", "request_id": "r3", "message": "hi"}
            ).status_code
            == 200
        )


def test_restart_persists_poll(settings):
    auth = {"Authorization": f"Bearer {settings.bot_api_key.get_secret_value()}"}
    with TestClient(create_app(settings), headers=auth) as client:
        assert (
            post(
                client,
                "/polls",
                {
                    **CTX,
                    "request_id": "restart",
                    "question": "Which?",
                    "option_a": "A",
                    "option_b": "B",
                },
            ).status_code
            == 200
        )
        assert post(client, "/polls/restart/vote", {**CTX, "option": "a"}).status_code == 200
    with TestClient(create_app(settings), headers=auth) as client:
        vote = post(client, "/polls/restart/vote", {**CTX, "user_id": "301", "option": "b"})
        assert vote.json()["votes_a"] == 1 and vote.json()["votes_b"] == 1
