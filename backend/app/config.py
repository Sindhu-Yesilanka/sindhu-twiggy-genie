"""Repository-relative configuration. Database settings load only when requested."""
import os
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = ROOT / "data" / "raw" / "1797832421911-twiggy_genie_v1.zip"


def dataset_path(override: str | Path | None = None) -> Path:
    value = override if override is not None else os.environ.get("TWIGGY_DATASET_ZIP")
    return ROOT / value if value is not None else DEFAULT_DATASET


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: SecretStr
    test_database_url: SecretStr | None = None
    app_migration_identity: SecretStr | None = None
    test_migration_identity: SecretStr | None = None


class TokenSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
        hide_input_in_errors=True, frozen=True,
    )

    regular_token_ttl_seconds: int = Field(default=86400, gt=0, le=31536000)
    eval_token_ttl_seconds: int = Field(default=86400, gt=0, le=31536000)
    confirmation_ttl_seconds: int = Field(default=300, gt=0, le=86400)
