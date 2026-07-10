from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # GitHub
    github_token: str
    github_webhook_secret: str

    # LLM provider: "openai" | "anthropic" | "ollama" | "groq" | "openai_compatible"
    llm_provider: str = "openai"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str | None = None  # override for "ollama" / "groq" / "openai_compatible"

    # Database
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/pr_review_bot"

    # Review behavior
    ignored_path_patterns: list[str] = [
        "*.lock",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "*.min.js",
        "*.map",
        "**/migrations/**",
        "**/dist/**",
        "**/build/**",
        "**/vendor/**",
    ]
    max_files_per_review: int = 40
    max_diff_chars_per_chunk: int = 6000

    # Which PR actions trigger a review
    reviewable_actions: list[str] = ["opened", "synchronize", "reopened"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
