"""Safe, deterministic visual templates. Neither chat replies nor users execute code."""

import re
from dataclasses import dataclass

import discord

BLUE = 0x5865F2
TEAL = 0x06B6D4
GREEN = 0x57F287
ORANGE = 0xF59E0B
MUTED = 0x95A5A6


@dataclass(frozen=True)
class Field:
    label: str
    placeholder: str = ""
    paragraph: bool = False
    required: bool = True


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    description: str
    emoji: str
    fields: tuple[Field, ...]


TEMPLATES = {
    "project": Template(
        "project",
        "Project brief",
        "Capture a project idea and its deliverables.",
        "🚀",
        (
            Field("Project name", "e.g. Campus assistant"),
            Field("Problem to solve", "What is the need?", True),
            Field("Proposed solution", "Describe your approach", True),
            Field("Deliverable", "What should be ready?"),
            Field("Deadline", "Date or milestone", required=False),
        ),
    ),
    "support": Template(
        "support",
        "Support request",
        "Collect the details needed to troubleshoot an issue.",
        "🛟",
        (
            Field("Subject", "Short summary"),
            Field("Issue details", "What happened?", True),
            Field("Steps to reproduce", "How can we reproduce the issue?", True, False),
            Field("Expected result", "What should happen?", True, False),
        ),
    ),
    "event": Template(
        "event",
        "Event plan",
        "Create a private event proposal with logistics and agenda.",
        "📅",
        (
            Field("Event name"),
            Field("Date and time", "Include timezone"),
            Field("Location or meeting link"),
            Field("Agenda", "What will happen?", True),
            Field("Audience", "Who should attend?", required=False),
        ),
    ),
    "task": Template(
        "task",
        "Task planner",
        "Capture a goal and break it into actionable work.",
        "🗂️",
        (
            Field("Task or goal"),
            Field("Deadline", "Date or milestone"),
            Field("Next steps", "List your next actions", True),
            Field("Priority", "Low / medium / high"),
            Field("Notes", "", True, False),
        ),
    ),
    "idea": Template(
        "idea",
        "Suggestion",
        "Record an idea and why it matters.",
        "💡",
        (
            Field("Idea title"),
            Field("Description", "", True),
            Field("Expected impact", "", True),
        ),
    ),
}


# Conservative routing: action language is required to avoid hijacking informational questions.
def route_prompt(prompt: str) -> str | None:
    words = set(re.findall(r"[a-z]+", prompt.casefold()))
    action = {
        "create",
        "make",
        "build",
        "open",
        "start",
        "draft",
        "fill",
        "submit",
        "design",
        "need",
        "want",
        "plan",
        "organize",
        "report",
    }
    if not words & action or re.match(
        r"\s*(what|why|how|explain|describe|compare)\b", prompt, re.IGNORECASE
    ):
        return None
    if words & {"poll", "vote", "voting"}:
        return "poll"
    if words & {"announcement", "embed", "card"}:
        return "card"
    if words & {"custom", "survey", "questionnaire", "form", "template"} and not words & {
        "project",
        "support",
        "event",
        "task",
        "suggestion",
        "bug",
    }:
        return "custom"
    if words & {"bug", "support", "ticket", "issue", "problem"}:
        return "support"
    if words & {"project", "proposal", "hackathon", "brief"}:
        return "project"
    if words & {"event", "meeting", "workshop", "session"}:
        return "event"
    if words & {"task", "study", "schedule", "deadline", "todo"}:
        return "task"
    if words & {"idea", "suggestion", "feature"}:
        return "idea"
    return None


def card(
    title,
    description="",
    *,
    color=BLUE,
    footer="Discord Assistant • Interactive workspace",
    fields=(),
    thumbnail=None,
):
    result = discord.Embed(title=title[:256], description=description[:4096] or None, color=color)
    # Discord limits each field and the combined embed to 6000 characters.
    used = len(result.title or "") + len(result.description or "") + len(footer[:2048])
    for name, value, inline in fields:
        if used + 4 >= 6000 or len(result.fields) >= 25:
            break
        name = str(name).strip()[:256] or "Details"
        remaining = 6000 - used - len(name)
        if remaining <= 0:
            break
        value = str(value).strip()[: min(1024, remaining)] or "—"
        result.add_field(name=name, value=value, inline=inline)
        used += len(name) + len(value)
    result.set_footer(text=footer[:2048])
    if thumbnail:
        result.set_thumbnail(url=thumbnail)
    return result


def answer_card(reply, mode, thumbnail=None):
    """Split sectioned answers into native embed fields; don't execute model markup."""
    footer = (
        "Local assistant • Private actions"
        if mode == "local"
        else "AI response • Verify important details"
    )
    # Keep code blocks and arbitrary text intact. Model is encouraged to use simple headings.
    if "```" not in reply:
        parts = re.split(r"(?m)^#{1,3}\s+(.+)\s*$", reply)
        if len(parts) >= 3:
            fields = [(parts[i], parts[i + 1], False) for i in range(1, len(parts), 2)]
            if len(fields) <= 12 and all(len(v.strip()) <= 1024 for _, v, _ in fields):
                return card(
                    "Assistant response",
                    parts[0].strip(),
                    footer=footer,
                    fields=fields,
                    thumbnail=thumbnail,
                )
    return card("Assistant response", reply, footer=footer, thumbnail=thumbnail)


def template_card(template: Template):
    return card(
        f"{template.emoji} {template.title}",
        template.description,
        color=TEAL,
        fields=[
            ("What you'll fill in", "\n".join(f"• {f.label}" for f in template.fields), False),
            ("Privacy", "Preview before saving. Only you can review your saved forms.", False),
        ],
        footer="Template • No information saved until confirmed",
    )


def custom_template(title: str, field_labels: str) -> Template:
    title = title.strip()
    labels = [x.strip() for x in field_labels.split(",")]
    if (
        not title
        or len(title) > 45
        or not 1 <= len(labels) <= 5
        or any(not x or len(x) > 45 for x in labels)
    ):
        raise ValueError(
            "Use a title up to 45 characters and 1–5 comma-separated labels (each up to 45)."
        )
    if len({label.casefold() for label in labels}) != len(labels):
        raise ValueError("Each field label must be unique.")
    return Template(
        "custom",
        title,
        "Fill in the requested information.",
        "📝",
        tuple(Field(label, paragraph=True) for label in labels),
    )


def custom_from_prompt(prompt: str) -> Template | None:
    """Only use explicitly supplied labels, never invent arbitrary fields."""
    if route_prompt(prompt) != "custom":
        return None
    match = re.search(r"\bfields?\s*(?:named\s+|:\s*|=\s*|are\s+)?(.+)$", prompt, re.IGNORECASE)
    if not match:
        return None
    try:
        labels = match.group(1).strip().rstrip(".")
        return custom_template("Custom intake", labels)
    except ValueError:
        return None
