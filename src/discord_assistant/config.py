from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    bot_api_key: SecretStr = Field(min_length=24)
    database_url: str = "sqlite+aiosqlite:///./assistant.db"
    backend_url: str = "http://127.0.0.1:8000"
    discord_token: SecretStr | None = None
    discord_guild_id: int | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    chat_mode: Literal["local", "llm"] = "local"
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    chat_history_turns: int = Field(8, ge=1, le=20)
    chat_retention_days: int = Field(30, ge=1, le=365)
    rate_limit_per_minute: int = Field(20, ge=1, le=1000)
    http_timeout_seconds: float = Field(25, ge=2, le=60)

    @field_validator(
        "discord_token",
        "discord_guild_id",
        "llm_base_url",
        "llm_api_key",
        "llm_model",
        mode="before",
    )
    @classmethod
    def blank_as_none(cls, value):
        return None if value == "" else value

    @model_validator(mode="after")
    def valid_config(self):
        if not self.database_url.startswith(("sqlite+aiosqlite://", "postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must use sqlite+aiosqlite or postgresql+asyncpg")
        if self.chat_mode == "llm":
            if not all((self.llm_base_url, self.llm_api_key, self.llm_model)):
                raise ValueError("LLM mode requires LLM_BASE_URL, LLM_API_KEY, LLM_MODEL")
            if not self.llm_base_url.startswith("https://"):
                raise ValueError("LLM_BASE_URL must use HTTPS")
        return self
