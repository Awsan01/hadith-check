"""Runtime settings, read from the environment (and a local .env in development)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["Settings", "get_settings"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # A full URL wins over the individual parts.
    database_url: SecretStr | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "hadith_check"
    postgres_user: str = "hadith_app"
    postgres_password: SecretStr = SecretStr("")

    data_dir: Path = Path("data")

    # --- API service ---
    api_host: str = "0.0.0.0"  # noqa: S104 (inside its container, behind the internal network)
    api_port: int = 8000
    api_url: str = "http://api:8000"  # how the bot reaches the API
    api_token: SecretStr | None = None  # optional shared secret between bot and API
    api_concurrency: int = 2  # parallel checks; more only oversubscribes the CPU
    # "local": the API runs checks itself (development, tests). "queue": the API hands
    # checks to the arq worker through Redis (production).
    backend: str = "local"
    redis_url: str = "redis://redis:6379/0"
    # Optional cross-encoder reranker (bge-reranker-v2-m3); costly on small CPUs.
    reranker_enabled: bool = False
    # Treat the same hadith in other wording or collections as one answer in the decision
    # (experimental; needs a decision model fitted with it, see eval/reports/README.md).
    variant_aware: bool = False
    # Separate several hadiths pasted into one paragraph (see core/split.py).
    split_merged: bool = False
    heartbeat_url: str = ""  # optional uptime monitor ping (e.g. healthchecks.io)
    heartbeat_interval_seconds: int = 300
    model_threads: int | None = None

    # --- Telegram bot ---
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str = "hadithcheck"
    bot_mode: str = "polling"  # "webhook" only when DOMAIN is set
    domain: str = ""
    webhook_secret: SecretStr | None = None  # checked on every webhook update
    webhook_port: int = 8080

    # --- Limits ---
    rate_limit_per_hour: int = 20
    text_timeout_seconds: float = 5.0
    image_timeout_seconds: float = 15.0

    # --- Privacy ---
    log_hash_salt: SecretStr = SecretStr("")

    def sqlalchemy_url(self) -> str:
        if self.database_url is not None:
            return self.database_url.get_secret_value()
        pw = self.postgres_password.get_secret_value()
        auth = f"{self.postgres_user}:{pw}" if pw else self.postgres_user
        return (
            f"postgresql+psycopg://{auth}@{self.postgres_host}:{self.postgres_port}"
            f"/{self.postgres_db}"
        )

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


@lru_cache
def get_settings() -> Settings:
    return Settings()
