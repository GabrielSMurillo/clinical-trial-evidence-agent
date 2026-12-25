"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Clinical Trial Evidence Agent API."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Clinical Trial Eligibility & Evidence Triage Agent"
    app_version: str = "0.1.0"
    agent_mode: Literal["auto", "adk_live", "deterministic"] = "auto"
    gemini_api_key: str | None = None
    use_live_apis: bool = False
    default_max_cost_usd: float = 0.05
    daily_budget_usd: float = 5.00
    request_timeout_seconds: float = 8.0
    # Total time for a triage request; must stay below the 30 s timeout of the Next.js BFF proxy.
    triage_deadline_seconds: float = 26.0
    # Hard ceiling on Gemini calls per triage (2 agents, one call each).
    adk_max_llm_calls: int = 4
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,https://gabrielmurillo.dev,https://portfolio-gabriel-murillo.vercel.app"
    cors_origin_regex: str | None = None

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def can_run_live_adk(self) -> bool:
        return bool(self.gemini_api_key) and self.agent_mode != "deterministic"


@lru_cache
def get_settings() -> Settings:
    return Settings()
