from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from discord_assistant.bot import chat_response
from discord_assistant.interactions import (
    CardModal,
    FormConfirm,
    HistoryView,
    PollModal,
    StudioView,
    TemplateModal,
    chat_visual,
)
from discord_assistant.visual import TEMPLATES, answer_card, card, custom_template, route_prompt

CTX = {"guild_id": "101", "channel_id": "202", "user_id": "303"}


@pytest.mark.parametrize(
    ("message", "key"),
    [
        ("Create a project brief", "project"),
        ("I need to open a support ticket", "support"),
        ("Plan an event", "event"),
        ("Make a task planner", "task"),
        ("Submit a suggestion", "idea"),
        ("Create a custom form", "custom"),
        ("Make an announcement card", "card"),
        ("Create a poll", "poll"),
        ("How do I create a poll?", None),
        ("What is a project?", None),
        ("hello", None),
    ],
)
def test_intents(message, key):
    assert route_prompt(message) == key


def test_embed_limits_and_sections():
    result = answer_card("Intro\n## Steps\nFirst step\n## Outcome\nWorking", "llm")
    assert result.description == "Intro"
    assert result.fields[1].name == "Outcome"
    result = card("x" * 500, "y" * 5000, fields=[("field", "z" * 2000, False)] * 30)
    assert len(result) <= 6000
    assert len(result.title) <= 256
    assert len(result.description) <= 4096
    assert all(len(f.value) <= 1024 for f in result.fields)
    raw = "```python\n# comment\nprint(1)\n```"
    assert answer_card(raw, "llm").description == raw


def test_custom_template_validation():
    result = custom_template("Intake", "Name, Topic, Deadline")
    assert len(result.fields) == 3
    for names in ("", "X,x", "a,b,c,d,e,f"):
        with pytest.raises(ValueError):
            custom_template("New", names)


async def test_views_and_modal_construction():
    assert len(StudioView(42).children) == 3
    for template in TEMPLATES.values():
        assert len(TemplateModal(42, template).children) == len(template.fields)
    assert len(PollModal(42).children) == 3
    assert len(CardModal(42).children) == 5
    embed, view = chat_visual("make a project brief", 42)
    assert embed.title.endswith("Project brief")
    assert len(view.children) == 2
    view = HistoryView(42, [{"id": "one", "title": "Project", "values": []}])
    assert isinstance(view.children[0], discord.ui.Select)
    assert view.children[0].options[0].value == "one"


def fake_interaction(user_id=303):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild_id, interaction.channel_id, interaction.user.id = 101, 202, user_id
    interaction.id = 404
    interaction.client.user = None
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client.backend.request = AsyncMock(return_value={"id": "form1"})
    return interaction


async def test_visual_chat_routes_without_provider():
    interaction = fake_interaction()
    await chat_response(interaction, "create a custom survey")
    interaction.client.backend.request.assert_not_awaited()
    kwargs = interaction.edit_original_response.await_args.kwargs
    assert "Custom form" in kwargs["embed"].title
    assert kwargs["view"].owner_id == 303


async def test_owner_check_and_confirm_idempotency():
    template = TEMPLATES["idea"]
    values = [{"label": f.label, "value": "sample"} for f in template.fields]
    view = FormConfirm(303, template, values, "form1")
    other = fake_interaction(999)
    assert not await view.interaction_check(other)
    other.response.send_message.assert_awaited_once()
    interaction = fake_interaction()
    assert await view.interaction_check(interaction)
    await view.save.callback(interaction)
    interaction.client.backend.request.assert_awaited_once_with(
        "POST",
        "/forms",
        {**CTX, "request_id": "form1", "template": "idea", "title": "Suggestion", "values": values},
    )
    await view.save.callback(interaction)
    assert interaction.client.backend.request.await_count == 1


def test_form_api_scope_validation_and_deletion(client):
    payload = {
        **CTX,
        "request_id": "form1",
        "template": "custom",
        "title": "Request",
        "values": [{"label": "Goal", "value": "Prototype"}],
    }
    assert client.post("/api/v1/forms", json=payload).json() == {"id": "form1"}
    assert client.post("/api/v1/forms", json=payload).status_code == 200
    assert client.post("/api/v1/forms", json={**payload, "title": "Different"}).status_code == 409
    assert client.post("/api/v1/forms", json={**payload, "values": []}).status_code == 422
    assert (
        client.post(
            "/api/v1/forms",
            json={
                **payload,
                "values": [{"label": "Goal", "value": "x"}, {"label": "goal", "value": "y"}],
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/forms", json={**payload, "values": [{"label": "Goal", "value": "x" * 701}]}
        ).status_code
        == 422
    )
    data = client.post("/api/v1/forms/list", json=CTX).json()["submissions"]
    assert data[0]["values"] == payload["values"]
    other = {**CTX, "user_id": "999"}
    assert client.post("/api/v1/forms/list", json=other).json() == {"submissions": []}
    assert client.post("/api/v1/forms/form1/delete", json=other).status_code == 404
    assert client.post("/api/v1/forms/form1/delete", json=CTX).json() == {"deleted": True}
    assert client.post("/api/v1/forms/list", json=CTX).json() == {"submissions": []}


def test_form_survives_restart(settings):
    from fastapi.testclient import TestClient

    from discord_assistant.api import create_app

    headers = {"Authorization": f"Bearer {settings.bot_api_key.get_secret_value()}"}
    payload = {
        **CTX,
        "request_id": "persistent",
        "template": "custom",
        "title": "Intake",
        "values": [{"label": "Goal", "value": "Demo"}],
    }
    with TestClient(create_app(settings), headers=headers) as client:
        assert client.post("/api/v1/forms", json=payload).status_code == 200
    with TestClient(create_app(settings), headers=headers) as client:
        assert (
            client.post("/api/v1/forms/list", json=CTX).json()["submissions"][0]["id"]
            == "persistent"
        )


async def test_custom_prompt_creates_explicit_fields():
    from discord_assistant.interactions import CustomOpenView

    result, view = chat_visual("Create a custom form with fields Name, Goal, Deadline", 303)
    assert isinstance(view, CustomOpenView)
    assert [field.label for field in view.template.fields] == ["Name", "Goal", "Deadline"]
    assert "Deadline" in result.fields[0].value


async def test_card_preview_requires_click_and_permits_once():
    from discord_assistant.interactions import CardPreview

    preview = CardPreview(303, card("Announcement", "Preview only"))
    interaction = fake_interaction()
    interaction.permissions.send_messages = False
    interaction.channel.send = AsyncMock()
    await preview.publish.callback(interaction)
    interaction.channel.send.assert_not_awaited()
    interaction.permissions.send_messages = True
    await preview.publish.callback(interaction)
    assert interaction.channel.send.await_count == 1
    await preview.publish.callback(interaction)
    assert interaction.channel.send.await_count == 1


async def test_form_discard_does_not_write():
    template = TEMPLATES["idea"]
    view = FormConfirm(
        303, template, [{"label": f.label, "value": "example"} for f in template.fields], "discard"
    )
    interaction = fake_interaction()
    await view.discard.callback(interaction)
    interaction.client.backend.request.assert_not_awaited()
    assert view.completed and view.is_finished()


async def test_history_queries_fresh_records_instead_of_showing_deleted_data():
    view = HistoryView(
        303, [{"id": "old", "title": "Old", "values": [{"label": "Goal", "value": "Private"}]}]
    )
    interaction = fake_interaction()
    view.selector._values = ["old"]
    interaction.client.backend.request.return_value = {"submissions": []}
    await view.select(interaction)
    assert (
        interaction.edit_original_response.await_args.kwargs["embed"].title == "Record unavailable"
    )
    assert "Private" not in str(
        interaction.edit_original_response.await_args.kwargs["embed"].to_dict()
    )
