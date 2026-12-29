from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Snowflake = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
RequestID = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def bounded(max_len):
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_len)


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Context(Schema):
    guild_id: Snowflake
    channel_id: Snowflake
    user_id: Snowflake

    @property
    def scope(self):
        return f"{self.guild_id}:{self.channel_id}:{self.user_id}"


class ChatRequest(Context):
    request_id: RequestID
    message: Annotated[str, bounded(2000)]


class ChatReply(Schema):
    reply: str
    mode: Literal["local", "llm"]


class FeedbackRequest(Context):
    request_id: RequestID
    category: Literal["bug", "feature", "general"]
    content: Annotated[str, bounded(1500)]


class Receipt(Schema):
    id: str


class PollCreate(Context):
    request_id: RequestID
    question: Annotated[str, bounded(200)]
    option_a: Annotated[str, bounded(80)]
    option_b: Annotated[str, bounded(80)]


class VoteRequest(Context):
    option: Literal["a", "b"]


class PollResult(Schema):
    id: str
    question: str
    option_a: str
    option_b: str
    votes_a: int
    votes_b: int
    closed: bool


class FormValue(Schema):
    label: Annotated[str, bounded(45)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, max_length=700)]


class FormRequest(Context):
    request_id: RequestID
    template: Literal["project", "support", "event", "task", "idea", "custom"]
    title: Annotated[str, bounded(45)]
    values: list[FormValue] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_labels(self):
        if len({item.label.casefold() for item in self.values}) != len(self.values):
            raise ValueError("Field labels must be unique")
        if not any(item.value for item in self.values):
            raise ValueError("At least one value is required")
        return self


class FormResult(Schema):
    id: str
    template: str
    title: str
    values: list[FormValue]
    created_at: str


class FormList(Schema):
    submissions: list[FormResult]
