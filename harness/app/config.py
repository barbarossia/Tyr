from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_url: SecretStr
    harness_token: SecretStr = Field(min_length=32)
    model_provider: Literal["deterministic", "hosted"] = "deterministic"
    model_base_url: str = "https://api.openai.com/v1"
    model_api_key: SecretStr = SecretStr("")
    chat_model: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 1536
    data_root: Path = ROOT / "db"
    skills_root: Path = ROOT / "harness" / "skills"

    @model_validator(mode="after")
    def hosted_requires_credentials(self):
        if self.model_provider == "hosted" and (
            not self.model_api_key.get_secret_value() or not self.chat_model
        ):
            raise ValueError("Hosted mode requires MODEL_API_KEY and CHAT_MODEL")
        if self.embedding_dimension != 1536:
            raise ValueError("The database schema requires 1536-dimensional embeddings")
        return self

    @property
    def model_id(self) -> str:
        return (
            "deterministic-v1" if self.model_provider == "deterministic" else self.embedding_model
        )
