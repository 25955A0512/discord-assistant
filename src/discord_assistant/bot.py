"""Discord interactions, slash commands, persistent poll buttons and chat."""

import asyncio
import logging
import re
from typing import Literal

import discord
from discord import app_commands

from .client import BackendClient
from .config import Settings
from .errors import ServiceError
from .interactions import chat_visual, show_history, show_studio
from .logging_config import configure_logging
from .visual import card

log = logging.getLogger(__name__)
BLUE = 0x5865F2
GREEN = 0x57F287
MENTIONS = discord.AllowedMentions.none()
HELP = (
    "**/chat** — Ask the assistant (private by default).\n"
    "**/panel** — Open a menu with buttons, dropdowns and forms.\n"
    "**/poll** — Publish a two-option poll in the current server channel.\n"
    "**/feedback** — Send a private feedback report to the application's database.\n"
    "**/reset** — Delete your chat history in this channel.\n"
    "**/status** — View bot and backend status.\n"
    "**/studio** — Browse visual workflows and custom forms.\n"
    "**/submissions** — Review your saved forms.\n"
    "You can also DM the bot or mention it in a server channel."
)


def context(source):
    if isinstance(source, discord.Interaction):
        guild_id, channel_id, user_id = source.guild_id, source.channel_id, source.user.id
    else:
        guild_id = source.guild.id if source.guild else None
        channel_id, user_id = source.channel.id, source.author.id
    return {
        "guild_id": str(guild_id or 0),
        "channel_id": str(channel_id or 0),
        "user_id": str(user_id),
    }


def embed(title, description, color=BLUE):
    return discord.Embed(title=title, description=description, color=color)


def poll_embed(poll):
    out = embed(
        ("Poll closed" if poll["closed"] else "📊 Community poll"),
        poll["question"],
        GREEN if poll["closed"] else BLUE,
    )
    total = poll["votes_a"] + poll["votes_b"]
    for option in ("a", "b"):
        votes = poll[f"votes_{option}"]
        pct = votes / total if total else 0
        bar = "█" * round(pct * 10) + "░" * (10 - round(pct * 10))
        out.add_field(
            name=f"{option.upper()}: {poll[f'option_{option}']}",
            value=f"{bar}  **{pct:.0%}** • {votes} vote(s)",
            inline=False,
        )
    out.set_footer(
        text=f"{total} voter(s) · "
        + ("Voting finished" if poll["closed"] else "Vote or change your vote below")
    )
    return out


async def fail(interaction, exc):
    message = exc.message if isinstance(exc, ServiceError) else "Something went wrong. Try again."
    if not isinstance(exc, ServiceError):
        log.error("interaction_failed", exc_info=(type(exc), exc, exc.__traceback__))
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True, allowed_mentions=MENTIONS)
        else:
            await interaction.response.send_message(
                message, ephemeral=True, allowed_mentions=MENTIONS
            )
    except discord.HTTPException:
        log.warning("interaction_error_response_failed")


async def chat_response(interaction, message, private=True):
    await interaction.response.defer(thinking=True, ephemeral=private)
    try:
        visual = chat_visual(message, interaction.user.id)
        if visual:
            result, view = visual
            await interaction.edit_original_response(
                embed=result, view=view, allowed_mentions=MENTIONS
            )
            return
        data = await interaction.client.backend.request(
            "POST",
            "/chat",
            {
                **context(interaction),
                "request_id": str(interaction.id),
                "message": message,
            },
        )
        result, view = chat_visual(message, interaction.user.id, data, interaction.client.user)
        await interaction.edit_original_response(embed=result, view=view, allowed_mentions=MENTIONS)
    except ServiceError as exc:
        await interaction.edit_original_response(
            content=exc.message, embed=None, allowed_mentions=MENTIONS
        )


class ChatModal(discord.ui.Modal, title="Ask the assistant"):
    question = discord.ui.TextInput(
        label="Your message", style=discord.TextStyle.paragraph, max_length=2000
    )

    async def on_submit(self, interaction):
        await chat_response(interaction, str(self.question))


class FeedbackModal(discord.ui.Modal, title="Send feedback"):
    feedback = discord.ui.TextInput(
        label="What should we know?", style=discord.TextStyle.paragraph, max_length=1500
    )

    def __init__(self, category="general"):
        super().__init__()
        self.category = category

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            receipt = await interaction.client.backend.request(
                "POST",
                "/feedback",
                {
                    **context(interaction),
                    "request_id": str(interaction.id),
                    "category": self.category,
                    "content": str(self.feedback),
                },
            )
            await interaction.edit_original_response(
                embed=embed("Feedback saved", f"Thanks! Reference: `{receipt['id']}`", GREEN)
            )
        except ServiceError as exc:
            await interaction.edit_original_response(content=exc.message)


class Panel(discord.ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=600)
        self.owner_id = owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Open your own /panel.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Chat", style=discord.ButtonStyle.primary, emoji="💬", row=0)
    async def ask(self, interaction, button):
        await interaction.response.send_modal(ChatModal())

    @discord.ui.button(label="Feedback", style=discord.ButtonStyle.secondary, emoji="✉️", row=0)
    async def feedback(self, interaction, button):
        await interaction.response.send_modal(FeedbackModal())

    @discord.ui.button(label="Reset chat", style=discord.ButtonStyle.danger, row=0)
    async def reset(self, interaction, button):
        await interaction.response.send_message(
            "Delete your saved chat history in this channel? This can't be undone.",
            view=ResetConfirm(interaction.user.id),
            ephemeral=True,
        )

    @discord.ui.button(label="Visual studio", style=discord.ButtonStyle.success, emoji="🧩", row=0)
    async def studio(self, interaction, button):
        await show_studio(interaction)

    @discord.ui.select(
        placeholder="Explore features",
        row=1,
        options=[
            discord.SelectOption(label="Chat", value="chat", emoji="💬"),
            discord.SelectOption(label="Community polls", value="poll", emoji="📊"),
            discord.SelectOption(label="Report a bug", value="bug", emoji="🐛"),
            discord.SelectOption(label="Request a feature", value="feature", emoji="✨"),
        ],
    )
    async def menu(self, interaction, select):
        choice = select.values[0]
        if choice == "chat":
            await interaction.response.send_modal(ChatModal())
        elif choice == "poll":
            await interaction.response.send_message(
                "Use /poll to create a two-choice vote.", ephemeral=True
            )
        else:
            await interaction.response.send_modal(FeedbackModal(choice))

    async def on_error(self, interaction, error, item):
        await fail(interaction, error)


class ResetConfirm(discord.ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=60)
        self.owner_id = owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This isn't your confirmation.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Delete chat history", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.defer()
        try:
            await interaction.client.backend.request("POST", "/chat/reset", context(interaction))
            await interaction.edit_original_response(
                content="Your chat history in this channel was deleted.", view=None
            )
        except ServiceError as exc:
            await interaction.followup.send(exc.message, ephemeral=True)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            content="Cancelled. No data was removed.", view=None
        )
        self.stop()


class PollButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"poll:(?P<poll_id>[A-Za-z0-9_-]{1,64}):(?P<action>a|b|close)",
):
    def __init__(self, poll_id, action, disabled=False):
        self.poll_id, self.action = poll_id, action
        super().__init__(
            discord.ui.Button(
                label={"a": "Vote A", "b": "Vote B", "close": "Close poll"}[action],
                style={
                    "a": discord.ButtonStyle.primary,
                    "b": discord.ButtonStyle.success,
                    "close": discord.ButtonStyle.secondary,
                }[action],
                custom_id=f"poll:{poll_id}:{action}",
                disabled=disabled,
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match):
        return cls(match["poll_id"], match["action"])

    async def callback(self, interaction):
        await interaction.response.defer()
        try:
            lock = interaction.client.poll_locks[hash(self.poll_id) % 128]
            async with lock:
                payload = context(interaction)
                path = f"/polls/{self.poll_id}/"
                if self.action == "close":
                    result = await interaction.client.backend.request(
                        "POST", path + "close", payload
                    )
                else:
                    result = await interaction.client.backend.request(
                        "POST", path + "vote", {**payload, "option": self.action}
                    )
                await interaction.edit_original_response(
                    embed=poll_embed(result), view=poll_view(result)
                )
            if self.action != "close":
                await interaction.followup.send("Vote recorded.", ephemeral=True)
        except ServiceError as exc:
            await interaction.followup.send(exc.message, ephemeral=True)
        except Exception as exc:  # noqa: BLE001 - Discord callback boundary
            await fail(interaction, exc)


def poll_view(result):
    view = discord.ui.View(timeout=None)
    for action in ("a", "b", "close"):
        view.add_item(PollButton(result["id"], action, disabled=result["closed"]))
    return view


class AssistantBot(discord.Client):
    def __init__(self, settings):
        intents = discord.Intents.default()
        # No privileged Message Content intent: Discord supplies DMs and direct mentions.
        super().__init__(intents=intents, allowed_mentions=MENTIONS)
        self.settings = settings
        self.backend = BackendClient(settings)
        self.tree = app_commands.CommandTree(self)
        self.poll_locks = [asyncio.Lock() for _ in range(128)]
        self.register_commands()

    async def setup_hook(self):
        self.add_dynamic_items(PollButton)
        if self.settings.discord_guild_id:
            guild = discord.Object(id=self.settings.discord_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
        else:
            synced = await self.tree.sync()
        log.info("slash_commands_synced", extra={"command": str(len(synced))})

    async def on_ready(self):
        log.info("discord_gateway_ready")

    async def close(self):
        await self.backend.close()
        await super().close()

    async def on_message(self, message):
        if message.author.bot or not self.user:
            return
        dm = message.guild is None
        mentioned = self.user in message.mentions
        if not dm and not mentioned:
            return
        prompt = re.sub(rf"<@!?{self.user.id}>", "", message.content).strip()
        if not prompt:
            await message.reply("Hi! Try /panel or ask me a question.", mention_author=False)
            return
        try:
            async with message.channel.typing():
                visual = chat_visual(prompt, message.author.id)
                if visual:
                    result, view = visual
                    await message.reply(
                        embed=result, view=view, mention_author=False, allowed_mentions=MENTIONS
                    )
                    return
                data = await self.backend.request(
                    "POST",
                    "/chat",
                    {
                        **context(message),
                        "request_id": str(message.id),
                        "message": prompt[:2000],
                    },
                )
                result, view = chat_visual(prompt, message.author.id, data, self.user)
                await message.reply(
                    embed=result, view=view, mention_author=False, allowed_mentions=MENTIONS
                )
        except ServiceError as exc:
            await message.reply(exc.message, mention_author=False)

    def register_commands(self):
        @self.tree.command(name="help", description="Discover what the assistant can do")
        async def help_command(interaction: discord.Interaction):
            await interaction.response.send_message(
                embed=embed("Assistant guide", HELP), ephemeral=True
            )

        @self.tree.command(name="panel", description="Open the interactive control panel")
        async def panel_command(interaction: discord.Interaction):
            await interaction.response.send_message(
                embed=card(
                    "✨ Assistant dashboard",
                    "Your interactive workspace. Choose an action below.",
                    fields=[
                        (
                            "💬 Conversation",
                            "Ask a question or request an interactive template.",
                            True,
                        ),
                        (
                            "🧩 Visual Studio",
                            "Forms, cards, polls and private saved records.",
                            True,
                        ),
                        ("✉️ Feedback", "Submit bug reports or feature requests.", True),
                        ("🔒 Privacy controls", "Reset chat history in this channel.", True),
                    ],
                    footer="Assistant v2 • Private dashboard",
                ),
                view=Panel(interaction.user.id),
                ephemeral=True,
            )

        @self.tree.command(name="studio", description="Open the visual template and form gallery")
        async def studio_command(interaction: discord.Interaction):
            await show_studio(interaction)

        @self.tree.command(name="submissions", description="Review or delete privately saved forms")
        async def submissions_command(interaction: discord.Interaction):
            await show_history(interaction)

        @self.tree.command(name="chat", description="Chat with the assistant")
        @app_commands.describe(message="Your question", private="Only you see the response")
        async def chat_command(
            interaction: discord.Interaction,
            message: app_commands.Range[str, 1, 2000],
            private: bool = True,
        ):
            await chat_response(interaction, message, private)

        @self.tree.command(name="feedback", description="Send private feedback")
        async def feedback_command(
            interaction: discord.Interaction,
            category: Literal["bug", "feature", "general"] = "general",
        ):
            await interaction.response.send_modal(FeedbackModal(category))

        @self.tree.command(name="reset", description="Delete your chat history in this channel")
        async def reset_command(interaction: discord.Interaction):
            await interaction.response.send_message(
                "Delete your saved chat history in this channel?",
                view=ResetConfirm(interaction.user.id),
                ephemeral=True,
            )

        @self.tree.command(name="poll", description="Create a persistent two-option community poll")
        @app_commands.guild_only()
        async def poll_command(
            interaction: discord.Interaction,
            question: app_commands.Range[str, 1, 200],
            option_a: app_commands.Range[str, 1, 80],
            option_b: app_commands.Range[str, 1, 80],
        ):
            await interaction.response.defer(thinking=True)
            try:
                result = await self.backend.request(
                    "POST",
                    "/polls",
                    {
                        **context(interaction),
                        "request_id": str(interaction.id),
                        "question": question,
                        "option_a": option_a,
                        "option_b": option_b,
                    },
                )
                await interaction.edit_original_response(
                    embed=poll_embed(result), view=poll_view(result)
                )
            except ServiceError as exc:
                await interaction.edit_original_response(content=exc.message)

        @self.tree.command(
            name="status", description="Check the assistant's connection and chat mode"
        )
        async def status_command(interaction: discord.Interaction):
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                status = await self.backend.request("GET", "/status")
                mode = (
                    "Offline local replies"
                    if status["chat_mode"] == "local"
                    else "Configured AI provider"
                )
                await interaction.edit_original_response(
                    embed=card(
                        "🟢 Operational",
                        "Discord gateway and backend are connected.",
                        color=GREEN,
                        fields=[
                            ("Gateway latency", f"{round(self.latency * 1000)} ms", True),
                            ("Backend", "Connected", True),
                            ("Chat mode", mode, True),
                            ("Version", status["version"], True),
                        ],
                        footer="Live service status",
                    )
                )
            except ServiceError as exc:
                await interaction.edit_original_response(content=exc.message)

        @self.tree.error
        async def on_command_error(interaction, error):
            await fail(interaction, getattr(error, "original", error))


def main():
    settings = Settings()
    configure_logging(settings.log_level)
    if not settings.discord_token:
        raise SystemExit("Set DISCORD_TOKEN in .env before starting the bot.")
    bot = AssistantBot(settings)
    bot.run(settings.discord_token.get_secret_value(), log_handler=None)


if __name__ == "__main__":
    main()
