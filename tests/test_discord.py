from unittest.mock import AsyncMock, MagicMock

import discord

from discord_assistant.bot import (
    AssistantBot,
    Panel,
    PollButton,
    chat_response,
    poll_embed,
    poll_view,
)
from discord_assistant.config import Settings

KEY = "test-key-for-local-automated-tests-only"


async def test_commands_and_panel():
    bot = AssistantBot(Settings(bot_api_key=KEY))
    try:
        names = {command.name for command in bot.tree.get_commands()}
        assert names == {
            "help",
            "chat",
            "panel",
            "feedback",
            "poll",
            "reset",
            "status",
            "studio",
            "submissions",
        }
        assert bot.intents.message_content is False
        panel = Panel(123)
        assert len(panel.children) == 5
        assert any(isinstance(item, discord.ui.Select) for item in panel.children)
    finally:
        await bot.close()


async def test_persistent_poll_button_ids():
    result = {
        "id": "42",
        "question": "Which?",
        "option_a": "A",
        "option_b": "B",
        "votes_a": 2,
        "votes_b": 1,
        "closed": False,
    }
    view = poll_view(result)
    assert view.is_persistent()
    assert all(isinstance(child, PollButton) for child in view.children)
    assert {child.item.custom_id for child in view.children} == {
        "poll:42:a",
        "poll:42:b",
        "poll:42:close",
    }
    closed_view = poll_view({**result, "closed": True})
    assert all(child.item.disabled for child in closed_view.children)
    assert poll_embed(result).fields[0].name == "A: A"


async def test_chat_interaction_defers_and_edits():
    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild_id = 100
    interaction.channel_id = 200
    interaction.user.id = 300
    interaction.id = 400
    interaction.response.defer = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    interaction.client.user = None
    interaction.client.backend.request = AsyncMock(return_value={"reply": "hello", "mode": "local"})
    await chat_response(interaction, "hi")
    interaction.response.defer.assert_awaited_once_with(thinking=True, ephemeral=True)
    interaction.client.backend.request.assert_awaited_once_with(
        "POST",
        "/chat",
        {
            "guild_id": "100",
            "channel_id": "200",
            "user_id": "300",
            "request_id": "400",
            "message": "hi",
        },
    )
    assert interaction.edit_original_response.await_args.kwargs["embed"].description == "hello"
