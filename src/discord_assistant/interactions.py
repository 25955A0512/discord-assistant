"""Reusable Discord views and modal workflows with owner-bound state."""

import asyncio
from urllib.parse import urlsplit

import discord

from .errors import ServiceError
from .visual import (
    GREEN,
    MUTED,
    ORANGE,
    TEAL,
    TEMPLATES,
    answer_card,
    card,
    custom_from_prompt,
    custom_template,
    route_prompt,
    template_card,
)

MENTIONS = discord.AllowedMentions.none()


def ctx(interaction):
    return {
        "guild_id": str(interaction.guild_id or 0),
        "channel_id": str(interaction.channel_id or 0),
        "user_id": str(interaction.user.id),
    }


def avatar(user):
    return str(user.display_avatar.url) if user and getattr(user, "display_avatar", None) else None


async def notify_error(interaction, exc):
    from .bot import fail

    await fail(interaction, exc)


class OwnerView(discord.ui.View):
    def __init__(self, owner_id, timeout=600):
        super().__init__(timeout=timeout)
        self.owner_id = owner_id
        self.lock = asyncio.Lock()

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "This control belongs to another user. Open your own /panel.", ephemeral=True
            )
            return False
        return True

    async def on_error(self, interaction, error, item):
        await notify_error(interaction, error)


class OwnerModal(discord.ui.Modal):
    def __init__(self, owner_id, title):
        super().__init__(title=title[:45], timeout=600)
        self.owner_id = owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This form is not yours.", ephemeral=True)
            return False
        return True

    async def on_error(self, interaction, error):
        await notify_error(interaction, error)


def gallery_card(user=None):
    return card(
        "✨ Assistant Studio",
        "Choose a workflow below. Forms open inside Discord.",
        color=TEAL,
        fields=[(f"{t.emoji} {t.title}", t.description, True) for t in TEMPLATES.values()]
        + [
            ("📝 Custom form", "Design your own 1–5 questions.", True),
            ("📊 Community poll", "Create a live two-option vote.", True),
            ("🎨 Card builder", "Design an announcement with a thumbnail.", True),
            ("🔒 My workspace", "View or delete recently saved form records.", True),
        ],
        thumbnail=avatar(user),
        footer="Studio v2 • Native Discord interactions",
    )


def template_options():
    return [
        discord.SelectOption(label=t.title, value=t.key, description=t.description, emoji=t.emoji)
        for t in TEMPLATES.values()
    ] + [
        discord.SelectOption(label="Custom form", value="custom", emoji="📝"),
        discord.SelectOption(label="Community poll", value="poll", emoji="📊"),
        discord.SelectOption(label="Card builder", value="card", emoji="🎨"),
        discord.SelectOption(label="My workspace", value="history", emoji="🔒"),
    ]


class StudioView(OwnerView):
    @discord.ui.select(placeholder="Choose an interactive template", options=template_options())
    async def choose(self, interaction, select):
        await open_workflow(interaction, select.values[0])

    @discord.ui.button(label="Ask assistant", emoji="💬", style=discord.ButtonStyle.primary, row=1)
    async def ask(self, interaction, button):
        from .bot import ChatModal

        await interaction.response.send_modal(ChatModal())

    @discord.ui.button(label="My submissions", emoji="📁", row=1)
    async def submissions(self, interaction, button):
        await show_history(interaction)


async def show_studio(interaction):
    await interaction.response.send_message(
        embed=gallery_card(interaction.client.user),
        view=StudioView(interaction.user.id),
        ephemeral=True,
    )


def workflow_card(key):
    if key in TEMPLATES:
        return template_card(TEMPLATES[key])
    options = {
        "custom": ("📝 Custom form builder", "Name your form and choose 1–5 fields."),
        "card": (
            "🎨 Visual card builder",
            "Design a polished embed with title, body, optional field and thumbnail.",
        ),
        "poll": (
            "📊 Poll builder",
            "Create a community vote with a question and two choices. Submitting publishes it in this server channel.",
        ),
    }
    title, description = options[key]
    return card(title, description, color=TEAL, footer="Interactive Studio • Click to continue")


class WorkflowView(OwnerView):
    def __init__(self, owner_id, key):
        super().__init__(owner_id)
        self.key = key

    @discord.ui.button(label="Open form", style=discord.ButtonStyle.primary, emoji="📝")
    async def open_form(self, interaction, button):
        await open_workflow(interaction, self.key, direct=True)

    @discord.ui.button(label="All templates", emoji="🗂️")
    async def gallery(self, interaction, button):
        await show_studio(interaction)


async def open_workflow(interaction, key, direct=False):
    if key == "history":
        await show_history(interaction)
    elif key == "custom":
        await interaction.response.send_modal(CustomTemplateModal(interaction.user.id))
    elif key == "card":
        await interaction.response.send_modal(CardModal(interaction.user.id))
    elif key == "poll":
        if not interaction.guild_id:
            await interaction.response.send_message(
                "Polls require a server channel.", ephemeral=True
            )
        else:
            await interaction.response.send_modal(PollModal(interaction.user.id))
    elif key in TEMPLATES:
        if direct:
            await interaction.response.send_modal(
                TemplateModal(interaction.user.id, TEMPLATES[key])
            )
        else:
            await interaction.response.send_message(
                embed=template_card(TEMPLATES[key]),
                view=WorkflowView(interaction.user.id, key),
                ephemeral=True,
            )
    else:
        await interaction.response.send_message("Unknown template.", ephemeral=True)


class CustomTemplateModal(OwnerModal):
    def __init__(self, owner_id):
        super().__init__(owner_id, "Design a custom form")
        self.form_title = discord.ui.TextInput(label="Form title", max_length=45)
        self.labels = discord.ui.TextInput(
            label="Fields separated by commas", placeholder="Name, Goal, Deadline", max_length=230
        )
        self.add_item(self.form_title)
        self.add_item(self.labels)

    async def on_submit(self, interaction):
        try:
            template = custom_template(str(self.form_title), str(self.labels))
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await interaction.response.send_message(
            embed=template_card(template),
            view=CustomOpenView(self.owner_id, template),
            ephemeral=True,
        )


class CustomOpenView(OwnerView):
    def __init__(self, owner_id, template):
        super().__init__(owner_id)
        self.template = template

    @discord.ui.button(label="Fill custom form", style=discord.ButtonStyle.primary)
    async def open_form(self, interaction, button):
        await interaction.response.send_modal(TemplateModal(self.owner_id, self.template))


class TemplateModal(OwnerModal):
    def __init__(self, owner_id, template, previous=None):
        super().__init__(owner_id, template.title)
        self.template = template
        self.inputs = []
        previous = previous or {}
        for field in template.fields:
            inp = discord.ui.TextInput(
                label=field.label,
                placeholder=field.placeholder or None,
                style=discord.TextStyle.paragraph if field.paragraph else discord.TextStyle.short,
                required=field.required,
                max_length=700 if field.paragraph else 150,
                default=previous.get(field.label),
            )
            self.add_item(inp)
            self.inputs.append(inp)

    async def on_submit(self, interaction):
        values = [{"label": inp.label, "value": str(inp).strip()} for inp in self.inputs]
        if any(
            f.required and not v["value"] for f, v in zip(self.template.fields, values, strict=True)
        ):
            await interaction.response.send_message(
                "Please fill every required field.", ephemeral=True
            )
            return
        preview = form_card(self.template.title, values, "Review your information", color=ORANGE)
        await interaction.response.send_message(
            embed=preview,
            view=FormConfirm(self.owner_id, self.template, values, str(interaction.id)),
            ephemeral=True,
        )


def form_card(
    title, values, description, *, color=TEAL, footer="Private workspace • Only visible to you"
):
    return card(
        title,
        description,
        color=color,
        footer=footer,
        fields=[
            (v["label"], discord.utils.escape_mentions(v["value"]) or "Not provided", False)
            for v in values
        ],
    )


class FormConfirm(OwnerView):
    def __init__(self, owner_id, template, values, request_id):
        super().__init__(owner_id, timeout=600)
        self.template, self.values, self.request_id = template, values, request_id
        self.completed = False

    @discord.ui.button(label="Confirm & save", style=discord.ButtonStyle.success, emoji="✅")
    async def save(self, interaction, button):
        await interaction.response.defer()
        async with self.lock:
            if self.completed:
                await interaction.followup.send("Already processed.", ephemeral=True)
                return
            try:
                receipt = await interaction.client.backend.request(
                    "POST",
                    "/forms",
                    {
                        **ctx(interaction),
                        "request_id": self.request_id,
                        "template": self.template.key,
                        "title": self.template.title,
                        "values": self.values,
                    },
                )
            except ServiceError as exc:
                await interaction.followup.send(exc.message, ephemeral=True)
                return
            self.completed = True
            await interaction.edit_original_response(
                embed=form_card(
                    self.template.title,
                    self.values,
                    f"Saved privately. Reference: `{receipt['id']}`",
                    color=GREEN,
                ),
                view=None,
            )
            self.stop()

    @discord.ui.button(label="Edit", emoji="✏️")
    async def edit(self, interaction, button):
        async with self.lock:
            if self.completed:
                await interaction.response.send_message("Already processed.", ephemeral=True)
                return
            await interaction.response.send_modal(
                TemplateModal(
                    self.owner_id, self.template, {v["label"]: v["value"] for v in self.values}
                )
            )
            self.completed = True
            # Keep this view briefly so stale controls report "Already processed".

    @discord.ui.button(label="Discard", style=discord.ButtonStyle.danger)
    async def discard(self, interaction, button):
        async with self.lock:
            if self.completed:
                await interaction.response.send_message("Already processed.", ephemeral=True)
                return
            self.completed = True
            await interaction.response.edit_message(
                embed=card("Draft discarded", "Nothing was saved.", color=MUTED), view=None
            )
            self.stop()


async def show_history(interaction):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await interaction.client.backend.request("POST", "/forms/list", ctx(interaction))
        rows = result["submissions"]
        history = card(
            "🔒 My workspace",
            "Select a saved record to view or delete it."
            if rows
            else "No forms saved in this channel. Open /studio to create one.",
            color=TEAL,
            fields=[(row["title"], f"Reference: `{row['id']}`", False) for row in rows],
            footer="Last 10 forms • scoped to your user and channel",
        )
        await interaction.edit_original_response(
            embed=history, view=HistoryView(interaction.user.id, rows) if rows else None
        )
    except ServiceError as exc:
        await interaction.edit_original_response(
            embed=card("Workspace unavailable", exc.message, color=ORANGE)
        )


class HistoryView(OwnerView):
    def __init__(self, owner_id, rows):
        super().__init__(owner_id)
        self.ids = {r["id"] for r in rows}
        select = discord.ui.Select(
            placeholder="Open a saved form",
            options=[
                discord.SelectOption(
                    label=r["title"], value=r["id"], description=f"Reference {r['id']}"
                )
                for r in rows
            ],
        )
        select.callback = self.select
        self.add_item(select)
        self.selector = select

    async def select(self, interaction):
        selected_id = self.selector.values[0]
        if selected_id not in self.ids:
            await interaction.response.send_message("Unknown record.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        data = await interaction.client.backend.request("POST", "/forms/list", ctx(interaction))
        selected = next((r for r in data["submissions"] if r["id"] == selected_id), None)
        if not selected:
            await interaction.edit_original_response(
                embed=card("Record unavailable", "It may have been deleted. Reopen /submissions.")
            )
            return
        await interaction.edit_original_response(
            embed=form_card(
                selected["title"], selected["values"], f"Reference: `{selected['id']}`"
            ),
            view=DeleteView(self.owner_id, selected["id"]),
        )


class DeleteView(OwnerView):
    def __init__(self, owner_id, form_id):
        super().__init__(owner_id, timeout=120)
        self.form_id = form_id

    @discord.ui.button(label="Delete saved form", style=discord.ButtonStyle.danger)
    async def delete(self, interaction, button):
        await interaction.response.edit_message(
            embed=card("Delete this form?", "Only this saved form will be deleted.", color=ORANGE),
            view=DeleteConfirm(self.owner_id, self.form_id),
        )
        self.stop()


class DeleteConfirm(OwnerView):
    def __init__(self, owner_id, form_id):
        super().__init__(owner_id, timeout=120)
        self.form_id = form_id

    @discord.ui.button(label="Confirm deletion", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.defer()
        try:
            await interaction.client.backend.request(
                "POST", f"/forms/{self.form_id}/delete", ctx(interaction)
            )
            await interaction.edit_original_response(
                embed=card("Form deleted", color=GREEN), view=None
            )
            self.stop()
        except ServiceError as exc:
            await interaction.followup.send(exc.message, ephemeral=True)

    @discord.ui.button(label="Cancel")
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            embed=card("Kept your form", color=MUTED), view=None
        )
        self.stop()


class PollModal(OwnerModal):
    def __init__(self, owner_id):
        super().__init__(owner_id, "Publish a community poll")
        self.question = discord.ui.TextInput(label="Poll question", max_length=200)
        self.option_a = discord.ui.TextInput(label="First option", max_length=80)
        self.option_b = discord.ui.TextInput(label="Second option", max_length=80)
        for item in (self.question, self.option_a, self.option_b):
            self.add_item(item)

    async def on_submit(self, interaction):
        from .bot import poll_embed, poll_view

        if not interaction.guild_id or not interaction.permissions.send_messages:
            await interaction.response.send_message(
                "You must be able to send messages in a server channel.", ephemeral=True
            )
            return
        await interaction.response.defer(thinking=True)
        try:
            result = await interaction.client.backend.request(
                "POST",
                "/polls",
                {
                    **ctx(interaction),
                    "request_id": str(interaction.id),
                    "question": str(self.question),
                    "option_a": str(self.option_a),
                    "option_b": str(self.option_b),
                },
            )
            await interaction.edit_original_response(
                embed=poll_embed(result), view=poll_view(result), allowed_mentions=MENTIONS
            )
        except ServiceError as exc:
            await interaction.edit_original_response(
                embed=card("Poll not created", exc.message, color=ORANGE)
            )


class CardModal(OwnerModal):
    def __init__(self, owner_id):
        super().__init__(owner_id, "Design an embed")
        self.heading = discord.ui.TextInput(label="Card title", max_length=100)
        self.body = discord.ui.TextInput(
            label="Description", style=discord.TextStyle.paragraph, max_length=1500
        )
        self.field_title = discord.ui.TextInput(
            label="Optional field heading", required=False, max_length=100
        )
        self.field_text = discord.ui.TextInput(
            label="Optional field content",
            required=False,
            style=discord.TextStyle.paragraph,
            max_length=700,
        )
        self.thumbnail = discord.ui.TextInput(
            label="Optional HTTPS thumbnail URL", required=False, max_length=400
        )
        for item in (self.heading, self.body, self.field_title, self.field_text, self.thumbnail):
            self.add_item(item)

    async def on_submit(self, interaction):
        url = str(self.thumbnail).strip()
        if url:
            try:
                parsed = urlsplit(url)
                if (
                    parsed.scheme != "https"
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                ):
                    raise ValueError
            except ValueError:
                await interaction.response.send_message(
                    "Use a public HTTPS image URL.", ephemeral=True
                )
                return
        fields = []
        if str(self.field_title).strip() or str(self.field_text).strip():
            fields.append((str(self.field_title), str(self.field_text), False))
        preview = card(
            str(self.heading),
            str(self.body),
            color=TEAL,
            fields=fields,
            thumbnail=url or avatar(interaction.client.user),
            footer="Created with Assistant Studio",
        )
        await interaction.response.send_message(
            embed=preview,
            view=CardPreview(self.owner_id, preview),
            ephemeral=True,
            allowed_mentions=MENTIONS,
        )


class CardPreview(OwnerView):
    def __init__(self, owner_id, preview):
        super().__init__(owner_id, timeout=300)
        self.preview = preview
        self.published = False

    @discord.ui.button(label="Publish to channel", style=discord.ButtonStyle.success)
    async def publish(self, interaction, button):
        # A public post is always a deliberate button action.
        async with self.lock:
            if self.published:
                await interaction.response.send_message("Already published.", ephemeral=True)
                return
            if not interaction.guild_id or not interaction.permissions.send_messages:
                await interaction.response.send_message(
                    "You need permission to post in a server channel.", ephemeral=True
                )
                return
            await interaction.response.defer(ephemeral=True, thinking=True)
            # Don't retry automatically after an uncertain Discord send.
            self.published = True
            try:
                await interaction.channel.send(embed=self.preview, allowed_mentions=MENTIONS)
            except discord.HTTPException:
                await interaction.edit_original_response(
                    content="Could not confirm publication. Check the channel."
                )
                self.stop()
                return
            await interaction.edit_original_response(embed=card("Card published", color=GREEN))
            self.stop()

    @discord.ui.button(label="Choose color", row=1)
    async def choose_color(self, interaction, button):
        async with self.lock:
            if self.published:
                await interaction.response.send_message("Already processed.", ephemeral=True)
                return
            self.published = True
            await interaction.response.edit_message(
                content="Choose an accent color.",
                embed=None,
                view=ColorView(self.owner_id, self.preview.copy()),
            )
            self.stop()

    @discord.ui.button(label="Discard", style=discord.ButtonStyle.danger)
    async def discard(self, interaction, button):
        async with self.lock:
            if self.published:
                await interaction.response.send_message("Already processed.", ephemeral=True)
                return
            self.published = True
            await interaction.response.edit_message(
                embed=card("Preview discarded", color=MUTED), view=None
            )
            self.stop()


class ColorView(OwnerView):
    def __init__(self, owner_id, preview):
        super().__init__(owner_id)
        self.preview = preview

    @discord.ui.select(
        placeholder="Choose an accent color",
        options=[
            discord.SelectOption(label="Indigo", value="5865F2"),
            discord.SelectOption(label="Teal", value="06B6D4"),
            discord.SelectOption(label="Green", value="57F287"),
            discord.SelectOption(label="Amber", value="F59E0B"),
        ],
    )
    async def color(self, interaction, select):
        async with self.lock:
            if self.is_finished():
                await interaction.response.send_message("Already processed.", ephemeral=True)
                return
            self.preview.color = discord.Color(int(select.values[0], 16))
            await interaction.response.edit_message(
                content=None, embed=self.preview, view=CardPreview(self.owner_id, self.preview)
            )
            self.stop()


class AnswerView(OwnerView):
    @discord.ui.button(label="Follow-up", style=discord.ButtonStyle.primary, emoji="💬")
    async def follow_up(self, interaction, button):
        from .bot import ChatModal

        await interaction.response.send_modal(ChatModal())

    @discord.ui.button(label="Visual templates", emoji="🧩")
    async def gallery(self, interaction, button):
        await show_studio(interaction)

    @discord.ui.button(label="My workspace", emoji="📁")
    async def records(self, interaction, button):
        await show_history(interaction)


def chat_visual(prompt, user_id, data=None, bot_user=None):
    custom = custom_from_prompt(prompt)
    if custom:
        return template_card(custom), CustomOpenView(user_id, custom)
    key = route_prompt(prompt)
    if key:
        return workflow_card(key), WorkflowView(user_id, key)
    if data is None:
        return None
    return answer_card(data["reply"], data["mode"], thumbnail=avatar(bot_user)), AnswerView(user_id)
